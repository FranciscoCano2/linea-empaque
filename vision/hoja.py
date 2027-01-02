"""Hoja de contacto: varias imágenes de un conjunto con sus etiquetas dibujadas, para revisarlas a ojo.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python vision/hoja.py prueba --camara camara2
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "vision"))

from png import escribir_png, leer_png  # noqa: E402
from rutas import DATOS  # noqa: E402


def dibujar(img: np.ndarray, etiquetas: str) -> np.ndarray:
    """El contorno de cada etiqueta: magenta si está sano, rojo si es una caja abierta o un film roto y amarillo si es una caja
    aplastada o un pack incompleto. El primer lado, en verde."""
    img, (alto, ancho) = img.copy(), img.shape[:2]
    for fila in etiquetas.splitlines():
        color = ((255, 0, 255), (255, 0, 0), (255, 255, 0), (255, 0, 255), (255, 255, 0), (255, 0, 0))[int(fila.split()[0])]
        e = np.array(fila.split()[1:], dtype=float).reshape(4, 2) * (ancho, alto)
        for k in range(4):
            t = np.linspace(0, 1, 800)[:, None]
            p = np.floor(e[k] * (1 - t) + e[(k + 1) % 4] * t).astype(int)
            p = np.clip(p, 0, (ancho - 1, alto - 1))
            img[p[:, 1], p[:, 0]] = (0, 255, 0) if k == 0 else color
    return img


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("nombre", help="carpeta dentro de los datos de visión")
    ap.add_argument("--camara", default="camara2")
    ap.add_argument("--desde", type=int, default=0)
    ap.add_argument("--columnas", type=int, default=3)
    ap.add_argument("--filas", type=int, default=3)
    a = ap.parse_args()
    base = DATOS / a.nombre
    rutas = sorted((base / "images").glob(f"*/{a.camara}-*.png"), key=lambda r: r.name)[a.desde:a.desde + a.columnas * a.filas]
    celdas = [dibujar(leer_png(r), (base / "labels" / r.parent.name / f"{r.stem}.txt").read_text(encoding="utf-8")) for r in rutas]
    celdas += [np.zeros_like(celdas[0])] * (a.columnas * a.filas - len(celdas))
    destino = base / f"hoja-{a.camara}.png"
    escribir_png(destino, np.vstack([np.hstack(celdas[f * a.columnas:(f + 1) * a.columnas]) for f in range(a.filas)]))
    print(destino)
