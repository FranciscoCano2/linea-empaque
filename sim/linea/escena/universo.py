"""Lectura de un universo: configuración fija + semillas.

La configuración que ve el usuario está en mm, g y grados; acá se pasa todo al SI.
"""

from __future__ import annotations

import copy
import dataclasses
import itertools
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from ..optimizador import acomodo as aco
from ..optimizador.rompecabezas import REGLAS, Tablero, piezas
from ..plc.emergencia import Parada, TiempoMaquina
from ..plc.encajonado import CARRERA, SUELTA_SOBRE
from .danos import FORMAS

RAIZ = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Formato:
    nombre: str
    medias: tuple[float, float, float]   # m, medias medidas en x (avance), y (ancho), z (alto)
    peso: float                          # kg
    sigma: float                         # kg


@dataclass(frozen=True)
class Generador:
    semilla: int
    cinta: str                           # geom de la cinta donde entran las cajas
    entrada: tuple[float, float]         # m, (x, y) del centro de la caja al aparecer
    separacion: tuple[float, float]      # m, paso entre cajas (de centro a centro), uniforme
    desvio_lateral: float                # m
    desvio_giro: float                   # rad
    grupo: int                           # cuerpos de caja que se reciclan


@dataclass(frozen=True)
class Universo:
    nombre: str
    escena: Path
    duracion: float
    paso: float
    muestreo_hz: float
    cintas: dict[str, dict]
    formato: Formato
    generador: Generador
    retiro: float
    tol_posicion: float                  # m
    tol_giro: float                      # rad
    config: dict                         # el JSON tal cual, para grabarlo en el guion


def cargar(ruta: str | Path) -> "Universo | UniversoLinea":
    ruta = Path(ruta)
    cfg = json.loads(ruta.read_text(encoding="utf-8"))
    if cfg.get("version", 1) == 2:
        return _cargar_linea(cfg)
    f, g, tol = cfg["formato"], cfg["generador"], cfg["tolerancia_guion"]
    med = f["medidas_mm"]
    escena = Path(cfg["escena"])
    if not escena.is_absolute():
        escena = RAIZ / escena
    return Universo(
        nombre=cfg["nombre"],
        escena=escena,
        duracion=float(cfg["duracion_s"]),
        paso=float(cfg["paso_s"]),
        muestreo_hz=float(cfg["muestreo_hz"]),
        cintas=cfg["cintas"],
        formato=Formato(
            nombre=f["nombre"],
            medias=(med["avance"] / 2000, med["ancho"] / 2000, med["alto"] / 2000),
            peso=f["peso_g"] / 1000,
            sigma=f["sigma_g"] / 1000,
        ),
        generador=Generador(
            semilla=int(g["semilla"]),
            cinta=g["cinta"],
            entrada=(float(g["entrada_m"][0]), float(g["entrada_m"][1])),
            separacion=(g["separacion_mm"][0] / 1000, g["separacion_mm"][1] / 1000),
            desvio_lateral=g["desvio_lateral_mm"] / 1000,
            desvio_giro=math.radians(g["desvio_giro_grados"]),
            grupo=int(g["grupo"]),
        ),
        retiro=float(cfg["retiro_s"]),
        tol_posicion=tol["posicion_mm"] / 1000,
        tol_giro=math.radians(tol["giro_grados"]),
        config=cfg,
    )


# ---------------------------------------------------------------------------------------
# Universo v2 (desde F1): disposición en planta, varios formatos, defectos, cintas
# continuas o indexadas. `cargar` elige la versión por el campo "version" del JSON.
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Defecto:
    nombre: str
    peso_relativo: float                 # fracción del peso nominal que se suma (negativa si falta algo)
    proporcion: float                    # entre los defectos, qué fracción es de este tipo


