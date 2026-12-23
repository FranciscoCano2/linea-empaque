"""F5: ¿cuánto se balancea cada caja al terminar de girar en el volteador y al arrancar hacia C1?

Pasa de a una caja por el volteador de `linea-canto`, con su PLC y sus haces reales, y mide la
inclinación desde que queda parada hasta que entra en C1. Una caja de 90 × 32 mm vuelca a los 19,6°.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f5_volteador.py [--giro 0.5] [--quieta 0] [--mu 0.6] [--rampa 1.5]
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


class Caja:
    def __init__(self, formato: str, peso: float):
        self.formato, self.peso = formato, peso


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--giro", type=float)
    ap.add_argument("--quieta", type=float)
    ap.add_argument("--rampa", type=float)
    ap.add_argument("--mu", type=float, default=0.6)
    ap.add_argument("--detalle", action="store_true")
    args = ap.parse_args()
    u = cargar(RAIZ / "universos/linea-canto.json")
    u = dataclasses.replace(u, encajonado=None, mu_cinta=args.mu,
                            generador=dataclasses.replace(u.generador, grupo={f: 1 for f in u.formatos}))
    mod = armar_modelo(u)
    m, disp = mod.m, mod.disposicion
    vd = disp.volteador
    if args.quieta is not None:
        vol.T_QUIETA = args.quieta
    t_giro, rampa = args.giro or vd.t_giro, args.rampa or vd.rampa
    v = u.cintas[vd.cinta].velocidad
    j = m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "volteador")]
    qp, qv = m.jnt_qposadr[j], m.jnt_dofadr[j]
    x_ini = float(disp.cintas["salida"].hasta[0]) - 0.02
    for f in u.formatos:
        fm = u.formatos[f]
        peores, vuelcan, desvio = [], 0, 0.0
        for y, giro in ((0.0, 0.0), (0.004, math.radians(1.5)), (-0.004, math.radians(-3))):
            d = mujoco.MjData(m)
            mujoco.mj_forward(m, d)
            cintas = Cintas(m, u.config_cintas(), u.arrastre_en_la_base)
            por_nombre = {c.nombre: c for c in cintas.cintas}
            haces = [Haz(n, disp.cintas[vd.cinta], disp.sensores[n].pos, mod.z_cinta, -1, disp.sensores[n].altura)
                     for n in ("v_entrada", "v_tope", "v_de_canto")]
            plc = vol.Volteador(v, rampa, t_giro, vd.t_vuelta, vd.frente)
            c = Grupo(mod).alta(d, Caja(f, fm.peso), np.array([x_ini - fm.medias[2], y, mod.z_cinta + fm.medias[0] + 1e-4]),
                                giro, np.array([0.5, 0.0]), volcada=True)
            peor, parada, fin = 0.0, False, None
            for k in range(int((3.0 + t_giro) / u.paso)):
                t = k * u.paso
                for h in haces:
                    h.leer(m, d)
                plc.e = vol.SenalesVolteador(*(h.estado for h in haces))
                plc.scan(t)
                plc.volteada = False
                d.qpos[qp], d.qvel[qv] = plc.angulo(t)
                por_nombre[vd.cinta].velocidad = plc.avanzar(u.paso)
                cintas.aplicar(d)
                mujoco.mj_step(m, d)
                inc = math.degrees(math.acos(max(-1.0, min(1.0, d.xmat[c.body][8]))))
                girada = plc.movimientos and t >= plc.movimientos[0][0] + t_giro
                if girada:
                    peor = max(peor, inc)
                if args.detalle and plc.movimientos and k % 20 == 0 and t < plc.movimientos[0][0] + t_giro + 0.6:
                    R = d.xmat[c.body].reshape(3, 3)
                    print(f"  {t - plc.movimientos[0][0]:5.2f} s  L {math.degrees(d.qpos[qp]):5.1f}°  caja {math.degrees(math.atan2(R[0, 2], R[2, 2])):6.1f}°"
                          f"  x {d.xpos[c.body][0] - vd.esquina[0]:+.4f}  z {d.xpos[c.body][2] - mod.z_cinta:.4f}")
                if d.xpos[c.body][0] > 1.45:
                    break
            peores.append(peor)
            vuelcan += inc > 45
            R = d.xmat[c.body].reshape(3, 3)
            desvio = max(desvio, abs(math.degrees(math.atan2(-R[0, 1], R[1, 1]) - giro)))
        limite = math.degrees(math.atan2(fm.medias[0], fm.medias[2]))
        print(f"{f}: {' · '.join(f'{p:4.1f}°' for p in peores)}  (vuelca a {limite:.1f}°){f'  VUELCAN {vuelcan}' if vuelcan else ''}"
              f"  cambia el giro {desvio:.1f}°")


if __name__ == "__main__":
    main()
