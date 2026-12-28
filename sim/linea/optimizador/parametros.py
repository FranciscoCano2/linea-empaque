"""Evaluación de una configuración de la línea, para la búsqueda de parámetros.

Un candidato es un juego de valores para los `PARAMETROS`; todo lo demás sale del universo de base. Se corre con varias
semillas, siempre las mismas para todos los candidatos: la caja número k es igual en todos (`generador.Tandas`).

De cada corrida sale:
  - **ritmo:** kits por minuto después del arranque; cajas por minuto donde cada bandeja lleva una cantidad distinta (los
    rompecabezas y los packs). Es el menor de dos: lo que arma el delta y lo que encajona el SCARA. Si uno se atrasa
    respecto del otro, manda el más lento.
  - **fallas:** lo que hace inaceptable a la configuración, con los mismos límites que `scripts/criterio_torre.py`, salvo la
    inclinación, que es más exigente. Un candidato con una sola falla en cualquier semilla no sirve, por rápido que sea.
  - **uso:** qué parte del tiempo pasa cada estación en cada estado. Dice cuál es la que limita.

Es una mirada rápida: no mide luces, choques ni el palet. Los que ganan se confirman con el criterio completo.
"""

from __future__ import annotations

import copy
import dataclasses
import math

from .rompecabezas import Planificado

VERSION = 5                          # de lo que se mide: si cambia, las corridas guardadas no sirven
ARRANQUE = 60.0                      # s que se descartan: la línea empieza vacía y C2 tarda en llenarse
KIT_MAX, KIT_GIRO_MAX = 0.002, math.radians(1.0)
C2_MAX = 0.0015                      # m
INCLINA_MAX = 5.0                    # grados. Con cajas espaciadas no pasan de 0,4; en la compuerta con fila, de 6 a 25
CERCA_LIMITE = 0.2e-3                # kg: tan cerca del límite de peso, la balanza puede decidir cualquiera de las dos
AMPLITUD_HUECO = 40                  # mm: el hueco se sortea a más o menos esto del medio

# cuentas de la corrida que tienen que terminar en cero
ANOMALIAS = ("perdidas", "disparos_perdidos", "final_tomas_fallidas", "final_sin_apoyo", "final_cajas_incompletas",
             "final_paletizador_fallidas", "final_bandejas_con_resto", "final_formadora_fallidas", "plc_sin_confirmar",
             "plc_sin_formato", "plc_ventana_invadida", "plc_pesaje_interrumpido", "rastreo_sin_pista", "rastreo_otro_formato",
             "delta_tomas_fallidas", "zonas_cuenta_negativa", "zonas_salida_por_el_final", "zonas_entrada_con_zona_ocupada",
             "compuerta_dobles", "pesajes_sin_id", "aceptadas_en_tolva")


def _cintas(*nombres):
    def poner(cfg: dict, v: float) -> None:
        for n in nombres:
            cfg["cintas"][n]["velocidad_m_s"] = v
    return poner


def _hueco(cfg: dict, medio: float) -> None:
    cfg["generador"]["hueco_mm"] = [medio - AMPLITUD_HUECO, medio + AMPLITUD_HUECO]


def _indexada(nombre: str):
    def poner(cfg: dict, v: float) -> None:
        cfg["cintas"][nombre]["indexado"]["velocidad_m_s"] = v
    return poner


def _c3(cfg: dict, v: float) -> None:
    """C4 recibe la caja copiando el avance de C3: van a la misma velocidad."""
    _indexada("c3")(cfg, v)
    cfg["cintas"]["c4"]["velocidad_m_s"] = v


def _compuerta(cfg: dict, s: float) -> None:
    cfg["compuerta"]["periodo_min_s"] = s


@dataclasses.dataclass(frozen=True)
class Parametro:
    """Un valor que se mueve: entre `desde` y `hasta`, de a `paso`."""

    desde: float
    hasta: float
    paso: float
    poner: object
    leer: object


PARAMETROS = {
    "entrada_m_s": Parametro(0.18, 0.34, 0.01, _cintas("c1_entrada"), lambda c: c["cintas"]["c1_entrada"]["velocidad_m_s"]),
    "hueco_mm": Parametro(120, 230, 10, _hueco, lambda c: sum(c["generador"]["hueco_mm"]) / 2),
    # un solo encoder: la balanza, la que la alimenta y la del empujador van juntas
    "balanza_m_s": Parametro(0.40, 0.70, 0.02, _cintas("espaciadora", "balanza", "salida"), lambda c: c["cintas"]["balanza"]["velocidad_m_s"]),
    "c1_m_s": Parametro(0.20, 0.36, 0.01, _cintas("c1", "retorno"), lambda c: c["cintas"]["c1"]["velocidad_m_s"]),
    "compuerta_s": Parametro(0.70, 1.10, 0.05, _compuerta, lambda c: c["compuerta"]["periodo_min_s"]),
    "c2_m_s": Parametro(0.30, 0.80, 0.05, _indexada("c2"), lambda c: c["cintas"]["c2"]["indexado"]["velocidad_m_s"]),
    "c3_m_s": Parametro(0.30, 0.80, 0.05, _c3, lambda c: c["cintas"]["c3"]["indexado"]["velocidad_m_s"]),
}