@dataclass(frozen=True)
class GeneradorLinea:
    semilla: int
    cinta: str
    borde_trasero: float                 # m a lo largo de la cinta: dónde queda el borde trasero al aparecer
    mezcla: dict[str, float]             # formato -> proporción
    hueco: tuple[float, float]           # m, hueco entre cajas sobre la cinta de entrada, uniforme
    desvio_lateral: float                # m
    desvio_giro: float                   # rad
    tasa_defectos: float
    defectos: tuple[Defecto, ...]
    grupo: dict[str, int]                # formato -> cuerpos que se reciclan
    # formato -> cajas en cada tanda balanceada; None: cada caja se sortea sin mirar las demás
    tanda: dict[str, int] | None = None
    repone: bool = False                 # cada tanda agrega las cajas que rechazó la balanza
    rachas: tuple[int, int] | None = None    # cuántas iguales seguidas llegan, como mínimo y como máximo
    lote: int | None = None              # cajas aceptadas de cada lote de un solo formato (modo pack, ver `Lotes`)
    # cajas dañadas (ver `danos.py`), entre las que no tienen un defecto de peso
    tasa_danos: float = 0.0
    danos: dict[str, float] = field(default_factory=dict)        # daño -> qué fracción de las dañadas es de ese tipo
    grupo_danadas: int = 0               # cuerpos que se reciclan, por formato y forma


@dataclass(frozen=True)
class Indexado:
    paso: float                          # m por indexado
    periodo: float                       # s entre comienzos de indexado
    velocidad: float                     # m/s, velocidad máxima
    aceleracion: float                   # m/s²
    desfase: float                       # s, cuándo empieza el primero
    # a demanda: no indexa por reloj sino cuando se lo piden (C2, con el aviso de kit completo);
    # el período queda como mínimo entre dos comienzos
    a_demanda: bool = False


@dataclass(frozen=True)
class CintaU:
    velocidad: float                     # m/s (continua) o 0 si es indexada
    indexado: Indexado | None
    # zona de una acumuladora con la lógica de acumulación sin presión; si no, la zona anda
    # siempre, como una cinta común
    acumula: bool = False


@dataclass(frozen=True)
class Encajonado:
    """Sección "encajonado": cómo se llena y se cierra la caja de envío y cómo se paletiza."""
    kits_por_caja: int           # si el universo no lo dice, los que da el optimizador de acomodo
    puesto_carga: int            # puesto de C3 donde el SCARA llena la caja (en el 0 se arma); de ahí pasa a C4
    t_cierre: float              # s
    capas_palet: int
    cajas_cerradas: int          # cuerpos de caja cerrada (C4 y un palet entero)
    kits_iniciales: bool         # C2 arranca con kits en las bandejas que ya pasaron por el delta
    planchas: int                # planchas de cartón en el cargador al arrancar
    palets_vacios: int           # palets en la pila al arrancar, además del de la estación
    paso_kit: float | None = None        # m entre las cajas del kit; None: repartidas en la bandeja


@dataclass(frozen=True)
class Soporte:
    """Bandejas (C2) o cajas de envío (C3): lo que viajan las cintas indexadas."""
    cinta: str
    medidas: tuple[float, float, float]  # m, largo (avance), ancho, alto
    pared: float                         # m, espesor de pared (0: plano)
    peso: float                          # kg
    grupo: int


@dataclass(frozen=True)
class Pack:
    """Modo pack: las cajas de `formatos_entrada` se juntan en una capa de `fila` × `filas` y, desde el túnel,
    la línea trabaja con los packs de `formatos`."""
    fila: int                    # cajas a lo largo de la cinta
    filas: int                   # cajas a lo ancho
    t_sellado: float             # s en el túnel
    grupo: dict[str, int]        # formato -> cuerpos de caja suelta que se reciclan
    semilla_defectos: int
    tasa_defectos: float         # probabilidad de que un pack salga mal
    defectos: dict[str, float]   # "incompleto" y "film_roto": qué parte de los defectuosos es de cada uno
    vaciar_tolva_con: int        # su tolva se vacía al juntar tantos packs

    @property
    def cajas(self) -> int:
        return self.fila * self.filas


@dataclass(frozen=True)
class Rompecabezas:
    """Sección "rompecabezas": cada bandeja se llena entera, con un dibujo que cambia según qué cajas llegan."""
    tablero: Tablero
    modulo: float                # m, lado de cada módulo de la bandeja
    luz: float                   # m entre dos cajas vecinas
    regla: str                   # cómo elige el lugar de cada caja (`optimizador/rompecabezas.REGLAS`)


