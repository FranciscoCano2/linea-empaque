"""Disposición en planta: dónde va cada cinta, estación y zona de robot.

La disposición es un dato (`modelos/disposiciones/*.json`, en mm) y la escena se arma desde
ahí con MjSpec. Así la misma línea puede tener más de una disposición sin tocar el código.

Regla que se verifica al cargar: cada robot tiene dentro de su zona de trabajo el final de
la cinta que lo alimenta (donde están el tope y la cola).
"""

from __future__ import annotations

import dataclasses
import json
import math
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import mujoco
import numpy as np

from linea.cinematica.brazos import Paletizador, Scara
from linea.cinematica.delta import Delta, FueraDeAlcance

# grupos de colisión (contype/conaffinity): lo fijo choca con las piezas; la paleta del
# empujador choca solo con las piezas, no con las cintas que tiene debajo
FIJO = 1
PALETA = 2
PIEZA = FIJO | PALETA

GRIS_CINTA = [0.12, 0.13, 0.14, 1.0]
AZUL_CINTA = [0.10, 0.17, 0.26, 1.0]        # banda de los tramos rápidos de la controladora
ACERO = [0.70, 0.72, 0.75, 1.0]
GRIS_MOTOR = [0.30, 0.33, 0.37, 1.0]
GRIS_ESTRUCTURA = [0.55, 0.58, 0.62, 1.0]
VERDE_ESTACION = [0.11, 0.62, 0.46, 1.0]
GRIS_BRAZO = [0.78, 0.80, 0.83, 1.0]
CARBONO = [0.15, 0.16, 0.18, 1.0]
GOMA = [0.08, 0.08, 0.09, 1.0]
NARANJA_CALOR = [0.85, 0.42, 0.18, 1.0]
GUARDA = [0.62, 0.72, 0.80, 0.28]          # policarbonato de la tolva: deja ver el empujador
LARGO_CON_PATAS = 0.4                      # m: los tramos más cortos se apoyan en los vecinos

MU_PALETA = 0.15         # fricción de la cara de la compuerta contra las cajas
DESNIVEL = (0.00019, 0.001) # m que cada cinta de abajo va por debajo de la anterior
DESNIVEL_C4 = (0.00004, 0.00006)     # m, ídem C4. Acá una caja puede parar a caballo de la junta: desde 0,1 mm queda vibrando
# grupo de geoms de las paletas de los empujadores del retorno: los haces no lo ven (la paleta
# en reposo queda donde está el emisor del sensor de la zona)
GRUPO_PALETAS = 3


@dataclass(frozen=True)
class Tramo:
    """Un tramo de cinta recto: avanza de `desde` a `hasta`."""

    nombre: str
    desde: np.ndarray        # m, (x, y)
    hasta: np.ndarray        # m, (x, y)
    ancho: float             # m
    z: float | None = None   # m, altura de la cara de arriba; None: la de todas las cintas
    banda: float | None = None       # m, ancho de la banda si es más angosta que el bastidor

    # cached_property escribe en el __dict__ de la instancia, así que anda con frozen; se
    # calculan una vez porque el bucle de simulación los pide en cada paso
    @cached_property
    def largo(self) -> float:
        return float(np.linalg.norm(self.hasta - self.desde))

    @cached_property
    def direccion(self) -> np.ndarray:
        return (self.hasta - self.desde) / self.largo

    @property
    def angulo(self) -> float:
        d = self.direccion
        return math.atan2(d[1], d[0])

    def avance(self, punto) -> float:
        """Coordenada a lo largo del tramo (m desde `desde`) de un punto del plano."""
        return float(np.dot(np.asarray(punto)[:2] - self.desde, self.direccion))


@dataclass(frozen=True)
class Sensor:
    nombre: str
    cinta: str
    pos: np.ndarray          # m, (x, y): el haz cruza la cinta por acá, perpendicular al avance
    altura: float = 0.005    # m sobre la cinta
    # fotocélula que mira hacia abajo desde arriba de la cinta, donde a los costados no hay lugar para el
    # emisor y el receptor. Es el lado del que cuelga: 1 a la izquierda del avance, -1 a la derecha
    desde_arriba: int = 0


@dataclass(frozen=True)
class Empujador:
    cinta: str
    pos: np.ndarray          # m, centro de la paleta en reposo (x, y sobre el eje de la cinta)
    largo: float             # m, paleta a lo largo de la cinta
    alto: float              # m
    carrera: float           # m
    t_salida: float          # s que tarda en salir toda la carrera (y lo mismo en volver)
    t_espera: float          # s que queda afuera
    hacia: np.ndarray        # vector unitario en el plano
    # donde no entra el cilindro común con su poste: uno delgado, tomado por el frente. m: cuánto va corrido del centro de
    # la paleta a lo largo de la cinta, largo y radio
    delgado: tuple[float, float, float] | None = None
    poste: float = 0.06      # m, del borde de la cinta al eje del poste del cilindro común


@dataclass(frozen=True)
class Compuerta:
    """Paleta que baja delante de las cajas y las retiene; sube para liberarlas."""

    cinta: str
    cara: np.ndarray         # m, (x, y) sobre el eje de la cinta: la cara contra la que se apoya la caja
    espesor: float           # m, de la paleta a lo largo de la cinta
    alto: float              # m
    luz: float               # m entre la paleta cerrada y la cinta
    carrera: float           # m que sube para abrir
    t_mov: float             # s que tarda en abrir o en cerrar


@dataclass(frozen=True)
class VolteadorD:
    """L de dedos que pone las cajas de canto girando 90° alrededor de su esquina, a los costados de
    una cinta de banda angosta (`plc/volteador.py`)."""

    cinta: str
    esquina: np.ndarray      # m, (x, y): el eje de giro, donde está la cara de los dedos parados
    base: float              # m, dedos sobre los que llega acostada
    frente: float            # m, dedos contra los que se detiene; al final quedan debajo de la caja
    rampa: float             # m/s², de su cinta
    t_giro: float            # s
    t_vuelta: float          # s


@dataclass(frozen=True)
class AgrupadoraD:
    """Modo pack: el carril donde se junta cada fila, la cinta donde se arma el grupo, el túnel y la cinta de
    revisión, que termina en C1 (`plc/agrupadora.py` y `plc/revision.py`). El empujador que junta es
    `empujadores["agrupador"]` y el que rechaza packs, `empujadores["pack"]`."""

    carril: str
    grupo: str
    tunel: str
    revision: str
    rampa_carril: float      # m/s²
    rampa: float             # m/s², de la cinta del grupo, la del túnel y la de revisión
    tope: Compuerta          # retiene el grupo; sube para entregarlo
    camara: np.ndarray       # m, (x, y): dónde ve el pack la cámara de la revisión
    alto_tunel: float        # m sobre la cinta


@dataclass(frozen=True)
class Pulmon:
    """Mesa fija de espera del delta, con la cara de arriba a la altura de las cintas."""

    x: tuple[float, float]
    y: tuple[float, float]
    lugares: tuple[np.ndarray, ...]      # centros (x, y), en fila a lo largo de x

    @property
    def paso(self) -> float:
        return (self.x[1] - self.x[0]) / len(self.lugares)


@dataclass(frozen=True)
class Acumuladora:
    """Cinta de acumulación sin presión: una recta partida en zonas iguales, cada una con su
    motor (un tramo de cinta propio) y un sensor de haz cerca de su final."""

    recta: Tramo                         # la cinta entera, de la primera zona a la última
    zonas: tuple[str, ...]               # nombres de los tramos, en el sentido de avance
    sensores: tuple[str, ...]            # nombre del sensor de cada zona
    pos_sensores: tuple[float, ...]      # m, avance de cada sensor en la recta
    rampa: float                         # m/s², aceleración de los motores al arrancar y al parar


@dataclass(frozen=True)
class Retorno:
    """Cinta de retorno de las cajas que sobran: un solo motor; frena cuando la primera queda
    con su frente en C1 (el borde +x) `frente_antes` antes del sensor de la zona de reingreso,
    así cae entera entre dos sensores (el PLC la sigue por encoder desde que la desviaron)."""

    cinta: str
    frente_antes: float                  # m antes del sensor de la zona de reingreso
    rampa: float                         # m/s²
    zona_reingreso: int                  # zona de C1 donde cae la caja que vuelve


@dataclass(frozen=True)
class Guia:
    separacion: float                    # m entre las caras de las dos guías
    alto: float                          # m
    lados: tuple[int, ...] = (1, -1)     # +1: a la izquierda del avance; -1: a la derecha
    aberturas: tuple[tuple[int, float, float], ...] = ()     # (lado, avance desde, avance hasta), m
    embudo: tuple[float, float] | None = None                # m: largo de la boca antes de la cinta y cuánto se abre de cada lado


@dataclass(frozen=True)
class Zona:
    nombre: str
    centro: np.ndarray
    radio: float
    alimenta: str


