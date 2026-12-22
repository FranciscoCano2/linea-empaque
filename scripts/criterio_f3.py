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
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.plc.emergencia import RAMPA, Parada  # noqa: E402
from linea.plc.estaciones import FALLA, PARADA, TRABAJANDO  # noqa: E402

ASIENTO = 1.0                # s después de frenar en que las cajas tienen que estar quietas
QUIETA = 1e-3                # m/s
QUIETA_MM = 0.01             # mm: con cajas colgando, la soldadura cede unos micrones
ANOMALIAS = ("perdidas", "disparos_perdidos", "plc_sin_confirmar", "plc_sin_formato", "plc_ventana_invadida",
             "rastreo_sin_pista", "rastreo_otro_formato", "delta_tomas_fallidas", "zonas_cuenta_negativa",
             "zonas_salida_por_el_final", "zonas_entrada_con_zona_ocupada", "zonas_en_camino_corregido", "compuerta_dobles",
             "final_tomas_fallidas", "final_paletizador_fallidas", "final_formadora_fallidas", "final_cajas_incompletas",
             "final_bandejas_con_resto", "rechazadas_retiradas", "aceptadas_en_tolva")
MAQUINAS = ("delta_plataforma", "scara_herramienta", "paletizador_herramienta", "empujador", "empujador_desvio",
            "empujador_reingreso", "compuerta", "elevador_baja", "elevador_sube", "carro", "palet_0", "palet_1")


class Quietud:
    """Con la línea parada: cuánto se mueve cada máquina y a qué velocidad van las cajas."""

    def __init__(self, paradas):
        self.paradas = paradas
        self.maquinas_mm = 0.0
        self.cual = ""
        self.cajas = 0.0             # m/s, después del asiento
        self.corrida_mm = 0.0        # lo que se corre una caja mientras se asienta
        self._cuerpos = None
        self._pos = {}

    def __call__(self, t, m, d, activas) -> None:
        p = next((p for p in self.paradas if p.t + RAMPA < t <= p.marcha), None)
        if p is None:
            self._pos = {}
            return
        if self._cuerpos is None:
            ids = {n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, n) for n in MAQUINAS}
            self._cuerpos = {n: b for n, b in ids.items() if b >= 0}
        for n, b in self._cuerpos.items():
            x = d.xpos[b].copy()
            e = 1000 * float(np.linalg.norm(x - self._pos.setdefault(n, x)))
            if e > self.maquinas_mm:
                self.maquinas_mm, self.cual = e, n
        for a in activas:
            x = d.xpos[a.cuerpo.body].copy()
            self.corrida_mm = max(self.corrida_mm, 1000 * float(np.linalg.norm(x - self._pos.setdefault(a.pieza.caja.id, x))))
            if t > p.t + RAMPA + ASIENTO:
                self.cajas = max(self.cajas, float(np.linalg.norm(d.qvel[a.cuerpo.dof:a.cuerpo.dof + 3])))


def estado_en(cambios, t: float) -> str:
    return cambios[max(bisect.bisect_right([c[0] for c in cambios], t + 1e-9) - 1, 0)][1]


def movimientos_sin_trabajar(u, r) -> dict[str, list[float]]:
    """Por estación, los instantes en que algo suyo se movió sin estar "trabajando". No cuentan el
    frenado de una parada ni las cintas de marcha continua."""
    por = {e.nombre: e.cambios for e in r.estaciones}
    pasos = {}
    if r.delta_pasos is not None and len(r.delta_pasos):
        pasos["delta"] = (r.delta_pasos, r.delta_q)
    for rob in (r.final.robots if r.final is not None else ()):
        pasos[rob.nombre] = (rob.pasos, rob.q)
    # lo que cambió en el paso k se movió entre k - 1 y k: se mira el estado a mitad de camino
    mueve = {n: (k[1:][np.abs(np.diff(q, axis=0)).max(axis=1) > 1e-9] - 0.5) * u.paso for n, (k, q) in pasos.items()}
    # las indexadas y los mecanismos, por sus perfiles: cada 5 ms de tiempo de máquina
    from linea.escena.indexada import PerfilIndexado
    for c in ("c2", "c3"):
        dur = PerfilIndexado(u.cintas[c].indexado).duracion
        mueve[c] = np.array([r.reloj.real(t0 + x) for t0 in r.inicios_indexado.get(c, []) for x in np.arange(0.005, dur - 0.005, 0.005)
                             if t0 + x < r.reloj.de(u.duracion)])
    if r.final is not None:
        est_de = {"elevador_baja": "c2", "carro": "formadora"}
        for n, _, _, t_mov, _, movs in r.final.mecanismos:
            if n in est_de:
                ts = [r.reloj.real(t0 + x) for t0, _ in movs for x in np.arange(0.005, t_mov - 0.005, 0.005)
                      if t0 + x < r.reloj.de(u.duracion)]
                mueve[est_de[n]] = np.concatenate([mueve.get(est_de[n], np.zeros(0)), ts])
    out = {}
    for n, ts in mueve.items():
        mal = [float(t) for t in ts if (e := estado_en(por[n], t)) != TRABAJANDO
               and not (e == PARADA and any(p.t <= t <= p.t + RAMPA + 1e-9 for p in u.paradas))]
        if mal:
            out[n] = mal
    return out


