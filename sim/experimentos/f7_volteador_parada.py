"""F7: ¿la caja que está a medio girar en el volteador se queda quieta durante una parada de emergencia?

Pasa una caja por vez por el volteador de `linea-canto`, con su PLC y sus haces reales, y para la línea en
distintos momentos del giro. Mide a qué velocidad va la caja 1 s después de frenar, cuánto se hunde en la L y
si termina de canto. Con el tope de la bisagra mal puesto (1,57° en vez de 90°), la L cedía y la caja rebotaba a
más de 100 mm/s.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f7_volteador_parada.py [--formato F2] [--cada 0.05]
"""

from __future__ import annotations

import argparse
import dataclasses
import math
import sys
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena.cinta import Cintas  # noqa: E402
from linea.escena.linea import Grupo, armar_modelo  # noqa: E402
from linea.escena.sensores import Haz  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.plc import volteador as vol  # noqa: E402
from linea.plc.emergencia import RAMPA, Parada, TiempoMaquina  # noqa: E402

DURA = 4.0                   # s de la parada


class Caja:
    def __init__(self, formato: str, peso: float):
        self.formato, self.peso = formato, peso


def pasar(u, mod, f: str, momento: float | None) -> dict:
    """Una caja de punta a punta. `momento`: s desde que empieza el giro hasta la parada."""
    m, disp, vd = mod.m, mod.disposicion, mod.disposicion.volteador
    j = m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "volteador")]
    qp, qv = m.jnt_qposadr[j], m.jnt_dofadr[j]
    d, fm = mujoco.MjData(m), u.formatos[f]
    mujoco.mj_forward(m, d)
    cintas = Cintas(m, u.config_cintas(), u.arrastre_en_la_base)
    por_nombre = {c.nombre: c for c in cintas.cintas}
    v_marcha = {n: c.velocidad for n, c in por_nombre.items()}
    haces = [Haz(n, disp.cintas[vd.cinta], disp.sensores[n].pos, mod.z_cinta, -1, disp.sensores[n].altura) for n in ("v_entrada", "v_tope", "v_de_canto")]
    plc = vol.Volteador(u.cintas[vd.cinta].velocidad, vd.rampa, vd.t_giro, vd.t_vuelta, vd.frente)
    c = Grupo(mod).alta(d, Caja(f, fm.peso), np.array([float(disp.cintas["salida"].hasta[0]) - 0.02 - fm.medias[2], 0.0, mod.z_cinta + fm.medias[0] + 1e-4]),
                        0.0, np.array([0.5, 0.0]), volcada=True)
    reloj, p, rapida, hundida, frenada = TiempoMaquina(), None, 0.0, 0.0, math.nan
    for k in range(int((3.8 + (DURA if momento is not None else 0.0)) / u.paso)):
        t = k * u.paso
        tm = reloj.de(t)
        for h in haces:
            h.leer(m, d)
        plc.e = vol.SenalesVolteador(*(h.estado for h in haces))
        plc.scan(tm)
        if momento is not None and p is None and plc.movimientos and tm >= plc.movimientos[0][0] + momento:
            p = Parada(t, t + 1, t + 2, t + DURA)
            reloj = TiempoMaquina((p,))
        dtm = reloj.de(t + u.paso) - tm
        ritmo = dtm / u.paso
        d.qpos[qp], v_l = plc.angulo(tm)
        d.qvel[qv] = v_l * ritmo
        for n, v in v_marcha.items():
            por_nombre[n].velocidad = v * ritmo
        por_nombre[vd.cinta].velocidad = plc.avanzar(dtm) * ritmo
        cintas.aplicar(d)
        mujoco.mj_step(m, d)
        if p is not None and p.t + RAMPA + 1.0 < t < p.marcha:
            frenada = math.degrees(d.qpos[qp])
            rapida = max(rapida, float(np.linalg.norm(d.qvel[c.dof:c.dof + 3])))
            hundida = min(hundida, min((float(d.contact[i].dist) for i in range(d.ncon) if c.body in m.geom_bodyid[d.contact[i].geom]), default=0.0))
        if d.xpos[c.body][0] > 1.45:
            break
    return {"v": 1000 * rapida, "hundida": -1000 * hundida, "angulo": frenada,
            "de_canto": bool(d.xmat[c.body][8] > 0.99) and plc.fallas == 0}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--formato", nargs="*")
    ap.add_argument("--cada", type=float, default=0.05)
    args = ap.parse_args()
    u = cargar(RAIZ / "universos/linea-canto.json")
    u = dataclasses.replace(u, encajonado=None, generador=dataclasses.replace(u.generador, grupo={f: 1 for f in u.formatos}))
    mod = armar_modelo(u)
    for f in args.formato or u.formatos:
        res = [pasar(u, mod, f, x) for x in np.arange(0.0, mod.disposicion.volteador.t_giro + 1e-9, args.cada)]
        print(f"{f}: la más rápida {max(r['v'] for r in res):.2f} mm/s, hundida hasta {max(r['hundida'] for r in res):.2f} mm, "
              f"{sum(r['de_canto'] for r in res)} de {len(res)} terminan de canto")
        print("   " + " · ".join(f"{r['angulo']:.0f}°: {r['v']:.2f}" for r in res), flush=True)


if __name__ == "__main__":
    main()
