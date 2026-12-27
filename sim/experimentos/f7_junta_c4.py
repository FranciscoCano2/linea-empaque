"""¿Cuánto más bajo tiene que ir cada tramo de C4 para que la caja de envío no choque con el canto?

Con las cintas a la misma altura, a veces el borde de la caja choca con el canto de la que sigue y la caja gira, con
lo que lleva adentro. Mide, para varias bajadas, cuántas chocan al cruzar acelerando (el pase de C3 a C4) y a
velocidad constante (entre zonas), y si una caja detenida a caballo de la junta queda vibrando, que es lo que
descartó la bajada en C1 (`f7_juntas.py`). Conclusiones en `docs/fase-7.md`.

    sim/.venv/Scripts/python sim/experimentos/f7_junta_c4.py
"""

from __future__ import annotations

import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from linea.escena.cinta import Cintas  # noqa: E402
from linea.escena.linea import SOLREF_CONTACTO  # noqa: E402

BAJADAS = (0.0, 0.00005, 0.0001, 0.00015, 0.0002)            # m
MEDIAS = {"388 x 260": (0.194, 0.130, 0.031), "336 x 260": (0.168, 0.130, 0.045)}        # m
CARGAS = ((0.9, 0.0), (0.9, 0.015))                          # kg y m que se aparta del medio lo que lleva
GIROS = (0.0, 0.2, 0.5)                                      # grados con que llega
V, A, PASE, JUNTA, LARGO = 0.5, 1.5, 0.006, 0.6, 1.0         # m/s y m/s² de C3 y C4; m del borde al medio de la luz
N, PARADAS = 60, 25                                          # llegadas a la junta por caso, y lugares donde se detiene


def armar(baja: float, medias, masa: float, lado: float):
    esc = mujoco.MjSpec()
    esc.option.timestep, esc.option.integrator = 0.001, mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    for k, (a, b) in enumerate(((0.0, JUNTA - PASE), (JUNTA + PASE, JUNTA + LARGO))):
        esc.worldbody.add_geom(name=f"cinta_{k}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[(b - a) / 2, 0.2, 0.02],
                               pos=[(a + b) / 2, 0, -0.02 - baja * k], friction=[0, 0, 0], condim=1, priority=1)
    c = esc.worldbody.add_body(name="caja", pos=[0.1, 0, medias[2]])
    c.add_freejoint()
    c.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=list(medias), mass=0.2)
    c.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.12, 0.08, 0.02], pos=[0, lado, 0], mass=masa - 0.2, contype=0, conaffinity=0)
    for g in esc.geoms:
        g.solref = [SOLREF_CONTACTO, 1.0]
    m = esc.compile()
    return m, Cintas(m, {f"cinta_{k}": {"velocidad_m_s": 0.0, "mu": 0.5} for k in range(2)}, en_la_base=True)


def correr(m, cintas, medias, x: float, giro: float, v, dura: float):
    """La caja sale de `x` y las dos cintas van a `v(t)`: el tirón más grande (m/s en un paso), lo que gira (grados)
    y lo más rápido que se mueve en el último medio segundo (m/s)."""
    d = mujoco.MjData(m)
    d.qpos[:3] = x, 0.0, medias[2] - 5e-6
    d.qpos[3:7] = math.cos(math.radians(giro) / 2), 0, 0, math.sin(math.radians(giro) / 2)
    d.qvel[0] = v(0.0)
    tiron, resto, gira = 0.0, 0.0, 0.0
    for k in range(int(dura * 1000)):
        for c in cintas.cintas:
            c.velocidad = v(d.time)
        antes = d.qvel[0]
        cintas.aplicar(d)
        mujoco.mj_step(m, d)
        if k > 20:
            tiron = max(tiron, abs(d.qvel[0] - antes))
        gira = max(gira, abs(2 * math.degrees(math.atan2(d.qpos[6], d.qpos[3])) - giro))
        if d.time > dura - 0.5:
            resto = max(resto, float(np.linalg.norm(d.qvel[:3])))
    return tiron, gira, resto


def caso(c):
    baja, medias = c
    pase, seguido, quieta = [], [], []
    arranca = lambda t: min(A * t, V)
    for masa, lado in CARGAS:
        m, cintas = armar(baja, medias, masa, lado)
        for giro in GIROS:
            for q in np.linspace(0, 0.001 * V, N, endpoint=False):
                # el pase: sale quieta, con el frente a 56 mm de la junta, como en C3
                pase.append(correr(m, cintas, medias, JUNTA - medias[0] - 0.056 + q, giro, arranca, 0.35)[:2])
                seguido.append(correr(m, cintas, medias, JUNTA - medias[0] - 0.03 + q, giro, lambda t: V, 0.16)[:2])
            for lejos in np.linspace(-medias[0], medias[0], PARADAS):
                quieta.append(correr(m, cintas, medias, JUNTA + lejos - 0.0833, giro, lambda t: max(V - A * t, 0.0), 1.3)[2])
    return np.array(pase), np.array(seguido), np.array(quieta)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    casos = [(b, x) for b in BAJADAS for x in MEDIAS.values()]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(caso, casos))
    f = lambda x, n=2: f"{x:.{n}f}".replace(".", ",")
    print("| Bajada | Caja | Chocan en el pase | Lo que más gira | Chocan entre zonas | Lo que más gira | Detenidas que vibran | La más rápida |\n" + "| --- " * 8 + "|")
    for (b, x), (p, s, q) in zip(casos, res):
        nombre = next(n for n, y in MEDIAS.items() if y == x)
        print(f"| {f(1000 * b)} mm | {nombre} | {(p[:, 0] > 0.01).sum()} de {len(p)} | {f(p[:, 1].max())}° | {(s[:, 0] > 0.01).sum()} de {len(s)} | "
              f"{f(s[:, 1].max())}° | {(q > 0.001).sum()} de {len(q)} | {f(1000 * q.max(), 1)} mm/s |")


if __name__ == "__main__":
    main()
