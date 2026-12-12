"""F0 · Paso de simulación: ¿con qué paso la pila de cajas en la tolva queda estable?

Corre el universo de prueba (30 s, unas 75 cajas que caen a la tolva) con paso de 2 ms
y de 1 ms, para tres semillas, sin la guarda de inestabilidad, y cuenta las cajas que
salen despedidas (alguna posición a más de 3 m del origen).

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f0_tolva.py

Resultado (mujoco 3.17.0, 12/12/2026):
  paso 2 ms  semilla 20261211: 1 caja despedida (29); semilla 1: ninguna; semilla 2: 1 (26)
  paso 1 ms  ninguna en las tres semillas
  (Antes de corregir la masa del arrastre y el atraso de xpos, con 2 ms y 60 s salían
  despedidas las cajas 29, 45 y 119.)
  Otras opciones probadas con 2 ms sin éxito: cono elíptico, armadura y amortiguamiento
  en las juntas libres, margen de contacto de 1 mm, condim 4. Se elige 1 ms.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import linea.escena.simulacion as S  # noqa: E402
from linea.escena.universo import RAIZ, cargar  # noqa: E402


def despedidas(paso: float, semilla: int, duracion: float = 30.0) -> list[int]:
    u = cargar(RAIZ / "universos" / "f0-prueba.json")
    u = dataclasses.replace(
        u, paso=paso, duracion=duracion, generador=dataclasses.replace(u.generador, semilla=semilla)
    )
    guarda, S.V_MAX = S.V_MAX, float("inf")
    try:
        r = S.correr(u)
    finally:
        S.V_MAX = guarda
    return [p.caja.id for p in r.piezas if np.abs(np.asarray(p.pos)).max() > 3]


if __name__ == "__main__":
    for paso in (0.002, 0.001):
        for semilla in (20261211, 1, 2):
            malas = despedidas(paso, semilla)
            print(f"paso {paso * 1e3:.0f} ms  semilla {semilla}: {len(malas)} cajas despedidas {malas}", flush=True)