def actuales(cfg: dict) -> dict[str, float]:
    return {n: p.leer(cfg) for n, p in PARAMETROS.items()}


def aplicar(cfg: dict, valores: dict[str, float]) -> dict:
    """La configuración de base con esos valores; la original no cambia."""
    cfg = copy.deepcopy(cfg)
    for n, v in valores.items():
        PARAMETROS[n].poner(cfg, v)
    return cfg


def por_minuto(tiempos: list[float], desde: float, hasta: float) -> float:
    """Cuántos por minuto, entre el último de antes de `desde` y el último de la corrida: así no depende de en qué
    momento del ciclo cae el corte. Si hace rato que no sale ninguno, cuenta hasta el final."""
    t = sorted(tiempos)
    antes = [x for x in t if x <= desde]
    dentro = [x for x in t if desde < x <= hasta]
    if len(dentro) < 2:
        return 0.0
    t0, n = (antes[-1], len(dentro)) if antes else (dentro[0], len(dentro) - 1)
    ciclo = (dentro[-1] - t0) / n
    fin = dentro[-1] if hasta - dentro[-1] < 3 * ciclo else hasta
    return 60 * n / (fin - t0)


class Inclinacion:
    """Lo que más se inclina una caja que va por las cintas. No cuentan las rechazadas, que caen a la tolva."""

    CADA = 5                         # pasos

    def __init__(self, tolva):
        self.x0, self.x1, self.y0, self.y1 = tolva[0] - 0.05, tolva[1] + 0.05, tolva[2], tolva[3] + 0.06
        self.k, self.peor = 0, (0.0, 0.0, 0.0)           # grados, cuándo (s) y en qué x (m)

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        self.k += 1
        if self.k % self.CADA:
            return
        for a in activas:
            b = a.cuerpo.body
            x, y = d.xpos[b][:2]
            if a.estado != "linea" or (self.x0 < x < self.x1 and self.y0 < y < self.y1):
                continue
            g = math.degrees(math.acos(max(-1.0, min(1.0, float(d.xmat[b][8])))))
            if g > self.peor[0]:
                self.peor = (g, t, float(x))


def mal_armadas(u, kits: list[dict]) -> int:
    """Cuántas bandejas salieron con algo distinto de lo que pide el universo."""
    if (rc := u.rompecabezas) is not None:
        modulos = {n: a * b for n, a, b in rc.tablero.formatos}
        total, (menos, mas) = rc.tablero.modulos[0] * rc.tablero.modulos[1], rc.tablero.cajas
        llenas = rc.regla == Planificado.nombre          # sin planificar salen con huecos: solo no pueden llevar de más
        return sum(len(k["cajas"]) > mas or llenas and (len(k["cajas"]) < menos or sum(modulos[x["formato"]] for x in k["cajas"]) != total) for k in kits)
    if not u.lugares:                                    # packs: uno de cada formato
        return sum(sorted(x["formato"] for x in k["cajas"]) != sorted(u.formatos) for k in kits)
    lugares = [set(l) for l in u.lugares]
    return sum(len(k["cajas"]) != len(lugares) or not all(sum(x["formato"] in l for x in k["cajas"]) == 1 for l in lugares) for k in kits)


