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
"""

from __future__ import annotations

from dataclasses import dataclass

import mujoco
import numpy as np

K_ARRASTRE = 200.0       # 1/s: constante de tiempo de 5 ms para alcanzar la velocidad de la cinta
RADIO_GIRO = 0.02        # m: brazo equivalente del par de fricción de giro
_LINEAL = np.array([0, 1])       # dofs de una junta libre: vx, vy
_ANGULAR = np.array([3, 4, 5])   # wx, wy, wz en ejes del cuerpo


@dataclass
class Cinta:
    nombre: str
    geom: int
    direccion: np.ndarray    # vector unitario en el plano xy, mundo
    velocidad: float         # m/s, se puede cambiar entre pasos (indexado)
    mu: float


class Cintas:
    """Aplica el arrastre de todas las cintas de la escena antes de cada mj_step."""

    def __init__(self, m: mujoco.MjModel, config: dict[str, dict]):
        self.m = m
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
        self._mu = np.array([c.mu for c in self.cintas])
        self._dir = np.array([c.direccion[:2] for c in self.cintas]).reshape(-1, 2)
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
        geom = d.contact.geom[:n]
        c0 = self._cinta_de_geom[geom[:, 0]]
        c1 = self._cinta_de_geom[geom[:, 1]]
        es1 = c0 >= 0
        sel = np.nonzero(es1 | (c1 >= 0))[0]
        if sel.size == 0:
            return
        e1 = es1[sel]
        i_cinta = np.where(e1, c0[sel], c1[sel])
        g_otro = np.where(e1, geom[sel, 1], geom[sel, 0])
        cuerpo = m.geom_bodyid[g_otro]
        libre = self._dof_libre[cuerpo] >= 0
        if not libre.any():
            return
        sel, i_cinta, cuerpo = sel[libre], i_cinta[libre], cuerpo[libre]
        # con condim 1 cada contacto tiene una sola fila: la fuerza normal
        normal = d.efc_force[d.contact.efc_address[sel]]
        normal = np.maximum(normal, 0.0)

        # Un grupo por par (cinta, cuerpo), todas las cintas juntas. Una caja apoyada en dos
        # cintas recibe el arrastre de cada una, sumado en el orden de self.cintas (las claves
        # ordenan primero por cinta). Las cuentas por cuerpo son las mismas que con un bucle
        # por cinta, así que el resultado no cambia ni en el último bit.
        claves, inv = np.unique(i_cinta * m.nbody + cuerpo, return_inverse=True)
        ic = claves // m.nbody
        cuerpos_c = claves % m.nbody
        n_c = np.zeros(claves.size)
        np.add.at(n_c, inv, normal)
        dof = self._dof_libre[cuerpos_c][:, None]
        v = d.qvel[dof + _LINEAL]
        # la velocidad angular de una junta libre está en ejes del cuerpo: pasarla a z del mundo
        w_local = d.qvel[dof + _ANGULAR]
        w = np.einsum("ij,ij->i", d.xmat[cuerpos_c][:, 6:9], w_local)
        # body_mass y no body_subtreemass: el simulador cambia la masa de cada caja al darla de
        # alta y subtreemass no se recalcula (las cajas son cuerpos de un solo nivel)
        masa = m.body_mass[cuerpos_c]
        vel = np.array([c.velocidad for c in self.cintas])
        v_cinta = (vel[:, None] * self._dir)[ic]
        f = -K_ARRASTRE * masa[:, None] * (v - v_cinta)
        limite = self._mu[ic] * n_c
        mod = np.linalg.norm(f, axis=1)
        escala = np.where(mod > limite, limite / np.maximum(mod, 1e-12), 1.0)
        f *= escala[:, None]
        # giro: el par lleva el giro relativo a cero, limitado por mu·N·r
        inercia_z = m.body_inertia[cuerpos_c, 2]
        tau = np.clip(-K_ARRASTRE * inercia_z * w, -limite * RADIO_GIRO, limite * RADIO_GIRO)
        xf = d.xfrc_applied
        np.add.at(xf[:, 0], cuerpos_c, f[:, 0])
        np.add.at(xf[:, 1], cuerpos_c, f[:, 1])
        np.add.at(xf[:, 5], cuerpos_c, tau)
        self._tocados = np.unique(cuerpos_c)
