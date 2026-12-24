"""F5: ¿aguantan de pie las cajas de canto en las cintas, los empujadores del retorno y C2?

Pone cajas de canto (32 mm de grosor a lo largo de la cinta) en cada mecanismo de la celda, con sus
rampas y carreras reales, y mide cuánto se inclinan. No corre la línea: el volteador todavía no existe.

`Cintas` aplica el arrastre en el centro de masa. Acostadas da lo mismo, pero de canto le saca a la
caja el momento que la voltea. Acá se compara con el arrastre aplicado en la base, que es lo real.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f5_canto.py [--rampa 2.5] [--a-c2 2.0] [--grosor 32]
        [--v-salida 0.5] [--t-empujador 0.35] [--mu 0.6]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena import universo as uni  # noqa: E402
from linea.escena.cinta import Cintas  # noqa: E402
from linea.escena.indexada import PerfilIndexado  # noqa: E402
from linea.escena.linea import Grupo, armar_modelo  # noqa: E402

FORMATOS = {"F1": (60, 100), "F2": (80, 120), "F3": (90, 140)}      # mm: alto de canto y ancho
GIRO = math.radians(2)               # el desvío con que llegan


class CintasBase(Cintas):
    """El arrastre, en la base de la caja: suma el momento respecto del centro de masa."""

    def aplicar(self, d) -> None:
        super().aplicar(d)
        for b in self._tocados.tolist():
            h = float(d.xpos[b][2]) - self.z
            fx, fy = d.xfrc_applied[b, 0], d.xfrc_applied[b, 1]
            d.xfrc_applied[b, 3:5] = (h * fy, -h * fx)


class Banco:
    def __init__(self, args, en_la_base: bool):
        cfg = json.loads((RAIZ / "universos/f2-corto.json").read_text(encoding="utf-8"))
        for n, (alto, ancho) in FORMATOS.items():
            cfg["formatos"][n]["medidas_mm"] = {"avance": args.grosor, "ancho": ancho, "alto": alto}
            cfg["generador"]["grupo"][n] = 4
        cfg["mu_cinta"] = args.mu
        self.u, self.args, self.en_la_base = uni._cargar_linea(cfg), args, en_la_base
        self.mod = armar_modelo(self.u)
        self.m, self.disp, self.dt = self.mod.m, self.mod.disposicion, self.u.paso

    def nuevo(self) -> None:
        self.d = mujoco.MjData(self.m)
        mujoco.mj_forward(self.m, self.d)
        self.cintas = (CintasBase if self.en_la_base else Cintas)(self.m, self.u.config_cintas())
        self.cintas.z = self.disp.z_cinta
        self.por_nombre = {c.nombre: c for c in self.cintas.cintas}
        for c in self.cintas.cintas:
            c.velocidad = 0.0
        self.grupo, self.cajas, self.t = Grupo(self.mod), [], 0.0

    def poner(self, f: str, x: float, y: float, z: float | None = None, v=(0.0, 0.0)):
        fm = self.u.formatos[f]
        z = self.disp.z_cinta if z is None else z
        c = self.grupo.alta(self.d, _caja(f, fm.peso),
                            np.array([x, y, z + fm.medias[2] + 1e-4]), GIRO, np.array(v))
        self.cajas.append((f, c, [0.0]))

    def inclinacion(self, c) -> float:
        w, x, y, z = self.d.xquat[c.body]
        return math.acos(max(-1.0, min(1.0, 1 - 2 * (x * x + y * y))))

    def correr(self, hasta: float, mando=None) -> None:
        while self.t < hasta:
            if mando is not None:
                mando(self.t)
            self.cintas.aplicar(self.d)
            mujoco.mj_step(self.m, self.d)
            self.t += self.dt
            for _, c, peor in self.cajas:
                peor[0] = max(peor[0], self.inclinacion(c))

    def informe(self, nombre: str) -> bool:
        partes, bien = [], True
        for f, c, peor in self.cajas:
            fin = math.degrees(self.inclinacion(c))
            bien &= fin < 5
            partes.append(f"{f} {math.degrees(peor[0]):5.2f}°" + (" VOLCÓ" if fin > 5 else ""))
        print(f"    {nombre:42s} {' · '.join(partes)}", flush=True)
        return bien


def _caja(f: str, peso: float):
    class C:                                  # lo que usa Grupo.alta
        formato = f
    C.peso = peso
    return C


def rampas(v: float, a: float, quieto: float, marcha: float):
    """Arranca, marcha, frena y espera, una y otra vez."""
    t_a = v / a
    ciclo = 2 * t_a + marcha + quieto

    def f(t: float) -> float:
        x = t % ciclo
        return max(0.0, min(v, a * x, a * (2 * t_a + marcha - x)))
    return f


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rampa", type=float, default=2.5)
    ap.add_argument("--a-c2", type=float, default=2.0)
    ap.add_argument("--grosor", type=float, default=32.0)
    ap.add_argument("--v-salida", type=float, default=0.5)
    ap.add_argument("--t-empujador", type=float, default=0.35)
    ap.add_argument("--mu", type=float, default=0.6)
    args = ap.parse_args()
    todo = True
    for en_la_base in (False, True):
        b = Banco(args, en_la_base)
        disp = b.disp
        c1, ret, c2 = disp.recta("c1"), disp.cintas["retorno"], disp.cintas["c2"]
        zonas = disp.acumuladoras["c1"].zonas
        bien = True
        print(f"  arrastre en {'la base' if en_la_base else 'el centro de masa'}:")

        b.nuevo()
        for f, x in zip(FORMATOS, (1.40, 1.75, 2.10)):
            b.poner(f, x, 0.0)
        perfil = rampas(0.25, args.rampa, 0.3, 0.3)

        def zonas_c1(t):
            for z in zonas:
                b.por_nombre[z].velocidad = perfil(t)
        b.correr(4.0, zonas_c1)
        bien &= b.informe(f"C1, arranques y frenadas a {args.rampa} m/s²")

        b.nuevo()
        for f, x in zip(FORMATOS, (0.90, 1.05, 1.20)):
            b.poner(f, x, 0.0, v=(args.v_salida, 0.0))
        b.por_nombre["salida"].velocidad = args.v_salida
        for z in zonas:
            b.por_nombre[z].velocidad = 0.25
        b.correr(2.0)
        bien &= b.informe(f"paso de la salida ({args.v_salida} m/s) a C1 (0,25)")

        for nombre, cual, origen, quien in (("desvío, de C1 al retorno", "desvio", c1, "c1"), ("reingreso, del retorno a C1", "reingreso", ret, "retorno")):
            e = disp.empujadores[cual]
            j = b.m.body_jntadr[mujoco.mj_name2id(b.m, mujoco.mjtObj.mjOBJ_BODY, f"empujador_{cual}")]
            q, v = b.m.jnt_qposadr[j], b.m.jnt_dofadr[j]
            peor = []
            for f in FORMATOS:
                b.nuevo()
                b.poner(f, float(e.pos[0]), float(e.pos[1]))

                def mando(t):
                    s, ts = t - 0.2, args.t_empujador
                    if 0 <= s < 2 * ts + e.t_espera:
                        w = s if s < ts else ts if s < ts + e.t_espera else 2 * ts + e.t_espera - s
                        signo = 1 if s < ts else 0 if s < ts + e.t_espera else -1
                        k = w / ts
                        b.d.qpos[q], b.d.qvel[v] = e.carrera * k * k * (3 - 2 * k), signo * e.carrera * 6 * k * (1 - k) / ts
                    else:
                        b.d.qpos[q] = b.d.qvel[v] = 0.0
                b.correr(1.6, mando)
                peor += b.cajas
            b.cajas = peor
            # cada caja se corrió en su propia simulación: la inclinación final sale de su máximo
            volco = [p[0] > math.radians(30) for _, _, p in peor]
            bien &= not any(volco)
            print(f"    {nombre:42s} " + " · ".join(f"{f} {math.degrees(p[0]):5.2f}°" + (" VOLCÓ" if v_ else "") for (f, _, p), v_ in zip(peor, volco)), flush=True)

        b.nuevo()
        ix = b.u.cintas["c2"].indexado
        ix = uni.Indexado(ix.paso, ix.periodo, ix.velocidad, args.a_c2, 0.2, False)
        perfil_c2 = PerfilIndexado(ix)
        band = b.mod.cuerpos["bandeja"][0]
        x0, y0 = 2.48, float(c2.desde[1])
        sop = b.u.soportes["bandeja"]
        b.grupo.masa0["bandeja"] = sop.peso
        b.grupo.alta(b.d, _caja("bandeja", sop.peso), np.array([x0, y0, disp.z_cinta + sop.medidas[2] / 2]), 0.0, np.zeros(2))
        for f, dx in zip(FORMATOS, (-0.1, 0.0, 0.1)):
            b.poner(f, x0 + dx, y0, disp.z_cinta + sop.medidas[2])

        def indexar(t):
            b.por_nombre["c2"].velocidad = perfil_c2.velocidad(t)
        b.correr(4.2, indexar)
        bien &= b.informe(f"C2 sobre la bandeja, indexando a {args.a_c2} m/s²")
        if en_la_base:
            todo = bien
    print("aguantan todas" if todo else "alguna vuelca")
    return 0 if todo else 1


if __name__ == "__main__":
    sys.exit(main())