@dataclass(frozen=True)
class UniversoLinea:
    nombre: str
    disposicion: Path
    duracion: float
    paso: float
    muestreo_hz: float
    mu_cinta: float
    cintas: dict[str, CintaU]
    # las cajas como van desde C1. Con volteador van de canto y en modo pack son los packs: como llegan
    # está en `formatos_entrada`
    formatos: dict[str, Formato]
    generador: GeneradorLinea
    tolerancia_sigma: float
    asentamiento_pesaje: float           # s que se descartan desde que la caja libera S1
    ventana_pesaje: float                # s de promedio después del asentamiento
    # qué hay al final de C1: "retiro" (F1: un retiro desde arriba mantiene la cola en
    # `cola_objetivo`) o "delta" (desde F2: el delta arma kits; C2 indexa a demanda)
    final_c1: str
    cola_objetivo: int
    periodo_retiro: float
    periodo_compuerta: float             # s mínimos entre dos cajas que libera la compuerta (0: abierta)
    retiro_rechazo: float                # s en el piso hasta que se recicla una caja perdida
    vaciar_tolva_con: int                # la tolva de rechazo se vacía entera al juntar tantas cajas
    soportes: dict[str, Soporte]
    encajonado: Encajonado | None         # SCARA, cerradora y paletizador; None: la línea termina en C2
    paradas: tuple[Parada, ...]          # paradas de emergencia, en instantes fijos
    tol_posicion: float
    tol_giro: float
    config: dict
    formatos_entrada: dict[str, Formato] = dataclasses.field(default_factory=dict)
    acomodo: aco.Eleccion | None = None  # lo que eligió el optimizador (si encajona)
    arrastre_en_la_base: bool = False    # ver `cinta.py`
    pack: Pack | None = None
    # qué formatos pueden ir en cada lugar del kit, de adelante para atrás. Vacío: un kit lleva una caja de
    # cada formato, el más chico adelante
    lugares: tuple[tuple[str, ...], ...] = ()
    rompecabezas: Rompecabezas | None = None

    @property
    def recetas(self) -> tuple[tuple[str, ...], ...]:
        """Los kits que puede armar la línea: los formatos de cada uno, de adelante para atrás."""
        if self.lugares:
            return tuple(itertools.product(*self.lugares))
        return (tuple(sorted(f for f, p in self.generador.mezcla.items() if p > 0)),)

    def lugares_kit(self) -> dict[str, float]:
        """Centro de cada caja del kit a lo largo de la bandeja (m desde el centro, + hacia donde
        avanza), en fila y del formato más chico adelante. Los formatos que se turnan en un lugar van
        centrados en el mismo punto. Con el rompecabezas no hay lugares fijos."""
        if self.rompecabezas is not None:
            return {}
        if self.lugares:
            largos = {n: max(2 * self.formatos[f].medias[0] for f in l) for n, l in enumerate(self.lugares)}
            pos = aco.lugares_kit(largos, self.soportes["bandeja"].medidas[0], self.encajonado.paso_kit)
            return {f: pos[n] for n, l in enumerate(self.lugares) for f in l}
        fmts = sorted(f for f, p in self.generador.mezcla.items() if p > 0)
        largos = {f: 2 * self.formatos[f].medias[0] for f in fmts}
        bandeja = self.soportes["bandeja"].medidas[0]
        if self.encajonado is not None:
            return aco.lugares_kit(largos, bandeja, self.encajonado.paso_kit)
        # sin encajonado: con el mismo espacio entre cajas y hasta los bordes
        hueco = (bandeja - sum(largos.values())) / (len(fmts) + 1)
        if hueco <= 0:
            raise ValueError("el kit no entra en la bandeja")
        out, borde = {}, bandeja / 2
        for f, L in largos.items():
            out[f] = borde - hueco - L / 2
            borde -= hueco + L
        return out

    def config_cintas(self) -> dict[str, dict]:
        """Lo que necesita `Cintas`: velocidad inicial y mu de cada una."""
        return {n: {"velocidad_m_s": c.velocidad, "mu": self.mu_cinta} for n, c in self.cintas.items()}


def desde_config(cfg: dict) -> UniversoLinea:
    """El universo de una configuración que no está en un archivo (la búsqueda de parámetros)."""
    if cfg.get("version", 1) != 2:
        raise ValueError("solo los universos de la línea se arman desde una configuración")
    return _cargar_linea(copy.deepcopy(cfg))


def _ruta(p: str) -> Path:
    p = Path(p)
    return p if p.is_absolute() else RAIZ / p


