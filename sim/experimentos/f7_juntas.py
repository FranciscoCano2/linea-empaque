"""¿Conviene que cada cinta de C1 entre más baja que la salida de la anterior?

A la misma altura, el borde de una caja que cruza una junta choca a veces con el canto de la segunda cinta y la
caja gira. Con una bajada en cada junta, que la cinta recupera en su largo para que el circuito de C1 y el
retorno cierre, el choque desaparece. Pero en C1 las cajas también se detienen, y a caballo de un escalón una caja
girada queda vibrando. Mide las dos cosas para varias bajadas. Conclusiones en `docs/torre-unica.md`.

    sim/.venv/Scripts/python sim/experimentos/f7_juntas.py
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

BAJADAS = (0.0, 0.00002, 0.00005, 0.0001, 0.0002)            # m
CAJAS = (((0.0225, 0.0375, 0.009), 0.013), ((0.0325, 0.05, 0.013), 0.028), ((0.0425, 0.06, 0.02), 0.05))     # medias (m) y kg
V, PASE, JUNTA, LARGO = 0.25, 0.006, 0.3, 0.125              # m/s de C1; m del borde al medio de la luz, y de la zona
GIRO = math.radians(2)


def armar(baja: float, medias, masa: float):
    esc = mujoco.MjSpec()
    esc.option.timestep, esc.option.integrator = 0.001, mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    for k, (a, b) in enumerate(((0.0, JUNTA - PASE), (JUNTA + PASE, JUNTA + LARGO - PASE))):
        bj = baja if k else 0.0
        t = math.atan2(bj, b - a) / 2
        esc.worldbody.add_geom(name=f"cinta_{k}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[(b - a) / 2, 0.1, 0.02], pos=[(a + b) / 2, 0, -0.02 - bj / 2],
                               quat=[math.cos(t), 0, -math.sin(t), 0], friction=[0, 0, 0], condim=1, priority=1)
    c = esc.worldbody.add_body(name="caja", pos=[0.1, 0, medias[2]])
    c.add_freejoint()
    c.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=list(medias), mass=masa)
    for g in esc.geoms:
        g.solref = [SOLREF_CONTACTO, 1.0]
    m = esc.compile()
    return m, Cintas(m, {f"cinta_{k}": {"velocidad_m_s": V, "mu": 0.5} for k in range(2)})


def caja_en(m, x: float, alto: float) -> mujoco.MjData:
    d = mujoco.MjData(m)
    d.qpos[:3] = x, 0.0, alto - 5e-6
    d.qpos[3:7] = math.cos(GIRO / 2), 0, 0, math.sin(GIRO / 2)
    d.qvel[0] = V
    mujoco.mj_step(m, d)
    return d


def cruzar(caso) -> int:
    """Cuántas de 100 cajas pegan contra el canto, con el borde cayendo en distintos lugares de un paso."""
    baja, (medias, masa) = caso
    m, cintas = armar(baja, medias, masa)
    pegan = 0
    for q in np.linspace(0, 0.001 * V, 100, endpoint=False):
        d, peor = caja_en(m, JUNTA - PASE - medias[0] - 0.03 + q, medias[2]), 0.0
        while d.qpos[0] < JUNTA + medias[0] and d.time < 1.5:
            antes = d.qvel[0]
            cintas.aplicar(d)
            mujoco.mj_step(m, d)
            if d.time > 0.02:
                peor = max(peor, abs(d.qvel[0] - antes))
        pegan += peor > 0.01
    return pegan


def detener(caso) -> tuple[int, float]:
    """Cuántas de 41 cajas siguen a más de 1 mm/s un segundo después de detenerse sobre la junta, y la más rápida."""
    baja, (medias, masa) = caso
    m, cintas = armar(baja, medias, masa)
    v = []
    for lejos in np.linspace(-medias[0], medias[0], 41):
        d, peor = caja_en(m, JUNTA + lejos - 0.0625, medias[2]), 0.0         # frena en 0,5 s: 62,5 mm
        for _ in range(1700):
            for c in cintas.cintas:
                c.velocidad = max(V * (1 - d.time / 0.5), 0.0)
            cintas.aplicar(d)
            mujoco.mj_step(m, d)
            if d.time > 1.5:
                peor = max(peor, float(np.linalg.norm(d.qvel[:3])))
        v.append(peor)
    return sum(x > 0.001 for x in v), 1000 * max(v)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    casos = [(b, c) for b in BAJADAS for c in CAJAS]
    with ProcessPoolExecutor(4) as ex:
        cruces, quietas = list(ex.map(cruzar, casos)), list(ex.map(detener, casos))
    n = len(CAJAS)
    print("| Bajada en cada junta | Cajas que pegan al cruzar | Detenidas que siguen vibrando | La más rápida |\n| --- | --- | --- | --- |")
    for k, b in enumerate(BAJADAS):
        q = quietas[k * n:(k + 1) * n]
        print(f"| {1000 * b:.2f} mm | {sum(cruces[k * n:(k + 1) * n])} de {100 * n} | {sum(x for x, _ in q)} de {41 * n} | {max(v for _, v in q):.1f} mm/s |".replace(".", ","))


if __name__ == "__main__":
    main()
