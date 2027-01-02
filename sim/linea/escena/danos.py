"""Cajas dañadas: abiertas y aplastadas. La forma que se ve es la que choca.

Las puntas de una caja, por donde se abre, miran a los costados de la cinta (± y en su marco). Por eso la solapa
de una abierta no cambia el largo que mide S1 ni el hueco con la que sigue.

Pesan lo mismo que una sana: la balanza no las distingue, solo la cámara.
"""

from __future__ import annotations

import math

import mujoco
import numpy as np

SOLAPA = 0.024              # m de largo
ESPESOR = 0.0012            # m del cartón de la solapa
LEVANTADA = math.radians(25)
BOCA = 0.001                # m: la punta abierta se ve oscura
COLOR_BOCA = [0.12, 0.09, 0.06, 1.0]

# daño -> las formas que puede tomar. Cada una, además, puede venir dada vuelta: así cualquier punta o esquina aparece
FORMAS = {"abierta": ("abierta",), "aplastada": ("aplastada_a", "aplastada_b")}
TIPO = {forma: dano for dano, formas in FORMAS.items() for forma in formas}
# forma -> (lado de la esquina hundida a lo largo, cuánto del alto baja)
HUNDIDA = {"aplastada_a": (1, 0.35), "aplastada_b": (-1, 0.5)}


def elegir(dano: str, u: float) -> tuple[str, bool]:
    """La forma de un daño y si la caja viene dada vuelta, de un número entre 0 y 1."""
    formas = FORMAS[dano]
    k = min(int(u * 2 * len(formas)), 2 * len(formas) - 1)
    return formas[k // 2], bool(k % 2)


def grupo(formato: str, forma: str) -> str:
    """El grupo de cuerpos, y la forma en el guion, de las cajas de un formato con un daño."""
    return f"{formato}_{forma}"


def vertices(medias, s: int, baja: float, quiebre: tuple[float, float] = (0.1, 0.3)) -> np.ndarray:
    """Los de una caja aplastada (n, 3). Es convexa: la cara de arriba se quiebra en una línea y la esquina baja.
    `s`: de qué lado, a lo largo; `baja`: cuánto, en partes del alto; `quiebre`: dónde corta los dos bordes, más allá del centro."""
    hx, hy, hz = medias
    return np.array([[-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],      # la base
                     [-hx, -hy, hz], [hx, -hy, hz], [-s * hx, hy, hz],                    # las tres esquinas sanas
                     [s * hx, -quiebre[0] * hy, hz], [-quiebre[1] * s * hx, hy, hz],                     # el quiebre
                     [s * hx * 0.96, hy * 0.97, hz - 2 * hz * baja]])                      # la hundida


def partes(medias, color, solapa: float = SOLAPA, levantada: float = LEVANTADA) -> list[dict]:
    """Las de una caja abierta: el cuerpo, la boca oscura y la solapa a medio levantar."""
    hx, hy, hz = medias
    c, s = math.cos(levantada), math.sin(levantada)
    clara = [*(min(1.0, 0.7 * v + 0.3) for v in color[:3]), 1.0]                  # el revés del cartón
    return [
        {"medias": [hx, hy - BOCA / 2, hz], "pos": [0.0, -BOCA / 2, 0.0], "quat": [1.0, 0.0, 0.0, 0.0], "color": list(color)},
        {"medias": [hx, BOCA / 2, hz], "pos": [0.0, hy - BOCA / 2, 0.0], "quat": [1.0, 0.0, 0.0, 0.0], "color": COLOR_BOCA},
        {"medias": [hx - 0.002, solapa / 2, ESPESOR / 2], "pos": [0.0, hy + solapa / 2 * c, hz - ESPESOR / 2 + solapa / 2 * s],
         "quat": [math.cos(levantada / 2), math.sin(levantada / 2), 0.0, 0.0], "color": clara},
    ]


def agregar_cuerpo(spec: mujoco.MjSpec, nombre: str, pos, medias, forma: str, peso: float, color, friccion) -> None:
    """Un cuerpo con la forma dañada, sin colisiones hasta que entre a la línea. La masa es la de la caja sana: lo de
    adentro no se movió."""
    b = spec.worldbody.add_body(name=nombre, pos=list(pos), gravcomp=1.0)
    b.add_freejoint()
    lados = 2 * np.asarray(medias)
    b.explicitinertial, b.mass, b.ipos = True, peso, [0.0, 0.0, 0.0]
    b.inertia = [peso / 12 * (lados[1] ** 2 + lados[2] ** 2), peso / 12 * (lados[0] ** 2 + lados[2] ** 2), peso / 12 * (lados[0] ** 2 + lados[1] ** 2)]
    kw = dict(friction=friccion, contype=0, conaffinity=0)
    if TIPO[forma] == "aplastada":
        malla = f"malla_{nombre.rsplit('_', 1)[0]}"
        if all(x.name != malla for x in spec.meshes):
            spec.add_mesh(name=malla, uservert=vertices(medias, *HUNDIDA[forma]).ravel().tolist())
        b.add_geom(name=nombre, type=mujoco.mjtGeom.mjGEOM_MESH, meshname=malla, rgba=color, **kw)
        return
    for k, p in enumerate(partes(medias, color)):
        b.add_geom(name=nombre if k == 0 else f"{nombre}_{k}", type=mujoco.mjtGeom.mjGEOM_BOX, size=p["medias"], pos=p["pos"], quat=p["quat"],
                   rgba=p["color"], **kw)


def forma_js(medias, forma: str, color) -> dict:
    """Cómo la dibuja el reproductor."""
    if TIPO[forma] == "aplastada":
        return {"tipo": "convexa", "vertices": vertices(medias, *HUNDIDA[forma]).tolist(), "color": list(color)}
    return {"tipo": "compuesta", "partes": partes(medias, color)}