@dataclass(frozen=True)
class Elevadores:
    """Los dos elevadores que pasan las bandejas entre C2 y la cinta de vuelta, que corre debajo."""
    x_baja: float            # m, centro de la bandeja contra el tope del que baja (lado del SCARA)
    x_sube: float            # m, ídem el que sube (lado del delta)
    arrimo: float            # m antes del tope donde la deja el indexado; el resto lo hace el arrimo
    v_arrimo: float          # m/s
    ancho: float             # m
    t_mov: float             # s


@dataclass(frozen=True)
class BandejasD:
    """Puestos de armado entre C1 y C2, bajo el delta; la torre que los abastece y el apilador, en la otra punta de C2.

    En cada estación, dos rieles con rodillos sostienen una bandeja por sus alas; en los puestos y en el apilador, un
    empujador la pasa de costado entre los rieles y C2. Una horquilla las sube y las baja desde la cinta inferior,
    que son tres tramos: "reposicion", "torre" y "reparto"."""
    centros: tuple[float, ...]       # m, x de cada puesto, en el sentido de avance de C2
    torre: float                     # m, x de la torre
    espera: float                    # m, x donde espera la pila nueva
    apilador: float                  # m, x del apilador
    puesto_scara: float              # m, x del lugar de C2 donde toma el SCARA
    y: float                         # m, centro de todas las estaciones y de la cinta inferior
    z_torre: float                   # m, apoyo de la última bandeja de la torre
    tope: int                        # bandejas de una pila completa del apilador
    minimo: int                      # las que tiene que haber juntado para ir a reponer
    aviso: int                       # con cuántas en la torre suena la alerta
    en_torre: int                    # bandejas de la torre al arrancar
    apiladas: int                    # y del apilador
    ala: float                       # m que sobresale la tapa de la bandeja en cada punta
    alto_ala: float                  # m
    riel: tuple[float, float]        # m: grosor y alto
    luz_riel: float                  # m entre el riel cerrado y la base de la bandeja: al cerrarse la centran
    apertura: float                  # m que se abre cada riel
    escalon: float                   # m que baja la bandeja al pasar de los rieles a C2, y de C2 al apilador
    hundida: float                   # m que baja la horquilla por debajo de la cinta inferior
    reposicion: tuple[float, float, float]   # esa cinta: m/s, m/s² y m/s en el arrimo
    reparto: tuple[float, float, float]


@dataclass(frozen=True)
class FormadoraD:
    """Túnel que arma la caja de envío desde una plancha, y el cargador de planchas al costado."""
    largo: float             # m
    techo: tuple[float, float]       # m sobre la cinta: cara de abajo y de arriba del techo
    t_forma: float           # s
    cargador: np.ndarray     # m, centro de la pila de planchas en el plano
    luz: float               # m entre la plancha que lleva el carro y la cinta
    despegue: float          # m que baja la pila después de que el carro toma la de arriba
    t_carro: float           # s
    t_cargador: float        # s


@dataclass(frozen=True)
class TransportadorPalets:
    """Transportador de cadenas en +x: pila de vacíos, estación del paletizador y salida."""
    alto: float              # m, cara de las cadenas
    paso: float              # m entre puestos
    t_paso: float            # s
    t_baja: float            # s que tarda la pila en bajar un palet


@dataclass(frozen=True)
class Disposicion:
    nombre: str
    z_cinta: float
    espesor: float
    cintas: dict[str, Tramo]
    balanza: str
    camara1: np.ndarray
    sensores: dict[str, Sensor]
    empujador: Empujador
    tolva: tuple[float, float, float, float, float, float]   # x0, x1, y0, y1, z piso, alto pared
    topes: dict[str, float]                                   # cinta -> alto del tope
    guias: dict[str, Guia]                                    # cinta -> guías laterales
    zonas: dict[str, Zona]
    palet: tuple[float, float, float, float]
    config: dict
    compuerta: Compuerta | None = None
    delta: Delta | None = None
    # cámara 2, sobre C1: vuelve a medir la pose después del paso desde la salida (más rápida)
    camara2: np.ndarray | None = None
    # pase entre dos cintas seguidas: (radio de la barra de punta, luz entre las dos bandas), m
    pase: tuple[float, float] | None = None
    pulmon: Pulmon | None = None
    # cámara 3, cenital sobre la zona del delta: vuelve a medir las cajas quietas en la cola
    camara3: tuple[float, float, float, float] | None = None     # campo x0, x1, y0, y1
    periodo_camara3: float = 0.05                                 # s entre imágenes
    # ruido de la pose que informan las cámaras: desvío estándar del centro (m, por eje) y del giro (rad)
    ruido_camaras: tuple[float, float] = (0.0, 0.0)
    resolucion_encoder: float = 0.0     # m por pulso de los encoders de los tramos
    portico_delta: tuple[float, float, float, float, float] | None = None   # x0, x1, y0, y1, alto
    acumuladoras: dict[str, Acumuladora] = field(default_factory=dict)
    # empujadores de la cinta de retorno ("desvio" y "reingreso") y el retorno mismo
    empujadores: dict[str, Empujador] = field(default_factory=dict)
    retorno: Retorno | None = None
    # chapas fijas a la altura de las cintas que cubren la luz entre dos cintas: x0, x1, y0, y1
    puentes: tuple[tuple[float, float, float, float], ...] = ()
    mu_deslizante: dict[str, float] = field(default_factory=dict)      # fricción de los topes y puentes pulidos
    # final de la línea (solo si el universo encajona)
    scara: Scara | None = None
    paletizador: Paletizador | None = None
    r_ventosa_scara: float = 0.018                      # m, radio de sus ventosas
    cerradora: tuple[float, float] | None = None        # m: largo del túnel, alto sobre la caja
    alto_palet: float = 0.0                             # m
    elevadores: Elevadores | None = None
    formadora: FormadoraD | None = None
    transportador: TransportadorPalets | None = None
    volteador: VolteadorD | None = None
    bandejas: BandejasD | None = None        # los puestos donde el delta arma varios kits a la vez
    agrupadora: AgrupadoraD | None = None
    tolva_packs: tuple[float, float, float, float, float, float] | None = None      # como `tolva`: los packs rechazados

    def recta(self, nombre: str) -> Tramo:
        """La cinta entera: la recta de una acumuladora o el tramo de una cinta común."""
        a = self.acumuladoras.get(nombre)
        return a.recta if a is not None else self.cintas[nombre]


def _cargar_delta(c: dict, zona_radio: float) -> Delta:
    """El radio de la zona de trabajo es el de la zona "delta" de la planta."""
    lim = c["limites_brazo_deg"]
    return Delta(
        base=_mm(c["base_mm"]), giro_base=math.radians(c["giro_base_deg"]),
        radio_base=c["radio_base_mm"] / 1000, radio_plataforma=c["radio_plataforma_mm"] / 1000,
        brazo=c["brazo_mm"] / 1000, antebrazo=c["antebrazo_mm"] / 1000,
        separacion=c["separacion_antebrazo_mm"] / 1000,
        largo_ventosa=c["ventosa_mm"]["largo"] / 1000, diametro_ventosa=c["ventosa_mm"]["diametro"] / 1000,
        limites_brazo=(math.radians(lim[0]), math.radians(lim[1])), cono_max=math.radians(c["cono_max_deg"]),
        zona_radio=zona_radio, zona_z=(c["zona_z_mm"][0] / 1000, c["zona_z_mm"][1] / 1000),
    )


def _quat_eje(eje) -> list[float]:
    """Cuaternión (w, x, y, z) que lleva el eje z local a `eje`, horizontal (rodillos)."""
    ex, ey = float(eje[0]), float(eje[1])
    # 90° alrededor de z × eje, el eje horizontal perpendicular a `eje`
    ax, ay = -ey, ex
    n = math.hypot(ax, ay)
    return [math.cos(math.pi / 4), ax / n * math.sin(math.pi / 4), ay / n * math.sin(math.pi / 4), 0.0]


def _mm(v) -> np.ndarray:
    return np.asarray(v, dtype=float) / 1000.0