def _cargar_linea(cfg: dict) -> UniversoLinea:
    g, tol = cfg["generador"], cfg["tolerancia_guion"]
    formatos = {}
    for n, f in cfg["formatos"].items():
        med = f["medidas_mm"]
        formatos[n] = Formato(n, (med["avance"] / 2000, med["ancho"] / 2000, med["alto"] / 2000),
                              f["peso_g"] / 1000, f["sigma_g"] / 1000)
    entran, pack = formatos, None
    if "pack" in cfg:
        p = cfg["pack"]
        pack = Pack(int(p["fila"]), int(p["filas"]), float(p["t_sellado_s"]), {k: int(v) for k, v in p["grupo"].items()},
                    int(p["defectos"]["semilla"]), float(p["defectos"]["tasa"]), {k: float(v) for k, v in p["defectos"]["tipos"].items()}, int(p["vaciar_tolva_con"]))
        if set(pack.defectos) != {"incompleto", "film_roto"} or not math.isclose(sum(pack.defectos.values()), 1.0):
            raise ValueError("los defectos de los packs son incompleto y film_roto, con proporciones que suman 1")
        if g.get("lote") != pack.cajas:
            raise ValueError(f"en modo pack la entrada es por lotes de {pack.cajas} cajas (\"lote\")")
        formatos = {n: Formato(n, (f.medias[0] * pack.fila, f.medias[1] * pack.filas, f.medias[2]), f.peso * pack.cajas,
                               f.sigma * math.sqrt(pack.cajas)) for n, f in formatos.items()}
    from .disposicion import cargar as cargar_disposicion
    disp = cargar_disposicion(_ruta(cfg["disposicion"]))
    if (pack is None) != (disp.agrupadora is None):
        raise ValueError("el modo pack necesita la agrupadora en la disposición, y la agrupadora solo se usa en modo pack")
    cintas = {}
    for n, c in cfg["cintas"].items():
        ix = c.get("indexado")
        cu = CintaU(
            float(c.get("velocidad_m_s", 0.0)),
            None if ix is None else Indexado(ix["paso_mm"] / 1000, float(ix["periodo_s"]), float(ix["velocidad_m_s"]),
                                             float(ix["aceleracion_m_s2"]), float(ix.get("desfase_s", 0.0)),
                                             bool(ix.get("a_demanda", False))),
            bool(c.get("acumulacion", False)),
        )
        acu = disp.acumuladoras.get(n)
        if acu is None:
            if cu.acumula:
                raise ValueError(f"la cinta {n} no tiene zonas en la disposición: no puede acumular")
            cintas[n] = cu
            continue
        if cu.indexado is not None:
            raise ValueError(f"la cinta {n} tiene zonas: no puede ser indexada")
        # una acumuladora es una cinta por zona, todas con la misma velocidad de marcha
        for nz in acu.zonas:
            cintas[nz] = cu
    mezcla = {k: float(v) for k, v in g["mezcla"].items()}
    if set(mezcla) - set(formatos):
        raise ValueError(f"la mezcla usa formatos que no están definidos: {set(mezcla) - set(formatos)}")
    if not math.isclose(sum(mezcla.values()), 1.0, abs_tol=1e-9):
        raise ValueError("las proporciones de la mezcla tienen que sumar 1")
    tanda = None
    if g.get("reponer_rechazos") and g.get("tanda") is None:
        raise ValueError("reponer los rechazos necesita una entrada por tandas")
    if g.get("tanda") is not None:
        tanda = {k: round(p * int(g["tanda"])) for k, p in mezcla.items()}
        if int(g["tanda"]) <= 0 or any(not math.isclose(n, mezcla[k] * int(g["tanda"]), abs_tol=1e-6)
                                       for k, n in tanda.items()):
            raise ValueError(f"una tanda de {g['tanda']} cajas no da cantidades enteras con la mezcla")
    lote = g.get("lote")
    if lote is not None and (tanda is not None or int(lote) <= 0):
        raise ValueError("el lote es de una caja o más y no se combina con las tandas: cada uno repone sus rechazos")
    d = g["defectos"]
    defectos = tuple(Defecto(n, float(v["peso_relativo"]), float(v["proporcion"])) for n, v in d["tipos"].items())
    if defectos and not math.isclose(sum(x.proporcion for x in defectos), 1.0, abs_tol=1e-9):
        raise ValueError("las proporciones de los defectos tienen que sumar 1")
    dn = g.get("danos", {"tasa": 0.0, "tipos": {}, "grupo": 0})
    danos = {k: float(v) for k, v in dn["tipos"].items()}
    if set(danos) - set(FORMAS) or (danos and not math.isclose(sum(danos.values()), 1.0, abs_tol=1e-9)):
        raise ValueError(f"los daños son {' y '.join(FORMAS)}, con proporciones que suman 1")
    if danos and ("pack" in cfg or disp.volteador is not None):
        raise ValueError("las cajas dañadas van acostadas y sueltas: todavía no se combinan con los packs ni con el volteador")
    if float(d["tasa"]) + float(dn["tasa"]) > 1.0 or (danos and int(dn["grupo"]) < 1):
        raise ValueError("las tasas de defectos y de daños no pueden sumar más de 1, y hace falta al menos un cuerpo por forma")
    soportes = {}
    for n, s in cfg["soportes"].items():
        med = s["medidas_mm"]
        soportes[n] = Soporte(s["cinta"], (med["avance"] / 1000, med["ancho"] / 1000, med["alto"] / 1000),
                              s.get("pared_mm", 0) / 1000, s["peso_g"] / 1000, int(s["grupo"]))
    encajonado = None
    if "encajonado" in cfg:
        e = cfg["encajonado"]
        encajonado = Encajonado(int(e.get("kits_por_caja", 0)), int(e["puesto_carga"]), float(e["t_cierre_s"]),
                                int(e["capas_palet"]), int(e["cajas_cerradas"]), bool(e.get("kits_iniciales", False)),
                                int(e["planchas"]), int(e["palets_vacios"]),
                                e["paso_kit_mm"] / 1000 if "paso_kit_mm" in e else None)
    fc1 = cfg["final_c1"]
    if fc1.get("estacion", "retiro") not in ("retiro", "delta"):
        raise ValueError(f"final_c1: estación desconocida {fc1['estacion']!r}")
    if fc1.get("estacion") == "delta" and not cintas["c2"].indexado.a_demanda:
        raise ValueError("con el delta al final de C1, C2 indexa a demanda (\"a_demanda\": true)")
    if fc1.get("estacion") == "delta" and not cfg["cintas"]["c1"].get("acumulacion", False):
        raise ValueError("con el delta al final de C1, C1 acumula sin presión (\"acumulacion\": true)")
    lugares = tuple(tuple(l) for l in cfg.get("kit", ()))
    if lugares:
        usados = [f for l in lugares for f in l]
        if sorted(usados) != sorted(f for f, p in mezcla.items() if p > 0) or not all(lugares):
            raise ValueError("en el kit, cada formato de la mezcla va en un lugar y en uno solo")
        for l in lugares:
            # si no, las cajas de un formato sobrarían cada vez más
            if not math.isclose(sum(mezcla[f] for f in l), 1 / len(lugares), abs_tol=1e-9):
                raise ValueError(f"la mezcla no alcanza para el kit: {' y '.join(l)} tienen que sumar 1/{len(lugares)}")
        if encajonado is None or disp.bandejas is None:
            raise ValueError("un kit con formatos que se turnan necesita los puestos de bandejas")
    if disp.bandejas is not None:
        t, b, paso = disp.bandejas, soportes["bandeja"].medidas, abs(disp.bandejas.centros[1] - disp.bandejas.centros[0])
        cinta = disp.cintas["torre"]
        if abs(cintas["c2"].indexado.paso - paso) > 1e-9:
            raise ValueError("C2 avanza de a un puesto: el paso del indexado es la distancia entre puestos")
        if t.riel[1] + t.escalon >= b[2] - t.alto_ala or b[0] - 2 * t.ala + 2 * (t.luz_riel + t.apertura + t.riel[0]) >= paso:
            raise ValueError("los rieles no entran entre las alas de dos bandejas apiladas o entre dos puestos vecinos")
        if cinta.z + t.tope * b[2] + 0.01 > t.z_torre or t.z_torre + (t.aviso + t.tope) * b[2] > disp.z_cinta + 0.1 or b[0] > cinta.largo:
            raise ValueError("una pila completa no entra debajo de la torre, o la torre llena queda demasiado alta")
        if soportes["bandeja"].grupo < 2 * len(t.centros) + t.en_torre + t.apiladas:
            raise ValueError("faltan cuerpos de bandeja para arrancar")
    rompecabezas = _rompecabezas(cfg["rompecabezas"], formatos, mezcla, soportes["bandeja"]) if "rompecabezas" in cfg else None
    if rompecabezas is not None and (lugares or encajonado is None or disp.bandejas is None or not encajonado.kits_por_caja):
        raise ValueError("el rompecabezas va con los puestos de bandejas, sin \"kit\" y con los kits por caja de envío en la receta")
    paradas = tuple(Parada(float(p["t_s"]), float(p["suelta_s"]), float(p["rearme_s"]), float(p["marcha_s"]))
                    for p in cfg.get("paradas", ()))
    TiempoMaquina(paradas)                               # valida el orden de los pasos
    u = UniversoLinea(
        paradas=paradas,
        nombre=cfg["nombre"],
        disposicion=_ruta(cfg["disposicion"]),
        duracion=float(cfg["duracion_s"]),
        paso=float(cfg["paso_s"]),
        muestreo_hz=float(cfg["muestreo_hz"]),
        mu_cinta=float(cfg["mu_cinta"]),
        cintas=cintas,
        formatos=formatos,
        generador=GeneradorLinea(
            semilla=int(g["semilla"]),
            cinta=g["cinta"],
            borde_trasero=g["borde_trasero_mm"] / 1000,
            mezcla=mezcla,
            hueco=(g["hueco_mm"][0] / 1000, g["hueco_mm"][1] / 1000),
            desvio_lateral=g["desvio_lateral_mm"] / 1000,
            desvio_giro=math.radians(g["desvio_giro_grados"]),
            tasa_defectos=float(d["tasa"]),
            defectos=defectos,
            grupo={k: int(v) for k, v in g["grupo"].items()},
            tanda=tanda,
            repone=bool(g.get("reponer_rechazos", False)),
            lote=None if lote is None else int(lote),
            rachas=None if g.get("rachas") is None else (int(g["rachas"][0]), int(g["rachas"][1])),
            tasa_danos=float(dn["tasa"]),
            danos=danos,
            grupo_danadas=int(dn["grupo"]),
        ),
        tolerancia_sigma=float(cfg["balanza"]["tolerancia_sigma"]),
        asentamiento_pesaje=cfg["balanza"]["asentamiento_ms"] / 1000,
        ventana_pesaje=cfg["balanza"]["ventana_ms"] / 1000,
        final_c1=fc1.get("estacion", "retiro"),
        cola_objetivo=int(fc1.get("cola_objetivo", 0)),
        periodo_retiro=float(fc1.get("periodo_retiro_s", 0.0)),
        periodo_compuerta=float(cfg["compuerta"]["periodo_min_s"]),
        retiro_rechazo=float(cfg["retiro_perdidas_s"]),
        vaciar_tolva_con=int(cfg["vaciar_tolva_con"]),
        soportes=soportes,
        encajonado=encajonado,
        tol_posicion=tol["posicion_mm"] / 1000,
        tol_giro=math.radians(tol["giro_grados"]),
        config=cfg,
        formatos_entrada=entran,
        arrastre_en_la_base=bool(cfg.get("arrastre_en_la_base", False)),
        pack=pack,
        lugares=lugares,
        rompecabezas=rompecabezas,
    )
    u = u if encajonado is None else _acomodar(u, disp.volteador is not None)
    if disp.bandejas is not None:
        _verificar_alcance(u, disp)
    return u


