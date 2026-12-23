"""Sensores de presencia por haz y cámara 1 mínima.

Cada haz es un rayo (`mj_ray`) que cruza la cinta de un costado al otro a 5 mm de la
superficie, o a la altura que diga la disposición, perpendicular al avance. Solo ve cuerpos móviles (cajas, soportes): los geoms
fijos de la escena no cortan el haz, ni las paletas de los empujadores del retorno (grupo de
geoms 3): en reposo, la del desvío queda donde está el emisor del sensor de la última zona.

La cámara 1 mínima es un haz más que, en el flanco de subida, informa el formato de la caja
que lo cortó. Es la verdad del simulador, sin ruido; la cámara con imagen llega en F2.

Casi siempre no hay nada cerca de casi ningún haz: `Cercania` descarta de una sola cuenta los
haces que no tocan la esfera envolvente de ningún geom móvil, y esos no tiran el rayo.
"""

from __future__ import annotations

import mujoco
import numpy as np

ALTURA_HAZ = 0.005       # m sobre la cinta
MARGEN = 0.02            # m del emisor y del receptor al borde de la cinta
GRUPOS_VISTOS = np.array([1, 1, 1, 0, 1, 1], dtype=np.uint8)     # todos menos el 3


class Haz:
    def __init__(self, nombre: str, tramo, pos_xy: np.ndarray, z_cinta: float, excluir_cuerpo: int = -1,
                 altura: float = ALTURA_HAZ):
        self.nombre = nombre
        lateral = np.array([-tramo.direccion[1], tramo.direccion[0]])
        self.origen = np.array([*(pos_xy + lateral * (tramo.ancho / 2 + MARGEN)), z_cinta + altura])
        self.vec = np.array([*(-lateral), 0.0])
        self.largo = tramo.ancho + 2 * MARGEN
        self.excluir = excluir_cuerpo
        self._geom = np.zeros(1, dtype=np.int32)
        self.estado = False
        self.flanco_previo = False

    def libre(self) -> int:
        """Lo que da `leer` cuando se sabe que nada corta el haz."""
        self.estado = False
        return -1

    def leer(self, m: mujoco.MjModel, d: mujoco.MjData) -> int:
        """Geom que corta el haz, o -1. Actualiza `estado`."""
        dist = mujoco.mj_ray(m, d, self.origen, self.vec, GRUPOS_VISTOS, 0, self.excluir, self._geom)
        hit = 0.0 <= dist <= self.largo
        self.estado = bool(hit)
        return int(self._geom[0]) if hit else -1


class Cercania:
    """Qué haces pueden estar cortados: los que pasan a menos de su radio envolvente del centro
    de algún geom que el rayo ve (de un cuerpo móvil o mocap, de los grupos vistos)."""

    def __init__(self, m: mujoco.MjModel, haces: list[Haz]):
        cuerpo = m.geom_bodyid
        movil = (m.body_weldid[cuerpo] != 0) | (m.body_mocapid[m.body_rootid[cuerpo]] >= 0)
        grupo = np.clip(m.geom_group, 0, 5)
        # un cuerpo que todos los haces excluyen no corta ninguno
        excluidos = {h.excluir for h in haces}
        if len(excluidos) == 1:
            movil &= cuerpo != excluidos.pop()
        self.geoms = np.nonzero(movil & (GRUPOS_VISTOS[grupo] == 1))[0]
        self.radios = m.geom_rbound[self.geoms] + 1e-6
        # dos ejes en el plano por haz: a lo largo del rayo y atravesado
        self.largo = np.array([h.vec[:2] for h in haces])
        self.traves = self.largo[:, ::-1] * np.array([-1.0, 1.0])
        origen = np.array([h.origen[:2] for h in haces])
        self.o_largo = (origen * self.largo).sum(axis=1)[:, None]
        self.o_traves = (origen * self.traves).sum(axis=1)[:, None]
        self.z = np.array([h.origen[2] for h in haces])[:, None]
        self.alcance = np.array([h.largo for h in haces])[:, None]

        # caja que encierra todos los haces: primero se descarta lo que no la toca
        puntas = np.array([p for h in haces for p in (h.origen, h.origen + h.vec * h.largo)])
        self.desde, self.hasta = puntas.min(axis=0) - self.radios[:, None], puntas.max(axis=0) + self.radios[:, None]

    def leer(self, d: mujoco.MjData) -> list[bool]:
        pos = d.geom_xpos[self.geoms]
        cerca = np.flatnonzero(((pos >= self.desde) & (pos <= self.hasta)).all(axis=1))
        pos, r = pos[cerca], self.radios[cerca]
        p = pos[:, :2].T
        s = self.largo @ p - self.o_largo
        return ((np.abs(self.traves @ p - self.o_traves) <= r) & (np.abs(pos[:, 2] - self.z) <= r)
                & (s >= -r) & (s <= self.alcance + r)).any(axis=1).tolist()