def _leer(ruta: Path) -> dict:
    """El JSON de la disposición. Con "base", parte de ese archivo (de la misma carpeta) y cambia
    solo lo que trae, clave por clave."""
    cfg = json.loads(ruta.read_text(encoding="utf-8"))
    if "base" not in cfg:
        return cfg

    def mezclar(a: dict, b: dict) -> dict:
        # una clave en null saca la de la base
        out = {**a, **{k: mezclar(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
                       for k, v in b.items()}}
        return {k: v for k, v in out.items() if v is not None}
    return mezclar(_leer(ruta.parent / cfg.pop("base")), cfg)


def cargar(ruta: str | Path) -> Disposicion:
    cfg = _leer(Path(ruta))
    cintas: dict[str, Tramo] = {}
    sensores = {n: Sensor(n, s["cinta"], _mm(s["pos_mm"]), s.get("altura_mm", 5) / 1000, int(s.get("desde_arriba_lado", 0)))
                for n, s in cfg["sensores"].items()}
    acumuladoras = {}
    for n, c in cfg["cintas"].items():
        recta = Tramo(n, _mm(c["desde_mm"]), _mm(c["hasta_mm"]), c["ancho_mm"] / 1000,
                      c["z_mm"] / 1000 if "z_mm" in c else None, c["banda_mm"] / 1000 if "banda_mm" in c else None)
        if "zonas" not in c:
            cintas[n] = recta
            continue
        # acumuladora: la recta se parte en zonas iguales, cada una un tramo con su motor
        z = c["zonas"]
        k_z = int(z["cantidad"])
        largo = recta.largo / k_z
        antes = z["sensor_antes_del_fin_mm"] / 1000
        baja = z.get("baja_mm", 0) / 1000          # cada zona, más baja que la cinta de la que recibe
        nombres, ns, pos = [], [], []
        for k in range(k_z):
            nz = f"{n}_z{k + 1:02d}"
            cintas[nz] = Tramo(nz, recta.desde + recta.direccion * largo * k,
                               recta.desde + recta.direccion * largo * (k + 1), recta.ancho,
                               cfg["z_cinta_mm"] / 1000 - baja * (k + 1) if baja else None)
            s_k = largo * (k + 1) - antes
            sensores[f"s_{nz}"] = Sensor(f"s_{nz}", nz, recta.desde + recta.direccion * s_k)
            nombres.append(nz)
            ns.append(f"s_{nz}")
            pos.append(s_k)
        acumuladoras[n] = Acumuladora(recta, tuple(nombres), tuple(ns), tuple(pos), float(z["rampa_m_s2"]))
    e = cfg["empujador"]
    p = cfg["palet_mm"]
    disp = Disposicion(
        nombre=cfg["nombre"],
        z_cinta=cfg["z_cinta_mm"] / 1000,
        espesor=cfg["espesor_cinta_mm"] / 1000,
        pase=(cfg["pase_mm"]["radio_punta"] / 1000, cfg["pase_mm"]["luz"] / 1000) if "pase_mm" in cfg else None,
        cintas=cintas,
        balanza=cfg["balanza"],
        camara1=_mm(cfg["camara1_mm"]),
        camara2=_mm(cfg["camara2_mm"]) if "camara2_mm" in cfg else None,
        pulmon=_cargar_pulmon(cfg["pulmon"]) if "pulmon" in cfg else None,
        camara3=(tuple(v / 1000 for v in (*cfg["camara3"]["campo_mm"]["x"], *cfg["camara3"]["campo_mm"]["y"]))
                 if "camara3" in cfg else None),
        periodo_camara3=1.0 / cfg["camara3"]["hz"] if "camara3" in cfg else 0.05,
        ruido_camaras=(cfg.get("camaras_ruido", {}).get("posicion_mm", 0.0) / 1000,
                       math.radians(cfg.get("camaras_ruido", {}).get("giro_deg", 0.0))),
        resolucion_encoder=cfg.get("encoder_mm_por_pulso", 0.0) / 1000,
        sensores=sensores,
        acumuladoras=acumuladoras,
        empujador=_cargar_empujador(e),
        tolva=_cargar_tolva(cfg["tolva_rechazo"]),
        tolva_packs=_cargar_tolva(cfg["tolva_packs"]) if "tolva_packs" in cfg else None,
        topes={n: v["alto_mm"] / 1000 for n, v in cfg["topes"].items()},
        guias={n: Guia(v["separacion_mm"] / 1000, v["alto_mm"] / 1000, tuple(v.get("lados", (1, -1))),
                       tuple((int(a["lado"]), a["avance_mm"][0] / 1000, a["avance_mm"][1] / 1000)
                             for a in v.get("aberturas", ())),
                       (v["embudo_mm"]["largo"] / 1000, v["embudo_mm"]["boca"] / 1000) if "embudo_mm" in v else None)
               for n, v in cfg.get("guias", {}).items()},
        empujadores={n: _cargar_empujador(v) for n, v in cfg.get("empujadores", {}).items()},
        puentes=tuple((v["x_mm"][0] / 1000, v["x_mm"][1] / 1000, v["y_mm"][0] / 1000, v["y_mm"][1] / 1000)
                      for v in cfg.get("puentes", ())),
        mu_deslizante={**{f"tope_{n}": float(v["mu"]) for n, v in cfg["topes"].items() if "mu" in v},
                       **{f"puente_{k}": float(v["mu"]) for k, v in enumerate(cfg.get("puentes", ())) if "mu" in v}},
        retorno=None if "retorno" not in cfg else Retorno(
            "retorno", cfg["retorno"]["frente_antes_del_sensor_mm"] / 1000, float(cfg["retorno"]["rampa_m_s2"]),
            int(cfg["retorno"]["zona_reingreso"])),
        zonas={n: Zona(n, _mm(z["centro_mm"]), z["radio_mm"] / 1000, z["alimenta"]) for n, z in cfg["zonas"].items()},
        palet=(p["x"][0] / 1000, p["x"][1] / 1000, p["y"][0] / 1000, p["y"][1] / 1000),
        config=cfg,
        compuerta=None if "compuerta" not in cfg else _cargar_compuerta(cfg["compuerta"], cfg["compuerta"]["cinta"]),
    )
    if "delta" in cfg:
        zona = disp.zonas.get("delta")
        po = cfg["delta"]["portico_mm"]
        disp = dataclasses.replace(
            disp, delta=_cargar_delta(cfg["delta"], zona.radio if zona else 0.0),
            portico_delta=(po["x"][0] / 1000, po["x"][1] / 1000, po["y"][0] / 1000, po["y"][1] / 1000,
                           po["alto"] / 1000))
    if "scara" in cfg:
        s, r, ce = cfg["scara"], cfg["paletizador"], cfg["cerradora"]
        disp = dataclasses.replace(
            disp,
            scara=Scara((s["base_mm"][0] / 1000, s["base_mm"][1] / 1000, 0.0), s["eslabones_mm"][0] / 1000,
                        s["eslabones_mm"][1] / 1000, int(s["codo"]), s["z_brazos_mm"] / 1000),
            paletizador=Paletizador(tuple(v / 1000 for v in r["base_mm"]), r["eslabones_mm"][0] / 1000,
                                    r["eslabones_mm"][1] / 1000, r["muneca_mm"] / 1000),
            r_ventosa_scara=s.get("ventosa_mm", 36) / 2000,
            cerradora=(ce["largo_mm"] / 1000, ce["alto_mm"] / 1000),
            alto_palet=p["alto"] / 1000)
        e, f, tp = cfg.get("elevadores"), cfg["formadora"], cfg["transportador_palets"]
        disp = dataclasses.replace(
            disp,
            elevadores=None if e is None else Elevadores(
                e["x_baja_mm"] / 1000, e["x_sube_mm"] / 1000, e["arrimo_mm"] / 1000, float(e["v_arrimo_m_s"]), e["ancho_mm"] / 1000, float(e["t_mov_s"])),
            formadora=FormadoraD(f["largo_mm"] / 1000, (f["techo_mm"][0] / 1000, f["techo_mm"][1] / 1000),
                                 float(f["t_forma_s"]), _mm(f["cargador_mm"]), f["luz_plancha_mm"] / 1000,
                                 f["despegue_mm"] / 1000, float(f["t_carro_s"]), float(f["t_cargador_s"])),
            transportador=TransportadorPalets(tp["alto_mm"] / 1000, tp["paso_mm"] / 1000, float(tp["t_paso_s"]),
                                              float(tp["t_baja_pila_s"])))
    if "volteador" in cfg:
        v = cfg["volteador"]
        disp = dataclasses.replace(disp, volteador=VolteadorD(
            v["cinta"], _mm(v["esquina_mm"]), v["base_mm"] / 1000, v["frente_mm"] / 1000, float(v["rampa_m_s2"]),
            v["t_giro_ms"] / 1000, v["t_vuelta_ms"] / 1000))
    if "agrupadora" in cfg:
        a = cfg["agrupadora"]
        disp = dataclasses.replace(disp, agrupadora=AgrupadoraD(
            a["carril"], a["grupo"], a["tunel"], a["revision"], float(a["rampa_carril_m_s2"]), float(a["rampa_m_s2"]),
            _cargar_compuerta(a["tope"], a["grupo"]), _mm(a["camara_mm"]), a["alto_tunel_mm"] / 1000))
    if "bandejas" in cfg:
        t = cfg["bandejas"]
        mm = lambda *n: [t[f"{k}_mm"] / 1000 for k in n]      # noqa: E731
        marcha = lambda n: tuple(float(t[n][k]) for k in ("velocidad_m_s", "aceleracion_m_s2", "arrimo_m_s"))      # noqa: E731
        disp = dataclasses.replace(disp, bandejas=BandejasD(
            tuple(v / 1000 for v in t["puestos_x_mm"]), *mm("torre_x", "espera_x", "apilador_x", "puesto_scara_x", "y", "torre_z"),
            *(int(t[k]) for k in ("tope", "minimo", "aviso", "en_torre", "apiladas")), *mm("ala", "alto_ala"),
            tuple(v / 1000 for v in t["riel_mm"]), *mm("luz_riel", "apertura", "escalon", "hundida"), marcha("reposicion"), marcha("reparto")))
    verificar(disp)
    return disp


def _cargar_compuerta(c: dict, cinta: str) -> Compuerta:
    return Compuerta(cinta, _mm(c["cara_mm"]), c["espesor_mm"] / 1000, c["alto_mm"] / 1000, c["luz_mm"] / 1000,
                     c["carrera_mm"] / 1000, c["t_mov_ms"] / 1000)


def _cargar_tolva(t: dict) -> tuple[float, float, float, float, float, float]:
    return tuple(v / 1000 for v in (*t["x_mm"], *t["y_mm"], t["piso_mm"], t["alto_pared_mm"]))


def _cargar_empujador(e: dict) -> Empujador:
    hacia = np.asarray(e["empuja_hacia"], dtype=float)
    return Empujador(e["cinta"], _mm(e["pos_mm"]), e["largo_mm"] / 1000, e["alto_mm"] / 1000,
                     e["carrera_mm"] / 1000, e["t_salida_ms"] / 1000, e["t_espera_ms"] / 1000,
                     hacia / np.linalg.norm(hacia), tuple(v / 1000 for v in e["cilindro_delgado_mm"]) if "cilindro_delgado_mm" in e else None,
                     e.get("poste_mm", 60) / 1000)


def _cargar_pulmon(c: dict) -> Pulmon:
    x0, x1 = (v / 1000 for v in c["x_mm"])
    y0, y1 = (v / 1000 for v in c["y_mm"])
    n = int(c["lugares"])
    paso = (x1 - x0) / n
    return Pulmon((x0, x1), (y0, y1), tuple(np.array([x0 + paso * (k + 0.5), (y0 + y1) / 2]) for k in range(n)))


def verificar(disp: Disposicion) -> None:
    """Errores de armado que conviene atrapar al cargar, no en la simulación."""
    if disp.compuerta is not None and not {"sa", "s0"} <= set(disp.sensores):
        raise ValueError(f"disposición {disp.nombre}: la compuerta necesita los sensores sa (antes) y s0 (después)")
    otras = [disp.compuerta.cinta] if disp.compuerta is not None else []
    for n in [disp.balanza, disp.empujador.cinta, *otras, *(s.cinta for s in disp.sensores.values())]:
        if n not in disp.cintas:
            raise ValueError(f"disposición {disp.nombre}: no hay una cinta {n!r}")
    for n in [*disp.topes, *disp.guias]:
        if n not in disp.cintas and n not in disp.acumuladoras:
            raise ValueError(f"disposición {disp.nombre}: no hay una cinta {n!r}")
    for n, e in disp.empujadores.items():
        if e.cinta not in disp.cintas and e.cinta not in disp.acumuladoras:
            raise ValueError(f"disposición {disp.nombre}: el empujador {n} va en {e.cinta!r}, que no existe")
    if disp.retorno is not None:
        if disp.retorno.cinta not in disp.cintas or not {"desvio", "reingreso"} <= set(disp.empujadores):
            raise ValueError(f"disposición {disp.nombre}: el retorno necesita la cinta \"retorno\" y los "
                             f"empujadores desvio y reingreso")
        if "c1" not in disp.acumuladoras or not 0 <= disp.retorno.zona_reingreso < len(disp.acumuladoras["c1"].zonas):
            raise ValueError(f"disposición {disp.nombre}: el retorno vuelve a una zona de C1 que no existe")
    if disp.volteador is not None:
        v = disp.volteador
        if v.cinta not in disp.cintas or not {"v_entrada", "v_tope", "v_de_canto"} <= set(disp.sensores):
            raise ValueError(f"disposición {disp.nombre}: el volteador necesita su cinta y los sensores v_entrada, v_tope y v_de_canto")
        t = disp.cintas[v.cinta]
        s = t.avance(v.esquina)
        if s - v.base < 0 or s + v.frente > t.largo or t.banda is None or t.banda / 2 > Y_DEDOS - ANCHO_DEDO / 2 - 0.001:
            raise ValueError(f"disposición {disp.nombre}: la L del volteador no entra a los costados de su cinta")
    if disp.bandejas is not None:
        _verificar_bandejas(disp)
    if disp.agrupadora is not None:
        a = disp.agrupadora
        if not {a.carril, a.grupo, a.tunel, a.revision} <= set(disp.cintas) or not {"g_fila", "g_tope", "t_llega", "r_pack", "r_fila", "s3"} <= set(disp.sensores) \
                or not {"agrupador", "pack"} <= set(disp.empujadores) or a.carril not in disp.topes or disp.tolva_packs is None:
            raise ValueError(f"disposición {disp.nombre}: la agrupadora necesita sus cuatro cintas, el tope del carril, los empujadores "
                             f"agrupador y pack, la tolva de packs y los sensores g_fila, g_tope, t_llega, r_pack, r_fila y s3")
        g, t, r = (disp.cintas[n] for n in (a.grupo, a.tunel, a.revision))
        if not (np.allclose(g.hasta, t.desde) and np.allclose(t.hasta, r.desde) and np.allclose(r.hasta, disp.recta("c1").desde)):
            raise ValueError(f"disposición {disp.nombre}: la cinta del grupo, el túnel, la revisión y C1 van una detrás de otra")
        if not 0 < g.avance(a.tope.cara) < g.largo - a.tope.espesor or disp.cintas[a.carril].largo < g.avance(a.tope.cara):
            raise ValueError(f"disposición {disp.nombre}: el tope del grupo va sobre su cinta")
    for a in disp.acumuladoras.values():
        if min(np.diff([0.0, *a.pos_sensores])) <= 0 or a.rampa <= 0:
            raise ValueError(f"disposición {disp.nombre}: zonas mal definidas en {a.recta.nombre!r}")
    for z in disp.zonas.values():
        if z.alimenta not in disp.cintas and z.alimenta not in disp.acumuladoras:
            raise ValueError(f"zona {z.nombre}: no hay una cinta {z.alimenta!r}")
        fin = disp.recta(z.alimenta).hasta
        if disp.bandejas is not None and z.nombre == "scara":       # después de su puesto, C2 sigue hasta el apilador
            fin = np.array([disp.bandejas.puesto_scara, fin[1]])
        dist = float(np.linalg.norm(fin - z.centro))
        if dist > z.radio:
            raise ValueError(
                f"zona {z.nombre}: el final de {z.alimenta} queda a {dist * 1000:.0f} mm del centro, "
                f"fuera del alcance de {z.radio * 1000:.0f} mm"
            )
    if disp.delta is not None:
        _verificar_delta(disp)
    if disp.pulmon is not None:
        zona = disp.zonas.get("delta")
        if zona is None:
            raise ValueError(f"disposición {disp.nombre}: el pulmón es del delta y no hay zona \"delta\"")
        pu = disp.pulmon
        for px in pu.x:
            for py in pu.y:
                if np.linalg.norm(np.array([px, py]) - zona.centro) > zona.radio:
                    raise ValueError(f"disposición {disp.nombre}: la esquina ({px:.3f}, {py:.3f}) del pulmón "
                                     f"queda fuera del alcance del delta")
        for t in disp.cintas.values():
            lat = np.array([-t.direccion[1], t.direccion[0]])
            for px in pu.x:
                for py in pu.y:
                    q = np.array([px, py])
                    if 0 <= t.avance(q) <= t.largo and abs(np.dot(q - t.desde, lat)) < t.ancho / 2 + 0.02:
                        raise ValueError(f"disposición {disp.nombre}: el pulmón se mete en la cinta {t.nombre}")


def _verificar_bandejas(disp: Disposicion) -> None:
    t, c2 = disp.bandejas, disp.cintas["c2"]
    abajo = [disp.cintas.get(n) for n in ("reposicion", "torre", "reparto")]
    if disp.delta is None or disp.pulmon is not None or disp.elevadores is not None or any(c is None or c.z is None for c in abajo):
        raise ValueError(f"disposición {disp.nombre}: los puestos de bandejas son del delta, reemplazan al pulmón y a los elevadores, y "
                         f"necesitan las cintas \"reposicion\", \"torre\" y \"reparto\" con su altura")
    paso = np.diff(t.centros) * c2.direccion[0]
    if len(t.centros) < 2 or np.ptp(paso) > 1e-9 or paso[0] <= 0:
        raise ValueError(f"disposición {disp.nombre}: los puestos van a la misma distancia uno de otro, en el sentido de C2")
    paso = float(paso[0])
    n = [(x - t.centros[0]) * c2.direccion[0] / paso for x in (t.puesto_scara, t.apilador)]
    if any(abs(v - round(v)) > 1e-6 for v in n) or round(n[1]) != round(n[0]) + 1 or round(n[0]) < len(t.centros):
        raise ValueError(f"disposición {disp.nombre}: el SCARA y el apilador van en dos lugares seguidos de C2, después de los puestos")
    a, b, c = abajo
    if any(abs(x.desde[1] - t.y) + abs(x.hasta[1] - t.y) > 1e-9 or x.direccion[0] * c2.direccion[0] >= 0 for x in abajo) \
            or not np.allclose(a.hasta, b.desde) or not np.allclose(b.hasta, c.desde):
        raise ValueError(f"disposición {disp.nombre}: las tres cintas de abajo van seguidas, por el centro de los puestos y al revés que C2")
    if any(not DESNIVEL[0] <= x.z - y.z <= DESNIVEL[1] for x, y in ((a, b), (b, c))):
        raise ValueError(f"disposición {disp.nombre}: cada cinta de abajo va entre {1000 * DESNIVEL[0]:g} y {1000 * DESNIVEL[1]:g} mm más baja que la "
                         f"anterior: a la misma altura, la bandeja choca con el canto de la siguiente y se tuerce")
    if abs(b.avance(np.array([t.torre, t.y])) - b.largo / 2) > 1e-9 or not 0 < a.avance(np.array([t.apilador, t.y])) < a.avance(np.array([t.espera, t.y])) < a.largo \
            or not all(0 < c.avance(np.array([x, t.y])) < c.largo for x in t.centros):
        raise ValueError(f"disposición {disp.nombre}: la torre va en el centro de su cinta; el apilador y la espera, en la de reposición, y los "
                         f"puestos, en la de reparto")
    if t.luz_riel >= t.ala or t.luz_riel + t.apertura <= t.ala:
        raise ValueError(f"disposición {disp.nombre}: cerrados, los rieles toman las alas de la bandeja; abiertos, la dejan pasar")


def _verificar_delta(disp: Disposicion) -> None:
    """El delta está centrado en su zona y alcanza todo el cilindro de trabajo: el borde y el
    eje, arriba y abajo, sin pasar los límites de los brazos ni de las rótulas."""
    d = disp.delta
    zona = disp.zonas.get("delta")
    if zona is None:
        raise ValueError(f"disposición {disp.nombre}: el delta necesita la zona \"delta\" en la planta")
    if np.linalg.norm(d.base[:2] - zona.centro) > 1e-6:
        raise ValueError(f"disposición {disp.nombre}: la base del delta no está en el centro de su zona")
    for z in d.zona_z:
        puntos = [d.base[:2]] + [d.base[:2] + d.zona_radio * np.array([math.cos(a), math.sin(a)])
                                for a in np.linspace(0, 2 * math.pi, 36, endpoint=False)]
        for p in puntos:
            try:
                d.ik([p[0], p[1], z])
            except FueraDeAlcance as e:
                raise ValueError(f"disposición {disp.nombre}: el delta no alcanza ({p[0]:.3f}, {p[1]:.3f}, {z:.3f}): {e}") from e


def armar(spec: mujoco.MjSpec, disp: Disposicion) -> dict[str, int | str]:
    """Agrega al mundo las cintas, la balanza, el tope, la tolva de rechazo, los sensores,
    el pórtico de la cámara 1 y el empujador. Devuelve los nombres de lo que el simulador
    necesita encontrar después de compilar."""
    w = spec.worldbody
    zc, esp = disp.z_cinta, disp.espesor

    def caja_fija(nombre, centro, medias, angulo=0.0, rgba=GRIS_ESTRUCTURA, choca=True, **kw):
        g = w.add_geom(
            name=nombre, type=mujoco.mjtGeom.mjGEOM_BOX, pos=list(map(float, centro)),
            size=list(map(float, medias)), rgba=rgba,
            quat=[math.cos(angulo / 2), 0.0, 0.0, math.sin(angulo / 2)],
            contype=FIJO if choca else 0, conaffinity=FIJO if choca else 0, **kw,
        )
        return g

    rapidos = set(disp.config.get("controladora", []))
    en_zonas = {n for a in disp.acumuladoras.values() for n in a.zonas}      # las patas van a lo largo de la recta entera
    z_comun = zc
    for t in disp.cintas.values():
        zc = z_comun if t.z is None else t.z
        centro = (t.desde + t.hasta) / 2
        banda = t.ancho if t.banda is None else t.banda
        # pase a la cinta que sigue: cada banda da la vuelta sobre una barra de punta fina y entre
        # las dos queda una luz. La parte plana, que es la que sostiene y arrastra la caja, termina
        # un radio antes: la caja cruza ese hueco apoyada en una sola cinta hasta pisar la otra.
        # Los largos y posiciones del Tramo (los que usa el PLC) van hasta el medio de la luz
        une = [disp.pase is not None and any(o is not t and np.allclose(p, q) for o in disp.cintas.values()
                                             for q in (o.desde, o.hasta)) for p in (t.desde, t.hasta)]
        r_punta, luz = disp.pase if disp.pase is not None else (0.0, 0.0)
        c0, c1 = ((r_punta + luz / 2) if u else 0.0 for u in une)
        plano = centro + t.direccion * (c0 - c1) / 2
        # la cinta: sin fricción, condim 1 y con prioridad (el avance lo pone cinta.py)
        caja_fija(t.nombre, [*plano, zc - esp / 2], [(t.largo - c0 - c1) / 2, banda / 2, esp / 2], t.angulo,
                  rgba=AZUL_CINTA if t.nombre in rapidos else GRIS_CINTA, friction=[0, 0, 0], condim=1, priority=1)
        # rodillos de punta, por donde da la vuelta la banda, y el motor de cada tramo, colgado
        # debajo del bastidor: cada tramo tiene el suyo. Solo se dibujan (no chocan)
        lateral = np.array([-t.direccion[1], t.direccion[0]])
        q_rodillo = _quat_eje(lateral)
        for k, (s, r) in enumerate(((c0, r_punta if une[0] else esp / 2 + 0.001),
                                    (t.largo - c1, r_punta if une[1] else esp / 2 + 0.001))):
            p = t.desde + t.direccion * s
            w.add_geom(name=f"rodillo_{t.nombre}_{k}", type=mujoco.mjtGeom.mjGEOM_CYLINDER,
                       pos=[*map(float, p), zc - (r_punta if une[k] else esp / 2)], quat=q_rodillo,
                       size=[r, banda / 2 + 0.006, 0.0], rgba=ACERO, contype=0, conaffinity=0)
        motor = centro + lateral * (t.ancho / 2 - 0.035)
        caja_fija(f"motor_{t.nombre}", [*motor, zc - esp - 0.04 - 0.035], [min(0.04, t.largo / 4), 0.03, 0.03],
                  t.angulo, rgba=GRIS_MOTOR, choca=False)
        caja_fija(f"bastidor_{t.nombre}", [*plano, zc - esp - 0.02], [(t.largo - c0 - c1) / 2, t.ancho / 2 + 0.012, 0.02],
                  t.angulo, choca=False)
        for k, s in enumerate((0.04, t.largo - 0.04) if t.largo >= LARGO_CON_PATAS and t.nombre not in en_zonas else ()):
            pie = t.desde + t.direccion * s
            if t.nombre in disp.config.get("patas_abiertas", ()):
                # dos parantes a los costados: por debajo pasa otra cinta
                for j, lado in enumerate((1, -1)):
                    caja_fija(f"pata_{t.nombre}_{k}_{j}", [*(pie + lateral * lado * t.ancho / 2), (zc - esp - 0.04) / 2],
                              [0.02, 0.012, (zc - esp - 0.04) / 2], t.angulo, choca=False)
                continue
            caja_fija(f"pata_{t.nombre}_{k}", [*pie, (zc - esp - 0.04) / 2],
                      [0.02, t.ancho / 2 - 0.01, (zc - esp - 0.04) / 2], t.angulo, choca=False)
    zc = z_comun

    # una acumuladora tiene tramos cortos: patas a lo largo de la recta entera
    for n, a in disp.acumuladoras.items():
        t = a.recta
        k_p = max(2, int(t.largo // 0.6) + 1)
        for k, s in enumerate(np.linspace(0.04, t.largo - 0.04, k_p)):
            pie = t.desde + t.direccion * s
            caja_fija(f"pata_{n}_{k}", [*pie, (zc - esp - 0.04) / 2],
                      [0.02, t.ancho / 2 - 0.01, (zc - esp - 0.04) / 2], t.angulo, choca=False)

    for n, alto in disp.topes.items():
        t = disp.recta(n)
        fin = t.hasta + t.direccion * 0.006
        caja_fija(f"tope_{n}", [*fin, zc + alto / 2 - 0.002], [0.006, t.ancho / 2 + 0.01, alto / 2], t.angulo,
                  rgba=VERDE_ESTACION, **_deslizante(disp, f"tope_{n}"))

    # guías laterales: contienen la cola contra el tope, que si no se abre hacia los costados
    # (con aberturas frente a los empujadores del retorno, y del lado que haga falta)
    for n, gu in disp.guias.items():
        t = disp.recta(n)
        lateral = np.array([-t.direccion[1], t.direccion[0]])
        for k, lado in enumerate(gu.lados):
            tramos = [(0.0, t.largo)]
            for la, a0, a1 in gu.aberturas:
                if la != lado:
                    continue
                tramos = [x for s0, s1 in tramos for x in ((s0, min(s1, a0)), (max(s0, a1), s1)) if x[1] - x[0] > 1e-6]
            for j, (s0, s1) in enumerate(tramos):
                p = t.desde + t.direccion * ((s0 + s1) / 2) + lateral * lado * (gu.separacion / 2 + 0.002)
                nombre = f"guia_{n}_{k}" if len(tramos) == 1 else f"guia_{n}_{k}_{j}"
                caja_fija(nombre, [*p, zc + 0.002 + gu.alto / 2], [(s1 - s0) / 2, 0.002, gu.alto / 2], t.angulo,
                          rgba=GRIS_ESTRUCTURA, friction=[0.15, 0.005, 0.0001], priority=1)
            if gu.embudo is not None:
                # la boca, antes del comienzo de la cinta: arrima las cajas que llegan corridas
                largo, boca = gu.embudo
                p = t.desde - t.direccion * (largo / 2) + lateral * lado * (gu.separacion / 2 + 0.002 + boca / 2)
                caja_fija(f"embudo_{n}_{k}", [*p, zc + 0.002 + gu.alto / 2], [math.hypot(largo, boca) / 2, 0.002, gu.alto / 2],
                          t.angulo - lado * math.atan2(boca, largo), rgba=GRIS_ESTRUCTURA, friction=[0.15, 0.005, 0.0001], priority=1)

    # puentes: chapa con la cara de arriba a la altura de las cintas (la caja empujada pasa por
    # encima de la luz entre dos cintas sin inclinarse)
    for k, (px0, px1, py0, py1) in enumerate(disp.puentes):
        caja_fija(f"puente_{k}", [(px0 + px1) / 2, (py0 + py1) / 2, zc - 0.005], [(px1 - px0) / 2, (py1 - py0) / 2, 0.005],
                  rgba=ACERO, **(_deslizante(disp, f"puente_{k}") or {"friction": [0.3, 0.005, 0.0001]}))

    _armar_tolva("tolva", disp.tolva, zc, esp, caja_fija)
    if disp.tolva_packs is not None:
        _armar_tolva("tolva_packs", disp.tolva_packs, zc, esp, caja_fija)

    # sensores de haz: emisor y receptor a los costados de la cinta, solo visuales. Donde la guía
    # tiene una abertura (ahí cruzan las cajas que empuja el retorno), el sensor es réflex y va
    # de un solo lado
    abiertas = []
    for n, gu in disp.guias.items():
        t = disp.recta(n)
        lateral = np.array([-t.direccion[1], t.direccion[0]])
        abiertas += [(t, lateral * la, a0, a1) for la, a0, a1 in gu.aberturas]
    for s in disp.sensores.values():
        t = disp.cintas[s.cinta]
        lateral = np.array([-t.direccion[1], t.direccion[0]])
        if s.desde_arriba:
            _armar_fotocelula(s, t, zc, caja_fija)
            continue
        for k, lado in enumerate((1, -1)):
            p = s.pos + lateral * lado * (t.ancho / 2 + 0.02)
            if any(a0 <= r.avance(s.pos) <= a1 and np.allclose(lat, lateral * lado) and np.dot(s.pos - r.desde, lat) < 1e-6
                   for r, lat, a0, a1 in abiertas if abs(np.dot(s.pos - r.desde, lat)) < r.ancho / 2):
                continue
            # del bastidor de la cinta hasta 5 cm sobre la superficie
            z0, z1 = zc - esp - 0.04, zc + max(0.05, s.altura + 0.01)
            caja_fija(f"sensor_{s.nombre}_{k}", [*p, (z0 + z1) / 2], [0.008, 0.008, (z1 - z0) / 2], t.angulo,
                      rgba=VERDE_ESTACION, choca=False)

    # pórticos de las cámaras, solo visuales
    camaras = [("camara1", disp.camara1, disp.cintas["c1_entrada"] if "c1_entrada" in disp.cintas
                else next(iter(disp.cintas.values())))]
    if disp.camara2 is not None:
        camaras.append(("camara2", disp.camara2, disp.recta("c1")))
    if disp.agrupadora is not None:
        camaras.append(("camara_pack", disp.agrupadora.camara, disp.cintas[disp.agrupadora.revision]))
    for nombre, pos, t in camaras:
        lateral = np.array([-t.direccion[1], t.direccion[0]])
        for k, lado in enumerate((1, -1)):
            p = pos + lateral * lado * (t.ancho / 2 + 0.03)
            caja_fija(f"{nombre}_poste_{k}", [*p, (zc + 0.32) / 2], [0.012, 0.012, (zc + 0.32) / 2], t.angulo,
                      choca=False)
        caja_fija(f"{nombre}_viga", [*pos, zc + 0.31], [0.012, t.ancho / 2 + 0.045, 0.012], t.angulo, choca=False)
        caja_fija(nombre, [*pos, zc + 0.28], [0.03, 0.03, 0.02], t.angulo, rgba=VERDE_ESTACION, choca=False)

    # empujadores: paleta en una junta prismática, movida en forma cinemática por el simulador
    _armar_empujador(w, "empujador", disp.empujador, disp.cintas[disp.empujador.cinta], zc, caja_fija)
    for n, e in disp.empujadores.items():
        _armar_empujador(w, f"empujador_{n}", e, disp.recta(e.cinta), zc, caja_fija, grupo=GRUPO_PALETAS)

    # compuerta: paleta en una junta prismática vertical, movida en forma cinemática; en qpos = 0
    # está cerrada (a `luz` de la cinta) y sube `carrera` para abrir
    cp = disp.compuerta
    if cp is not None:
        _armar_compuerta(w, "compuerta", cp, disp.cintas[cp.cinta], zc, esp, caja_fija)

    if disp.agrupadora is not None:
        a = disp.agrupadora
        # el poste, de un solo lado: del otro está el carril
        _armar_compuerta(w, "tope_grupo", a.tope, disp.cintas[a.grupo], zc, esp, caja_fija, lados=(1,), grupo=GRUPO_PALETAS)
        _armar_tunel(w, a, disp.cintas[a.tunel], zc, esp, caja_fija)

    if disp.volteador is not None:
        _armar_volteador(w, disp.volteador, disp.cintas[disp.volteador.cinta], zc, caja_fija)

    if disp.delta is not None:
        _armar_delta(w, disp, caja_fija)

    # pulmón: tablero fijo con la cara de arriba a la altura de las cintas y cuatro patas
    pu = disp.pulmon
    if pu is not None:
        cx, cy = (pu.x[0] + pu.x[1]) / 2, (pu.y[0] + pu.y[1]) / 2
        hx, hy = (pu.x[1] - pu.x[0]) / 2, (pu.y[1] - pu.y[0]) / 2
        caja_fija("pulmon", [cx, cy, zc - 0.01], [hx, hy, 0.01], rgba=GRIS_MOTOR)
        for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            caja_fija(f"pulmon_pata_{k}", [cx + sx * (hx - 0.02), cy + sy * (hy - 0.02), (zc - 0.02) / 2],
                      [0.015, 0.015, (zc - 0.02) / 2], choca=False)
        # marcas de los lugares, solo visuales (un pelo arriba de la cara, sin chocar)
        for k, c in enumerate(pu.lugares):
            caja_fija(f"pulmon_lugar_{k}", [c[0], c[1], zc + 0.0002], [pu.paso / 2 - 0.004, hy - 0.006, 0.0002],
                      rgba=GRIS_ESTRUCTURA, choca=False)

    return {"empujador": "empujador", "balanza": disp.balanza}


def _armar_tolva(n: str, tolva: tuple, zc: float, esp: float, caja_fija) -> None:
    x0, x1, y0, y1, zp, alto = tolva
    cx, cy, mx, my = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    caja_fija(f"{n}_piso", [cx, cy, zp - 0.01], [mx, my, 0.01])
    for k, (px, py) in enumerate(((x0 + 0.02, y0 + 0.02), (x1 - 0.02, y0 + 0.02), (x0 + 0.02, y1 - 0.02), (x1 - 0.02, y1 - 0.02))):
        caja_fija(f"{n}_pata_{k}", [px, py, (zp - 0.02) / 2], [0.015, 0.015, (zp - 0.02) / 2], choca=False)
    caja_fija(f"{n}_pared_x0", [x0 - 0.01, cy, zp + alto / 2], [0.01, my + 0.02, alto / 2], rgba=GUARDA)
    caja_fija(f"{n}_pared_x1", [x1 + 0.01, cy, zp + alto / 2], [0.01, my + 0.02, alto / 2], rgba=GUARDA)
    caja_fija(f"{n}_pared_y0", [cx, y0 - 0.01, zp + alto / 2], [mx, 0.01, alto / 2], rgba=GUARDA)
    # la pared del lado de la cinta llega hasta debajo de ella, para que la caja empujada caiga adentro
    caja_fija(f"{n}_pared_y1", [cx, y1 + 0.01, zp + (zc - esp - 0.05 - zp) / 2], [mx, 0.01, (zc - esp - 0.05 - zp) / 2])


def _deslizante(disp: Disposicion, nombre: str) -> dict:
    """Chapa pulida, si la disposición le da fricción propia: manda sobre la de la caja."""
    mu = disp.mu_deslizante.get(nombre)
    return {} if mu is None else {"friction": [mu, 0.005, 0.0001], "priority": 1}


def _armar_compuerta(w, nombre: str, cp: Compuerta, t: Tramo, zc: float, esp: float, caja_fija, lados=(1, -1), grupo: int = 0) -> None:
    centro = cp.cara + t.direccion * (cp.espesor / 2)
    z_cerrada = zc + cp.luz + cp.alto / 2
    b = w.add_body(name=nombre, pos=[*map(float, centro), z_cerrada],
                   quat=[math.cos(t.angulo / 2), 0.0, 0.0, math.sin(t.angulo / 2)])
    b.add_joint(name=nombre, type=mujoco.mjtJoint.mjJNT_SLIDE, axis=[0.0, 0.0, 1.0],
                range=[0.0, cp.carrera], limited=mujoco.mjtLimited.mjLIMITED_TRUE)
    # cara de plástico de baja fricción (como el UHMW de las compuertas reales). La prioridad
    # hace que mande su fricción: sin ella MuJoCo usa la mayor del par (la de la caja, 0,6), y
    # al subir la paleta arrastraba la cara de la caja retenida y la giraba hasta 17°
    b.add_geom(name=nombre, type=mujoco.mjtGeom.mjGEOM_BOX, size=[cp.espesor / 2, t.ancho / 2, cp.alto / 2],
               mass=0.5, rgba=VERDE_ESTACION, contype=PALETA, conaffinity=PALETA,
               friction=[MU_PALETA, 0.005, 0.0001], priority=2, group=grupo)
    # pórtico (o ménsula, con un solo poste) con el cilindro arriba, solo visual
    lateral = np.array([-t.direccion[1], t.direccion[0]])
    z_top = z_cerrada + cp.alto / 2 + cp.carrera + 0.065
    for k, lado in enumerate(lados):
        p = centro + lateral * lado * (t.ancho / 2 + 0.03)
        caja_fija(f"{nombre}_poste_{k}", [*p, (zc - esp + z_top) / 2], [0.01, 0.01, (z_top - zc + esp) / 2],
                  t.angulo, choca=False)
    if len(lados) == 2:
        viga, media = centro, t.ancho / 2 + 0.04
    else:
        media = (t.ancho / 2 + 0.04 + 0.025) / 2             # del cilindro al poste
        viga = centro + lateral * lados[0] * (t.ancho / 2 + 0.04 - media)
    caja_fija(f"{nombre}_viga", [*viga, z_top], [0.015, media, 0.012], t.angulo, choca=False)
    caja_fija(f"{nombre}_cilindro", [*centro, z_top - 0.035], [0.015, 0.025, 0.025], t.angulo, choca=False)


ALTURA_FOTOCELULA = 0.10     # m sobre la cinta


def _armar_fotocelula(s: Sensor, t: Tramo, zc: float, caja_fija) -> None:
    """La cabeza que mira hacia abajo, su brazo y el poste, de un lado de la cinta. Solo se dibuja."""
    lat = np.array([-t.direccion[1], t.direccion[0]]) * s.desde_arriba
    pie, z = t.ancho / 2 + 0.035, zc + ALTURA_FOTOCELULA + 0.02
    caja_fija(f"sensor_{s.nombre}_0", [*s.pos, zc + ALTURA_FOTOCELULA], [0.008, 0.008, 0.012], t.angulo, rgba=VERDE_ESTACION, choca=False)
    caja_fija(f"sensor_{s.nombre}_brazo", [*(s.pos + lat * pie / 2), z], [0.005, pie / 2 + 0.005, 0.008], t.angulo, choca=False)
    z0 = zc - 0.08
    caja_fija(f"sensor_{s.nombre}_poste", [*(s.pos + lat * pie), (z0 + z) / 2], [0.005, 0.005, (z - z0) / 2], t.angulo, choca=False)


def _armar_tunel(w, a: AgrupadoraD, t: Tramo, zc: float, esp: float, caja_fija) -> None:
    """La carcasa del túnel, con las resistencias a los costados. Las cajas pasan por adentro sin tocarla."""
    lat = np.array([-t.direccion[1], t.direccion[0]])
    centro, medio = (t.desde + t.hasta) / 2, t.largo / 2 - 0.02
    y, alto = t.ancho / 2 + 0.045, a.alto_tunel
    for k, lado in enumerate((1, -1)):
        caja_fija(f"tunel_pared_{k}", [*(centro + lat * lado * y), zc - esp + (alto + esp) / 2], [medio, 0.003, (alto + esp) / 2], t.angulo,
                  rgba=GUARDA, choca=False)
        w.add_geom(name=f"tunel_resistencia_{k}", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[*map(float, centro + lat * lado * (y - 0.012)), zc + alto * 0.6],
                   quat=_quat_eje(t.direccion), size=[0.004, medio - 0.01, 0.0], rgba=NARANJA_CALOR, contype=0, conaffinity=0)
    caja_fija("tunel_techo", [*centro, zc + alto + 0.003], [medio, y + 0.003, 0.003], t.angulo, rgba=GUARDA, choca=False)


def _armar_empujador(w, nombre: str, e: Empujador, t: Tramo, zc: float, caja_fija, grupo: int = 0) -> None:
    reposo = e.pos - e.hacia * (t.ancho / 2 + 0.012)
    b = w.add_body(name=nombre, pos=[*map(float, reposo), zc + e.alto / 2 + 0.002],
                   quat=[math.cos(t.angulo / 2), 0.0, 0.0, math.sin(t.angulo / 2)])
    # el eje de la junta va en ejes del cuerpo (girado como la cinta)
    ca, sa = math.cos(t.angulo), math.sin(t.angulo)
    eje = [ca * e.hacia[0] + sa * e.hacia[1], -sa * e.hacia[0] + ca * e.hacia[1], 0.0]
    b.add_joint(name=nombre, type=mujoco.mjtJoint.mjJNT_SLIDE, axis=list(map(float, eje)),
                range=[0.0, e.carrera], limited=mujoco.mjtLimited.mjLIMITED_TRUE)
    b.add_geom(name=nombre, type=mujoco.mjtGeom.mjGEOM_BOX, size=[e.largo / 2, 0.01, e.alto / 2],
               mass=2.0, rgba=VERDE_ESTACION, contype=PALETA, conaffinity=PALETA, friction=[0.3, 0.005, 0.0001],
               group=grupo)
    if e.delgado is not None:
        _armar_cilindro_delgado(w, b, nombre, e, t, zc, reposo, caja_fija)
        return
    cuerpo_fijo = reposo - e.hacia * 0.06
    z_cil = zc + e.alto / 2 + 0.002
    caja_fija(f"{nombre}_cilindro", [*cuerpo_fijo, z_cil], [0.03, 0.05, 0.02], t.angulo, choca=False)
    caja_fija(f"{nombre}_soporte", [*(reposo - e.hacia * e.poste), (z_cil - 0.02) / 2], [0.015, 0.015, (z_cil - 0.02) / 2], t.angulo,
              choca=False)


def _armar_cilindro_delgado(w, b, nombre: str, e: Empujador, t: Tramo, zc: float, reposo: np.ndarray, caja_fija) -> None:
    """Entra entre dos puestos de bandejas, por encima de los rieles, y lo sostiene una escuadra del bastidor de la cinta."""
    corrido, largo, r = e.delgado
    if largo < e.carrera + 0.03 or 2 * abs(corrido) + 0.02 > e.largo:
        raise ValueError(f"{nombre}: el cilindro es más corto que la carrera, o empuja afuera de la paleta")
    z = zc + 0.014 + r
    atras = -e.hacia * 0.012                                     # la cara de atrás de la paleta, en el plano
    centro = reposo + atras + t.direccion * corrido - e.hacia * largo / 2
    w.add_geom(name=f"{nombre}_cilindro", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[*map(float, centro), z], quat=_quat_eje(e.hacia),
               size=[r, largo / 2, 0.0], rgba=ACERO, contype=0, conaffinity=0)
    ca, sa = math.cos(t.angulo), math.sin(t.angulo)
    # el vástago sale con la paleta, adentro del cilindro cuando está en reposo
    q = atras + t.direccion * corrido - e.hacia * (e.carrera / 2)
    local = [ca * q[0] + sa * q[1], -sa * q[0] + ca * q[1], z - (zc + e.alto / 2 + 0.002)]
    eje = np.array([ca * e.hacia[0] + sa * e.hacia[1], -sa * e.hacia[0] + ca * e.hacia[1]])
    b.add_geom(name=f"{nombre}_vastago", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=list(map(float, local)), quat=_quat_eje(eje),
               size=[0.4 * r, e.carrera / 2, 0.0], mass=0.0, rgba=ACERO, contype=0, conaffinity=0)
    alto = z - (zc - 0.05)
    pie = reposo + atras + t.direccion * corrido - e.hacia * 0.012
    caja_fija(f"{nombre}_escuadra", [*pie, z - alto / 2], [r, 0.010, alto / 2], t.angulo, rgba=GRIS_MOTOR, choca=False)


# volteador: medidas de la L, a cada lado de la banda
Y_DEDOS, ANCHO_DEDO, GROSOR_DEDO = 0.036, 0.016, 0.006      # m
BAJO_LA_BANDA = 0.001        # m que quedan los dedos acostados por debajo de la banda: no frenan la caja
Y_PLACA = 0.082              # m, placa que lleva los dedos: pasa por afuera de la caja más ancha
INERCIA_L = 1.0              # kg·m², del motor y la reducción


def _armar_volteador(w, v: VolteadorD, t: Tramo, zc: float, caja_fija) -> None:
    """La L gira en una bisagra, movida en forma cinemática por el simulador. No cruza la banda: son dos
    mitades iguales, cada una con sus dedos, un travesaño, la placa que los lleva al eje y su motor. El
    eje pasa por la esquina de la L, así que los dedos parados terminan donde estaban los acostados."""
    ca, sa = math.cos(t.angulo / 2), math.sin(t.angulo / 2)
    lat = np.array([-t.direccion[1], t.direccion[0]])
    b = w.add_body(name="volteador", pos=[*map(float, v.esquina), zc - BAJO_LA_BANDA], quat=[ca, 0.0, 0.0, sa], gravcomp=1.0)
    # sin tope: el recorrido lo pone el PLC. Con la inercia del motor, la caja no la empuja dentro de un paso
    b.add_joint(name="volteador", type=mujoco.mjtJoint.mjJNT_HINGE, axis=[0.0, 1.0, 0.0], armature=INERCIA_L)
    e, x_t = GROSOR_DEDO / 2, -v.base * 0.7                  # x_t: dónde cruza el travesaño
    kw = dict(rgba=VERDE_ESTACION, contype=PALETA, conaffinity=PALETA, friction=[MU_PALETA, 0.005, 0.0001], priority=2,
              group=GRUPO_PALETAS)
    for k, lado in enumerate((1, -1)):
        cajas = {
            "base": ([-v.base / 2, lado * Y_DEDOS, -e], [v.base / 2, ANCHO_DEDO / 2, e]),
            "frente": ([e, lado * Y_DEDOS, (v.frente - 2 * e) / 2], [e, ANCHO_DEDO / 2, (v.frente + 2 * e) / 2]),
            "travesano": ([x_t, lado * (Y_DEDOS + Y_PLACA) / 2, -3 * e], [0.006, (Y_PLACA - Y_DEDOS) / 2 + 0.002, e]),
            "placa": ([x_t / 2, lado * Y_PLACA, -2 * e], [-x_t / 2 + 0.006, 0.002, 2 * e]),
        }
        for n, (pos, medias) in cajas.items():
            b.add_geom(name=f"volteador_{n}_{k}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=pos, size=medias, mass=0.5, **kw)
        b.add_geom(name=f"volteador_eje_{k}", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[0.0, lado * (Y_PLACA + 0.03), 0.0],
                   quat=_quat_eje([0.0, 1.0]), size=[0.005, 0.03, 0.0], mass=0.5, **{**kw, "rgba": ACERO})
        # motor y soporte hasta el piso, quietos
        p = v.esquina + lat * lado * (Y_PLACA + 0.09)
        caja_fija(f"volteador_motor_{k}", [*p, zc - BAJO_LA_BANDA], [0.028, 0.035, 0.028], t.angulo, rgba=GRIS_MOTOR, choca=False)
        z1 = zc - BAJO_LA_BANDA - 0.028
        caja_fija(f"volteador_soporte_{k}", [*p, z1 / 2], [0.02, 0.02, z1 / 2], t.angulo, choca=False)


# nombres de los cuerpos móviles del delta (mocap): el simulador los ubica con la FK
PIEZAS_DELTA = [f"brazo_{k}" for k in range(3)] + [f"barra_{k}_{j}" for k in range(3) for j in range(2)] + ["plataforma"]


MASA_PLATAFORMA = 50.0      # kg: solo para que la caja pegada no la desvíe dentro de un paso


def _armar_delta(w, disp: Disposicion, caja_fija) -> None:
    """Pórtico, base con los tres motores y las piezas móviles del delta. Nada choca: en la
    v0.1 el robot es cinemático y la ventosa toma la caja por contacto geométrico.

    Brazos y barras son mocap. La plataforma no: tiene junta libre y el simulador le fija pose
    y velocidad en cada paso. Un mocap tiene velocidad cero para MuJoCo, y la soldadura de la
    ventosa, que amortigua la velocidad relativa, frenaría la caja pegada (unos 8 mm de atraso
    a 3 m/s). Con la velocidad real la caja sigue a la ventosa. Es pesada y sin gravedad, así
    que la caja que lleva no la mueve."""
    d = disp.delta
    B = d.base
    x0, x1, y0, y1, alto = disp.portico_delta
    lado = 0.03                                          # media sección de los perfiles
    for k, (px, py) in enumerate(((x0, y0), (x1, y0), (x0, y1), (x1, y1))):
        caja_fija(f"delta_poste_{k}", [px, py, alto / 2], [lado, lado, alto / 2], choca=False)
    zv = alto - lado
    caja_fija("delta_viga_y0", [(x0 + x1) / 2, y0, zv], [(x1 - x0) / 2 + lado, lado, lado], choca=False)
    caja_fija("delta_viga_y1", [(x0 + x1) / 2, y1, zv], [(x1 - x0) / 2 + lado, lado, lado], choca=False)
    caja_fija("delta_viga_x0", [x0, (y0 + y1) / 2, zv], [lado, (y1 - y0) / 2 - lado, lado], choca=False)
    caja_fija("delta_viga_x1", [x1, (y0 + y1) / 2, zv], [lado, (y1 - y0) / 2 - lado, lado], choca=False)
    # dos travesaños a lo largo de y sostienen la placa de la base
    r_placa = d.radio_base + 0.07
    for k, dx in enumerate((-0.18, 0.18)):
        caja_fija(f"delta_travesano_{k}", [B[0] + dx, (y0 + y1) / 2, zv], [lado * 0.8, (y1 - y0) / 2 - lado, lado],
                  choca=False)
    z_placa = zv - lado - 0.012
    w.add_geom(name="delta_placa", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[float(B[0]), float(B[1]), z_placa],
               size=[r_placa, 0.012, 0.0], rgba=GRIS_ESTRUCTURA, contype=0, conaffinity=0)
    # motores: el eje es tangente y el brazo va en el eje; el cuerpo del motor y el reductor al costado
    for k, phi in enumerate(d.phis):
        c, s = math.cos(phi), math.sin(phi)
        S = B + np.array([d.radio_base * c, d.radio_base * s, 0.0])
        tang = np.array([-s, c, 0.0])
        cm = S + tang * 0.085
        w.add_geom(name=f"delta_motor_{k}", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=list(map(float, cm)),
                   quat=_quat_eje(tang), size=[0.045, 0.06, 0.0], rgba=GRIS_MOTOR, contype=0, conaffinity=0)
        z_sup = B[2] + 0.045
        caja_fija(f"delta_soporte_{k}", [cm[0], cm[1], (z_sup + z_placa - 0.012) / 2],
                  [0.03, 0.03, (z_placa - 0.012 - z_sup) / 2], phi, choca=False)

    poses = d.poses(d.ik([B[0], B[1], 0.5 * (d.zona_z[0] + d.zona_z[1])]))
    sin_choque = dict(contype=0, conaffinity=0)
    for nombre in PIEZAS_DELTA:
        pos, q = poses[nombre]
        if nombre == "plataforma":
            b = w.add_body(name="delta_plataforma", pos=list(map(float, pos)), quat=list(map(float, q)), gravcomp=1.0)
            b.add_freejoint(name="delta_plataforma")
        else:
            b = w.add_body(name=f"delta_{nombre}", mocap=True, pos=list(map(float, pos)), quat=list(map(float, q)))
        if nombre.startswith("brazo"):
            b.add_geom(name=f"delta_{nombre}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[d.brazo / 2 + 0.02, 0.02, 0.022],
                       rgba=GRIS_BRAZO, **sin_choque)
        elif nombre.startswith("barra"):
            b.add_geom(name=f"delta_{nombre}", type=mujoco.mjtGeom.mjGEOM_CAPSULE, size=[0.008, d.antebrazo / 2, 0.0],
                       rgba=CARBONO, **sin_choque)
        else:
            rp = d.radio_plataforma + 0.015
            b.add_geom(name="delta_plataforma", type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[rp, 0.01, 0.0],
                       rgba=GRIS_BRAZO, mass=MASA_PLATAFORMA, **sin_choque)
            largo_eje = d.largo_ventosa - 0.022
            b.add_geom(name="delta_eje_giro", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[0.0, 0.0, -0.01 - largo_eje / 2],
                       size=[0.012, largo_eje / 2, 0.0], rgba=ACERO, **sin_choque)
            # marca en el eje para ver el giro
            b.add_geom(name="delta_marca_giro", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[0.016, 0.0, -0.03],
                       size=[0.006, 0.004, 0.01], rgba=VERDE_ESTACION, **sin_choque)
            b.add_geom(name="delta_ventosa", type=mujoco.mjtGeom.mjGEOM_CYLINDER,
                       pos=[0.0, 0.0, -d.largo_ventosa + 0.006], size=[d.diametro_ventosa / 2, 0.006, 0.0],
                       rgba=GOMA, **sin_choque)