def _rompecabezas(r: dict, formatos: dict[str, Formato], mezcla: dict[str, float], bandeja: Soporte) -> Rompecabezas:
    modulo, luz = r["modulo_mm"] / 1000, r["luz_mm"] / 1000
    modulos = {}
    for n, f in formatos.items():
        lados = [(2 * v + luz) / modulo for v in f.medias[:2]]
        if any(abs(v - round(v)) > 1e-6 for v in lados):
            raise ValueError(f"la {n} no ocupa módulos enteros de {r['modulo_mm']} mm con {r['luz_mm']} mm de luz")
        modulos[n] = (round(lados[0]), round(lados[1]))
    if len({round(f.medias[2], 6) for f in formatos.values()}) > 1:
        raise ValueError("en el rompecabezas todas las cajas tienen el mismo alto: así una bandeja se apila sobre cualquier otra")
    if any(n * modulo > v + 1e-9 for n, v in zip(r["modulos"], bandeja.medidas)):
        raise ValueError("los módulos no entran en la bandeja")
    if r["regla"] not in REGLAS:
        raise ValueError(f"no hay una regla {r['regla']!r}: están {', '.join(REGLAS)}")
    return Rompecabezas(Tablero.de(r["modulos"], modulos, mezcla, r["cajas"]), modulo, luz, r["regla"])


