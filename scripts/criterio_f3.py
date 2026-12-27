"""Criterio de cierre de F3 sobre la simulación: estados, C2 por señales y parada de emergencia.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/criterio_f3.py universos/linea-emergencia.json [--duracion 40] [--parada 23.4]

Corre el universo mirando cada paso y compara con el guion de salidas/guiones/. `--duracion` y
`--parada` (instante; el reinicio, 4 s después) sirven para comprobaciones cortas. Lo que muestra
la HMI, los fps y la referencia de movimientos van aparte.
"""

from __future__ import annotations

import argparse
import bisect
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

from criterio_f1 import clasificacion  # noqa: E402
from linea.escena import disposicion  # noqa: E402
from linea.escena.abastecimiento import PLANCHA  # noqa: E402
from linea.escena.linea import ID_PACKS, correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.plc.emergencia import RAMPA, Parada  # noqa: E402
from linea.plc.estaciones import FALLA, PARADA, REFRESCO, TRABAJANDO  # noqa: E402

ASIENTO = 1.0                # s después de frenar en que las cajas tienen que estar quietas
QUIETA = 1e-3                # m/s
QUIETA_MM = 0.01             # mm: con cajas colgando, la soldadura cede unos micrones
ANOMALIAS = ("perdidas", "disparos_perdidos", "plc_sin_confirmar", "plc_sin_formato", "plc_ventana_invadida",
             "rastreo_sin_pista", "rastreo_otro_formato", "delta_tomas_fallidas", "zonas_cuenta_negativa",
             "zonas_salida_por_el_final", "zonas_entrada_con_zona_ocupada", "zonas_en_camino_corregido", "compuerta_dobles",
             "final_tomas_fallidas", "final_sin_apoyo", "final_paletizador_fallidas", "final_formadora_fallidas", "final_cajas_incompletas",
             "final_bandejas_con_resto", "rechazadas_retiradas", "aceptadas_en_tolva")
DE_LOS_PUESTOS = {f"{n}_{x}": e for n, e in (*((f"puesto_{k}", "puestos") for k in range(1, 5)), ("torre", "torre"), ("apilador", "apilador"))
                  for x in ("riel_0", "riel_1", "horquilla", "empujador")}       # cuerpo -> estación; la torre no tiene empujador
MAQUINAS = (*DE_LOS_PUESTOS, "delta_plataforma", "scara_herramienta", *(f"scara_ventosa_{k}" for k in range(3)), "paletizador_herramienta", "empujador", "empujador_desvio",
            "empujador_reingreso", "empujador_agrupador", "tope_grupo", "empujador_pack", "compuerta", "elevador_baja", "elevador_sube", "carro", "volteador", *(f"palet_{k}" for k in range(8)))
BRAZO_L = 0.05                # m: la L del volteador gira sin moverse de su eje; su giro cuenta a esta distancia


class Quietud:
    """Con la línea parada: cuánto se mueve cada máquina y a qué velocidad van las cajas."""

    def __init__(self, paradas):
        self.paradas = paradas
        self.maquinas_mm = 0.0
        self.cual = ""
        self.cajas = 0.0             # m/s, después del asiento
        self.en_tolva = 0.0          # m/s, las rechazadas que se acomodan unas sobre otras: ya no están en la línea
        self.corrida_mm = 0.0        # lo que se corre una caja mientras se asienta
        self._cuerpos = None
        self._pos = {}

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        p = next((p for p in self.paradas if p.t + RAMPA < t <= p.marcha), None)
        if p is None:
            self._pos = {}
            return
        if self._cuerpos is None:
            ids = {n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, n) for n in MAQUINAS}
            self._cuerpos = {n: b for n, b in ids.items() if b >= 0}
        for n, b in self._cuerpos.items():
            x = d.xpos[b].copy() if n != "volteador" else d.xmat[b][[0, 2, 6, 8]] * BRAZO_L
            e = 1000 * float(np.linalg.norm(x - self._pos.setdefault(n, x)))
            if e > self.maquinas_mm:
                self.maquinas_mm, self.cual = e, n
        for a in (*activas, *soportes):
            x, asentada = d.xpos[a.cuerpo.body].copy(), t > p.t + RAMPA + ASIENTO
            v = float(np.linalg.norm(d.qvel[a.cuerpo.dof:a.cuerpo.dof + 3])) if asentada else 0.0
            if a.estado == "caida":
                self.en_tolva = max(self.en_tolva, v)
                continue
            self.corrida_mm = max(self.corrida_mm, 1000 * float(np.linalg.norm(x - self._pos.setdefault(a.cuerpo.body, x))))
            self.cajas = max(self.cajas, v)


