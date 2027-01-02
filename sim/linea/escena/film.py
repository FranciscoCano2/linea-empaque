"""Un pack por dentro: dónde va cada caja y el film que las envuelve, entero o roto.

Para la física un pack sellado es un solo cuerpo. Esto es lo que ve una cámara: las cajas y el film. Son las mismas
medidas con las que lo dibuja el reproductor (`web/src/reproductor/packs.ts`).
"""

from __future__ import annotations

import numpy as np

FILM = 0.0008                # m que sobresale
JUNTA = 0.0004               # m que se achica cada caja por lado: deja ver dónde termina una y empieza la otra
COLOR = (0.91, 0.957, 1.0, 0.3)


def lugar(n: int, fila: int, filas: int) -> tuple[float, float]:
    """Lugar `n` de la grilla, en cajas desde el centro del pack: a lo largo y a lo ancho."""
    return n // filas - (fila - 1) / 2, n % filas - (filas - 1) / 2


def caja_en_pack(caja: np.ndarray, n: int, fila: int, filas: int) -> tuple[np.ndarray, np.ndarray]:
    """Centro, en el marco del pack, y medias de la caja del lugar `n`, con su junta."""
    i, j = lugar(n, fila, filas)
    return np.array([2 * caja[0] * i, 2 * caja[1] * j, 0.0]), caja - [JUNTA, JUNTA, 0.0]


def entero(caja: np.ndarray, fila: int, filas: int) -> np.ndarray:
    """Medias del film sano, centrado en el pack. Sin una caja queda tenso sobre el hueco."""
    return caja * [fila, filas, 1] + FILM


def roto(caja: np.ndarray, n: int, fila: int, filas: int, parte: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Centro, en el marco de la caja del lugar `n`, y medias del pedazo que le queda: tapa `parte` de la caja, desde el
    borde del pack hacia adentro."""
    mx = caja[0] + FILM
    largo = mx * (0.45 + 0.13 * (n % 4) if parte is None else parte)
    lado = -1 if lugar(n, fila, filas)[0] < 0 else 1
    return np.array([lado * (mx - largo), 0.0, 0.0]), np.array([largo, caja[1] + FILM, caja[2] + FILM])
