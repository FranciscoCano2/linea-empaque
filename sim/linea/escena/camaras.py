"""Cámaras de verdad: dónde está cada una, qué campo ve y la imagen que saca, en color y en profundidad.

Las cuatro miran derecho hacia abajo. El eje x de la imagen es el avance de la cinta, así que en píxeles una
caja gira lo mismo que sobre la cinta. La profundidad da la altura de la cara de arriba y, con ella, los mm.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import mujoco
import numpy as np

from .disposicion import Disposicion

BAJO_LA_CAMARA = 0.255      # m sobre la cinta: la lente de las cámaras 1 y 2, justo debajo de su cuerpo
ALTURA_CAMARA3 = 0.75       # m sobre la cinta
MM_POR_PIXEL = 0.4e-3       # m sobre la cinta, en las cámaras 1, 2 y la de packs
# m que avanza lo que se mira desde que corta el haz hasta la foto: si no, la compuerta abierta tapa la cola de la caja, y
# el túnel, la del pack
RETARDO = {"camara1": 0.02, "camara_pack": 0.05}


@dataclass(frozen=True)
class Camara:
    nombre: str
    centro: np.ndarray       # m, (x, y) de lo que mira
    z_cinta: float           # m
    altura: float            # m, de la cinta a la lente
    campo: float             # m a lo ancho de la imagen, medido sobre la cinta
    pixeles: tuple[int, int] # ancho y alto
    angulo: float = 0.0      # rad, avance de la cinta

    @property
    def foco(self) -> float:
        """Distancia focal, en píxeles."""
        return self.altura * self.pixeles[0] / self.campo

    @property
    def fovy(self) -> float:
        return math.degrees(2 * math.atan(self.pixeles[1] / 2 / self.foco))

    def proyectar(self, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Puntos del mundo (n, 3) a píxeles (n, 2), y su profundidad (m)."""
        p = np.asarray(p, dtype=float)
        c, s = math.cos(self.angulo), math.sin(self.angulo)
        dx, dy = p[:, 0] - self.centro[0], p[:, 1] - self.centro[1]
        z = self.z_cinta + self.altura - p[:, 2]
        return np.column_stack((self.pixeles[0] / 2 + self.foco * (c * dx + s * dy) / z,
                                self.pixeles[1] / 2 - self.foco * (c * dy - s * dx) / z)), z

    def ubicar(self, px: np.ndarray, z: np.ndarray) -> np.ndarray:
        """Píxeles (n, 2) con su profundidad (m) a puntos del mundo (n, 3): la inversa de `proyectar`."""
        px, z = np.asarray(px, dtype=float), np.asarray(z, dtype=float)
        a, b = (px[:, 0] - self.pixeles[0] / 2) * z / self.foco, -(px[:, 1] - self.pixeles[1] / 2) * z / self.foco
        c, s = math.cos(self.angulo), math.sin(self.angulo)
        return np.column_stack((self.centro[0] + c * a - s * b, self.centro[1] + s * a + c * b, self.z_cinta + self.altura - z))


def camaras(disp: Disposicion) -> dict[str, Camara]:
    """Las cámaras de una disposición: la 1 y, según la planta, la 2 y la 3 o la de packs."""
    out = {"camara1": Camara("camara1", disp.camara1, disp.z_cinta, BAJO_LA_CAMARA, 640 * MM_POR_PIXEL, (640, 512))}
    if disp.camara2 is not None:
        out["camara2"] = Camara("camara2", disp.camara2, disp.z_cinta, BAJO_LA_CAMARA, 640 * MM_POR_PIXEL, (640, 512))
    if disp.camara3 is not None:
        x0, x1, y0, y1 = disp.camara3
        out["camara3"] = Camara("camara3", np.array([(x0 + x1) / 2, (y0 + y1) / 2]), disp.z_cinta, ALTURA_CAMARA3, x1 - x0, (1024, 320))
    if disp.agrupadora is not None:
        out["camara_pack"] = Camara("camara_pack", disp.agrupadora.camara, disp.z_cinta, BAJO_LA_CAMARA, 640 * MM_POR_PIXEL, (640, 512),
                                    disp.cintas[disp.agrupadora.revision].angulo)
    return out


def agregar_luces(spec: mujoco.MjSpec) -> None:
    """Dos luces de nave. Solo cambian la imagen: la física no las ve."""
    spec.worldbody.add_light(name="nave_0", pos=[1.2, -1.5, 3.2], dir=[0.1, 0.45, -1.0], diffuse=[0.55, 0.55, 0.55], castshadow=True)
    spec.worldbody.add_light(name="nave_1", pos=[2.8, 1.2, 3.2], dir=[-0.1, -0.35, -1.0], diffuse=[0.3, 0.3, 0.3], castshadow=False)


class Ojo:
    """Saca las imágenes. Con el mismo estado de la escena, los mismos píxeles."""

    def __init__(self, m: mujoco.MjModel) -> None:
        self.m = m
        # sin suavizado de bordes: junto con las sombras, cambia algún píxel entre una imagen y su repetición
        m.vis.quality.offsamples = 0
        m.vis.global_.offwidth, m.vis.global_.offheight = 1024, 512
        self._renders: dict[tuple[int, int], mujoco.Renderer] = {}

    def mirar(self, d: mujoco.MjData, c: Camara) -> tuple[np.ndarray, np.ndarray]:
        """Color (alto, ancho, 3) y profundidad en m (alto, ancho). Pide la cinemática al día, con `mj_camlight`."""
        if c.pixeles not in self._renders:
            self._renders[c.pixeles] = mujoco.Renderer(self.m, c.pixeles[1], c.pixeles[0])
        r = self._renders[c.pixeles]
        self.m.vis.global_.fovy = c.fovy
        cam = mujoco.MjvCamera()
        cam.type = mujoco.mjtCamera.mjCAMERA_FREE
        cam.lookat[:] = [*c.centro, c.z_cinta]
        cam.distance, cam.azimuth, cam.elevation = c.altura, 90.0 + math.degrees(c.angulo), -90.0
        r.update_scene(d, cam)
        color = r.render().copy()
        r.enable_depth_rendering()
        prof = r.render().copy()
        r.disable_depth_rendering()
        return color, prof

    def cerrar(self) -> None:
        for r in self._renders.values():
            r.close()
        self._renders.clear()


def visible(c: Camara, prof: np.ndarray, centro: np.ndarray, rot: np.ndarray, medias: np.ndarray, tol: float = 0.003) -> float:
    """Parte de la cara de arriba de una caja que se ve: la que está en la imagen y a la profundidad que le toca."""
    u = (np.arange(16) + 0.5) / 8 - 1
    gx, gy = np.meshgrid(u, u)
    px, z = c.proyectar(centro + np.column_stack((gx.ravel() * medias[0], gy.ravel() * medias[1], np.full(256, medias[2]))) @ rot.T)
    k = np.floor(px).astype(int)
    dentro = (k[:, 0] >= 0) & (k[:, 0] < c.pixeles[0]) & (k[:, 1] >= 0) & (k[:, 1] < c.pixeles[1])
    k = np.where(dentro[:, None], k, 0)
    return float(np.mean(dentro & (np.abs(prof[k[:, 1], k[:, 0]] - z) < tol)))


def esquinas(c: Camara, centro: np.ndarray, rot: np.ndarray, medias: np.ndarray) -> np.ndarray:
    """Las cuatro esquinas de la cara de arriba, en píxeles (4, 2)."""
    return c.proyectar(centro + np.array([[1, 1, 1], [-1, 1, 1], [-1, -1, 1], [1, -1, 1]]) * medias @ rot.T)[0]
