"""Cintas transportadoras por arrastre.

MuJoCo no tiene velocidad de superficie. Cada cinta es un geom fijo sin fricción
(condim 1 y prioridad, para que mande sobre el geom de la caja) y a cada cuerpo que la
toca se le aplica, en su centro de masa, una fuerza horizontal que imita la fricción de
Coulomb contra una superficie que se mueve a la velocidad de la cinta:

    F = -k·m·(v_cuerpo - v_cinta),   con |F| <= mu·N

y un par de giro alrededor de z que frena el giro relativo, con la misma idea. N sale de
las fuerzas normales de los contactos del paso anterior.

Por qué así y no con una cinta que se mueve de verdad: ver
sim/experimentos/f0_comparar_cinta.py. Con la cinta móvil, las cajas en cola contra un
tope tiemblan (~9 mm/s de velocidad media); con el arrastre quedan quietas.

La fricción de verdad actúa en la base de la caja, no en su centro: acostadas da lo mismo, pero de
canto es lo que las puede voltear. Con `en_la_base`, la fuerza lleva además su momento respecto del
centro de masa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import mujoco
import numpy as np

K_ARRASTRE = 200.0       # 1/s: constante de tiempo de 5 ms para alcanzar la velocidad de la cinta
RADIO_GIRO = 0.02        # m: brazo equivalente del par de fricción de giro
_DOFS = np.array([0, 1, 3, 4, 5])   # dofs de una junta libre: vx, vy y wx, wy, wz en ejes del cuerpo
_FUERZAS = np.array([0, 1, 5])      # columnas de xfrc_applied: fx, fy y el par en z
_MOMENTO = np.array([3, 4])         # y las del par en x e y


@dataclass
class Cinta:
    nombre: str
    geom: int
    direccion: np.ndarray    # vector unitario en el plano xy, mundo
    velocidad: float         # m/s, se puede cambiar entre pasos (indexado)
    mu: float


class Cintas:
    """Aplica el arrastre de todas las cintas de la escena antes de cada mj_step."""

    def __init__(self, m: mujoco.MjModel, config: dict[str, dict], en_la_base: bool = False):
        self.m, self.en_la_base = m, en_la_base
        self.cintas: list[Cinta] = []
        for nombre, c in config.items():
            g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, nombre)
            if g < 0:
                raise ValueError(f"la escena no tiene el geom de cinta {nombre!r}")
            if m.geom_condim[g] != 1 or m.geom_priority[g] < 1:
                raise ValueError(f"la cinta {nombre!r} tiene que tener condim=1 y priority>=1")
            # el eje x local del geom es el sentido de avance
            mat = np.empty(9)
            mujoco.mju_quat2Mat(mat, m.geom_quat[g])
            eje = mat.reshape(3, 3)[:, 0]
            # geoms fijos al mundo: la orientación del cuerpo 0 es la identidad
            eje = np.array([eje[0], eje[1], 0.0])
            eje /= np.linalg.norm(eje)
            self.cintas.append(Cinta(nombre, g, eje, float(c["velocidad_m_s"]), float(c["mu"])))
        self._por_geom = {c.geom: c for c in self.cintas}
        self._geoms = np.array([c.geom for c in self.cintas], dtype=np.int64)
        # geom -> índice de su cinta en self.cintas (-1 si no es cinta): reemplaza a np.isin
        self._cinta_de_geom = np.full(m.ngeom, -1, dtype=np.int64)
        self._cinta_de_geom[self._geoms] = np.arange(len(self.cintas))
        self._mu_c = [float(c.mu) for c in self.cintas]
        self._dir_xy = [tuple(c.direccion[:2].tolist()) for c in self.cintas]
        self._medio_alto = [float(m.geom_size[c.geom][2]) for c in self.cintas]
        self._cuerpo_de_geom = np.array(m.geom_bodyid, dtype=np.int64)
        # cuerpos con junta libre: dirección de su primer dof
        self._dof_libre = np.full(m.nbody, -1, dtype=np.int64)
        for b in range(m.nbody):
            j = m.body_jntadr[b]
            if j >= 0 and m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
                self._dof_libre[b] = m.jnt_dofadr[j]
        self._tocados = np.empty(0, dtype=np.int64)

    def aplicar(self, d: mujoco.MjData) -> None:
        m = self.m
        if self._tocados.size:
            d.xfrc_applied[self._tocados] = 0.0
            self._tocados = np.empty(0, dtype=np.int64)
        n = d.ncon
        if n == 0:
            return
        contacto = d.contact
        geom = contacto.geom
        par = self._cinta_de_geom[geom]
        sel = np.flatnonzero((par >= 0).any(axis=1))
        if sel.size == 0:
            return
        par, geom = par[sel], geom[sel]
        e1 = par[:, 0] >= 0
        i_cinta = np.where(e1, par[:, 0], par[:, 1])
        cuerpo = self._cuerpo_de_geom[np.where(e1, geom[:, 1], geom[:, 0])]
        libre = self._dof_libre[cuerpo] >= 0
        if not libre.all():
            if not libre.any():
                return
            sel, i_cinta, cuerpo = sel[libre], i_cinta[libre], cuerpo[libre]
        # con condim 1 cada contacto tiene una sola fila: la fuerza normal
        normal = np.maximum(d.efc_force[contacto.efc_address[sel]], 0.0)

        # Un grupo por par (cinta, cuerpo), todas las cintas juntas. Una caja apoyada en dos
        # cintas recibe el arrastre de cada una, sumado en el orden de self.cintas (las claves
        # ordenan primero por cinta). Los grupos salen de contar claves (enteros chicos), que
        # suma en el orden de los contactos; después son pocos y conviene ir con números simples.
        nb = m.nbody
        clave = i_cinta * nb + cuerpo
        claves = np.flatnonzero(np.bincount(clave))
        n_c = np.bincount(clave, weights=normal)[claves].tolist()
        cuerpos_c = claves % nb
        vels = d.qvel[self._dof_libre[cuerpos_c][:, None] + _DOFS].tolist()
        ejes_z = d.xmat[cuerpos_c, 6:9].tolist()
        # body_mass y no body_subtreemass: el simulador cambia la masa de cada caja al darla de
        # alta y subtreemass no se recalcula (las cajas son cuerpos de un solo nivel)
        masas, inercias = m.body_mass[cuerpos_c].tolist(), m.body_inertia[cuerpos_c, 2].tolist()
        suma: dict[int, list[float]] = {}
        momento: dict[int, list[float]] = {}
        for ic, b, normal_c, (vx, vy, wx, wy, wz), (ax, ay, az), masa, inercia_z in zip(
                (claves // nb).tolist(), cuerpos_c.tolist(), n_c, vels, ejes_z, masas, inercias):
            v_cinta, (dx, dy) = self.cintas[ic].velocidad, self._dir_xy[ic]
            fx = -K_ARRASTRE * masa * (vx - v_cinta * dx)
            fy = -K_ARRASTRE * masa * (vy - v_cinta * dy)
            limite = self._mu_c[ic] * normal_c
            mod = math.sqrt(fx * fx + fy * fy)
            if mod > limite:
                escala = limite / max(mod, 1e-12)
                fx, fy = fx * escala, fy * escala
            # giro: el par lleva el giro relativo a cero, limitado por mu·N·r. La velocidad
            # angular de una junta libre está en ejes del cuerpo: pasarla a z del mundo. El orden
            # de la suma importa en el último bit: cambiarlo cambia los guiones
            w = ax * wx + az * wz + ay * wy
            tope = limite * RADIO_GIRO
            tau = min(max(-K_ARRASTRE * inercia_z * w, -tope), tope)
            s = suma.get(b)
            if s is None:
                suma[b] = [0.0 + fx, 0.0 + fy, 0.0 + tau]      # 0.0 + x: nunca queda un -0.0
            else:
                s[0], s[1], s[2] = s[0] + fx, s[1] + fy, s[2] + tau
            if self.en_la_base:
                # la cara de arriba en este paso: las cintas de los elevadores suben y bajan. MuJoCo aplica
                # la fuerza en el centro de masa, que en una caja abierta no es el del cuerpo
                z = float(d.geom_xpos[self.cintas[ic].geom][2]) + self._medio_alto[ic]
                h, p = float(d.xipos[b][2]) - z, momento.setdefault(b, [0.0, 0.0])
                p[0], p[1] = p[0] + h * fy, p[1] - h * fx
        tocados = np.array(list(suma), dtype=np.int64)
        d.xfrc_applied[tocados[:, None], _FUERZAS] = list(suma.values())
        if self.en_la_base:
            d.xfrc_applied[tocados[:, None], _MOMENTO] = list(momento.values())
        self._tocados = tocados