def estado_en(cambios, t: float) -> str:
    return cambios[max(bisect.bisect_right([c[0] for c in cambios], t + 1e-9) - 1, 0)][1]


class Movimiento:
    """Qué estaciones tienen algo en movimiento, mirando los cuerpos de la simulación y no el PLC.
    Cada `CADA` pasos compara la posición de cada máquina, caja, bandeja y plancha con la anterior.

    Las cajas cuentan para la entrada entre la compuerta y C1, y para C1 desde que terminan de pasar
    por s3. En modo pack, entre las dos hay tres cintas más, cada una con su estación; lo que está
    entre dos lo puede mover cualquiera. En el aire, dentro de otra caja o cayendo no son de ninguna."""

    CADA = 10
    MAQUINA, CAJA = 1e-3, 5e-3           # m/s desde los que algo se mueve (una caja apoyada vibra)
    ASENTARSE = 1e-3                     # m que puede correrse una caja al asentarse, con la máquina ya quieta
    DE = {"empujador": "entrada", "compuerta": "entrada", "empujador_desvio": "c1", "empujador_reingreso": "c1", "volteador": "volteador",
          "empujador_agrupador": "agrupadora", "tope_grupo": "agrupadora", "empujador_pack": "revision",
          "delta_plataforma": "delta", "elevador_baja": "c2", "elevador_sube": "c2", "scara_herramienta": "scara", **{f"scara_ventosa_{k}": "scara" for k in range(3)},
          "carro": "formadora", "paletizador_herramienta": "paletizador", **DE_LOS_PUESTOS}

    def __init__(self, u):
        self.u, self.disp = u, disposicion.cargar(u.disposicion)
        self.k = 0
        self.previas: dict[int, np.ndarray] = {}
        self.maquinas = None
        # estación -> [fin del intervalo, cuánto se movió (m; infinito si fue una máquina)]
        self.tramos: dict[str, list[tuple[float, float]]] = {}
        self.asentadas = 0.0                             # m, lo más que se corrió algo al asentarse
        s0, s3 = (self.disp.sensores[n].pos[0] if n in self.disp.sensores else math.nan for n in ("s0", "s3"))
        self.s0, self.s3 = (0.0 if math.isnan(s0) else s0), (math.inf if math.isnan(s3) else s3)
        # sin zonas de acumulación, C1 no es una estación
        self.c1 = self.disp.recta("c1") if self.disp.acumuladoras else None
        ag = self.disp.agrupadora
        self.packs = [] if ag is None else [(n, self.disp.cintas[c]) for n, c in (
            ("agrupadora", ag.carril), ("agrupadora", ag.grupo), ("tunel", ag.tunel), ("revision", ag.revision))]

    def _de_caja(self, a, p, R) -> str | tuple[str, ...] | None:
        if a.estado != "linea" or abs(p[2] - self.disp.z_cinta) > 0.05:
            return None
        if self.packs:
            medio = (self.u.formatos if a.pieza.caja.id >= ID_PACKS else self.u.formatos_entrada)[a.cuerpo.formato].medias[0]
            sobre = [n for n, c in self.packs if -medio < c.avance(p) < c.largo + medio and abs(float((p[:2] - c.desde) @ (-c.direccion[1], c.direccion[0]))) < c.ancho / 2]
            if sobre:
                antes = [] if p[0] - medio > self.packs[0][1].desde[0] else ["entrada"]
                return (*antes, *sobre, *(["c1"] if p[0] + medio > self.packs[-1][1].desde[0] + self.packs[-1][1].largo else []))
            if abs(p[1]) > 0.15 and p[0] > self.packs[0][1].desde[0]:
                return "c1" if p[0] > self.s3 else None  # en el retorno, o empujada a la tolva de packs
        vd = self.disp.volteador                         # hasta ahí van acostadas
        medio = (self.u.formatos_entrada if vd is not None and p[0] < vd.esquina[0] else self.u.formatos)[a.cuerpo.formato].medias[0]
        if abs(p[1]) > self.disp.cintas["salida"].ancho / 2:
            return "c1" if self.disp.retorno is not None and p[0] > self.s3 else None
        x, y, _ = self.u.formatos[a.cuerpo.formato].medias
        if p[0] - abs(R[0]) * x - abs(R[1]) * y >= self.s3:     # girada, s3 la ve hasta que pasa la esquina de atrás
            return "c1" if self.c1 is not None else None
        return "entrada" if p[0] + medio >= self.s0 else None

    def _de_soporte(self, a, p) -> str | tuple[str, ...] | None:
        forma, pb = a.pieza.forma, self.disp.bandejas
        if forma == "bandeja" and pb is not None:
            if p[2] < self.disp.cintas["torre"].z + 0.02:
                return "torre"                           # en las cintas de abajo
            # la pila que va del apilador a la torre es alta: también la mueve la cinta de abajo
            suya = "apilador" if p[0] < pb.apilador + 0.1 else "torre" if p[0] < pb.torre + 0.1 else "puestos"
            # al cruzar entre C2 y su estación la mueve el empujador, y C2 la recibe o la entrega
            return suya if abs(p[1] - pb.y) < 0.005 else "c2" if abs(p[1] - self.disp.cintas["c2"].desde[1]) < 0.005 else (suya, "c2")
        if forma == "bandeja":
            return "c2"
        if forma == PLANCHA:
            return "formadora"
        c3 = self.disp.cintas["c3"]
        en_c3 = 0 <= c3.avance(p) <= c3.largo and abs(p[1] - c3.desde[1]) < c3.ancho / 2 and p[2] < self.disp.z_cinta + 0.06
        if a.estado != "linea":
            return None
        if en_c3:
            return "c3"
        # C4: su primera zona es de la cerradora, que recibe la caja en el avance de C3
        for k, n in enumerate(self.disp.acumuladoras["c4"].zonas):
            z = self.disp.cintas[n]
            if 0 <= z.avance(p) <= z.largo and abs(p[1] - z.desde[1]) < z.ancho / 2 and p[2] < self.disp.z_cinta + 0.06:
                return "c4" if k else ("cerradora", "c3")
        return None

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        self.k += 1
        if self.k % self.CADA:
            return
        if self.maquinas is None:
            nombre = lambda b: mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or ""
            self.maquinas = {b: self.DE.get(nombre(b), "palets" if nombre(b).startswith("palet_") else None) for b in range(m.nbody)}
            self.maquinas = {b: e for b, e in self.maquinas.items() if e}
        dt = self.CADA * self.u.paso
        ahora, mueve = {}, {}

        def mirar(clave, x, estacion, v):
            ahora[clave] = x
            antes = self.previas.get(clave)
            if estacion is not None and antes is not None and (dx := float(np.abs(x - antes).max())) > v * dt:
                mueve[estacion] = max(mueve.get(estacion, 0.0), math.inf if v == self.MAQUINA else dx)
        for b, e in self.maquinas.items():
            # la L del volteador gira sin moverse de su eje
            mirar(b, (d.xquat if e == "volteador" else d.xpos)[b].copy(), e, self.MAQUINA)
        for a in activas:
            p = d.xpos[a.cuerpo.body]
            mirar((a.cuerpo.body, a.pieza.caja.id), p[:2].copy(), self._de_caja(a, p, d.xmat[a.cuerpo.body]), self.CAJA)
        for a in soportes:
            p = d.xpos[a.cuerpo.body]
            mirar((a.cuerpo.body, a.pieza.caja.id), p[:2].copy(), self._de_soporte(a, p), self.CAJA)
        self.previas = ahora
        for e, dx in mueve.items():
            self.tramos.setdefault(e, []).append((t, dx))

    @staticmethod
    def _estados(cambios, ini, desde: float, hasta: float) -> list[str]:
        a, b = (max(bisect.bisect_right(ini, x) - 1, 0) for x in (desde, hasta))
        return [c[1] for c in cambios[a:b + 1]]

    def sin_trabajar(self, r) -> dict[str, list[float]]:
        """Por estación, cuándo se movió algo suyo sin que estuviera "trabajando" en ningún momento
        de los 10 ms que se miran (más lo que tarda en refrescarse el tablero). No cuenta el frenado
        de una parada, ni lo que una caja se corre al asentarse (menos de `ASENTARSE` en total)."""
        por, dt = {e.nombre: e.cambios for e in r.estaciones}, self.CADA * self.u.paso
        out = {}
        for n, ts in self.tramos.items():
            cuales = [x for x in (n if isinstance(n, tuple) else (n,)) if x in por]
            if not cuales:
                continue
            inis = {x: [c[0] for c in por[x]] for x in cuales}
            mal, corrida, previo = [], 0.0, -math.inf
            for t, dx in ts:
                if any(estado == TRABAJANDO for x in cuales for estado in self._estados(por[x], inis[x], t - dt - REFRESCO, t + REFRESCO)):
                    continue
                if any(p.t <= t <= p.t + RAMPA + ASIENTO for p in self.u.paradas):
                    continue
                corrida, previo = (corrida + dx if t - previo < 5 * dt else dx), t
                if corrida >= self.ASENTARSE:
                    mal.append(t)
                else:
                    self.asentadas = max(self.asentadas, corrida)
            if mal:
                out["/".join(cuales)] = mal
        # lo que no se ve moverse: la cerradora durante cada cierre
        if r.final is not None:
            for t, *_ in r.final.cierres:
                t0 = r.reloj.real(max(r.reloj.de(t) - self.u.encajonado.t_cierre, 0.0))
                if any(estado_en(por["cerradora"], x) not in (TRABAJANDO, PARADA) for x in (t0 + 0.01, (t0 + t) / 2, t - 0.01)):
                    out.setdefault("cerradora", []).append(t)
        return out


