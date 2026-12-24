"""F7: ¿se puede bajar una bandeja cargada a C2 y subir una vacía sin correr las cajas?

Las cuatro bases de la torre sobre un tramo de C2, con la lógica de verdad (`plc/torre.py`) y con física.
El delta se reemplaza por algo más simple: cada `--toma` segundos aparece una caja, un milímetro sobre su
lugar, en alguna bandeja que la necesite. Al final de C2 un retiro se lleva el kit `--retiro` segundos
después de que llega.

Mide, cuando el kit llega al final de C2, cuánto se corrió cada caja desde que apoyó en la bandeja, cuánto se
apartó la bandeja de su puesto y cuánto tarda cada base en cambiar una completa por una vacía.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f7_torre.py [--duracion 60] [--toma 1.1] [--t-mov 0.4] [--semilla 1]
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena.cinta import Cintas  # noqa: E402
from linea.escena.disposicion import FIJO, PALETA, PIEZA  # noqa: E402
from linea.escena.indexada import PerfilIndexado  # noqa: E402
from linea.escena.linea import MU_CAJA, SOLREF_CONTACTO  # noqa: E402
from linea.escena.universo import Indexado  # noqa: E402
from linea.plc.compuerta import perfil_tramos  # noqa: E402
from linea.plc.torre import ARRIBA, HUECO, KIT, VACIA, Torre  # noqa: E402

# m y kg: avance, ancho, alto, peso. Una chica, la mediana y una grande por kit
FORMATOS = {"CA": (0.045, 0.075, 0.018, 0.013), "CB": (0.055, 0.090, 0.018, 0.018), "M": (0.065, 0.100, 0.026, 0.028),
            "GA": (0.072, 0.110, 0.034, 0.040), "GB": (0.080, 0.120, 0.034, 0.048)}
RECETAS = [(g, "M", c) for g in ("GA", "GB") for c in ("CA", "CB")]
LUGARES = (-0.088, 0.0, 0.088)                           # m a lo largo de la bandeja: la chica adelante
Z, PASO, DT = 0.8, 0.285, 0.001
BANDEJA, ALA, ALA_ABAJO, ALA_ALTO = (0.270, 0.200, 0.015), 0.010, 0.010, 0.005       # m; la cara de abajo del ala, sobre el apoyo
RIEL_LUZ, RIEL_ABAJO, RIEL_ALTO, RIEL_LARGO = 0.0025, 0.002, 0.005, 0.250             # m; al costado de la bandeja y sobre C2
LUZ_ARRIBA = 0.013                                       # m entre un kit que pasa y la bandeja de arriba
ALTO_KIT = BANDEJA[2] + 0.034
CARRERA = ALTO_KIT + LUZ_ARRIBA + ALA_ABAJO - (RIEL_ABAJO + RIEL_ALTO)
PUESTOS, BASES = 7, [0, 1, 2, 3]
_CAJA = mujoco.mjtGeom.mjGEOM_BOX


def armar(bandejas: int, cajas: int) -> mujoco.MjModel:
    s = mujoco.MjSpec()
    s.option.timestep = DT
    w = s.worldbody
    largo = PUESTOS * PASO + 0.6
    w.add_geom(name="c2", type=_CAJA, size=[largo / 2, 0.15, 0.02], pos=[largo / 2 - 0.3, 0, Z - 0.02], contype=FIJO, conaffinity=FIJO,
               friction=[0, 0, 0], condim=1, priority=1)
    for k, p in enumerate(BASES):
        b = w.add_body(name=f"base_{k}", pos=[p * PASO, 0, Z + RIEL_ABAJO + RIEL_ALTO / 2], gravcomp=1.0)
        b.add_joint(name=f"base_{k}", type=mujoco.mjtJoint.mjJNT_SLIDE, axis=[0, 0, 1])
        for lado in (-1, 1):
            y0 = BANDEJA[1] / 2 + RIEL_LUZ
            b.add_geom(name=f"riel_{k}_{lado}", type=_CAJA, size=[RIEL_LARGO / 2, 0.006, RIEL_ALTO / 2], pos=[0, lado * (y0 + 0.006), 0],
                       mass=25.0, contype=PALETA, conaffinity=PALETA, friction=[MU_CAJA, 0.005, 0.0001])
    for k in range(bandejas):
        b = w.add_body(name=f"bandeja_{k}", pos=[-2.0, 0.5 * k, 0.3], gravcomp=1.0)
        b.add_freejoint()
        L, A, H = BANDEJA
        vol, vol_ala = L * A * H, L * 2 * ALA * ALA_ALTO
        b.add_geom(name=f"bandeja_{k}", type=_CAJA, size=[L / 2, A / 2, H / 2], mass=0.08 * vol / (vol + vol_ala),
                   friction=[MU_CAJA, 0.005, 0.0001], contype=0, conaffinity=0)
        for lado in (-1, 1):
            b.add_geom(name=f"ala_{k}_{lado}", type=_CAJA, size=[L / 2, ALA / 2, ALA_ALTO / 2],
                       pos=[0, lado * (A + ALA) / 2, ALA_ABAJO + ALA_ALTO / 2 - H / 2], mass=0.08 * vol_ala / 2 / (vol + vol_ala),
                       friction=[MU_CAJA, 0.005, 0.0001], contype=0, conaffinity=0)
    for n, (f, (a, an, h, peso)) in enumerate(FORMATOS.items()):
        for k in range(cajas):
            b = w.add_body(name=f"{f}_{k}", pos=[-4.0 - 0.3 * n, 0.3 * k, 0.3], gravcomp=1.0)
            b.add_freejoint()
            b.add_geom(name=f"{f}_{k}", type=_CAJA, size=[a / 2, an / 2, h / 2], mass=peso, friction=[MU_CAJA, 0.005, 0.0001],
                       contype=0, conaffinity=0)
    for g in s.geoms:
        g.solref = [SOLREF_CONTACTO, 1.0]
    return s.compile()


class Cuerpos:
    """Altas y bajas, como `Grupo` en la línea."""

    def __init__(self, m, d):
        self.m, self.d = m, d
        self.libres = {n: [b for b in range(m.nbody) if m.body(b).name.rsplit("_", 1)[0] == n] for n in ("bandeja", *FORMATOS)}

    def _choca(self, b, grupo):
        for g in range(self.m.body_geomadr[b], self.m.body_geomadr[b] + self.m.body_geomnum[b]):
            self.m.geom_contype[g] = self.m.geom_conaffinity[g] = grupo
        self.m.body_contype[b] = self.m.body_conaffinity[b] = grupo
        self.m.body_gravcomp[b] = 0.0 if grupo else 1.0

    def alta(self, n, pos, giro=0.0):
        b = self.libres[n].pop(0)
        self._choca(b, PIEZA)
        j = self.m.body_jntadr[b]
        self.d.qpos[self.m.jnt_qposadr[j]:][:7] = [*pos, math.cos(giro / 2), 0, 0, math.sin(giro / 2)]
        self.d.qvel[self.m.jnt_dofadr[j]:][:6] = 0.0
        return b

    def baja(self, n, b):
        self._choca(b, 0)
        j = self.m.body_jntadr[b]
        self.d.qpos[self.m.jnt_qposadr[j]:][:7] = [-2.0 - 0.01 * b, -3.0, 0.3, 1, 0, 0, 0]
        self.d.qvel[self.m.jnt_dofadr[j]:][:6] = 0.0
        self.libres[n].append(b)


def relativa(d, bandeja, caja) -> tuple[float, float, float]:
    """Dónde está la caja en el marco de la bandeja (m) y su giro (rad)."""
    R = d.xmat[bandeja].reshape(3, 3)
    p = R.T @ (d.xpos[caja] - d.xpos[bandeja])
    r = R.T @ d.xmat[caja].reshape(3, 3)
    return float(p[0]), float(p[1]), math.atan2(r[1, 0], r[0, 0])


def correr(a) -> dict:
    m = armar(16, 10)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    cu, rng = Cuerpos(m, d), np.random.default_rng(a.semilla)
    cintas = Cintas(m, {"c2": {"velocidad_m_s": 0.0, "mu": 0.6}})
    perfil = PerfilIndexado(Indexado(PASO, 0.9, 0.6, 2.0, 0.0, True))
    torre = Torre([HUECO, VACIA] * (PUESTOS // 2) + [HUECO] * (PUESTOS % 2), BASES, a.t_mov)
    juntas = [(m.joint(f"base_{k}").qposadr[0], m.joint(f"base_{k}").dofadr[0]) for k in range(len(BASES))]
    medio = BANDEJA[2] / 2 + 1e-4
    z_arriba = Z + ALTO_KIT + LUZ_ARRIBA

    def nueva(x, z=Z):
        return cu.alta("bandeja", (x + rng.uniform(-0.0003, 0.0003), rng.uniform(-0.0003, 0.0003), z + medio), rng.uniform(-0.001, 0.001))
    for q, _ in juntas:
        d.qpos[q] = CARRERA
    en_base = [nueva(p * PASO, z_arriba) for p in BASES]
    en_c2 = [nueva(k * PASO) if c == VACIA else None for k, c in enumerate(torre.puestos)]
    carga: dict[int, list] = {b: [] for b in [*en_base, *en_c2] if b is not None}         # bandeja -> [(formato, cuerpo, pose al apoyar)]
    recetas = [RECETAS[rng.integers(4)] for _ in BASES]
    faltan = [set(r) for r in recetas]
    out = dict(corrida=[], giro=[], bandeja=[], altura=[], inclina=0.0, kits=0, avances=0, t_avance=0.0)
    proxima, avanza_hasta, kit_llego, asienta = 0.5, -1.0, None, []
    t, k_paso = 0.0, 0
    while t < a.duracion:
        quieta = t >= avanza_hasta
        # sensores de cada base
        z_riel = [d.qpos[q] for q, _ in juntas]
        cerca = [[b for b in carga if abs(d.xpos[b][0] - p * PASO) < 0.02] for p in BASES]
        en_rieles = [any(abs(d.xpos[b][2] - (Z + z + RIEL_ABAJO + RIEL_ALTO - ALA_ABAJO + BANDEJA[2] / 2)) < 0.002 and z > 0.004 for b in c)
                     for c, z in zip(cerca, z_riel)]
        en_cinta = [any(d.xpos[b][2] < Z + BANDEJA[2] / 2 + 0.002 for b in c) for c in cerca]
        antes = [b.estado for b in torre.bases]
        torre.scan(t, quieta, en_rieles, en_cinta)
        if torre.motivo_falla:
            raise RuntimeError(f"t = {t:.3f} s: {torre.motivo_falla}")
        for k, b in enumerate(torre.bases):
            if b.estado != antes[k]:
                if b.estado == "abajo":
                    en_c2[b.puesto], en_base[k] = en_base[k], None
                elif b.estado == ARRIBA:
                    en_base[k], en_c2[b.puesto] = en_c2[b.puesto], None
                    recetas[k] = RECETAS[rng.integers(4)]
                    faltan[k] = set(recetas[k])
                    out["altura"].append(1000 * abs(d.xpos[en_base[k]][2] - z_arriba - BANDEJA[2] / 2))
        # el retiro del final
        if quieta and torre.puestos[-1] == KIT:
            kit_llego = t if kit_llego is None else kit_llego
            if t - kit_llego >= a.retiro:
                b = en_c2[-1]
                out["bandeja"].append(1000 * math.hypot(d.xpos[b][0] - (PUESTOS - 1) * PASO, d.xpos[b][1]))
                for f, c, (x, y, g) in carga[b]:
                    x1, y1, g1 = relativa(d, b, c)
                    out["corrida"].append(1000 * math.hypot(x1 - x, y1 - y))
                    out["giro"].append(abs(math.degrees(g1 - g)))
                    cu.baja(f, c)
                carga[b] = []
                out["kits"] += 1
                torre.vaciar(PUESTOS - 1)
                kit_llego = None
        # C2
        if quieta and torre.quieta and torre.pide_avance and torre.puestos[-1] != KIT and perfil.lista(t):
            perfil.arrancar(t)
            avanza_hasta = t + perfil.duracion + 0.05
            entra = torre.toca
            sale = en_c2.pop()
            if sale is not None:
                cu.baja("bandeja", sale)
                del carga[sale]
            torre.avanzar(entra)
            nb = nueva(-PASO) if entra == VACIA else None
            en_c2.insert(0, nb)
            if nb is not None:
                carga[nb] = []
            out["avances"] += 1
        cintas.cintas[0].velocidad = perfil.velocidad(t)
        # el delta de mentira
        if t >= proxima:
            op = [k for k in range(len(BASES)) if torre.recibe(k) and faltan[k]]
            if op:
                k = op[rng.integers(len(op))]
                f = sorted(faltan[k])[rng.integers(len(faltan[k]))]
                faltan[k].discard(f)
                b, lugar = en_base[k], LUGARES[recetas[k].index(f)]
                p = d.xpos[b]
                c = cu.alta(f, (p[0] + lugar + rng.uniform(-0.001, 0.001), p[1] + rng.uniform(-0.001, 0.001),
                                p[2] + BANDEJA[2] / 2 + FORMATOS[f][2] / 2 + 0.001), rng.uniform(-0.005, 0.005))
                asienta.append((t + 0.15, k, b, f, c))
                proxima = t + a.toma
        while asienta and asienta[0][0] <= t:
            _, k, b, f, c = asienta.pop(0)
            carga[b].append((f, c, relativa(d, b, c)))
            if len(carga[b]) == 3:
                torre.completar(k)
        for (q, v), b in zip(juntas, torre.bases):
            d.qpos[q], d.qvel[v] = perfil_tramos(t, b.movimientos, CARRERA, a.t_mov, 1)
        cintas.aplicar(d)
        mujoco.mj_step(m, d)
        k_paso += 1
        t = k_paso * DT
        if k_paso % 5 == 0:
            for b, cs in carga.items():
                for _, c, _ in cs:
                    out["inclina"] = max(out["inclina"], math.degrees(math.acos(min(1.0, abs(d.xmat[c][8])))))
    out["cambios"] = [t1 - t0 for t0, t1, _ in torre.cambios]
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--duracion", type=float, default=60.0)
    ap.add_argument("--toma", type=float, default=1.1, help="s entre dos cajas que deja el delta")
    ap.add_argument("--retiro", type=float, default=1.2, help="s que tarda en liberarse el último puesto")
    ap.add_argument("--t-mov", type=float, default=0.4, help="s que tarda una base en subir o en bajar")
    ap.add_argument("--semilla", type=int, default=1)
    a = ap.parse_args()
    r = correr(a)
    c = np.array(r["cambios"] or [math.nan])
    print(f"carrera {1000 * CARRERA:.0f} mm en {a.t_mov} s, semilla {a.semilla}: {r['kits']} kits retirados, {r['avances']} avances de C2")
    print(f"  cajas: corridas {max(r['corrida'], default=0):.2f} mm y {max(r['giro'], default=0):.2f}°, inclinación {r['inclina']:.2f}°")
    print(f"  bandejas: a {max(r['bandeja'], default=0):.2f} mm de su puesto al final; arriba, {max(r['altura'], default=0):.2f} mm de error de altura")
    print(f"  cambio de una completa por una vacía: mediana {np.median(c):.1f} s, máximo {c.max():.1f} s ({len(r['cambios'])})")
    return 0 if max(r["corrida"], default=9) < 0.5 else 1


if __name__ == "__main__":
    sys.exit(main())
