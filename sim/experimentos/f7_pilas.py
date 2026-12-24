"""F7: el circuito completo de las pilas de bandejas, con física.

Cuatro pilas, C2, el apilador de vacías y la cinta de abajo, con la lógica de verdad (`plc/pilas.py`). Los dos
robots se reemplazan por algo más simple: cada `--toma` segundos aparece una caja, un milímetro sobre su lugar,
en alguna bandeja que la necesite, y en el puesto del SCARA desaparece un kit cada `--scara` segundos.

Mide cuánto se corrió cada caja en su bandeja desde que apoyó hasta el SCARA, cuánto se apartan las bandejas de
su lugar en los rieles, en C2 y dentro de las pilas, y cuánto tardan el cambio de bandeja y la reposición.

x va en el sentido de avance de C2, desde la primera pila (en la planta es al revés).

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f7_pilas.py [--duracion 60] [--toma 1.1] [--scara 3.8] [--semilla 1]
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

from linea.escena import disposicion  # noqa: E402
from linea.escena.cinta import Cintas  # noqa: E402
from linea.escena.disposicion import FIJO, PALETA, PIEZA  # noqa: E402
from linea.escena.indexada import PerfilIndexado  # noqa: E402
from linea.escena.linea import MU_CAJA, SOLREF_CONTACTO  # noqa: E402
from linea.escena.universo import Indexado  # noqa: E402
from linea.plc.compuerta import perfil_tramos  # noqa: E402
from linea.plc.pilas import HUECO, KIT, Alturas, CintaDePilas, Pilas, Tiempos  # noqa: E402

# m y kg: avance, ancho, alto, peso. Una chica, la mediana y una grande por kit
FORMATOS = {"CA": (0.045, 0.075, 0.018, 0.013), "CB": (0.055, 0.090, 0.018, 0.018), "M": (0.065, 0.100, 0.026, 0.028),
            "GA": (0.072, 0.110, 0.034, 0.040), "GB": (0.080, 0.120, 0.034, 0.048)}
RECETAS = [(g, "M", c) for g in ("GA", "GB") for c in ("CA", "CB")]
LUGARES = (-0.088, 0.0, 0.088)                           # m a lo largo de la bandeja: la chica adelante
# las medidas son las de la planta
_D = disposicion.cargar(RAIZ / "modelos/disposiciones/en-u-pilas.json")
_P = _D.pilas
DT, Z, PASO = 0.001, _D.z_cinta, abs(_P.centros[1] - _P.centros[0])
PUESTOS = round(abs(_P.apilador - _P.centros[0]) / PASO) + 1
Y_PILA, Y_C2 = _P.y, float(_D.cintas["c2"].desde[1])     # m, centro de las pilas y de C2
BORDE_C2 = Y_C2 - _D.cintas["c2"].ancho / 2
# la bandeja: una base y, arriba, una tapa que sobresale en cada punta (las alas que toman los rieles)
LARGO, ANCHO, ALTO, ALA, ALTO_ALA = 0.270, 0.200, 0.015, _P.ala, _P.alto_ala
RIEL = dict(adentro=LARGO / 2 - ALA + _P.luz_riel, grosor=_P.riel[0], alto=_P.riel[1], carrera=_P.apertura)
ESCALON, HUNDIDA, Z_PILAS = _P.escalon, _P.hundida, _D.cintas["pilas"].z
ANTICIPO = 0.0015                                        # m antes de su lugar donde el sensor de la estación ve la pila: lo que tarda en frenar
ESCALON = 0.0005                                         # m que baja la bandeja al pasar de los rieles a C2, y al revés
Z_PILAS, HUNDIDA = 0.440, 0.005                          # m, cinta de abajo, y la horquilla por debajo de ella
JUEGO = 0.0005                                           # m entre el empujador y la bandeja
CARRERA = Y_C2 - Y_PILA + JUEGO
_CAJA, _DESLIZA = mujoco.mjtGeom.mjGEOM_BOX, mujoco.mjtJoint.mjJNT_SLIDE


def armar(bandejas: int, cajas: int) -> mujoco.MjModel:
    s = mujoco.MjSpec()
    s.option.timestep = DT
    w = s.worldbody
    largo = (PUESTOS - 1) * PASO
    rodillo = dict(friction=[0, 0, 0], condim=1, priority=1)
    w.add_geom(name="c2", type=_CAJA, size=[largo / 2 + 0.2, 0.15, 0.02], pos=[largo / 2, Y_C2, Z - 0.02], contype=FIJO, conaffinity=FIJO, **rodillo)
    # la de abajo avanza hacia las pilas, al revés que C2
    w.add_geom(name="cinta_pilas", type=_CAJA, size=[largo / 2 + 0.2, 0.10, 0.02], pos=[largo / 2, Y_PILA, Z_PILAS - 0.02], quat=[0, 0, 0, 1],
               contype=FIJO, conaffinity=FIJO, **rodillo)
    mec = dict(contype=PALETA, conaffinity=PALETA)
    for n, k, lado, esc in [*((f"p{k}", k, 1, ESCALON) for k in range(4)), ("ap", PUESTOS - 1, -1, -ESCALON)]:
        x, y0, y1 = k * PASO, Y_PILA - ANCHO / 2, BORDE_C2 - 0.003
        for q, sx in enumerate((-1, 1)):
            b = w.add_body(name=f"{n}_riel{q}", pos=[x + sx * (RIEL["adentro"] + RIEL["grosor"] / 2), (y0 + y1) / 2,
                                                    Z + esc + ALTO - ALTO_ALA - RIEL["alto"] / 2], gravcomp=1.0)
            b.add_joint(name=f"{n}_riel{q}", type=_DESLIZA, axis=[sx, 0, 0])
            b.add_geom(name=f"{n}_riel{q}", type=_CAJA, size=[RIEL["grosor"] / 2, (y1 - y0) / 2, RIEL["alto"] / 2], mass=25.0, **mec, **rodillo)
        # del lado de C1 en las pilas; del lado de afuera de C2 en el apilador
        cara = (Y_PILA if lado > 0 else Y_C2) - lado * (ANCHO / 2 + JUEGO)
        b = w.add_body(name=f"{n}_empujador", pos=[x, cara - lado * 0.004, Z + 0.008], gravcomp=1.0)
        b.add_joint(name=f"{n}_empujador", type=_DESLIZA, axis=[0, lado, 0])
        b.add_geom(name=f"{n}_empujador", type=_CAJA, size=[0.11, 0.004, 0.0045], mass=50.0, friction=[0.15, 0.005, 0.0001], priority=1, **mec)
        b = w.add_body(name=f"{n}_horquilla", pos=[x, Y_PILA, 0.0], gravcomp=1.0)
        b.add_joint(name=f"{n}_horquilla", type=_DESLIZA, axis=[0, 0, 1])
        for q in (-1, 0, 1):
            b.add_geom(name=f"{n}_diente{q}", type=_CAJA, size=[0.010, ANCHO / 2, 0.005], pos=[q * 0.09, 0, -0.005], mass=20.0,
                       friction=[MU_CAJA, 0.005, 0.0001], **mec)
    # la vacía entra al apilador rodando: la para un tope fijo, no el empujador
    w.add_geom(name="ap_tope", type=_CAJA, size=[0.11, 0.004, 0.0045], pos=[(PUESTOS - 1) * PASO, Y_PILA - ANCHO / 2 - JUEGO - 0.004, Z + 0.008],
               contype=FIJO, conaffinity=FIJO, friction=[0.15, 0.005, 0.0001], priority=1)
    libre = dict(friction=[MU_CAJA, 0.005, 0.0001], contype=0, conaffinity=0)
    for k in range(bandejas):
        b = w.add_body(name=f"bandeja_{k}", pos=[-2.0, 0.5 * k, 0.3], gravcomp=1.0)
        b.add_freejoint()
        base, tapa = (LARGO - 2 * ALA) * (ALTO - ALTO_ALA), LARGO * ALTO_ALA
        b.add_geom(name=f"bandeja_{k}", type=_CAJA, size=[LARGO / 2 - ALA, ANCHO / 2, (ALTO - ALTO_ALA) / 2], pos=[0, 0, -ALTO_ALA / 2],
                   mass=0.08 * base / (base + tapa), **libre)
        b.add_geom(name=f"tapa_{k}", type=_CAJA, size=[LARGO / 2, ANCHO / 2, ALTO_ALA / 2], pos=[0, 0, (ALTO - ALTO_ALA) / 2],
                   mass=0.08 * tapa / (base + tapa), **libre)
    for n, (f, (a, an, h, peso)) in enumerate(FORMATOS.items()):
        for k in range(cajas):
            b = w.add_body(name=f"{f}_{k}", pos=[-4.0 - 0.3 * n, 0.3 * k, 0.3], gravcomp=1.0)
            b.add_freejoint()
            b.add_geom(name=f"{f}_{k}", type=_CAJA, size=[a / 2, an / 2, h / 2], mass=peso, **libre)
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


class Mecanismo:
    """Rieles, empujador y horquilla de una estación, movidos en forma cinemática."""

    def __init__(self, m, nombre: str, estacion, tm: Tiempos):
        self.e, self.tm = estacion, tm
        self.j = {n: (m.joint(f"{nombre}_{n}").qposadr[0], m.joint(f"{nombre}_{n}").dofadr[0]) for n in ("riel0", "riel1", "empujador", "horquilla")}

    def mover(self, d, t: float) -> None:
        e, tm = self.e, self.tm
        r = perfil_tramos(t, e.rieles, RIEL["carrera"], tm.rieles, 0)
        afuera = bool(e.empujador) and e.empujador[-1][1] == 1
        for n, x in (("riel0", r), ("riel1", r), ("empujador", perfil_tramos(t, e.empujador, CARRERA, tm.empuje if afuera else tm.vuelta, 0)),
                     ("horquilla", e.horquilla.en(t))):
            d.qpos[self.j[n][0]], d.qvel[self.j[n][1]] = x


def correr(a) -> dict:
    ini, apiladas, por_pila = list(_P.al_arrancar), _P.apiladas, _P.por_pila
    if a.reposicion:                                     # arranca con dos pilas por reponer y la nueva lista
        ini, apiladas = [3, 2, 8, 9], 10
    total = sum(ini) + apiladas
    m = armar(total, 14)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    cu, rng, tm = Cuerpos(m, d), np.random.default_rng(a.semilla), Tiempos()
    cintas = Cintas(m, {"c2": {"velocidad_m_s": 0.0, "mu": 0.6}, "cinta_pilas": {"velocidad_m_s": 0.0, "mu": 0.6}})
    perfil = PerfilIndexado(Indexado(PASO, 0.9, 0.6, 2.0, 0.0, True))
    abajo = CintaDePilas(*_P.marcha)
    x_ap = (PUESTOS - 1) * PASO
    pl = Pilas(PUESTOS, ini, apiladas, por_pila, _P.aviso, Alturas(Z + ESCALON, ALTO, Z_PILAS - HUNDIDA), Alturas(Z - ESCALON, ALTO, Z_PILAS - HUNDIDA),
               abajo, abs(_P.espera - _P.apilador), [x_ap - k * PASO for k in range(4)], tm)
    est = [*pl.pilas, pl.apilador]
    mecs = [Mecanismo(m, n, e, tm) for n, e in zip(("p0", "p1", "p2", "p3", "ap"), est)]
    medio = ALTO / 2

    def nueva(x, z):
        return cu.alta("bandeja", (x + rng.uniform(-0.0003, 0.0003), Y_PILA + rng.uniform(-0.0003, 0.0003), z + medio + 1e-5), rng.uniform(-0.001, 0.001))
    carga: dict[int, list] = {}                          # bandeja -> [(formato, cuerpo, pose al apoyar)]
    for e in est:
        x = e.puesto * PASO
        for k in range(e.n):
            carga[nueva(x, e.horquilla.x + k * ALTO)] = []
        if e is not pl.apilador:
            carga[nueva(x, e.z.rieles)] = []
    todas = np.array(sorted(carga))
    for mec in mecs:
        mec.mover(d, 0.0)
    mujoco.mj_forward(m, d)

    def cual(x, y, z, dy=0.012, dz=0.002):
        """La bandeja que está ahí, o -1: es lo que ve un sensor."""
        p = d.xpos[todas]
        k = np.flatnonzero((np.abs(p[:, 0] - x) < 0.02) & (np.abs(p[:, 1] - y) < dy) & (np.abs(p[:, 2] - z - medio) < dz))
        return int(todas[k[0]]) if k.size else -1
    recetas = [RECETAS[rng.integers(4)] for _ in range(4)]
    faltan = [set(r) for r in recetas]
    out = dict(corrida=[], giro=[], c2=[], rieles=[], pila=0.0, inclina=0.0, vuelca=0.0, kits=0, avances=0, recarga=[])
    proxima, kit_llego, ult_scara, asienta = 0.3, None, -9.0, []
    t, paso, antes = 0.0, 0, [e.estado for e in est]
    while t < a.duracion:
        quieta = not (perfil.en_movimiento(t) or perfil.en_movimiento(t - 0.05))
        if paso % 5 == 0:                                # los sensores se leen cada 5 ms, como la imagen de E/S
            for e in est:
                x = e.puesto * PASO
                e.en_rieles, e.en_cinta = cual(x, Y_PILA, e.z.rieles) >= 0, quieta and cual(x, Y_C2, Z) >= 0
            tr = pl.transporte
            if tr.para is not None:
                p = d.xpos[todas]
                x = tr.para.puesto * PASO
                tr.en_estacion = bool(np.any((p[:, 2] < Z_PILAS + ALTO) & (p[:, 0] <= x + ANTICIPO) & (p[:, 0] > x - 0.02)))
        pl.scan(t, quieta)
        if pl.motivo_falla:
            raise RuntimeError(f"t = {t:.3f} s: {pl.motivo_falla}")
        for k, e in enumerate(pl.pilas):
            if e.estado != antes[k]:
                antes[k] = e.estado
                if e.estado == "llenando":
                    recetas[k] = RECETAS[rng.integers(4)]
                    faltan[k] = set(recetas[k])
                    b = cual(k * PASO, Y_PILA, e.z.rieles)
                    out["rieles"].append(1000 * math.hypot(d.xpos[b][0] - k * PASO, d.xpos[b][1] - Y_PILA))
        # el SCARA de mentira
        if quieta and pl.puestos[-2] == KIT:
            kit_llego = t if kit_llego is None else kit_llego
            if t >= kit_llego + 1.2 and t >= ult_scara + a.scara:
                x = (PUESTOS - 2) * PASO
                b = cual(x, Y_C2, Z)
                out["c2"].append(1000 * math.hypot(d.xpos[b][0] - x, d.xpos[b][1] - Y_C2))
                for f, c, (x0, y0, g0) in carga[b]:
                    x1, y1, g1 = relativa(d, b, c)
                    out["corrida"].append(1000 * math.hypot(x1 - x0, y1 - y0))
                    out["giro"].append(abs(math.degrees(g1 - g0)))
                    cu.baja(f, c)
                carga[b] = []
                out["kits"] += 1
                pl.vaciar()
                kit_llego, ult_scara = None, t
        if pl.pide_avance and perfil.arrancar(t):
            pl.avanzar()
            out["avances"] += 1
        # el delta de mentira
        if t >= proxima:
            op = [k for k in range(4) if pl.pilas[k].recibe and faltan[k]]
            if op:
                k = op[rng.integers(len(op))]
                f = sorted(faltan[k])[rng.integers(len(faltan[k]))]
                faltan[k].discard(f)
                b = cual(k * PASO, Y_PILA, pl.pilas[k].z.rieles)
                p = d.xpos[b]
                c = cu.alta(f, (p[0] + LUGARES[recetas[k].index(f)] + rng.uniform(-0.001, 0.001), p[1] + rng.uniform(-0.001, 0.001),
                                p[2] + medio + FORMATOS[f][2] / 2 + 0.001), rng.uniform(-0.005, 0.005))
                asienta.append((t + 0.15, k, b, f, c))
                proxima = t + a.toma
        while asienta and asienta[0][0] <= t:
            _, k, b, f, c = asienta.pop(0)
            carga[b].append((f, c, relativa(d, b, c)))
            if len(carga[b]) == 3:
                pl.pilas[k].completar()
        for mec in mecs:
            mec.mover(d, t)
        cintas.cintas[0].velocidad, cintas.cintas[1].velocidad = perfil.velocidad(t), abajo.velocidad(t)
        cintas.aplicar(d)
        mujoco.mj_step(m, d)
        paso += 1
        t = paso * DT
        if paso % 10 == 0:
            cajas = [c for cs in carga.values() for _, c, _ in cs]
            if cajas:
                out["inclina"] = max(out["inclina"], math.degrees(math.acos(min(1.0, d.xmat[cajas, 8].min()))))
            out["vuelca"] = max(out["vuelca"], math.degrees(math.acos(min(1.0, d.xmat[todas, 8].min()))))
        if paso % 100 == 0:                              # en las pilas de las horquillas: cuánto se aparta cada una del centro
            p = d.xpos[todas]
            for e in est:
                en = p[(np.abs(p[:, 0] - e.puesto * PASO) < 0.05) & (np.abs(p[:, 1] - Y_PILA) < 0.05) & (p[:, 2] < Z - 0.001) & (p[:, 2] > Z_PILAS + 0.17)]
                if len(en) and e.n:
                    out["pila"] = max(out["pila"], 1000 * float(np.abs(en[:, :2] - (e.puesto * PASO, Y_PILA)).max()))
    out["cambios"] = [b - a_ for p in pl.pilas for a_, b in p.cambios]
    out["recargas"] = [b - a_ for p in pl.pilas for a_, b in p.recargas]
    out["viajes"], out["alertas"], out["bandejas"] = pl.transporte.viajes, pl.alertas, total
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--duracion", type=float, default=60.0)
    ap.add_argument("--toma", type=float, default=1.1, help="s entre dos cajas que deja el delta")
    ap.add_argument("--scara", type=float, default=3.8, help="s entre dos kits que se lleva el SCARA")
    ap.add_argument("--reposicion", action="store_true", help="arranca con dos pilas por terminarse, para ver el viaje enseguida")
    ap.add_argument("--semilla", type=int, default=1)
    a = ap.parse_args()
    r = correr(a)
    tope = lambda v: max(v, default=0.0)      # noqa: E731
    print(f"semilla {a.semilla}, {a.duracion:.0f} s, {r['bandejas']} bandejas: {r['kits']} kits, {r['avances']} avances de C2")
    print(f"  cajas: corridas {tope(r['corrida']):.2f} mm y {tope(r['giro']):.2f}°, inclinación {r['inclina']:.2f}°")
    print(f"  bandejas: en los rieles a {tope(r['rieles']):.2f} mm de su lugar, en C2 a {tope(r['c2']):.2f}, en las pilas a {r['pila']:.2f}; "
          f"inclinación {r['vuelca']:.2f}°")
    c = r["cambios"] or [math.nan]
    print(f"  cambio de bandeja: mediana {np.median(c):.1f} s, máximo {max(c):.1f} s ({len(r['cambios'])}); alertas {[(round(t, 1), k + 1) for t, k in r['alertas']]}")
    print(f"  pilas nuevas: {[(round(a, 1), round(b, 1), k + 1) for a, b, k in r['viajes']]}; sin bandejas debajo {[round(v, 1) for v in r['recargas']]} s")
    return 0 if tope(r["corrida"]) < 0.5 else 1


if __name__ == "__main__":
    sys.exit(main())
