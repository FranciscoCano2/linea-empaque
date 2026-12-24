"""F5: ¿la caja de canto que vuelve del retorno entra derecha a C1?

Empuja una caja por vez del retorno a C1, con la paleta y la carrera reales, arranca las zonas y mide
cuánto se giró y a qué distancia quedó de la guía. La guía de C1 se corta frente al empujador y se
reanuda enseguida: si la caja no pasó esa línea, la esquina se engancha en la punta y la caja gira.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f5_reingreso.py [--carrera 240] [--salida 450] [--mu 0.6]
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
from linea.escena.linea import Grupo, _perfil_empujador, armar_modelo  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402

LLEGADAS = ((0.0, 0.0), (0.004, math.radians(3)), (-0.004, math.radians(-3)))      # corrida de costado y giro


class Caja:
    def __init__(self, formato: str, peso: float):
        self.formato, self.peso = formato, peso


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--carrera", type=float, help="mm")
    ap.add_argument("--salida", type=float, help="ms")
    ap.add_argument("--mu", type=float, default=0.6)
    args = ap.parse_args()
    u = cargar(RAIZ / "universos/linea-canto.json")
    u = dataclasses.replace(u, encajonado=None, mu_cinta=args.mu,
                            generador=dataclasses.replace(u.generador, grupo={f: 1 for f in u.formatos}))
    mod = armar_modelo(u)
    m, disp = mod.m, mod.disposicion
    e = disp.empujadores["reingreso"]
    e = dataclasses.replace(e, carrera=e.carrera if args.carrera is None else args.carrera / 1000,
                            t_salida=e.t_salida if args.salida is None else args.salida / 1000)
    j = m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "empujador_reingreso")]
    qp, qv = m.jnt_qposadr[j], m.jnt_dofadr[j]
    c1, acu = disp.recta("c1"), disp.acumuladoras["c1"]
    ret = disp.cintas["retorno"]
    borde = float(c1.desde[0]) + acu.pos_sensores[disp.retorno.zona_reingreso] - disp.retorno.frente_antes
    guia = float(c1.desde[1]) - disp.guias["c1"].separacion / 2      # cara de la guía del lado del retorno
    v, ciclo, bien = u.cintas[acu.zonas[0]].velocidad, 2 * e.t_salida + e.t_espera, True
    print(f"carrera {e.carrera * 1000:.0f} mm en {e.t_salida * 1000:.0f} ms, fricción {args.mu}")
    for f, fm in u.formatos.items():
        out = []
        for corrida, giro in LLEGADAS:
            d = mujoco.MjData(m)
            mujoco.mj_forward(m, d)
            cintas = Cintas(m, u.config_cintas(), u.arrastre_en_la_base)
            por_nombre = {c.nombre: c for c in cintas.cintas}
            for c in cintas.cintas:
                c.velocidad = 0.0
            y = float(ret.desde[1]) + ret.ancho / 2 - 0.012 - fm.medias[1] + corrida
            c = Grupo(mod).alta(d, Caja(f, fm.peso), np.array([borde - fm.medias[0], y, mod.z_cinta + fm.medias[2] + 1e-4]), giro, np.zeros(2))
            luz = vaiven = 0.0
            for k in range(int(round((0.1 + ciclo + 1.2) / u.paso))):
                t = k * u.paso - 0.1
                d.qpos[qp], d.qvel[qv] = _perfil_empujador(t, e)
                for z in acu.zonas:
                    por_nombre[z].velocidad = min(max(t - ciclo, 0.0) * acu.rampa, v)
                cintas.aplicar(d)
                mujoco.mj_step(m, d)
                R = d.xmat[c.body].reshape(3, 3)
                vaiven = max(vaiven, math.degrees(math.acos(min(1.0, abs(R[2, 2])))))
                if t < ciclo:
                    # el punto de la caja más cercano a la guía, antes de arrancar
                    luz = d.xpos[c.body][1] - abs(R[1, 0]) * fm.medias[0] - abs(R[1, 1]) * fm.medias[1] - guia
            queda = math.degrees(math.atan2(-R[0, 1], R[1, 1]))
            bien &= abs(queda) < 5 and vaiven < 15
            out.append(f"luz {luz * 1000:5.1f} mm, giro {math.degrees(giro):4.1f} → {queda:5.1f}°, vaivén {vaiven:4.1f}°")
        print(f"  {f}: " + " · ".join(out), flush=True)
    return 0 if bien else 1


if __name__ == "__main__":
    raise SystemExit(main())
