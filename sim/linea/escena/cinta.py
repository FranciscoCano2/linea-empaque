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
        es1 = np.isin(geom[:, 0], self._geoms)
        es2 = np.isin(geom[:, 1], self._geoms)
        sel = np.nonzero(es1 | es2)[0]
        if sel.size == 0:
            return
        g_cinta = np.where(es1[sel], geom[sel, 0], geom[sel, 1])
        g_otro = np.where(es1[sel], geom[sel, 1], geom[sel, 0])
        cuerpo = m.geom_bodyid[g_otro]
        libre = self._dof_libre[cuerpo] >= 0
        if not libre.any():
            return
        sel, g_cinta, cuerpo = sel[libre], g_cinta[libre], cuerpo[libre]
        # con condim 1 cada contacto tiene una sola fila: la fuerza normal
        normal = d.efc_force[d.contact.efc_address[sel]]
        normal = np.maximum(normal, 0.0)

        # una cinta por cuerpo: la que más carga (casos raros: caja apoyada en dos cintas)
        for c in self.cintas:
            en_c = g_cinta == c.geom
            if not en_c.any():
                continue
            cuerpos_c, inv = np.unique(cuerpo[en_c], return_inverse=True)
            n_c = np.zeros(cuerpos_c.size)
            np.add.at(n_c, inv, normal[en_c])
            dof = self._dof_libre[cuerpos_c]
            v = np.stack([d.qvel[dof], d.qvel[dof + 1]], axis=1)
            # la velocidad angular de una junta libre está en ejes del cuerpo: pasarla a z del mundo
            w_local = np.stack([d.qvel[dof + 3], d.qvel[dof + 4], d.qvel[dof + 5]], axis=1)
            w = np.einsum("ij,ij->i", d.xmat[cuerpos_c][:, 6:9], w_local)
            # body_mass y no body_subtreemass: el simulador cambia la masa de cada caja al darla de
            # alta y subtreemass no se recalcula (las cajas son cuerpos de un solo nivel)
            masa = m.body_mass[cuerpos_c]
            v_cinta = c.velocidad * c.direccion[:2]
            f = -K_ARRASTRE * masa[:, None] * (v - v_cinta)
            limite = c.mu * n_c
            mod = np.linalg.norm(f, axis=1)
            escala = np.where(mod > limite, limite / np.maximum(mod, 1e-12), 1.0)
            f *= escala[:, None]
            # giro: el par lleva el giro relativo a cero, limitado por mu·N·r
            inercia_z = m.body_inertia[cuerpos_c, 2]
            tau = np.clip(-K_ARRASTRE * inercia_z * w, -limite * RADIO_GIRO, limite * RADIO_GIRO)
            d.xfrc_applied[cuerpos_c, 0] += f[:, 0]
            d.xfrc_applied[cuerpos_c, 1] += f[:, 1]
            d.xfrc_applied[cuerpos_c, 5] += tau
            self._tocados = np.union1d(self._tocados, cuerpos_c)
