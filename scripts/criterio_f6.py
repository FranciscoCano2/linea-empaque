"""Criterio de cierre de F6 sobre la simulación: el modo pack, de la agrupadora al cambio de palet.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/criterio_f6.py universos/linea-pack.json [--duracion 35]

Corre el universo mirando cada paso y compara con el guion de salidas/guiones/. `--duracion` sirve
para comprobaciones cortas. Suma lo que piden F3 (que nada se mueva sin estar trabajando), F4 (el SCARA),
F5 (el paletizador) y C4. La referencia de los universos anteriores, el tiempo de precálculo y los fps van aparte.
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

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "scripts"))

from criterio_f1 import clasificacion  # noqa: E402
from criterio_f3 import ANOMALIAS, Movimiento  # noqa: E402
from criterio_f4 import LUZ_MIN, NO_VA, Mirada, filas_c4, filas_scara  # noqa: E402
from criterio_f5 import GIRO_MAX, LUGAR_MAX, SOPORTE_MAX, VUELCA, MiradaPalet  # noqa: E402
from linea.escena import disposicion  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.optimizador.acomodo import VOLTEABLES  # noqa: E402
from linea.plc.estaciones import FALLA  # noqa: E402

PACK_MAX, PACK_GIRO_MAX = 2e-3, 1.0  # m y grados: cada caja respecto de su lugar en el pack
FALLAS_PACK = ("agrupadora_fallas", "tunel_fallas", "revision_fallas", "pesajes_sin_id")
EN_REVISION = 6.0                    # s desde que se sella hasta que un pack rechazado está en su tolva: se decide a los 0,6 s y se empuja 1 s después
PAUSA_PACKS, PAUSA_KITS = 30.0, 60.0 # s sin que salga ninguno, desde los que la línea se da por trabada


class MiradaPacks(MiradaPalet):
    """Lo de F5, y qué packs cayeron en su tolva: por dónde están los cuerpos, no por lo que dice el PLC."""

    def __init__(self, u, disp):
        super().__init__(u, disp)
        self.tolva_packs = disp.tolva_packs[:4]
        self.caidos: dict[int, set[int]] = {}        # por número de pack: los cuerpos que se vieron ahí

    def _sobre_la_tolva(self, d, a) -> bool:
        x, y = d.xpos[a.cuerpo.body][:2]
        x0, x1, y0, y1 = self.tolva_packs
        return x0 - 0.05 < x < x1 + 0.05 and y0 < y < y1 + 0.06

    def _inclinaciones(self, t, d, activas) -> None:
        ahi = [a for a in activas if self._sobre_la_tolva(d, a)]
        for a in ahi:
            if a.pack >= 0 and a.estado == "caida":
                self.caidos.setdefault(a.pack, set()).add(a.pieza.caja.id)
        super()._inclinaciones(t, d, [a for a in activas if a not in ahi])


def pausa(ts, fin: float) -> float:
    """s, lo más que pasó sin que saliera uno, desde el primero hasta el final de la corrida."""
    return max((b - a for a, b in zip(ts, [*ts[1:], fin])), default=math.nan)


def revisar_packs(r, caidos) -> dict:
    """Compara cada pack con lo que de verdad lleva: cuántas cajas, de qué formato y si el film las sujeta."""
    formato = {p.caja.id: p.caja.formato for p in r.piezas}
    en_kit = {c["id"] for k in r.kits for c in k["cajas"]}
    out = {"sanos": 0, "malos": 0, "en_revision": 0, "malos_sin_rechazar": [], "sanos_rechazados": [], "malos_en_kits": [],
           "mal_armados": [], "error": 0.0, "giro": 0.0}
    for n, p in enumerate(r.packs):
        out["error"] = max([out["error"], *(math.hypot(*c["error"]) for c in p["cajas"])])
        out["giro"] = max([out["giro"], *(abs(math.degrees(c["giro"])) for c in p["cajas"])])
        completo = len(p["cajas"]) == r.universo.pack.cajas and len({c["lugar"] for c in p["cajas"]}) == len(p["cajas"])
        iguales = {formato[c["id"]] for c in p["cajas"]} == {p["formato"]}
        sano = completo and iguales and p["film"]
        if sano != (not p["defecto"]) or not iguales:
            out["mal_armados"].append(p["id"])       # un defecto que no se inyectó, o uno que no salió como se pidió
        # las piezas que tienen que caer: el pack o, si el film no las sujetó, cada una de sus cajas
        piezas = {p["id"]} if p["film"] else {c["id"] for c in p["cajas"]}
        cayo = caidos.get(n, set())
        if n == len(r.packs) - 1 and p["t"] > r.universo.duracion - EN_REVISION and (p["motivo"] is None or p["motivo"] and not piezas <= cayo):
            out["en_revision"] += 1                  # la corrida terminó antes
            continue
        out["sanos" if sano else "malos"] += 1
        if not sano and not piezas <= cayo:
            out["malos_sin_rechazar"].append(p["id"])
        if sano and cayo:
            out["sanos_rechazados"].append(p["id"])
        if not sano and piezas & en_kit:
            out["malos_en_kits"].append(p["id"])
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--duracion", type=float)
    args = ap.parse_args()
    u = cargar(args.universo)
    if u.pack is None:
        ap.error("el universo no es de modo pack")
    corta = args.duracion is not None
    if corta:
        u = dataclasses.replace(u, duracion=args.duracion)
    disp = disposicion.cargar(u.disposicion)
    mira, scara, mov = MiradaPacks(u, disp), Mirada(u), Movimiento(u)

    def mirar(*x):
        for ojo in (mira, scara, mov):
            ojo(*x)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=mirar)
    reloj = time.perf_counter() - t0
    guion = armar_linea(r)
    datos = guion.a_bytes()
    sha = hashlib.sha256(datos).hexdigest()
    ref = RAIZ / "salidas" / "guiones" / f"{u.nombre}.guion"
    igual = NO_VA if corta else None if not ref.exists() else hashlib.sha256(ref.read_bytes()).hexdigest() == sha
    f = lambda x, nd=2: f"{x:.{nd}f}".replace(".", ",")
    cont = r.contadores

    pesos = clasificacion(dataclasses.replace(u, formatos=u.formatos_entrada), r)      # se pesan las cajas sueltas
    pk = revisar_packs(r, mira.caidos)
    dejadas = [c for c in mira.cajas.values() if c["suelta"]]
    medidas = [c for c in dejadas if c["error"] is not None]
    lejos = max((c["error"] for c in medidas), default=math.nan)
    torcida = max((c["giro"] for c in medidas), default=math.nan)
    por_palet = len(mira.lugares)
    volcadas = {i: x for i, x in mira.inclina.items() if x[0] > VUELCA}
    peor = max(mira.inclina.values(), default=(0.0, 0.0, ""))
    mal = [i for i, g in mira.en_c1.items() if g > VUELCA]
    acomodo = guion.encabezado["acomodo"]
    kits = {c["orientacion"]: c["kits"] for c in acomodo["candidatos"]}
    elegida = acomodo["elegida"]
    en_kit = [c for k in r.kits for c in k["cajas"]]
    err = max((math.hypot(*c["error"]) for c in en_kit), default=math.nan) * 1000
    giro = max((abs(math.degrees(c["giro"])) for c in en_kit), default=math.nan)
    fallas = [(x.nombre, t, m) for x in r.estaciones for t, est, m in x.cambios if est == FALLA]
    anom = {k: cont[k] for k in (*ANOMALIAS, *FALLAS_PACK) if cont.get(k)}
    luces = {q: f"{f(x[0] * 1000, 1)} mm ({x[1]} y {x[2]}, {f(x[3])} s)" for q, x in mira.luz.items()}
    mb = len(datos) / 1e6 / (u.duracion / 60)
    quietas = mov.sin_trabajar(r)

    filas = [
        ("Completa un palet y lo cambia", f"{len(dejadas)} cajas de envío, {por_palet} por palet; palets cambiados: {', '.join(f(t, 1) + ' s' for t in r.final.palets) or 'ninguno'}",
         len(r.final.palets) >= 1 if not corta or r.final.palets else None),
        ("No se traba: sigue saliendo producto hasta el final", f"lo más que pasó sin un pack, {f(pausa([p['t'] for p in r.packs], u.duracion), 1)} s; sin un kit, {f(pausa([k['t'] for k in r.kits], u.duracion), 1)} s",
         pausa([p["t"] for p in r.packs], u.duracion) < PAUSA_PACKS and pausa([k["t"] for k in r.kits], u.duracion) < PAUSA_KITS if r.kits else None),
        ("Todas las cajas fuera de peso van a rechazo, y solo ellas", f"{pesos['pesadas']} pesadas, {pesos['fuera_en_tolva']} de {pesos['fuera_de_tolerancia']} fuera de peso en la tolva, "
         f"{pesos['dentro_en_tolva']} buenas rechazadas, {pesos['cerca_del_limite']} en el límite", not pesos["mal_clasificadas"] if pesos["fuera_de_tolerancia"] else None),
        ("Todos los packs defectuosos van a rechazo, y solo ellos", f"{pk['malos'] - len(pk['malos_sin_rechazar'])} de {pk['malos']} defectuosos en su tolva, "
         f"{len(pk['sanos_rechazados'])} de {pk['sanos']} buenos rechazados, {len(pk['malos_en_kits'])} defectuosos en kits, {pk['en_revision']} sin decidir al final",
         not (pk["malos_sin_rechazar"] or pk["sanos_rechazados"] or pk["malos_en_kits"]) if pk["malos"] else None),
        (f"Cada pack, {u.pack.cajas} cajas del mismo formato en su lugar (< 2 mm, < 1°)", f"{len(r.packs)} packs, {len(pk['mal_armados'])} mal armados; {f(pk['error'] * 1000)} mm, {f(pk['giro'])}°",
         not pk["mal_armados"] and pk["error"] < PACK_MAX and pk["giro"] < PACK_GIRO_MAX if r.packs else None),
        ("El optimizador elige la orientación que mete más kits", f"{elegida}: " + ", ".join(f"{o} {n}" for o, n in kits.items()), kits[elegida] == max(kits[o] for o in VOLTEABLES)),
        ("La línea la respeta", f"{len(mira.en_c1) - len(mal)} de {len(mira.en_c1)} packs llegan bien puestos a C1; van {u.encajonado.kits_por_caja} kits por caja de envío",
         not mal and u.encajonado.kits_por_caja <= kits[elegida] if mira.en_c1 else None),
        ("Ninguna caja ni pack vuelca", f"{len(volcadas)} de {len(mira.inclina)}; lo que más se inclina, {f(peor[0], 1)}° ({f(peor[1])} s, {peor[2]})", not volcadas if mira.inclina else None),
        ("Kits en su lugar (< 2 mm, < 1°)", f"{len(r.kits)} kits, {f(err)} mm, {f(giro)}°", err < 2 and giro < 1 if r.kits else None),
        ("Cada caja en su lugar del palet (< 5 mm, < 1°)", f"{f(lejos * 1000)} mm, {f(torcida)}° en {len(medidas)} de {len(dejadas)}; al salir el palet se corren {f(mira.viaje * 1000)} mm",
         lejos < LUGAR_MAX and torcida < GIRO_MAX if medidas else None),
        ("El paletizador no choca y pasa a 10 mm o más", f"{len(mira.choques)} choques; {luces['paletizador']}; la caja que lleva, {luces['carga']}",
         not mira.choques and min(mira.luz["paletizador"][0], mira.luz["carga"][0]) >= LUZ_MIN if dejadas else None),
        ("Ninguna bandeja ni caja de envío se inclina (< 1°)", f"{f(mira.soportes[0])}° ({mira.soportes[2]}, {f(mira.soportes[1])} s)", mira.soportes[0] < SOPORTE_MAX),
        *((f"SCARA: {a}", b, ok) for a, b, ok in filas_scara(u, disp, scara, r)),
        *((f"C4: {a}", b, ok) for a, b, ok in filas_c4(u, r)),
        ("Nada se mueve sin estar trabajando", ", ".join(f"{n}: {len(v)} (desde {f(v[0], 3)} s)" for n, v in quietas.items()) or "nada", not quietas),
        ("Ninguna falla ni anomalía", f"{fallas or 'sin fallas'}, {anom or 'sin anomalías'}", not fallas and not anom),
        ("Guion < 0,5 MB por minuto", f"{f(mb, 3)} MB", mb < 0.5),
        ("Guion idéntico al repetir", sha[:16], igual),
    ]
    print(f"{u.nombre}, {f(u.duracion, 0)} s, {reloj:.0f} s de reloj\n\n| Criterio | Medido | ¿Cumple? |\n| --- | --- | --- |")
    for a, b, ok in filas:
        print(f"| {a} | {b} | {ok if ok == NO_VA else '**sin medir**' if ok is None else 'sí' if ok else '**no**'} |")
    print(f"\n{len(r.packs)} packs, {len(r.kits)} kits ({f(len(r.kits) / (u.duracion / 60), 1)} por minuto), {len(r.final.cierres)} cajas de envío cerradas.")
    detalle = {k: v for k, v in pk.items() if isinstance(v, list) and v}
    if detalle or volcadas:
        print("Detalle:", detalle, {i: (round(g, 1), round(t, 2), e) for i, (g, t, e) in list(volcadas.items())[:8]})
    sal = RAIZ / "salidas" / "criterio" / f"{u.nombre}-f6{'-corta' if corta else ''}.json"
    sal.write_text(json.dumps({"criterio": filas, "packs": pk, "pesos": pesos, "fallas": fallas, "contadores": cont}, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return 0 if all(ok for _, _, ok in filas) else 1         # lo que no se midió no está cumplido


if __name__ == "__main__":
    sys.exit(main())
