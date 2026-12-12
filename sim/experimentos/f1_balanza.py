"""F1: cómo se asienta la lectura de la balanza y cuánto tiempo de pesaje hace falta.

Corre el universo corto y graba, en cada paso, la lectura de la celda y qué cajas la tocan.
Para cada caja toma el intervalo en que está entera y sola sobre la balanza (verdad del
simulador, por contactos) y mide el error de la lectura respecto de su masa real según
cuánto se espera para empezar a promediar (asentamiento) y cuánto se promedia (pesaje).

Uso: sim/.venv/Scripts/python sim/experimentos/f1_balanza.py [segundos]
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from linea.escena.balanza import Balanza  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.universo import RAIZ, cargar  # noqa: E402

duracion = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
u = replace(cargar(RAIZ / "universos/f1-corto.json"), duracion=duracion)

registro: dict[int, list[tuple[float, float]]] = {}
masa: dict[int, float] = {}
formato: dict[int, str] = {}
estado = {}


def observar(t, m, d, activas):
    if "bal" not in estado:
        estado["bal"] = Balanza(m, "balanza")
        estado["cintas"] = {mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, n) for n in u.cintas}
    bal = estado["bal"]
    w = bal.lectura(d)
    sobre, fuera = set(), set()
    for i in range(d.ncon):
        g1, g2 = d.contact.geom[i]
        for gc, go in ((g1, g2), (g2, g1)):
            if gc == bal.geom:
                sobre.add(int(m.geom_bodyid[go]))
            elif gc in estado["cintas"] and gc != bal.geom:
                fuera.add(int(m.geom_bodyid[go]))
    if len(sobre) == 1:
        (b,) = sobre
        if b not in fuera:
            a = next(a for a in activas if a.cuerpo.body == b)
            registro.setdefault(a.pieza.caja.id, []).append((t, w))
            masa[a.pieza.caja.id] = float(m.body_mass[b])
            formato[a.pieza.caja.id] = a.cuerpo.formato


correr_linea(u, observar)

print(f"{len(registro)} cajas pesadas en {duracion:.0f} s")
largos = []
ejemplo = None
for cid, filas in registro.items():
    t = np.array([f[0] for f in filas])
    # solo el primer tramo continuo (entera y sola)
    corte = np.nonzero(np.diff(t) > 1.5e-3)[0]
    fin = corte[0] + 1 if corte.size else len(t)
    largos.append(t[fin - 1] - t[0])
    if ejemplo is None and formato[cid] == "F2":
        ejemplo = cid
print(f"tiempo entera y sola: mín {min(largos) * 1000:.0f} ms, máx {max(largos) * 1000:.0f} ms")

filas = registro[ejemplo]
t0 = filas[0][0]
print(f"\ncaja {ejemplo} ({formato[ejemplo]}, {masa[ejemplo] * 1000:.3f} g): error de la lectura cruda")
for i in range(0, len(filas), 5):
    print(f"  {(filas[i][0] - t0) * 1000:5.0f} ms  {(filas[i][1] - masa[ejemplo]) * 1000:+8.4f} g")

print("\nerror máximo |promedio - masa| (g) según asentamiento y pesaje")
pesajes = [0.02, 0.05, 0.1, 0.15]
print("asent \\ pesaje " + "".join(f"{p * 1000:>9.0f}" for p in pesajes))
for asent in (0.0, 0.005, 0.01, 0.02, 0.04):
    linea = f"{asent * 1000:>8.0f} ms    "
    for pes in pesajes:
        peor = 0.0
        for cid, fl in registro.items():
            t = np.array([f[0] for f in fl]) - fl[0][0]
            w = np.array([f[1] for f in fl])
            sel = (t >= asent) & (t < asent + pes)
            if t[-1] < asent + pes - 1e-3:
                peor = np.nan
                break
            peor = max(peor, abs(w[sel].mean() - masa[cid]) * 1000)
        linea += f"{peor:9.4f}"
    print(linea)