def fallas(u, r, inclina: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> list[str]:
    """Todo lo que no puede pasar, en palabras. `inclina` es lo peor que vio `Inclinacion`."""
    c, out = r.contadores, []
    if inclina[0] >= INCLINA_MAX:
        out.append(f"una caja se inclinó {inclina[0]:.1f}° a los {inclina[1]:.1f} s, en x = {inclina[2]:.2f} m")
    out += [f"{n} = {c[n]}" for n in ANOMALIAS if c.get(n, 0)]
    if malos := mal_armadas(u, r.kits):
        out.append(f"{malos} kits mal armados")
    cajas = [x for k in r.kits for x in k["cajas"]]
    corrida = max((math.hypot(*x["error"]) for x in cajas), default=0.0)
    girada = max((abs(x["giro"]) for x in cajas), default=0.0)
    if corrida >= KIT_MAX or girada >= KIT_GIRO_MAX:
        out.append(f"una caja a {1000 * corrida:.2f} mm y {math.degrees(girada):.2f}° de su lugar en el kit")
    c2 = max((abs(x) for _, x in r.errores_indexado), default=0.0)
    if c2 >= C2_MAX:
        out.append(f"una bandeja o caja de envío a {1000 * c2:.2f} mm de su lugar")
    total = u.soportes["bandeja"].grupo
    quedan = sum(p.forma == "bandeja" and p.desaparece == u.duracion for p in r.soportes)
    if quedan != total:
        out.append(f"quedan {quedan} de {total} bandejas")
    for e in r.estaciones:
        motivos = sorted({m for _, estado, m in e.cambios if estado == "falla"})
        if motivos:
            out.append(f"falla de {e.titulo}: {', '.join(motivos)}")
        if e.nombre == "torre" and any(m == "no quedan bandejas vacías" for _, _, m in e.cambios):
            out.append("la torre se quedó sin bandejas")
    pes = {e["id"]: e for e in r.eventos if e["tipo"] == "pesaje" and "id" in e and not e.get("interrumpida")}
    mal = 0
    for p in r.piezas:
        if p.caja.id in pes:
            f = u.formatos_entrada[p.caja.formato]           # se pesan sueltas, también en modo pack
            margen = abs(p.caja.peso - f.peso) - u.tolerancia_sigma * f.sigma
            mal += abs(margen) >= CERCA_LIMITE and pes[p.caja.id]["aceptada"] == (margen > 0)
    if mal:
        out.append(f"{mal} cajas mal clasificadas por peso")
    return out


def uso(r, desde: float, hasta: float) -> dict[str, dict[str, float]]:
    """De cada estación, qué parte del tiempo entre `desde` y `hasta` pasa en cada estado. Las que no trabajan, con el motivo."""
    out = {}
    for e in r.estaciones:
        partes: dict[str, float] = {}
        fines = [*(c[0] for c in e.cambios[1:]), hasta]
        for (a, estado, motivo), b in zip(e.cambios, fines):
            estado = estado if estado == "trabajando" else f"{estado}: {motivo}"
            t = min(b, hasta) - max(a, desde)
            if t > 0:
                partes[estado] = partes.get(estado, 0.0) + t / (hasta - desde)
        out[e.nombre] = {k: round(v, 3) for k, v in partes.items()}
    return out


def evaluar(cfg: dict, valores: dict[str, float], semilla: int, duracion: float) -> dict:
    """Una corrida de un candidato. `semilla` se suma a la del universo."""
    from ..escena import disposicion
    from ..escena.linea import correr_linea
    from ..escena.universo import desde_config
    nueva = aplicar(cfg, valores)
    nueva["duracion_s"] = duracion
    nueva["generador"]["semilla"] += semilla
    try:
        u = desde_config(nueva)
        disp = disposicion.cargar(u.disposicion)
        mira = Inclinacion(disp.tolva[:4]) if disp.volteador is None else None        # el volteador inclina a propósito
        r = correr_linea(u, observador=mira)
    except (ValueError, RuntimeError) as e:          # no es posible (balanza, empujador...) o la línea se atascó
        return {"ritmo": 0.0, "fallas": [f"no corre: {e}"]}
    cajas = [e["t"] for e in r.eventos_delta if e["tipo"] == "suelta"]
    delta, scara = por_minuto(cajas, ARRANQUE, duracion), por_minuto([t for t, _ in r.final.encajonados], ARRANQUE, duracion)
    if u.lugares:
        delta /= len(u.lugares)
    elif r.kits:                                     # todo en cajas: lo que lleva una bandeja, en promedio
        scara *= sum(len(k["cajas"]) for k in r.kits) / len(r.kits)
    errores = [math.hypot(*x["error"]) for k in r.kits for x in k["cajas"]]
    peor = mira.peor if mira is not None else (0.0, 0.0, 0.0)
    return {"ritmo": round(min(delta, scara), 3), "fallas": fallas(u, r, peor), "inclina": round(peor[0], 1), "delta": round(delta, 3), "scara": round(scara, 3),
            "unidad": "kits" if u.lugares else "cajas", "cajas": sum(len(k["cajas"]) for k in r.kits), "kits": len(r.kits), "encajonados": len(r.final.encajonados), "entradas": r.contadores["entradas"],
            "demora_alta_s": round(r.contadores["demora_alta_s"], 2), "al_retorno": r.contadores["delta_al_retorno"],
            "caja_mm": round(1000 * max(errores, default=0.0), 2), "uso": uso(r, ARRANQUE, duracion),
            "t_encajonados": [round(t, 2) for t, _ in r.final.encajonados], "t_kits": [round(k["t"], 2) for k in r.kits]}
