"""Criterio de cierre de F5 sobre la simulación: el paletizador, el optimizador de acomodo y el volteador.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/criterio_f5.py universos/linea-canto.json [--duracion 60]

Corre el universo mirando cada paso y compara con el guion de salidas/guiones/. `--duracion` sirve
para comprobaciones cortas. Los criterios de F3 y F4, la referencia de movimientos de F1 y F2, el
tiempo de precálculo y los fps van aparte.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "scripts"))

from criterio_f3 import ANOMALIAS  # noqa: E402
from criterio_f4 import LUZ_MIN, NO_VA, Mirada, coma, ejes_medidos  # noqa: E402
from linea.escena import disposicion  # noqa: E402
from linea.escena.final import CERRADA, LUZ_PALET  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.optimizador.acomodo import VOLTEABLES  # noqa: E402
from linea.plc.encajonado import EJES_PALETIZADOR, lugares_en_grilla  # noqa: E402
from linea.plc.estaciones import FALLA  # noqa: E402

LUGAR_MAX, GIRO_MAX = 5e-3, 1.0      # m y grados, sobre el palet
VUELCA = 20.0                        # grados: más inclinada que esto, una caja se da por volcada
SOPORTE_MAX = 1.0                    # grados, de una bandeja o una caja de envío abierta
EJES = ("φ", "α", "β", "θ4")
EN_LA_LINEA = ("linea", "pegada", "suelta", "scara")
ORIENTACION = {"linea-suelto": "acostada", "linea-canto": "canto"}      # lo que tiene que elegir el optimizador


class MiradaPalet(Mirada):
    """Lo de F4, con el paletizador y la caja de envío que lleva. Suma dónde queda cada caja respecto de
    su palet, también mientras el palet lleno sale, y cuánto se inclinan las cajas de producto."""

    ROBOT = "paletizador"
    DESTINOS = ("c4_", "rodillo_c4_", "palet_")      # C4 con sus rodillos de punta: la caja para a 16 mm del último
    CADA_INCLINACION = 5
    ASIENTO = 1.0                    # s después de soltarla: recién ahí se mide dónde quedó

    def __init__(self, u, disp):
        super().__init__(u)
        largo, ancho, self.alto = u.soportes["caja_envio"].medidas
        self.lugares = [(c, n) for n in range(u.encajonado.capas_palet)
                        for c in lugares_en_grilla(disp.palet[:2], disp.palet[2:], largo, ancho, LUZ_PALET)]
        self.x_c1 = float(disp.recta("c1").desde[0])
        self.tolva = disp.tolva[:4]                  # x0, x1, y0, y1
        self.esquina = float(disp.volteador.esquina[0]) if disp.volteador is not None else None
        self.paradas: set[int] = set()               # cajas de producto que ya van como tienen que ir
        self.inclina: dict[int, tuple[float, float, str]] = {}       # por caja: grados, cuándo y en qué estado
        self.vaiven: dict[str, float] = {}           # por formato, grados entre el volteador y C1
        self.en_c1: dict[int, float] = {}            # por caja que llegó a C1: grados, lo que más se inclinó ahí
        self.soportes = (0.0, 0.0, "")               # bandejas y cajas de envío abiertas: grados, cuándo y cuál
        self.viaje = 0.0                             # m que se corrió una caja mientras salía su palet

    def _preparar(self, m, activas, soportes) -> None:
        super()._preparar(m, activas, soportes)
        self.palets = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"palet_{k}") for k in range(self.u.encajonado.palets_vacios + 1)]
        self.palet0 = None

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        if self.scara is None:
            self._preparar(m, activas, soportes)
        if self.palet0 is None:
            self.palet0 = d.xpos[self.palets[0]].copy()              # el de la estación
        self.k += 1
        if d.ncon:
            propio = self.scara[m.geom_bodyid[d.contact.geom]].any(axis=1)
            for i in np.nonzero(propio)[0]:
                self._chocar(*(self.nombre[g] for g in d.contact.geom[i]), t)
        llevadas = {}
        for s in soportes:
            if s.pieza.forma != CERRADA:
                continue
            i, b = s.pieza.caja.id, s.cuerpo.body
            if s.estado == "paletizador":
                c = self.cajas.setdefault(i, {"n": len(self.cajas), "v": 0.0, "v_previa": 0.0, "suelta": None, "error": None,
                                              "giro": 0.0, "z": 0.0, "aire": False, "apoyada": True, "toques": 0})
                llevadas[b] = c
            elif i in self.cajas:
                c = self.cajas[i]
                c["suelta"] = c["suelta"] or t
                if t > c["suelta"] + self.ASIENTO and self.k % self.CADA_POSE == 0:
                    self._sobre_el_palet(d, b, c)
        if llevadas:
            self._apoyos(t, m, d, llevadas)
            for b, c in llevadas.items():
                c["v_previa"] = abs(float(d.qvel[m.body_dofadr[b] + 2]))
        if self.k % self.CADA_LUZ == 0:
            pose = d.xpos[self.scara].tobytes()
            if pose != self._previa or self.k % self.CADA_LUZ_QUIETO == 0:
                self._previa = pose
                self._luces(self.ROBOT, self.propios, self.ajenos, t, m, d)
                if llevadas:
                    self._luces("carga", np.array([m.body_geomadr[b] for b in llevadas]), self.para_la_carga, t, m, d)
        if self.k % self.CADA_INCLINACION == 0:
            self._inclinaciones(t, d, activas)
            for s in soportes:
                if s.pieza.forma in ("bandeja", "caja_envio"):
                    g = math.degrees(math.acos(min(1.0, abs(float(d.xmat[s.cuerpo.body][8])))))
                    if g > self.soportes[0]:
                        self.soportes = (g, t, s.pieza.forma)

    def _sobre_el_palet(self, d, b, c) -> None:
        """Error de la caja respecto de su lugar, en el marco del palet que la lleva."""
        k, n = divmod(c["n"], len(self.lugares))
        xy, capa = self.lugares[n]
        palet = d.xpos[self.palets[k]]
        e = d.xpos[b] - palet - (np.array([*xy, self.palet0[2]]) - self.palet0)
        R = d.xmat[b].reshape(3, 3)
        giro = math.degrees(math.atan2(R[1, 0], R[0, 0]))
        error = float(np.linalg.norm(e[:2]))
        if c["error"] is not None and np.linalg.norm(palet[:2] - self.palet0[:2]) > 0.01:
            self.viaje = max(self.viaje, float(np.linalg.norm(e[:2] - c["e"])))
        else:
            c["e"] = e[:2].copy()
        c["error"] = max(c["error"] or 0.0, error)
        c["giro"] = max(c["giro"], abs((giro + 90) % 180 - 90), math.degrees(math.acos(min(abs(float(R[2, 2])), 1.0))))
        c["z"] = float(e[2])

    def _inclinaciones(self, t, d, activas) -> None:
        for a in activas:
            if a.estado not in EN_LA_LINEA or a.cuerpo.formato not in self.u.formatos:
                continue
            i, b = a.pieza.caja.id, a.cuerpo.body
            x, y = d.xpos[b][:2]
            if self.tolva[0] - 0.05 < x < self.tolva[1] + 0.05 and self.tolva[2] < y < self.tolva[3] + 0.06:
                continue                                             # rechazada: cae a la tolva
            g = math.degrees(math.acos(max(-1.0, min(1.0, float(d.xmat[b][8])))))
            if a.estado == "linea" and x > self.x_c1 + 0.05 and abs(y) < 0.1:
                self.en_c1[i] = max(self.en_c1.get(i, 0.0), g)
            if i not in self.paradas:
                if g > 1.0:
                    continue                                         # todavía no pasó por el volteador
                self.paradas.add(i)
            if g > self.inclina.get(i, (0.0,))[0]:
                self.inclina[i] = (g, t, a.estado)
            if self.esquina is not None and a.estado == "linea" and self.esquina < d.xpos[b][0] < self.x_c1 + 0.1 and abs(d.xpos[b][1]) < 0.05:
                f = a.cuerpo.formato
                self.vaiven[f] = max(self.vaiven.get(f, 0.0), g)


def fila_volteador(mira: MiradaPalet, r) -> tuple:
    """Que ninguna caja llegue a C1 sin girar: esas no cuentan en «ninguna vuelca»."""
    f, volt, mal = coma, r.volteador, [i for i, g in mira.en_c1.items() if g > VUELCA]
    if volt is None:
        return "El volteador pone de canto todas", NO_VA, NO_VA
    return ("El volteador pone de canto todas", f"{volt.volteadas} cajas, {volt.fallas} fallas; vaivén " + ", ".join(f"{k} {f(v, 1)}°" for k, v in sorted(mira.vaiven.items())),
            not volt.fallas and not mal and volt.volteadas >= len(mira.en_c1) > 0)


def filas_paletizador(u, mira: MiradaPalet, r, caen: frozenset[int] = frozenset()) -> list[tuple]:
    """El criterio del paletizador, el palet y las cajas sobre una corrida: qué se pide, lo medido y si cumple.
    `caen`: las que el SCARA apoya sobre bandejas con huecos, donde es esperable que se inclinen."""
    f, rob = coma, r.final.robots[1]
    dejadas = [c for c in mira.cajas.values() if c["suelta"]]
    medidas = [c for c in dejadas if c["error"] is not None]
    lejos = max((c["error"] for c in medidas), default=math.nan)
    torcida = max((c["giro"] for c in medidas), default=math.nan)
    por_palet = len(mira.lugares)

    lim = EJES_PALETIZADOR
    e = ejes_medidos(rob, u.paso) if len(rob.pasos) > 2 else None
    pasa = e is None or bool((e["v"] > np.array(lim.v) * 1.001).any() or (e["a"] > np.array(lim.a) * 1.001).any())
    grados = lambda x: " / ".join(f(math.degrees(v), 0) for v in x)
    luces = {q: f"{f(x[0] * 1000, 1)} mm ({x[1]} y {x[2]}, {f(x[3])} s)" for q, x in mira.luz.items()}

    volcadas = {i: x for i, x in mira.inclina.items() if x[0] > VUELCA and i not in caen}
    peor = max((x for i, x in mira.inclina.items() if i not in caen), default=(0.0, 0.0, ""))
    completos = len(dejadas) // por_palet
    return [
        ("Completa un palet y lo cambia", f"{len(dejadas)} cajas de envío, {por_palet} por palet, {len(r.final.palets)} palets cambiados",
         len(r.final.palets) >= 1 if completos else None),
        ("El paletizador no choca con nada", ", ".join(f"{a}–{b}: {n} pasos desde {f(t, 3)} s" for (a, b), (n, t) in mira.choques.items()) or "0 contactos",
         not mira.choques if dejadas else None),
        ("Pasa a 10 mm o más de lo demás", luces["paletizador"], mira.luz["paletizador"][0] >= LUZ_MIN if mira.mide["paletizador"] else None),
        ("La caja que lleva, también", luces["carga"], mira.luz["carga"][0] >= LUZ_MIN if mira.mide["carga"] else None),
        ("Ningún eje pasa sus límites", "no se movió" if e is None else
         f"velocidad {grados(e['v'])} °/s; aceleración {' / '.join(f(x, 1) for x in e['a'])} rad/s²; recorrido {grados(e['recorrido'])}°",
         not pasa and lim.fuera_de_recorrido(rob.q) is None if e is not None else None),
        ("Cada caja en su lugar del palet (< 5 mm, < 1°)", f"{f(lejos * 1000)} mm, {f(torcida)}° en {len(medidas)} de {len(dejadas)}; "
         f"al salir el palet se corren {f(mira.viaje * 1000)} mm", lejos < LUGAR_MAX and torcida < GIRO_MAX if medidas else None),
        ("Ninguna caja vuelca", f"{len(volcadas)} volcadas de {len(mira.inclina.keys() - caen)}; la que más se inclina, {f(peor[0], 1)}° ({f(peor[1])} s, {peor[2]})",
         not volcadas),
        ("Ninguna bandeja ni caja de envío se inclina (< 1°)", f"{f(mira.soportes[0])}° ({mira.soportes[2]}, {f(mira.soportes[1])} s)", mira.soportes[0] < SOPORTE_MAX),
    ]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--duracion", type=float)
    ap.add_argument("--con-kits", action="store_true", help="arranca con kits en C2, para llegar antes al paletizador en las cortas")
    args = ap.parse_args()
    u = cargar(args.universo)
    corta = args.duracion is not None or args.con_kits
    if args.duracion is not None:
        u = dataclasses.replace(u, duracion=args.duracion)
    if args.con_kits:
        u = dataclasses.replace(u, encajonado=dataclasses.replace(u.encajonado, kits_iniciales=True))
    disp = disposicion.cargar(u.disposicion)
    mira = MiradaPalet(u, disp)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=mira)
    reloj = time.perf_counter() - t0
    guion = armar_linea(r)
    datos = guion.a_bytes()
    sha = hashlib.sha256(datos).hexdigest()
    ref = RAIZ / "salidas" / "guiones" / f"{u.nombre}.guion"
    igual = NO_VA if corta else None if not ref.exists() else hashlib.sha256(ref.read_bytes()).hexdigest() == sha
    f, cont = coma, r.contadores

    volcadas = {i: x for i, x in mira.inclina.items() if x[0] > VUELCA}
    mal = [i for i, g in mira.en_c1.items() if g > VUELCA]            # en C1, volcadas o sin girar
    fallas = [(x.nombre, t, m) for x in r.estaciones for t, est, m in x.cambios if est == FALLA]
    anom = {k: cont[k] for k in ANOMALIAS if cont.get(k)}
    enc = guion.encabezado
    kits = {c["orientacion"]: c["kits"] for c in enc["acomodo"]["candidatos"]}
    elegida, espera = enc["acomodo"]["elegida"], ORIENTACION.get(u.nombre)
    mb = len(datos) / 1e6 / (u.duracion / 60)
    filas = [
        ("El optimizador elige la orientación que mete más kits", f"{elegida}: " + ", ".join(f"{o} {n}" for o, n in kits.items()),
         NO_VA if espera is None else elegida == espera and kits[elegida] == max(kits[o] for o in VOLTEABLES)),
        ("La línea lo respeta", f"{u.encajonado.kits_por_caja} kits por caja de envío; {len(mira.en_c1) - len(mal)} de {len(mira.en_c1)} cajas llegan bien puestas a C1",
         u.encajonado.kits_por_caja == kits[elegida] and not mal if mira.en_c1 else None),
        *filas_paletizador(u, mira, r),
        fila_volteador(mira, r),
        ("Ninguna falla ni anomalía", f"{fallas or 'sin fallas'}, {anom or 'sin anomalías'}", not fallas and not anom),
        ("Guion < 0,5 MB por minuto", f"{f(mb, 3)} MB", mb < 0.5),
        ("Guion idéntico al repetir", sha[:16], igual),
    ]
    print(f"{u.nombre}, {f(u.duracion, 0)} s, {reloj:.0f} s de reloj\n\n| Criterio | Medido | ¿Cumple? |\n| --- | --- | --- |")
    for a, b, ok in filas:
        print(f"| {a} | {b} | {ok if ok == NO_VA else '**sin medir**' if ok is None else 'sí' if ok else '**no**'} |")
    print(f"\n{len(r.kits)} kits ({f(len(r.kits) / (u.duracion / 60), 1)} por minuto), {len(r.final.cierres)} cajas de envío cerradas.")
    if volcadas:
        print("Volcadas:", {i: (round(g, 1), round(t, 2), est) for i, (g, t, est) in list(volcadas.items())[:8]})
    sal = RAIZ / "salidas" / "criterio" / f"{u.nombre}-f5{'-corta' if corta else ''}.json"
    sal.write_text(json.dumps({"criterio": filas, "fallas": fallas, "contadores": cont}, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return 0 if all(ok for _, _, ok in filas) else 1         # lo que no se midió no está cumplido


if __name__ == "__main__":
    sys.exit(main())