def main() -> None:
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
    q = Quietud(u.paradas)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=q if u.paradas else None)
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
    mal = movimientos_sin_trabajar(u, r)
    anom = {k: r.contadores[k] for k in ANOMALIAS if r.contadores.get(k)}
    mal_clas = clasificacion(u, r)["mal_clasificadas"]
    en_kit = [c for k in r.kits for c in k["cajas"]]
    err = max((math.hypot(*c["error"]) for c in en_kit), default=math.nan) * 1000
    giro = max((abs(math.degrees(c["giro"])) for c in en_kit), default=math.nan)
    mb = len(datos) / 1e6 / (u.duracion / 60)
    filas = [
        ("C2 avanza solo con el kit completo", f"{len(inicios)} avances, {len(sin_kit)} sin kit", bool(inicios) and not sin_kit),
        ("Nada se mueve sin estar trabajando", ", ".join(f"{n}: {len(v)} (desde {f(v[0], 3)} s)" for n, v in mal.items()) or "ninguno", not mal),
        ("Ninguna falla ni anomalía", f"{fallas or 'sin fallas'}, {anom or 'sin anomalías'}", not fallas and not anom),
        ("Ninguna caja mal clasificada", str(len(mal_clas)), not mal_clas),
        ("Kits en su lugar (< 2 mm, < 1°)", f"{len(r.kits)} kits, {f(err)} mm, {f(giro)}°", err < 2 and giro < 1),
        ("Guion < 0,5 MB por minuto", f"{f(mb, 3)} MB", mb < 0.5),
        ("Guion idéntico al repetir", sha[:16], igual),
    ]
    if u.paradas:
        p = u.paradas[-1]
        despues = [k for k in r.kits if k["t"] > p.marcha]
        sueltas = [ev for ev in r.eventos_delta if ev["tipo"] == "suelta" and any(x.t + RAMPA < ev["t"] < x.marcha for x in u.paradas)]
        filas += [
            ("Parada: las máquinas, quietas a los 0,5 s", f"{f(q.maquinas_mm, 4)} mm {q.cual}", q.maquinas_mm < QUIETA_MM),
            ("Parada: las cajas, quietas 1 s después (< 1 mm/s)", f"{f(q.cajas * 1000, 3)} mm/s; se corren {f(q.corrida_mm)} mm al asentarse", q.cajas < QUIETA),
            ("Parada: la ventosa no suelta nada", str(len(sueltas)), not sueltas),
            ("Después del reinicio salen kits completos", f"{len(despues)} kits", len(despues) > 0),
        ]
    print(f"{u.nombre}, {f(u.duracion, 0)} s, {reloj:.0f} s de reloj\n\n| Criterio | Medido | ¿Cumple? |\n| --- | --- | --- |")
    for a, b, ok in filas:
        print(f"| {a} | {b} | {'sin medir' if ok is None else 'sí' if ok else '**no**'} |")
    print("\nPesajes interrumpidos:", r.contadores["plc_pesaje_interrumpido"])
    for e in r.estaciones:
        tot = {}
        for (t, est, _), sig in zip(e.cambios, [c[0] for c in e.cambios[1:]] + [u.duracion]):
            tot[est] = tot.get(est, 0) + sig - t
        print(f"  {e.titulo}: {len(e.cambios)} cambios;", ", ".join(f"{k} {100 * v / u.duracion:.0f} %" for k, v in tot.items()))
    sal = RAIZ / "salidas" / "criterio" / f"{u.nombre}-f3{'-corta' if corta else ''}.json"
    sal.write_text(json.dumps({"criterio": filas, "fallas": fallas, "sin_trabajar": mal, "contadores": r.contadores},
                              indent=1, ensure_ascii=False, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
