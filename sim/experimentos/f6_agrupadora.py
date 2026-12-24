"""F6: ¿quedan alineadas las cajas chicas al juntarlas contra topes para armar un pack?

Las cajas aceptadas llegan en fila por un carril angosto y se frenan contra un tope. Cuando hay una fila
completa (`--fila` cajas a lo largo), un empujador lateral la pasa a la cinta del grupo, que está quieta, y
corre las filas anteriores. Con `--filas` empujes el pack está armado; la cinta del grupo lo arrima un momento
contra el tope, el tope baja y la cinta se lo lleva.
Mide, después de ese avance, cuánto se aparta cada caja de su lugar en la grilla, el giro y la luz que queda.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python sim/experimentos/f6_agrupadora.py [--fila 2] [--filas 3] [--t-empuje 0.35]
        [--mu 0.6] [--v-carril 0.3] [--luz-guia 6] [--arrime 0.15] [--semillas 6]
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
from linea.escena.disposicion import MU_PALETA  # noqa: E402
from linea.escena.linea import MU_CAJA, SOLREF_CONTACTO  # noqa: E402

LARGO, ANCHO = 0.050, 0.046                              # m, de la caja: a lo largo de la cinta y a lo ancho
ALTOS = {"F1": (0.020, 0.012), "F2": (0.030, 0.018), "F3": (0.040, 0.024)}      # m y kg
Z, PASO, MU_GUIA = 0.8, 0.001, 0.15
BANDA_CARRIL, PUENTE = 0.060, 0.010                      # m
V_ARRIME = 0.05                                          # m/s
T_ASIENTO = 0.10                                         # s con la fila completa antes de empujar
FIJO, PIEZA = 1, 2


class Banco:
    def __init__(self, args, formato: str):
        self.a, self.formato = args, formato
        self.alto, self.peso = ALTOS[formato]
        self.L, self.W = args.fila * LARGO, args.filas * ANCHO
        self.n = args.fila * args.filas
        medio = self.W / 2 + 0.011                       # media banda de la cinta del grupo
        self.y_c = -(medio + PUENTE + BANDA_CARRIL / 2)  # eje del carril
        self.x_tope = 0.80
        s = mujoco.MjSpec()
        s.option.timestep = PASO
        w = s.worldbody

        def fija(nombre, x, y, z, **kw):
            w.add_geom(name=nombre, type=mujoco.mjtGeom.mjGEOM_BOX, size=[(b - a) / 2 for a, b in (x, y, z)],
                       pos=[(a + b) / 2 for a, b in (x, y, z)], contype=FIJO, conaffinity=PIEZA, **kw)
        banda = dict(friction=[0, 0, 0], condim=1, priority=1)
        chapa = dict(friction=[MU_GUIA, 0.005, 0.0001], priority=1)
        paleta = dict(friction=[MU_PALETA, 0.005, 0.0001], priority=2)
        x_carril = self.x_tope - self.L - 0.20
        fija("salida", (-0.10, x_carril), (self.y_c - 0.1, self.y_c + 0.1), (Z - 0.04, Z), **banda)
        fija("carril", (x_carril, self.x_tope + 0.02), (self.y_c - BANDA_CARRIL / 2, self.y_c + BANDA_CARRIL / 2), (Z - 0.04, Z), **banda)
        fija("grupo", (self.x_tope - self.L - 0.03, self.x_tope + 0.40), (-medio, medio), (Z - 0.04, Z), **banda)
        fija("puente", (self.x_tope - self.L - 0.03, self.x_tope), (-medio - PUENTE, -medio), (Z - 0.004, Z), **chapa)
        # guías del carril: un embudo sobre la salida y dos rectas; frente al empujador, sin guía del lado del grupo
        g = ANCHO / 2 + args.luz_guia / 2000
        x_ventana = self.x_tope - self.L - 0.004
        for lado in (-1, 1):
            y0, y1 = sorted((self.y_c + lado * g, self.y_c + lado * (g + 0.006)))
            fija(f"guia_{lado}", (x_carril - 0.02, x_ventana), (y0, y1), (Z + 0.002, Z + 0.017), **chapa)
            boca, largo = 0.012, 0.12
            ang = -lado * math.atan2(boca, largo)
            cx, cy = x_carril - 0.02 - largo / 2, self.y_c + lado * (g + 0.003 + boca / 2)
            w.add_geom(name=f"embudo_{lado}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[largo / 2, 0.003, 0.0075], pos=[cx, cy, Z + 0.0095],
                       quat=[math.cos(ang / 2), 0, 0, math.sin(ang / 2)], contype=FIJO, conaffinity=PIEZA, **chapa)
        # tope: un cuerpo que baja
        t = w.add_body(name="tope", pos=[self.x_tope + 0.004, (self.y_c - 0.04 + medio) / 2, Z + 0.017], gravcomp=1.0)
        t.add_joint(name="tope", type=mujoco.mjtJoint.mjJNT_SLIDE, axis=[0, 0, 1])
        t.add_geom(name="tope", type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.004, (medio - self.y_c + 0.04) / 2, 0.015], mass=1.0,
                   contype=FIJO, conaffinity=PIEZA, **paleta)
        # empujador: descansa detrás de la guía y termina en el borde del pack
        self.y_reposo, self.y_fin = self.y_c - g - 0.001, -self.W / 2
        e = w.add_body(name="empujador", pos=[self.x_tope - self.L / 2, self.y_reposo - 0.005, Z + 0.010], gravcomp=1.0)
        e.add_joint(name="empujador", type=mujoco.mjtJoint.mjJNT_SLIDE, axis=[0, 1, 0])
        e.add_geom(name="empujador", type=mujoco.mjtGeom.mjGEOM_BOX, size=[self.L / 2 - 0.002, 0.005, 0.0075], mass=1.0,
                   contype=FIJO, conaffinity=PIEZA, **paleta)
        for k in range(self.n + 2):
            b = w.add_body(name=f"c{k}", pos=[-2 - 0.1 * k, 0, 0.3], gravcomp=1.0)
            b.add_freejoint()
            b.add_geom(name=f"c{k}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[LARGO / 2, ANCHO / 2, self.alto / 2], mass=self.peso,
                       contype=0, conaffinity=0, friction=[MU_CAJA, 0.005, 0.0001])
        for geo in s.geoms:
            geo.solref = [SOLREF_CONTACTO, 1.0]
        self.m = s.compile()

    def correr(self, semilla: int):
        a, m = self.a, self.m
        d = mujoco.MjData(m)
        for k in range(self.n + 2):                      # todas afuera
            b = m.body(f"c{k}").id
            m.geom_contype[m.body_geomadr[b]] = m.geom_conaffinity[m.body_geomadr[b]] = 0
            m.body_contype[b] = m.body_conaffinity[b] = 0
            m.body_gravcomp[b] = 1.0
        mujoco.mj_forward(m, d)
        cintas = Cintas(m, {"salida": {"velocidad_m_s": 0.5, "mu": a.mu}, "carril": {"velocidad_m_s": a.v_carril, "mu": a.mu},
                            "grupo": {"velocidad_m_s": 0.0, "mu": a.mu}})
        por = {c.nombre: c for c in cintas.cintas}
        q_e, v_e = m.joint("empujador").qposadr[0], m.joint("empujador").dofadr[0]
        q_t = m.joint("tope").qposadr[0]
        rng = np.random.default_rng(semilla)
        carrera = self.y_fin - self.y_reposo
        ids: list[int] = []
        proxima, empujadas, contadas = 0.2, 0, 0
        antes = False
        lista = empuje = sale = None
        x_haz = self.x_tope - self.L + 0.012              # la última caja de la fila lo tapa
        volco = 0.0
        t = 0.0
        while t < 40.0:
            if len(ids) < self.n + 2 and t >= proxima:
                b = m.body(f"c{len(ids)}").id
                g = m.body_geomadr[b]
                m.geom_contype[g], m.geom_conaffinity[g] = PIEZA, FIJO | PIEZA
                m.body_contype[b], m.body_conaffinity[b] = PIEZA, FIJO | PIEZA
                m.body_gravcomp[b] = 0.0
                q = m.jnt_qposadr[m.body_jntadr[b]]
                giro = rng.uniform(-a.giro, a.giro)
                d.qpos[q:q + 7] = [-0.06, self.y_c + rng.uniform(-0.005, 0.005), Z + self.alto / 2 + 1e-4,
                                   math.cos(math.radians(giro) / 2), 0, 0, math.sin(math.radians(giro) / 2)]
                d.qvel[m.jnt_dofadr[m.body_jntadr[b]]:][:6] = [0.5, 0, 0, 0, 0, 0]
                ids.append(b)
                proxima = t + rng.uniform(a.periodo, a.periodo * 1.25)
            x = d.xpos[ids] if ids else np.zeros((0, 3))
            en_carril = np.abs(x[:, 1] - self.y_c) < 0.02
            haz = bool((en_carril & (np.abs(x[:, 0] - x_haz) < LARGO / 2)).any())
            if haz and not antes:
                contadas += 1
            antes = haz
            if lista is None and empuje is None and sale is None and haz and contadas == a.fila:
                lista = t
            if lista is not None and t - lista >= T_ASIENTO + LARGO / a.v_carril:
                lista, empuje, contadas = None, t, 0
            q = v = 0.0
            if empuje is not None:
                s = t - empuje
                if s < 2 * a.t_empuje:
                    k = min(s, 2 * a.t_empuje - s) / a.t_empuje
                    q, v = carrera * k * k * (3 - 2 * k), (1 if s < a.t_empuje else -1) * carrera * 6 * k * (1 - k) / a.t_empuje
                else:
                    empuje, empujadas = None, empujadas + 1
                    if empujadas == a.filas:
                        sale = t
            d.qpos[q_e], d.qvel[v_e] = q, v
            por["carril"].velocidad = 0.0 if empuje is not None or sale is not None else a.v_carril
            if sale is not None:
                s = t - sale - a.arrime                  # arrima, baja el tope y avanza con rampa
                d.qpos[q_t] = -0.034 * min(1.0, max(0.0, s / 0.15))
                s -= 0.15
                por["grupo"].velocidad = V_ARRIME if t - sale < a.arrime else float(np.clip(min(2.0 * s, 2.0 * (1.1 - s)), 0.0, 0.25))
                if s > 1.5:
                    break
            cintas.aplicar(d)
            mujoco.mj_step(m, d)
            for b in ids:
                volco = max(volco, math.degrees(math.acos(min(1.0, abs(d.xmat[b][8])))))
            t += PASO
        if sale is None:
            return None
        pack = [b for b in ids if abs(d.xpos[b][1]) < self.W / 2 + 0.02]
        p = d.xpos[pack][:, :2]
        giros = [math.degrees(math.atan2(d.xmat[b][3], d.xmat[b][0])) for b in pack]
        centro = p.mean(axis=0) if pack else np.zeros(2)
        lugares = [((i - (a.fila - 1) / 2) * LARGO, (j - (a.filas - 1) / 2) * ANCHO) for i in range(a.fila) for j in range(a.filas)]
        errores = []
        for l in lugares:
            if pack:
                errores.append(min(float(np.hypot(*(q - centro - l))) for q in p))
        return dict(n=len(pack), error=1000 * max(errores, default=9), giro=max(map(abs, giros), default=99), volco=volco, t=sale,
                    lateral=1000 * abs(centro[1]), largo=1000 * float(np.ptp(p[:, 0]) + LARGO), ancho=1000 * float(np.ptp(p[:, 1]) + ANCHO))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fila", type=int, default=2, help="cajas a lo largo")
    ap.add_argument("--filas", type=int, default=3, help="empujes: cajas a lo ancho")
    ap.add_argument("--t-empuje", type=float, default=0.35)
    ap.add_argument("--mu", type=float, default=0.6)
    ap.add_argument("--v-carril", type=float, default=0.3)
    ap.add_argument("--luz-guia", type=float, default=6.0, help="mm entre la caja y las dos guías, sumadas")
    ap.add_argument("--arrime", type=float, default=0.15, help="s que la cinta del grupo empuja contra el tope")
    ap.add_argument("--giro", type=float, default=2.0, help="grados con que puede llegar cada caja")
    ap.add_argument("--periodo", type=float, default=1.0)
    ap.add_argument("--semillas", type=int, default=6)
    args = ap.parse_args()
    peor = 0.0
    for f in ALTOS:
        b = Banco(args, f)
        rs = [b.correr(s) for s in range(args.semillas)]
        ok = [r for r in rs if r is not None and r["n"] == b.n]
        if len(ok) < len(rs):
            print(f"  {f}: {len(rs) - len(ok)} de {len(rs)} no completan el pack", [r and r["n"] for r in rs])
            peor = math.inf
        if ok:
            mx = {k: max(r[k] for r in ok) for k in ok[0]}
            peor = max(peor, mx["error"])
            print(f"  {f}: lugar {mx['error']:.2f} mm, giro {mx['giro']:.2f}°, inclinación {mx['volco']:.1f}°, centro del pack a {mx['lateral']:.2f} mm, "
                  f"mide hasta {mx['largo']:.1f} × {mx['ancho']:.1f} mm (nominal {1000 * b.L:.0f} × {1000 * b.W:.0f}); listo a los {mx['t']:.1f} s")
    print("queda alineado (< 2 mm)" if peor < 2 else "NO queda alineado")
    return 0 if peor < 2 else 1


if __name__ == "__main__":
    sys.exit(main())
