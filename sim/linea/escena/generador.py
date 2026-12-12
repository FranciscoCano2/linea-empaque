"""Generador de cajas con semilla: la misma semilla da siempre la misma secuencia."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .universo import Formato, Generador


@dataclass(frozen=True)
class Caja:
    id: int
    t: float            # s, cuándo entra a la cinta
    y: float            # m, desvío lateral
    giro: float         # rad, desvío de giro alrededor de z
    peso: float         # kg


def secuencia(gen: Generador, formato: Formato, velocidad: float, duracion: float) -> list[Caja]:
    """Cajas que entran a la cinta en [0, duracion).

    El paso entre cajas se sortea de centro a centro y se pasa a tiempo con la velocidad
    de la cinta. Cada caja saca sus números en el mismo orden, así que la secuencia no
    depende de la duración: una corrida más larga agrega cajas al final.
    """
    if velocidad <= 0:
        raise ValueError("la cinta de entrada tiene que avanzar")
    if gen.separacion[0] <= 2 * formato.medias[0]:
        raise ValueError("la separación mínima no deja hueco entre cajas")
    rng = np.random.Generator(np.random.PCG64(gen.semilla))
    cajas: list[Caja] = []
    t = 0.0
    while t < duracion:
        sep, y, giro, peso = (
            rng.uniform(*gen.separacion),
            rng.uniform(-gen.desvio_lateral, gen.desvio_lateral),
            rng.uniform(-gen.desvio_giro, gen.desvio_giro),
            rng.normal(formato.peso, formato.sigma),
        )
        cajas.append(Caja(len(cajas), t, float(y), float(giro), float(peso)))
        t += float(sep) / velocidad
    return cajas
