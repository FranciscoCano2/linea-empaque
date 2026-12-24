"""Reducción de una trayectoria muestreada a claves.

Se queda con las muestras justas para que, interpolando entre claves (lineal en posición,
slerp en giro, igual que el reproductor), ninguna muestra original quede a más de la
tolerancia. Es Douglas-Peucker con el error medido en el tiempo: un tramo de cinta a
velocidad constante queda en dos claves; una caída que da vueltas, en muchas.
"""

from __future__ import annotations

from typing import Callable

import numpy as np


def continuar_hemisferio(quat: np.ndarray) -> np.ndarray:
    """Cambia el signo de los cuaterniones para que cada uno quede cerca del anterior.

    q y -q son el mismo giro; el reproductor interpola por el camino corto solo si las
    claves vecinas están en el mismo hemisferio.
    """
    q = quat.copy()
    for k in range(1, len(q)):
        if np.dot(q[k - 1], q[k]) < 0:
            q[k] = -q[k]
    return q


def slerp(q0: np.ndarray, q1: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Slerp vectorizado de q0 a q1 (mismo hemisferio) para cada fracción de `a`."""
    cos = float(np.clip(np.dot(q0, q1), -1.0, 1.0))
    if cos > 0.9995:
        q = q0[None, :] + a[:, None] * (q1 - q0)[None, :]
    else:
        th = np.arccos(cos)
        s = np.sin(th)
        q = (np.sin((1 - a) * th) / s)[:, None] * q0 + (np.sin(a * th) / s)[:, None] * q1
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def reducir(t: np.ndarray, pos: np.ndarray, quat: np.ndarray, tol_pos: float, tol_giro: float) -> np.ndarray:
    """Índices de las muestras que quedan como claves (siempre la primera y la última)."""
    n = len(t)
    if n <= 2:
        return np.arange(n)
    guardar = np.zeros(n, dtype=bool)
    guardar[0] = guardar[-1] = True
    pila = [(0, n - 1)]
    while pila:
        i, j = pila.pop()
        if j - i < 2:
            continue
        if np.dot(quat[i], quat[j]) < 0:
            # el reproductor iría por el camino corto y esta validación por el largo: partir
            m = (i + j) // 2
            guardar[m] = True
            pila.append((i, m))
            pila.append((m, j))
            continue
        k = np.arange(i + 1, j)
        a = (t[k] - t[i]) / (t[j] - t[i])
        p = pos[i] + a[:, None] * (pos[j] - pos[i])
        e_pos = np.linalg.norm(pos[k] - p, axis=1) / tol_pos
        q = slerp(quat[i], quat[j], a)
        cos = np.clip(np.abs(np.einsum("ij,ij->i", q, quat[k])), 0.0, 1.0)
        e_giro = 2 * np.arccos(cos) / tol_giro
        e = np.maximum(e_pos, e_giro)
        peor = int(np.argmax(e))
        if e[peor] > 1.0:
            m = int(k[peor])
            guardar[m] = True
            pila.append((i, m))
            pila.append((m, j))
    return np.nonzero(guardar)[0]


def reducir_articular(t: np.ndarray, q: np.ndarray, fk: Callable[[np.ndarray], np.ndarray], tol_pos: float,
                      tol_giro: float, giro: Callable[[np.ndarray], np.ndarray] | None = None) -> np.ndarray:
    """Como `reducir`, para un robot: `q` son los ángulos de los brazos y, al final, el giro. El
    reproductor interpola lineal en los ángulos y aplica la FK, así que el error se mide donde
    importa: en la posición que da `fk` y en el giro. Con `giro`, las dos funciones reciben las filas enteras
    de `q` y el giro es el que da esa función."""
    if giro is None:
        fk_brazos, giro = fk, lambda filas: filas[:, -1]
        fk = lambda filas: fk_brazos(filas[:, :-1])
    n = len(t)
    if n <= 2:
        return np.arange(n)
    pos, psi = fk(q), giro(q)
    guardar = np.zeros(n, dtype=bool)
    guardar[0] = guardar[-1] = True
    # un robot quieto no deja muestras: los bordes de cada hueco son claves seguras
    salto = np.nonzero(np.diff(t) > 1.5 * np.diff(t).min())[0]
    guardar[salto] = guardar[salto + 1] = True
    bordes = np.nonzero(guardar)[0]
    pila = [(int(i), int(j)) for i, j in zip(bordes, bordes[1:])]
    while pila:
        i, j = pila.pop()
        if j - i < 2:
            continue
        k = np.arange(i + 1, j)
        a = ((t[k] - t[i]) / (t[j] - t[i]))[:, None]
        qi = q[i] + a * (q[j] - q[i])
        e = np.maximum(np.linalg.norm(fk(qi) - pos[k], axis=1) / tol_pos,
                       np.abs(giro(qi) - psi[k]) / tol_giro)
        peor = int(np.argmax(e))
        if e[peor] > 1.0:
            m = int(k[peor])
            guardar[m] = True
            pila.append((i, m))
            pila.append((m, j))
    return np.nonzero(guardar)[0]