def filas_parada(u, q: Quietud, r) -> list[tuple]:
    """El criterio de las paradas de emergencia sobre una corrida: qué se pide, lo medido y si cumple."""
    f = lambda x, nd=2: f"{x:.{nd}f}".replace(".", ",")
    despues = [k for k in r.kits if k["t"] > u.paradas[-1].marcha]
    eventos = [(ev["t"], ev["tipo"]) for ev in r.eventos_delta] + [(t, tipo) for rob in r.final.robots for t, tipo, _ in rob.eventos]
    # en el frenado la máquina sigue su trayectoria: si justo estaba por apoyar una caja, la apoya en su lugar
    sueltas = [t for t, tipo in eventos if tipo == "suelta" and any(x.t + RAMPA < t < x.marcha for x in u.paradas)]
    al_frenar = [t for t, tipo in eventos if tipo == "suelta" and any(x.t < t <= x.t + RAMPA for x in u.paradas)]
    por_robot = {"delta": [(ev["t"], ev["tipo"]) for ev in r.eventos_delta], **{rob.nombre: [(t, tipo) for t, tipo, _ in rob.eventos] for rob in r.final.robots}}
    cargados = max((sorted(n for n, evs in por_robot.items() if [tipo for t, tipo in evs if t <= p.t][-1:] == ["toma"]) for p in u.paradas), key=len)
    cortadas = {ev["id"] for ev in r.eventos if ev["tipo"] == "pesaje" and ev.get("interrumpida")}
    fuera = [x.caja.id for x in r.piezas if x.caja.id in cortadas and x.destino != "rechazo"]
    return [
        ("Parada: las máquinas, quietas a los 0,5 s", f"{f(q.maquinas_mm, 4)} mm {q.cual}", q.maquinas_mm < QUIETA_MM),
        ("Parada: las cajas, quietas 1 s después (< 1 mm/s)", f"{f(q.cajas * 1000, 3)} mm/s; se corren {f(q.corrida_mm)} mm al asentarse; en la tolva, {f(q.en_tolva * 1000, 3)} mm/s", q.cajas < QUIETA),
        ("Parada: las ventosas no sueltan nada", f"{len(sueltas)}; {len(al_frenar)} apoyadas al frenar; en la que más, cargados: {', '.join(cargados) or 'ninguno'}", not sueltas and len(cargados) >= 2),
        ("Parada: la caja que se pesaba va a la tolva", f"{len(cortadas)} interrumpidas, {len(fuera)} fuera de la tolva", not fuera if cortadas else None),
        ("Después del reinicio salen kits completos", f"{len(despues)} kits", len(despues) > 0),
    ]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--duracion", type=float)
    ap.add_argument("--parada", type=float)
    args = ap.parse_args()
    u = cargar(args.universo)
    corta = args.duracion is not None or args.parada is not None
    if args.duracion is not None:
        u = dataclasses.replace(u, duracion=args.duracion)
    if args.parada is not None:
        u = dataclasses.replace(u, paradas=(Parada(args.parada, args.parada + 2, args.parada + 3, args.parada + 4),))
    q, mov = Quietud(u.paradas), Movimiento(u)

    def mirar(*x):
        q(*x)
        mov(*x)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=mirar)
    reloj = time.perf_counter() - t0
    datos = armar_linea(r).a_bytes()
    sha = hashlib.sha256(datos).hexdigest()
    ref = RAIZ / "salidas" / "guiones" / f"{u.nombre}.guion"
    igual = None if corta or not ref.exists() else hashlib.sha256(ref.read_bytes()).hexdigest() == sha

    def f(x, nd=2):
        return f"{x:.{nd}f}".replace(".", ",")

    inicios = [r.reloj.real(t) for t in r.inicios_indexado.get("c2", [])]
    sin_kit = [t for t in inicios if not any(abs(k["t"] - t) < 2 * u.paso and sorted(c["formato"] for c in k["cajas"]) == sorted(u.formatos)
                                             for k in r.kits)]
    fallas = [(e.nombre, t, m) for e in r.estaciones for t, est, m in e.cambios if est == FALLA]
    mal = mov.sin_trabajar(r)
    con_mov = {x for n in mov.tramos for x in (n if isinstance(n, tuple) else (n,))}
    quietas = [e.nombre for e in r.estaciones if e.nombre not in con_mov]
    anom = {k: r.contadores[k] for k in ANOMALIAS if r.contadores.get(k)}
    # en modo pack se pesan las cajas sueltas
    mal_clas = clasificacion(dataclasses.replace(u, formatos=u.formatos_entrada) if u.pack is not None else u, r)["mal_clasificadas"]
    en_kit = [c for k in r.kits for c in k["cajas"]]
    err = max((math.hypot(*c["error"]) for c in en_kit), default=math.nan) * 1000
    giro = max((abs(math.degrees(c["giro"])) for c in en_kit), default=math.nan)
    mb = len(datos) / 1e6 / (u.duracion / 60)
    filas = [
        ("C2 avanza solo con el kit completo", f"{len(inicios)} avances, {len(sin_kit)} sin kit", bool(inicios) and not sin_kit),
        ("Nada se mueve sin estar trabajando", ", ".join(f"{n}: {len(v)} (desde {f(v[0], 3)} s)" for n, v in mal.items()) or f"ninguna de {len(con_mov)} estaciones con movimiento; las cajas se asientan {f(mov.asentadas * 1000)} mm", not mal),
        ("Ninguna falla ni anomalía", f"{fallas or 'sin fallas'}, {anom or 'sin anomalías'}", not fallas and not anom),
        ("Ninguna caja mal clasificada", str(len(mal_clas)), not mal_clas),
        ("Kits en su lugar (< 2 mm, < 1°)", f"{len(r.kits)} kits, {f(err)} mm, {f(giro)}°", err < 2 and giro < 1),
        ("Guion < 0,5 MB por minuto", f"{f(mb, 3)} MB", mb < 0.5),
        ("Guion idéntico al repetir", sha[:16], igual),
    ]
    if u.paradas:
        filas += filas_parada(u, q, r)
    print(f"{u.nombre}, {f(u.duracion, 0)} s, {reloj:.0f} s de reloj\n\n| Criterio | Medido | ¿Cumple? |\n| --- | --- | --- |")
    for a, b, ok in filas:
        print(f"| {a} | {b} | {'sin medir' if ok is None else 'sí' if ok else '**no**'} |")
    print("\nPesajes interrumpidos:", r.contadores["plc_pesaje_interrumpido"], "· estaciones sin movimiento:", ", ".join(quietas) or "ninguna")
    for e in r.estaciones:
        tot = {}
        for (t, est, _), sig in zip(e.cambios, [c[0] for c in e.cambios[1:]] + [u.duracion]):
            tot[est] = tot.get(est, 0) + sig - t
        print(f"  {e.titulo}: {len(e.cambios)} cambios;", ", ".join(f"{k} {100 * v / u.duracion:.0f} %" for k, v in tot.items()))
    sal = RAIZ / "salidas" / "criterio" / f"{u.nombre}-f3{'-corta' if corta else ''}.json"
    sal.write_text(json.dumps({"criterio": filas, "fallas": fallas, "sin_trabajar": mal, "contadores": r.contadores},
                              indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return 0 if all(ok or ok is None for _, _, ok in filas) else 1


if __name__ == "__main__":
    sys.exit(main())
