"""Celda de carga simulada bajo el tramo de balanza.

La lectura es lo que mediría una celda de carga real: la suma de las fuerzas normales
de todos los contactos sobre el geom de la balanza, dividida por g. No sabe qué caja
tiene encima; eso lo decide la lógica de la entrada con el sensor S1 y el encoder.
"""

from __future__ import annotations

import mujoco
import numpy as np


class Balanza:
    def __init__(self, m: mujoco.MjModel, geom: str):
        self.geom = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, geom)
        if self.geom < 0:
            raise ValueError(f"la escena no tiene el geom de balanza {geom!r}")
        if m.geom_condim[self.geom] != 1:
            raise ValueError("la balanza tiene que ser una cinta con condim=1 (una fila por contacto)")
        self.g = float(np.linalg.norm(m.opt.gravity))

    def lectura(self, d: mujoco.MjData) -> float:
        """kg sobre la celda en el último paso integrado."""
        n = d.ncon
        if n == 0:
            return 0.0
        geom = d.contact.geom[:n]
        sel = np.nonzero((geom[:, 0] == self.geom) | (geom[:, 1] == self.geom))[0]
        if sel.size == 0:
            return 0.0
        return float(np.maximum(d.efc_force[d.contact.efc_address[sel]], 0.0).sum() / self.g)