def _verificar_alcance(u: UniversoLinea, disp) -> None:
    """Los puestos de las puntas quedan fuera de la zona del delta, que es un cilindro entero: acá se comprueba cada caja."""
    t, b = disp.bandejas, u.soportes["bandeja"].medidas[2]
    if (rc := u.rompecabezas) is not None:
        for f, lista in piezas(rc.tablero).items():
            for x in t.centros:
                for p in lista:
                    dx, dy = rc.tablero.centro(p, rc.modulo)
                    try:
                        disp.delta.ik((x + dx, t.y + dy, disp.z_cinta + t.escalon + b + 2 * u.formatos[f].medias[2]))
                    except ValueError as e:
                        raise ValueError(f"universo {u.nombre}: el delta no llega a un lugar de la {f} en el puesto de x = {x:.3f} m: {e}") from e
    for x in t.centros:
        for f, lugar in u.lugares_kit().items():
            p = (x + lugar * disp.cintas["c2"].direccion[0], t.y, disp.z_cinta + t.escalon + b + 2 * u.formatos[f].medias[2])
            try:
                disp.delta.ik(p)
            except ValueError as e:
                raise ValueError(f"universo {u.nombre}: el delta no llega a la {f} del puesto en x = {x:.3f} m: {e}") from e


def _acomodar(u: UniversoLinea, hay_volteador: bool) -> UniversoLinea:
    """El optimizador elige cómo van las cajas en la de envío, y la línea se arma para eso: con
    volteador si van de canto."""
    envio = u.soportes["caja_envio"]
    largo, ancho, alto = envio.medidas
    if (rc := u.rompecabezas) is not None:
        capa = (*(n * rc.modulo - rc.luz for n in rc.tablero.modulos), 2 * max(f.medias[2] for f in u.formatos.values()))
        a = aco.acomodar_bandejas(capa, (largo - 2 * envio.pared, ancho - 2 * envio.pared, alto - envio.pared))
        if hay_volteador or u.encajonado.kits_por_caja != a.kits:
            raise ValueError(f"universo {u.nombre}: en la caja de envío entran {a.kits} bandejas acostadas")
        return dataclasses.replace(u, acomodo=aco.Eleccion(a, (a,)))
    medidas = {f: tuple(2 * v for v in u.formatos[f].medias) for f in sorted(f for f, p in u.generador.mezcla.items() if p > 0)}
    if u.lugares:                        # de cada lugar, la medida más grande entre los formatos que se turnan
        medidas = {l[0]: tuple(max(medidas[f][k] for f in l) for k in range(3)) for l in u.lugares}
    lugares = aco.lugares_por_orientacion(medidas, u.soportes["bandeja"].medidas[0], u.encajonado.paso_kit)
    eleccion = aco.elegir(medidas, lugares, (largo - 2 * envio.pared, ancho - 2 * envio.pared, alto - envio.pared))
    elegido = eleccion.elegido
    if (elegido.orientacion == "canto") != hay_volteador:
        raise ValueError(f"universo {u.nombre}: conviene poner las cajas {'de canto' if elegido.orientacion == 'canto' else 'acostadas'} "
                         f"({elegido.kits} kits por caja de envío) y la disposición {'tiene' if hay_volteador else 'no tiene'} volteador")
    kits = u.encajonado.kits_por_caja or elegido.kits
    if kits > elegido.kits:
        raise ValueError(f"la receta pide {kits} kits por caja de envío y entran {elegido.kits}")
    formatos = u.formatos if elegido.orientacion == "acostada" else {
        n: dataclasses.replace(f, medias=aco.orientar(f.medias, elegido.orientacion)) for n, f in u.formatos.items()}
    u = dataclasses.replace(u, formatos=formatos, acomodo=eleccion, encajonado=dataclasses.replace(u.encajonado, kits_por_caja=kits))
    l = u.lugares_kit()                  # con la orientación elegida, la separación de la receta tiene que entrar
    d = aco.desnivel({f: tuple(2 * v for v in formatos[f].medias) for f in l}, l)
    if elegido.capas > 1 and d + SUELTA_SOBRE > CARRERA:
        raise ValueError(f"universo {u.nombre}: en la segunda capa las bases quedan a {d * 1000:.0f} mm de desnivel y los "
                         f"cilindros del SCARA tienen {CARRERA * 1000:.0f} mm de carrera")
    return u
