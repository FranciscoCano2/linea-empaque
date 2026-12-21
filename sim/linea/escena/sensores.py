"""Sensores de presencia por haz y cámara 1 mínima.

Cada haz es un rayo (`mj_ray`) que cruza la cinta de un costado al otro a 5 mm de la
superficie, perpendicular al avance. Solo ve cuerpos móviles (cajas, soportes): los geoms
fijos de la escena no cortan el haz, ni las paletas de los empujadores del retorno (grupo de
geoms 3): en reposo, la del desvío queda donde está el emisor del sensor de la última zona.

La cámara 1 mínima es un haz más que, en el flanco de subida, informa el formato de la caja
que lo cortó. Es la verdad del simulador, sin ruido; la cámara con imagen llega en F2.
"""

from __future__ import annotations

import mujoco
import numpy as np

ALTURA_HAZ = 0.005       # m sobre la cinta
MARGEN = 0.02            # m del emisor y del receptor al borde de la cinta
GRUPOS_VISTOS = np.array([1, 1, 1, 0, 1, 1], dtype=np.uint8)     # todos menos el 3


class Haz:
    def __init__(self, nombre: str, tramo, pos_xy: np.ndarray, z_cinta: float, excluir_cuerpo: int = -1):
        self.nombre = nombre
        lateral = np.array([-tramo.direccion[1], tramo.direccion[0]])
        self.origen = np.array([*(pos_xy + lateral * (tramo.ancho / 2 + MARGEN)), z_cinta + ALTURA_HAZ])
        self.vec = np.array([*(-lateral), 0.0])
        self.largo = tramo.ancho + 2 * MARGEN
        self.excluir = excluir_cuerpo
        self._geom = np.zeros(1, dtype=np.int32)
        self.estado = False
        self.flanco_previo = False

    def leer(self, m: mujoco.MjModel, d: mujoco.MjData) -> int:
        """Geom que corta el haz, o -1. Actualiza `estado`."""
        dist = mujoco.mj_ray(m, d, self.origen, self.vec, GRUPOS_VISTOS, 0, self.excluir, self._geom)
        hit = 0.0 <= dist <= self.largo
        self.estado = bool(hit)
        return int(self._geom[0]) if hit else -1
