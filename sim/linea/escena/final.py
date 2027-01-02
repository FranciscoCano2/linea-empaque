"""Final de la línea: SCARA que encajona, cerradora, paletizador y palet.

`agregar` suma los cuerpos y soldaduras a la escena y `FinalDeLinea` los mueve en cada paso con
lo que decide el PLC (`plc/encajonado.py`). Está solo si el universo trae la sección
"encajonado".

Como en el delta, los robots son cinemáticos y las cajas no: las ventosas las sueldan a la
herramienta y siguen teniendo peso y choques. El SCARA está entero en MuJoCo: los eslabones y
la herramienta chocan con las cajas, y cada ventosa es un cuerpo que se desliza con su propio
cilindro. Los dos robots están enteros: los eslabones se ubican con la FK y chocan con las cajas.

La cerradora pliega y encinta la caja de envío. Al salir, la caja y lo que lleva adentro pasan
a ser un solo cuerpo rígido con el peso de todo, como el pack que sale del túnel.
"""

from __future__ import annotations

import math
from array import array
from dataclasses import dataclass, field

import mujoco
import numpy as np

from ..cinematica.brazos import BIELA_1, BIELA_2, Paletizador, Scara
from ..plc import estaciones as est
from ..plc.c4 import C4
from ..plc.senales import VENTOSAS_SCARA
from ..plc.encajonado import CARRERA, SUELTA_SOBRE, Encajonador, Final, Lugar, Paletizado, lugares_en_grilla
from . import abastecimiento as ab
from . import disposicion as dm
from . import puestos
from .abastecimiento import MecanismoGrabado
from .generador import Caja
from .simulacion import Pieza
from .ventosa import PlacaVentosas, Ventosa, agregar_soldaduras

CERRADA = "caja_cerrada"
CARTON = [0.72, 0.58, 0.40, 1.0]
ROBOT = [0.90, 0.52, 0.16, 1.0]
MASA_HERRAMIENTA = 50.0      # kg: como la plataforma del delta, para que lo que lleva no la mueva
Z_PLACA_SCARA = 0.10         # m del TCP a la placa de las ventosas: queda arriba del borde de la caja
CAMISA = 0.04                # m que cuelga de la placa el cuerpo de cada cilindro
# Con el rompecabezas, el SCARA lleva una placa con una ventosa chica en el centro de cada módulo, colgada de un solo
# cilindro. Las ventosas son de goma y ceden: choca la placa, no ellas
R_CHICA, ALTO_CHICA, ESPESOR_PLACA = 0.009, 0.012, 0.010      # m
MARGEN_PLACA = 0.002         # m que le falta a la placa para llegar al borde de los módulos
APOYO_VERTICAL = 0.7         # un contacto sostiene una caja si su normal es casi vertical; contra una pared, no
LUZ_PALET = 0.006            # m entre cajas en el palet


# --- escena -----------------------------------------------------------------------------------


def _geom(tipo, medias, pos=(0, 0, 0), color=ROBOT, quat=(1, 0, 0, 0), nombre=""):
    return {"nombre": nombre, "tipo": tipo, "medias": list(map(float, medias)), "pos": list(map(float, pos)),
            "quat": list(map(float, quat)), "color": list(color)}


_ACOSTADO = (math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0)       # eje z local a lo largo de x
_TRANSVERSAL = (math.sqrt(0.5), math.sqrt(0.5), 0.0, 0.0)    # eje z local a lo largo de y


def por_lugar(u, lugares: dict[str, float]) -> dict[str, tuple[str, ...]]:
    """Los formatos que puede haber en cada lugar del kit, con el primero como nombre del lugar."""
    if not u.lugares:
        return {f: (f,) for f in lugares}
    for l in u.lugares:
        if len({round(u.formatos[f].medias[2], 6) for f in l}) > 1:
            raise ValueError(f"cada ventosa del SCARA tiene un largo fijo: {' y '.join(l)} tienen que ser del mismo alto")
    return {l[0]: l for l in u.lugares}


def ventosas_scara(u, lugares: dict[str, float]) -> dict[str, tuple[float, float]]:
    """formato -> (x en la herramienta, altura de la punta sobre el TCP): la ventosa de la caja
    más baja es la más larga y define el TCP."""
    altos = {f: 2 * u.formatos[f].medias[2] for f in lugares}
    return {f: (x, altos[f] - min(altos.values())) for f, x in lugares.items()}


def puntas_placa(rc) -> np.ndarray:
    """(n, 2), m: el centro de cada módulo de la bandeja."""
    L, A = rc.tablero.modulos
    return np.array([((x + 0.5 - L / 2) * rc.modulo, (y + 0.5 - A / 2) * rc.modulo) for x in range(L) for y in range(A)])


def _placa(rc, largo: float) -> list[dict]:
    """La placa del rompecabezas con su vástago y dos guías que no la dejan girar."""
    medias = [n * rc.modulo / 2 - MARGEN_PLACA for n in rc.tablero.modulos]
    z = ALTO_CHICA + ESPESOR_PLACA
    out = [_geom("caja", (*medias, ESPESOR_PLACA / 2), (0, 0, ALTO_CHICA + ESPESOR_PLACA / 2), dm.GRIS_BRAZO),
           _geom("cilindro", (0.006, (largo + 0.012 - z) / 2, 0), (0, 0, (largo + 0.012 + z) / 2), dm.ACERO)]
    out += [_geom("cilindro", (0.004, (largo + 0.012 - z) / 2, 0), (x, 0, (largo + 0.012 + z) / 2), dm.ACERO) for x in (-0.03, 0.03)]
    return out + [_geom("cilindro", (R_CHICA, ALTO_CHICA / 2, 0), (x, y, ALTO_CHICA / 2), dm.GOMA) | {"blanda": True} for x, y in puntas_placa(rc)]


def piezas_scara(b: Scara, puntas: dict[str, tuple[float, float]], r_ventosa: float, rc=None) -> dict[str, list[dict]]:
    """Formas de cada pieza móvil, en el marco de `Scara.poses`. Cada ventosa (con su vástago) es
    una pieza aparte, `ventosa_<k>`, con el origen en la punta: baja respecto de la herramienta. Con el
    rompecabezas (`rc`) hay una sola, la placa."""
    xs = [x for x, _ in puntas.values()]
    herr = [_geom("cilindro", (0.012, 0.24, 0), (0, 0, Z_PLACA_SCARA + 0.24), dm.ACERO),
            _geom("caja", ((max(xs) - min(xs)) / 2 + 0.025, 0.022, 0.006), ((max(xs) + min(xs)) / 2, 0, Z_PLACA_SCARA),
                  dm.GRIS_BRAZO)]
    ventosas = {}
    for k, (x, dz) in enumerate(puntas.values()):
        herr.append(_geom("cilindro", (0.011, CAMISA / 2, 0), (x, 0, Z_PLACA_SCARA - 0.006 - CAMISA / 2), dm.GRIS_MOTOR))
        largo = Z_PLACA_SCARA - 0.008 - dz - 0.012           # adentro, el vástago llega hasta la placa
        if largo - CARRERA < Z_PLACA_SCARA - 0.006 - CAMISA - dz - 0.012:
            raise ValueError("el vástago de una ventosa se sale de su cilindro")
        ventosas[f"ventosa_{k}"] = _placa(rc, largo) if rc is not None else [_geom("cilindro", (0.006, largo / 2, 0), (0, 0, 0.012 + largo / 2), dm.ACERO),
                                    _geom("cilindro", (r_ventosa, 0.006, 0), (0, 0, 0.006), dm.GOMA)]
    return {
        "brazo": [_geom("caja", (b.l1 / 2, 0.045, 0.03), (b.l1 / 2, 0, -0.035)),
                  _geom("cilindro", (0.06, 0.035, 0), (0, 0, -0.035)),
                  _geom("cilindro", (0.05, 0.035, 0), (b.l1, 0, -0.035))],
        "antebrazo": [_geom("caja", (b.l2 / 2, 0.04, 0.03), (b.l2 / 2, 0, 0.035), dm.GRIS_BRAZO),
                      _geom("cilindro", (0.05, 0.035, 0), (0, 0, 0.035), dm.GRIS_BRAZO),
                      _geom("cilindro", (0.042, 0.05, 0), (b.l2, 0, 0.05), dm.GRIS_BRAZO)],
        "herramienta": herr,
        **ventosas,
    }


def piezas_paletizador(b: Paletizador) -> dict[str, list[dict]]:
    (ux, uz), (wx, wz) = BIELA_1, BIELA_2
    alto = b.muneca
    herr = [_geom("cilindro", (0.03, (alto - 0.07) / 2, 0), (0, 0, 0.05 + (alto - 0.07) / 2), dm.ACERO),
            _geom("caja", (0.11, 0.09, 0.008), (0, 0, 0.045), dm.GRIS_BRAZO)]
    for sx in (-1, 1):
        for sy in (-1, 1):
            herr.append(_geom("cilindro", (0.022, 0.019, 0), (sx * 0.08, sy * 0.06, 0.019), dm.GOMA))
    return {
        "torreta": [_geom("cilindro", (0.16, 0.05, 0), (0, 0, -0.13), dm.GRIS_MOTOR),
                    _geom("caja", (0.05, 0.10, 0.10), (ux / 2, 0, -0.02)),
                    _geom("cilindro", (0.075, 0.13, 0), (0, 0, 0), dm.GRIS_MOTOR, _TRANSVERSAL)],
        "brazo": [_geom("caja", (b.l1 / 2, 0.04, 0.055), (b.l1 / 2, 0, 0))],
        "antebrazo": [_geom("caja", (b.l2 / 2, 0.035, 0.04), (b.l2 / 2, 0, 0)),
                      _geom("cilindro", (0.06, 0.09, 0), (0, 0, 0), dm.GRIS_MOTOR, _TRANSVERSAL)],
        "biela_1": [_geom("cilindro", (0.014, b.l1 / 2, 0), (b.l1 / 2, 0.075, 0), dm.CARBONO, _ACOSTADO)],
        "biela_2": [_geom("cilindro", (0.014, b.l2 / 2, 0), (b.l2 / 2, 0.075, 0), dm.CARBONO, _ACOSTADO)],
        # une las dos bielas en el codo: no gira con el brazo
        "triangulo": [_geom("caja", (abs(ux) / 2 + 0.02, 0.008, 0.02), (ux / 2, 0.095, 0), dm.GRIS_BRAZO),
                      _geom("caja", (0.02, 0.008, wz / 2 + 0.02), (wx, 0.095, wz / 2), dm.GRIS_BRAZO)],
        "muneca": [_geom("caja", (0.045, 0.06, wz / 2 + 0.02), (0, 0, wz / 2), dm.GRIS_BRAZO),
                   _geom("cilindro", (0.045, 0.03, 0), (0, 0, -0.02), dm.GRIS_MOTOR)],
        "herramienta": herr,
    }


PLACA = {"placa": (0.0, 0.0)}                 # como si fuera una sola ventosa, en el eje de la herramienta
ESLABONES_SCARA = ("brazo", "antebrazo")
ESLABONES_PALETIZADOR = ("torreta", "brazo", "antebrazo", "biela_1", "biela_2", "triangulo", "muneca")
_TIPOS = {"caja": mujoco.mjtGeom.mjGEOM_BOX, "cilindro": mujoco.mjtGeom.mjGEOM_CYLINDER}


def _geoms(b, nombre: str, piezas: list[dict], choca: bool) -> None:
    for k, g in enumerate(piezas):
        grupo = dm.PALETA if choca and not g.get("blanda") else 0
        b.add_geom(name=f"{nombre}_{k}", type=_TIPOS[g["tipo"]], size=g["medias"], pos=g["pos"], quat=g["quat"],
                   rgba=g["color"], mass=MASA_HERRAMIENTA if k == 0 else 0.0, contype=grupo, conaffinity=grupo)


def _herramienta(w, nombre: str, piezas: list[dict], choca: bool):
    b = w.add_body(name=nombre, pos=[0, 0, 3.0], gravcomp=1.0)
    b.add_freejoint(name=nombre)
    _geoms(b, nombre, piezas, choca)
    return b


def _brazo(spec: mujoco.MjSpec, robot: str, eslabones: tuple[str, ...], piezas: dict[str, list[dict]]):
    """Los eslabones, que se ubican con la cinemática, y la herramienta. Chocan con las cajas, pero no
    entre sí: la caña del SCARA pasa por adentro del antebrazo y las bielas se articulan con el resto."""
    w = spec.worldbody
    for n in eslabones:
        _geoms(w.add_body(name=f"{robot}_{n}", mocap=True, pos=[0, 0, 3.0]), f"{robot}_{n}", piezas[n], True)
    h = _herramienta(w, f"{robot}_herramienta", piezas["herramienta"], True)
    for n in eslabones:
        spec.add_exclude(bodyname1=f"{robot}_{n}", bodyname2=f"{robot}_herramienta")
    return h


def _scara(spec: mujoco.MjSpec, brazo: Scara, puntas: dict[str, tuple[float, float]], r_ventosa: float, rc=None) -> None:
    """El brazo, con una junta deslizante por ventosa."""
    piezas = piezas_scara(brazo, puntas, r_ventosa, rc)
    h = _brazo(spec, "scara", ESLABONES_SCARA, piezas)
    for k, (x, dz) in enumerate(puntas.values()):
        v = h.add_body(name=f"scara_ventosa_{k}", pos=[x, 0, dz], gravcomp=1.0)
        v.add_joint(name=f"scara_ventosa_{k}", type=mujoco.mjtJoint.mjJNT_SLIDE, axis=[0, 0, -1])
        _geoms(v, f"scara_ventosa_{k}", piezas[f"ventosa_{k}"], True)
    for n in ESLABONES_SCARA:
        for k in range(len(puntas)):
            spec.add_exclude(bodyname1=f"scara_{n}", bodyname2=f"scara_ventosa_{k}")


def agregar(spec: mujoco.MjSpec, u, disp, nombres: dict[str, list[str]], lugares: dict[str, float]) -> None:
    """Columnas y cerradora, las dos herramientas y sus soldaduras, y lo que abastece."""
    w = spec.worldbody
    if disp.scara is None or disp.formadora is None:
        raise ValueError(f"disposición {disp.nombre}: el encajonado necesita la disposición con el final de línea")
    fijo = dict(contype=0, conaffinity=0)
    caja, cil = mujoco.mjtGeom.mjGEOM_BOX, mujoco.mjtGeom.mjGEOM_CYLINDER

    s = disp.scara
    alto = s.base[2] + s.z_brazos - 0.07
    w.add_geom(name="scara_base", type=caja, pos=[s.base[0], s.base[1], 0.01], size=[0.12, 0.12, 0.01],
               rgba=dm.GRIS_MOTOR, **fijo)
    w.add_geom(name="scara_columna", type=cil, pos=[s.base[0], s.base[1], alto / 2], size=[0.06, alto / 2, 0],
               rgba=dm.GRIS_ESTRUCTURA, **fijo)
    p = disp.paletizador
    alto = p.base[2] - 0.18
    w.add_geom(name="paletizador_base", type=caja, pos=[p.base[0], p.base[1], 0.015], size=[0.24, 0.24, 0.015],
               rgba=dm.GRIS_MOTOR, **fijo)
    w.add_geom(name="paletizador_columna", type=cil, pos=[p.base[0], p.base[1], alto / 2], size=[0.13, alto / 2, 0],
               rgba=dm.GRIS_ESTRUCTURA, **fijo)

    # cerradora: túnel sobre la primera zona de C4, donde C3 deja la caja al avanzar
    c3 = disp.cintas["c3"]
    ancho = c3.ancho / 2 + 0.03
    ix = u.cintas["c3"].indexado
    sop = u.soportes["caja_envio"]
    x = c3.desde + c3.direccion * (sop.medidas[0] / 2 + 0.01 + (u.encajonado.puesto_carga + 1) * ix.paso)
    z0, z1 = disp.z_cinta + sop.medidas[2] + 0.04, disp.z_cinta + sop.medidas[2] + disp.cerradora[1]
    medio = disp.cerradora[0] / 2
    w.add_geom(name="cerradora_techo", type=caja, pos=[x[0], x[1], (z0 + z1) / 2],
               size=[medio, ancho + 0.012, (z1 - z0) / 2], rgba=dm.VERDE_ESTACION, **fijo)
    for k, lado in enumerate((-1, 1)):
        w.add_geom(name=f"cerradora_lado_{k}", type=caja, pos=[x[0], x[1] + lado * ancho, z0 / 2],
                   size=[medio, 0.012, z0 / 2], rgba=dm.GRIS_MOTOR, **fijo)

    if u.rompecabezas is not None:
        grupos = {"placa": tuple(u.formatos)}
        _scara(spec, s, PLACA, disp.r_ventosa_scara, u.rompecabezas)
    else:
        grupos = por_lugar(u, lugares)
        _scara(spec, s, ventosas_scara(u, {f: lugares[f] for f in grupos}), disp.r_ventosa_scara)
    _brazo(spec, "paletizador", ESLABONES_PALETIZADOR, piezas_paletizador(p))
    for k, l in enumerate(grupos.values()):
        agregar_soldaduras(spec, f"scara_ventosa_{k}", [n for f in l for n in nombres[f]], "scara")
    agregar_soldaduras(spec, "paletizador_herramienta", nombres[CERRADA], "paletizador")
    ab.agregar(spec, u, disp, nombres)


# --- simulación -------------------------------------------------------------------------------


class _Herramienta:
    """Pone la herramienta en la pose que pide el PLC, ubica los eslabones y graba los ángulos del robot."""

    def __init__(self, m: mujoco.MjModel, robot: str, eslabones: tuple[str, ...], brazo, plc):
        nombre = f"{robot}_herramienta"
        self.body = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, nombre)
        j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, nombre)
        self.q, self.v = m.jnt_qposadr[j], m.jnt_dofadr[j]
        self.eslabones = {n: m.body_mocapid[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"{robot}_{n}")] for n in eslabones}
        self.brazo, self.plc = brazo, plc
        self.pasos, self.angulos = array("q"), array("d")
        self.previa = None

    def mover(self, k: int, tm: float, ritmo: float, d: mujoco.MjData) -> None:
        pos, giro, vel, w = self.plc.rec.herramienta(tm)
        if ritmo != 1.0:
            vel, w = tuple(v * ritmo for v in vel), w * ritmo
        d.qpos[self.q:self.q + 3] = pos
        d.qpos[self.q + 3:self.q + 7] = (math.cos(giro / 2), 0.0, 0.0, math.sin(giro / 2))
        d.qvel[self.v:self.v + 3] = vel
        d.qvel[self.v + 3:self.v + 6] = (0.0, 0.0, w)
        punto = tuple(self.plc.rec.estado(tm)[0])
        if punto != self.previa:
            if self.pasos and self.pasos[-1] < k - 1:
                self.pasos.append(k - 1)                     # hasta acá estuvo quieto
                self.angulos.extend(self.angulos[-4:])
            self.pasos.append(k)
            self.angulos.extend(self.brazo.ik(*punto))
            self.previa = punto
            poses = self.brazo.poses(self.angulos[-4:])
            for n, i in self.eslabones.items():
                d.mocap_pos[i], d.mocap_quat[i] = poses[n]

    def claves(self) -> tuple[np.ndarray, np.ndarray]:
        return np.array(self.pasos, dtype=np.int64), np.array(self.angulos).reshape(-1, 4)


class _HerramientaScara(_Herramienta):
    """Además baja cada ventosa con su cilindro."""

    def __init__(self, m: mujoco.MjModel, brazo: Scara, plc: Encajonador):
        super().__init__(m, "scara", ESLABONES_SCARA, brazo, plc)
        self.juntas = [ab._Junta(m, f"scara_ventosa_{k}") for k in range(plc.ventosas)]
        self.cuerpos = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"scara_ventosa_{k}") for k in range(plc.ventosas)]

    def mover(self, k: int, tm: float, ritmo: float, d: mujoco.MjData) -> None:
        super().mover(k, tm, ritmo, d)
        for j, c in zip(self.juntas, self.plc.cilindros):
            s, v = c.estado(tm)
            d.qpos[j.q], d.qvel[j.v] = s, v * ritmo


@dataclass
class RobotGrabado:
    nombre: str
    brazo: object
    piezas: dict[str, list[dict]]
    pasos: np.ndarray
    q: np.ndarray
    estados: list[tuple[float, str]]
    eventos: list[tuple[float, str, int]]        # t, toma o suelta, id de la pieza (soportes aparte)
    # por ventosa con cilindro propio: pieza, dónde está adentro (marco de la herramienta) y [t de máquina, desde, hasta]
    ventosas: list[tuple[str, tuple[float, float, float], list[list[float]]]] = field(default_factory=list)


@dataclass
class ResultadoFinal:
    robots: list[RobotGrabado]
    mecanismos: list[MecanismoGrabado]
    encajonados: list[tuple[float, int]]         # kit dejado: t, cuántos van en la caja
    cierres: list[tuple[float, int, int]]        # t, id de la caja abierta y de la cerrada
    paletizadas: list[tuple[float, int]]         # t, cuántas van en el palet
    palets: list[float]                          # cuándo salió cada palet completo
    contadores: dict[str, float]
    zonas_c4: list                               # con las órdenes a su motor
    # con torre de bandejas: la marcha de sus cintas (t de máquina, m/s, m/s²), cuántas quedan en la torre (t, n) y con
    # cuántas da la alerta
    tramos_cintas: dict[str, list[tuple[float, float, float]]] = field(default_factory=dict)
    en_torre: list[tuple[float, int]] = field(default_factory=list)
    aviso_torre: int = 0


class FinalDeLinea:
    def __init__(self, u, mod, m: mujoco.MjModel, grupo, ind_c2: dict, ind_c3: dict, perfil_c2, perfil_c3,
                 perfil_vuelta, soportes: list, lugares: dict[str, float], nueva_activa):
        disp = mod.disposicion
        self.u, self.m, self.grupo, self.disp = u, m, grupo, disp
        self.ind_c2, self.ind_c3, self.perfil_c2, self.perfil_c3 = ind_c2, ind_c3, perfil_c2, perfil_c3
        self.soportes, self.nueva_activa = soportes, nueva_activa
        self.grupos = por_lugar(u, lugares)
        lugares = self.lugares_kit = {f: lugares[f] for f in self.grupos}
        self.por_puestos = disp.bandejas is not None
        cfg = u.encajonado
        self.envio_largo = u.soportes["caja_envio"].medidas[0]
        if not perfil_c3.ix.a_demanda:
            raise ValueError("con el encajonado, C3 indexa a demanda")
        if not 0 < cfg.puesto_carga == ind_c3["puestos"] - 1:
            raise ValueError("C3 va de la formadora al puesto de carga, que es el último")
        self.reg = Final(ind_c2["puestos"], ind_c2["puesto_delta"], ind_c3["puestos"], cfg.puesto_carga)
        self.c4 = self._armar_c4()
        self.en_c4: list = []                                # las cajas de envío que están en C4, de adelante para atrás
        self.errores_c4: list[float] = []                    # m que se aparta de su lugar la que se cierra y la que toma el robot

        def polar(base, p, cerca=None):
            dx, dy = p[0] - base[0], p[1] - base[1]
            phi = math.atan2(dy, dx)
            if cerca is not None:                            # la vuelta más cercana a `cerca`
                phi += 2 * math.pi * round((cerca - phi) / (2 * math.pi))
            return math.hypot(dx, dy), phi

        def puesto(ind, k):
            return ind["tramo"].desde + ind["tramo"].direccion * (ind["s0"] + k * ind["paso"])

        if abs(ind_c3["tramo"].avance(np.array([disp.formadora.cargador[0], ind_c3["tramo"].desde[1]])) - ind_c3["s0"]) > 1e-3:
            raise ValueError("la formadora no está en el primer puesto de C3: su lugar depende del largo de la caja de envío")

        # SCARA. Va de C2 a C3 por el lado de afuera (φ = 180°), lejos de la cerradora
        s, zc = disp.scara, disp.z_cinta
        envio, bandeja = u.soportes["caja_envio"], u.soportes["bandeja"]
        self.envio = envio
        rc = u.rompecabezas
        altos = {f: 2 * u.formatos[f].medias[2] for f in (lugares if rc is None else u.formatos)}
        bajo = min(altos.values())
        r, phi = polar(s.base, puesto(ind_c2, ind_c2["puesto_scara"]), -math.pi / 2)
        giro = ind_c2["tramo"].angulo
        toma = Lugar(r, phi, zc + bandeja.medidas[2] + bajo + 0.0005, giro)
        ac = u.acomodo.elegido                               # cómo se llena la caja de envío, según el optimizador
        centro, dir_c3 = puesto(ind_c3, cfg.puesto_carga), ind_c3["tramo"].direccion
        lat = np.array([-dir_c3[1], dir_c3[0]])
        dejar = []
        for l in ac.lugares[:cfg.kits_por_caja]:
            rk, pk = polar(s.base, centro + lat * l.ancho + dir_c3 * l.largo, -math.pi * 3 / 2)
            z_apoyo = zc + envio.pared + (l.capa // 2) * ac.alto_par
            if l.capa % 2:                                   # la primera que toca abajo manda la altura
                z_apoyo += ac.alto_max
            dejar.append(Lugar(rk, pk, z_apoyo + bajo + SUELTA_SOBRE, giro - math.pi * l.girado - math.pi / 2 * l.cruzado))
        self.puntas = PLACA if rc is not None else ventosas_scara(u, lugares)
        z_alto = zc + max(envio.medidas[2], bandeja.medidas[2] + max(altos.values())) + bajo + 0.04
        z_alto = max(z_alto, zc + disp.formadora.techo[1] + bajo + 0.02)     # pasa sobre la esquina de la formadora
        if rc is None and len(lugares) != VENTOSAS_SCARA:
            raise ValueError(f"el SCARA tiene {VENTOSAS_SCARA} ventosas y el kit, {len(lugares)} cajas")
        self.scara = Encajonador(s, toma, dejar, z_alto, len(self.puntas))

        # paletizador
        p, h_palet = disp.paletizador, disp.transportador.alto + disp.alto_palet
        r, phi = polar(p.base, self._en_descarga())
        alto = envio.medidas[2]
        toma_p = Lugar(r, phi % (2 * math.pi), disp.cintas[disp.acumuladoras["c4"].zonas[-1]].z + alto + 0.0005, 0.0)
        capa = lugares_en_grilla(disp.palet[:2], disp.palet[2:], envio.medidas[0], envio.medidas[1], LUZ_PALET)
        dejar_p = []
        for n in range(cfg.capas_palet):
            for c in capa:
                rk, pk = polar(p.base, c, toma_p.phi)
                dejar_p.append(Lugar(rk, pk, h_palet + (n + 1) * alto + SUELTA_SOBRE, 0.0))
        z_p = max(zc, h_palet + cfg.capas_palet * alto) + alto + 0.10
        self.pale = Paletizado(p, toma_p, dejar_p, z_p, disp.transportador.t_paso)
        if cfg.cajas_cerradas < len(dejar_p) + len(self.c4.zonas):
            raise ValueError("faltan cuerpos de caja cerrada para un palet entero y C4")
        # que alcancen todos los puntos, antes de simular
        for rob, b in ((self.scara, s), (self.pale, p)):
            for l in (rob.toma, *rob.lugares):
                for z in (l.z, rob.z_alto):
                    b.ik(l.r, l.phi, z, l.giro)
        for rob, b, nombre in ((self.scara, s, "SCARA"), (self.pale, p, "paletizador")):
            self._controlar_recorrido(rob, b, nombre)

        self.herr = [_HerramientaScara(m, s, self.scara),
                     _Herramienta(m, "paletizador", ESLABONES_PALETIZADOR, p, self.pale)]
        self.placa = None if rc is None else PlacaVentosas(
            m, self.herr[0].cuerpos[0], puntas_placa(rc), R_CHICA, {c.body: np.array(f.medias) for g, f in u.formatos.items() for c in mod.tomables(g)}, "scara")
        self.en_caja, self.por_cerrar = 0, []                # cajas sueltas por el SCARA en la de envío actual, y en las que siguen
        self.ventosas_s = {} if rc is not None else {f: Ventosa(m, b, 0.0, {c.body: np.array(u.formatos[g].medias) for g in self.grupos[f] for c in mod.tomables(g)},
                                      prefijo="scara", punta=np.zeros(3))
                           for f, b in zip(self.puntas, self.herr[0].cuerpos)}
        self.ventosa_p = Ventosa(m, self.herr[1].body, 0.0,
                                 {c.body: np.array([v / 2 for v in envio.medidas]) for c in mod.cuerpos[CERRADA]},
                                 prefijo="paletizador", punta=np.zeros(3))
        self.eventos: list[list] = [[], []]
        self.en_palet: list = []                             # cajas cerradas que ya tomó el paletizador
        self.dejados: list[Pieza] = []                       # las de los palets que ya salieron
        # lo que abastece: bandejas, cajas de envío y palets
        self.circuito = puestos.CircuitoPuestos(u, disp, m, ind_c2, perfil_c2, self._alta) if self.por_puestos else \
            ab.CircuitoBandejas(u, disp, m, ind_c2, perfil_c2, perfil_vuelta, self._alta)
        nueva = lambda forma, peso: ab.nueva_pieza(soportes, forma, peso)
        self.formadora = ab.FormadoraDeCajas(u, disp, m, mod, grupo, self._alta, nueva)
        self.transportador = ab.TransportadorDePalets(u, disp, m, nueva)
        self.cierres: list[tuple[float, int, int]] = []
        self._llena = False
        self.palets: list[float] = []
        self.incompletas = 0
        self.inclinacion_max = 0.0

    def _armar_c4(self) -> C4:
        """C4 recibe la caja copiando el avance de C3, así que comparten velocidad y rampa."""
        disp, ix, largo = self.disp, self.perfil_c3.ix, self.envio_largo
        acu = disp.acumuladoras.get("c4")
        if acu is None or not np.allclose(acu.recta.desde, self.ind_c3["tramo"].hasta):
            raise ValueError("el encajonado necesita C4, partida en zonas, a continuación de C3")
        v = self.u.cintas[acu.zonas[0]].velocidad
        if not (math.isclose(v, ix.velocidad) and math.isclose(v, self.perfil_c3.v_pico) and math.isclose(acu.rampa, ix.aceleracion)):
            raise ValueError("C4 lleva la misma velocidad y la misma rampa que el avance de C3")
        alturas = [disp.z_cinta, *(disp.z_cinta if disp.cintas[n].z is None else disp.cintas[n].z for n in acu.zonas)]
        if any(not dm.DESNIVEL_C4[0] <= a - b <= dm.DESNIVEL_C4[1] for a, b in zip(alturas, alturas[1:])):
            raise ValueError("cada zona de C4 va 0,05 mm más baja que la cinta de la que recibe: a la misma altura, la caja choca "
                             "con el canto y gira; más baja, queda vibrando si para a caballo de la junta")
        zona, pase = disp.cintas[acu.zonas[0]].largo, 2 * disp.pase[0] + disp.pase[1]
        haz = acu.pos_sensores[0]
        # dónde queda el frente: en la cerradora, por el avance de C3; en las demás, frenando desde el haz
        entra = self.ind_c3["s0"] + self.ind_c3["puestos"] * ix.paso - self.ind_c3["tramo"].largo + largo / 2
        frena = haz + v * v / (2 * acu.rampa)
        if haz - largo < pase / 2 or not haz + 0.005 < entra < zona - pase / 2 or not frena < zona - pase / 2 - 0.002 or entra - largo < pase / 2:
            raise ValueError("la caja de envío no para entera en cada zona de C4: revisar el largo de las zonas y dónde está el haz")
        return C4(len(acu.zonas), zona, haz, pase, v, acu.rampa, self.perfil_c3.duracion, self.u.encajonado.t_cierre)

    def _en_descarga(self) -> np.ndarray:
        """Dónde queda el centro de la caja en la última zona de C4."""
        z, recta = self.c4.descarga, self.disp.acumuladoras["c4"].recta
        return recta.hasta + recta.direccion * (z.haz_en - z.largo + z.frenado - self.envio_largo / 2)

    @staticmethod
    def _controlar_recorrido(rob, brazo, nombre: str) -> None:
        """Que ningún eje se pase de su recorrido en todo el ciclo, antes de simular."""
        u = np.linspace(0.0, 1.0, 50)[:, None]
        t, puntos = rob.toma, []
        for l in rob.lugares:
            # sube con lo que tomó, va por arriba y baja a dejarlo; vuelve por el mismo camino
            vuelta = np.array([(t.r, t.phi, t.z, t.giro), (t.r, t.phi, rob.z_alto, t.giro),
                               (l.r, l.phi, rob.z_alto, l.giro), (l.r, l.phi, l.z, l.giro)])
            for a, b in zip(vuelta, vuelta[1:]):
                puntos.extend(a + u * (b - a))
        if (motivo := rob.rec.ejes.fuera_de_recorrido(np.array([brazo.ik(*p) for p in puntos]))) is not None:
            raise ValueError(f"{nombre} fuera de recorrido, {motivo}")

    # --- permisos ---------------------------------------------------------------------------

    @property
    def condiciones_c2(self) -> list[tuple[str, object]]:
        """Lo que tiene que cumplirse, además del kit completo, para que C2 avance."""
        return [("queda un kit sin tomar al final", lambda: not self.reg.c2[-1]),
                ("el SCARA está sobre C2", lambda: not self.scara.sobre_c2),
                ("los elevadores no terminaron", lambda: self.circuito.plc.lista)]

    def estaciones(self, plc_c2) -> dict[str, object]:
        """Cómo se mira cada estación del final de la línea (ver `plc/estaciones.py`)."""
        de_bandejas = est.de_bandejas(self.circuito.plc, self.perfil_c2, self.scara) if self.por_puestos else {"c2": est.c2(plc_c2, self.circuito.plc)}
        return {
            **de_bandejas,
            "scara": est.secuencia(self.scara, est.PASOS_SCARA),
            "formadora": est.secuencia(self.formadora.plc, est.PASOS_FORMADORA),
            "c3": est.c3(self.reg, self.perfil_c3, self.scara, self.c4.cierre),
            "cerradora": est.secuencia(self.c4.cierre, est.PASOS_CERRADORA),
            "c4": est.c4(self.c4),
            "paletizador": est.secuencia(self.pale, est.PASOS_PALETIZADOR),
            "palets": est.palets(self.transportador, self.pale),
        }

    def senales(self) -> tuple[list[str], object]:
        """Las señales de la tabla de E/S del final de la línea, y la función que las lee."""
        sc, pa, fo, reg, tr = self.scara, self.pale, self.formadora, self.reg, self.transportador
        n_bandejas, leer_bandejas = self.circuito.senales()
        vp, vc, zonas = self.ventosa_p, fo.ventosa, self.c4.zonas
        nombres = [*n_bandejas,
                   "kit_en_descarga", "scara_vacio", "scara_tomada", "scara_sobre_c2", "scara_bajar",
                   *(f"scara_apoyo_{k + 1}" for k in range(sc.ventosas)),
                   "plancha_vacio", "plancha_tomada", "carro_al_tunel", "caja_armada", "caja_llena",
                   "cerradora_marcha", "c4_libre", *(f"c4_zona_{k + 1}" for k in range(len(zonas))),
                   *(f"c4_motor_{k + 1}" for k in range(len(zonas))), "caja_en_descarga", "paletizador_vacio", "paletizador_tomada", "palet_completo",
                   "palets_avanzar", "salida_libre", "quedan_palets"]
        n_palet = len(pa.lugares)

        def leer() -> list[bool]:
            carro = fo.plc.carro
            return [*leer_bandejas(),
                    sc.e.kit, sc.vacio, sc.e.tomadas == sc.ventosas, sc.sobre_c2, sc.bajar, *sc.e.apoyadas,
                    fo.plc.vacio, vc.vacio, bool(carro) and carro[-1][1] == 1, reg.c3[0] == "abierta", self._llena,
                    zonas[0].estado == "cerrando", zonas[0].libre, *(z.haz for z in zonas), *(z.marcha for z in zonas), pa.e.caja, pa.vacio, vp.vacio, pa.en_palet == n_palet,
                    tr.en_marcha, tr.salida_libre, tr.quedan > 0]
        return nombres, leer

    def kit_completo(self) -> None:
        self.reg.kit_completo()

    def _alta(self, forma: str, pos, giro: float, t: float, pieza: Pieza | None = None):
        """Pone en la escena un cuerpo de `forma`. Si la pieza ya existía (una plancha de la pila), sigue."""
        if pieza is None:
            sop = self.u.soportes[forma]
            pieza = ab.nueva_pieza(self.soportes, forma, sop.peso, t)
        cu = self.grupo.alta(self.d, pieza.caja, np.array(pos, dtype=float), giro, np.zeros(2))
        mujoco.mj_kinematics(self.m, self.d)
        if not pieza.t or pieza.t[-1] != t:
            pieza.muestrear(t, self.d, cu.body)
        return self.nueva_activa(pieza, cu, t)

    def cargar(self, t: float, d: mujoco.MjData) -> None:
        self.d = d
        self.circuito.cargar(t)

    @property
    def sueltas(self) -> list:
        """Lo que hay que muestrear y no está en C2, en C3 ni entre las cajas de producto."""
        pl = self.formadora.plancha
        return [*self.en_c4, *self.en_palet, *self.circuito.bandejas, *([pl] if pl is not None else ())]

    # --- un paso ----------------------------------------------------------------------------

    def mover(self, k: int, t: float, tm: float, ritmo: float, d: mujoco.MjData, activas: list, muestrear: bool,
              haces_c4: list[bool]) -> None:
        """PLC de las estaciones y las poses de las herramientas y los mecanismos. `tm` es el
        tiempo de máquina y `ritmo`, lo que avanza por segundo real."""
        c3_quieta = self.perfil_c3.lista(tm) and not self.ind_c3["entra"] and self.ind_c3["k"] == len(self.perfil_c3.inicios)
        sc, pa, reg = self.scara, self.pale, self.reg
        # con el kit ya soldado y el robot arriba, la bandeja quedó vacía
        arriba_antes, sobre_antes = sc.sobre_c2, pa.sobre_c4
        kit = self.circuito.plc.puestos[self.ind_c2["puesto_scara"]] == puestos.KIT if self.por_puestos else reg.c2[-1]
        sc.e.kit = kit and self.perfil_c2.lista(tm) and self.ind_c2["k"] == len(self.perfil_c2.inicios)
        sc.e.caja = c3_quieta and reg.c3[reg.puesto_carga] == "abierta"
        sc.e.tomadas = self._tomadas()
        sc.e.apoyadas = self._apoyadas(d) if sc.bajar else [False] * sc.ventosas
        sc.scan(tm)
        if arriba_antes and not sc.sobre_c2:
            if self.por_puestos:
                self._vaciar(d, activas)
            else:
                reg.c2[-1] = False
        if self.por_puestos:
            self.circuito.scan(k, tm, d, not sc.sobre_c2)
        pa.e.caja = self.c4.descarga.lista
        pa.e.tomada = self.ventosa_p.vacio
        pa.e.salida_libre, pa.e.quedan_palets = self.transportador.salida_libre, self.transportador.quedan > 0
        pa.scan(tm)
        if sobre_antes and not pa.sobre_c4:
            self.c4.descarga.llevada = True
        if pa.avanzar:
            pa.avanzar = False
            self.transportador.avanzar(t, tm)
        if pa.llego:
            # el palet lleno queda en la salida, a la vista. Nada más lo toca: sus cajas dejan de
            # simularse y quedan donde están
            pa.llego = False
            self.palets.append(t)
            for a in self.en_palet:
                if a.pieza.t[-1] != t:
                    a.pieza.muestrear(t, d, a.cuerpo.body)
                a.pieza.desaparece, a.pieza.destino = self.u.duracion, "palet"
                self.dejados.append(a.pieza)
                self.grupo.baja(d, a.cuerpo)
            self.en_palet = []
        self._llena = sc.llena               # antes de que C3 se la lleve: si nada la frena, dura un scan
        if c3_quieta and reg.c3_puede(sc.llena, self.c4.cierre.libre) and self.perfil_c3.arrancar(tm):
            c3_quieta = False                # arranca en este mismo paso, y C4 con ella
            if pasa := reg.c3_indexa():
                self.c4.cierre.recibir(pasa)
            self.por_cerrar.append(self.en_caja)
            self.en_caja = 0
            sc.c3_indexo()
        self.c4.scan(tm, haces_c4)
        if self.c4.cierre.recien_cerrada:
            self._cerrar(t, d, activas)

        for h in self.herr:
            h.mover(k, tm, ritmo, d)
        self.circuito.mover(tm, ritmo, d)
        armada = self.formadora.mover(t, tm, ritmo, d, reg.c3[0] == "" and c3_quieta, muestrear)
        if armada is not None:
            (x, y, _), giro = armada
            z = self.disp.z_cinta + self.envio.medidas[2] / 2 + 1e-4
            self.ind_c3["vivos"].append([self._alta("caja_envio", (x, y, z), giro, t), 0])
            reg.c3[0] = "abierta"
        self.transportador.mover(t, tm, ritmo, d, muestrear)

    def _vaciar(self, d: mujoco.MjData, activas: list) -> None:
        """El SCARA se llevó el kit. Si en la bandeja quedó algo, se cuenta: con `Circuito` sigue como vacía."""
        c = self.circuito
        b, (lx, ly, lz) = c.en_c2(d, self.ind_c2["puesto_scara"]), c.sop.medidas
        if b is None:
            raise RuntimeError("no hay una bandeja donde toma el SCARA")
        resto = np.array([d.xpos[a.cuerpo.body] for a in activas if a.estado == "suelta"]).reshape(-1, 3) - d.xpos[b.cuerpo.body]
        c.con_resto += bool(np.any((np.abs(resto[:, 0]) < lx / 2) & (np.abs(resto[:, 1]) < ly / 2) & (resto[:, 2] > 0) & (resto[:, 2] < lz + 0.1)))
        c.plc.vaciar()

    def _tomadas(self) -> int:
        """Vacuostatos del SCARA. Los de la placa van juntos: tiene que cerrar una ventosa por módulo ocupado, y eso lo
        dice la carga que viajó con la bandeja."""
        if self.placa is None:
            return sum(v.vacio for v in self.ventosas_s.values())
        return int(self.placa.vacio and self.placa.cerradas >= self.circuito.plc.cargas[self.ind_c2["puesto_scara"]])

    def _apoyadas(self, d: mujoco.MjData) -> list[bool]:
        """El sensor de cada cilindro: si la caja que lleva su ventosa se apoyó en algo. Mira los
        contactos del último paso. La placa del rompecabezas tiene uno solo: frena con la primera que apoya."""
        c = d.contact
        cuerpos = self.m.geom_bodyid[c.geom]
        sostiene = np.abs(c.frame[:, 2]) > APOYO_VERTICAL
        salida = []
        if self.placa is not None:
            llevadas = np.array([*self.placa.con_vacio], dtype=int)
            q = np.where(np.isin(cuerpos[:, 0], llevadas), cuerpos[:, 0], cuerpos[:, 1])
            return [bool(np.any(sostiene & np.isin(q, llevadas) & (c.pos[:, 2] < d.xpos[q, 2])))]
        for v in self.ventosas_s.values():
            b = v.pegada.cuerpo if v.vacio else -1
            toca = sostiene & (cuerpos == b).any(axis=1) & (c.pos[:, 2] < d.xpos[b, 2])
            salida.append(b >= 0 and bool(toca.any()))
        return salida

    def _cerrar(self, t: float, d: mujoco.MjData, activas: list) -> None:
        """La caja abierta y las que lleva pasan a ser un cuerpo rígido con la misma pose."""
        k = next(k for k, x in enumerate(self.en_c4) if x.pieza.forma != CERRADA)
        a = self.en_c4[k]
        b = a.cuerpo.body
        R, c = d.xmat[b].reshape(3, 3), d.xpos[b].copy()
        i = self.ind_c3
        self.errores_c4.append(float(i["tramo"].avance(c)) - i["s0"] - i["puestos"] * i["paso"])
        hx, hy, hz = (v / 2 for v in self.envio.medidas)
        peso = self.envio.peso
        n = 0
        for x in activas:
            if x.estado != "suelta":
                continue
            q = R.T @ (d.xpos[x.cuerpo.body] - c)
            if abs(q[0]) < hx and abs(q[1]) < hy and abs(q[2]) < hz:
                n += 1
                peso += x.pieza.caja.peso
                self.inclinacion_max = max(self.inclinacion_max,
                                           math.acos(min(abs(float(d.xmat[x.cuerpo.body][8])), 1.0)))
                if x.pieza.t[-1] != t:
                    x.pieza.muestrear(t, d, x.cuerpo.body)
                x.pieza.desaparece, x.pieza.destino, x.estado = t, "caja_envio", "encajada"
                self.grupo.baja(d, x.cuerpo)
        # con el rompecabezas, las que llevaban las bandejas: el SCARA cuenta las que suelta
        self.incompletas += n != (self.por_cerrar.pop(0) if self.placa is not None else self.u.encajonado.kits_por_caja * len(self.lugares_kit))
        if a.pieza.t[-1] != t:
            a.pieza.muestrear(t, d, b)
        a.pieza.desaparece, a.pieza.destino = t, "cerrada"
        giro = math.atan2(R[1, 0], R[0, 0])
        self.grupo.baja(d, a.cuerpo)
        caja = Caja(len(self.soportes), t, 0.0, 0.0, peso, CERRADA)
        cu = self.grupo.alta(d, caja, c, giro, np.zeros(2))
        mujoco.mj_kinematics(self.m, d)
        p = Pieza(caja, CERRADA, t)
        p.muestrear(t, d, cu.body)
        self.soportes.append(p)
        self.en_c4[k] = self.nueva_activa(p, cu, t)
        self.cierres.append((t, a.pieza.caja.id, caja.id))

    def ventosas(self, t: float, d: mujoco.MjData, activas: list) -> None:
        """Después de la cinemática del paso: tomar y soltar."""
        self.formadora.ventosas(t, d)
        pide = self.scara.vacio
        if self.placa is not None:
            if pide != self.placa.vacio or pide and self.scara.sobre_c2 and not self._tomadas():
                for ev in self.placa.scan(t, d, pide, [a.cuerpo.body for a in activas if a.estado == "suelta"] if pide else None):
                    self.en_caja += ev[0] == "suelta"
                    self._evento(0, ev, "scara", t, d, activas)
        elif pide or any(v.vacio for v in self.ventosas_s.values()):
            faltan = pide and not all(v.vacio for v in self.ventosas_s.values())
            hab = [a.cuerpo.body for a in activas if a.estado == "suelta"] if faltan else None
            for v in self.ventosas_s.values():
                if v.vacio and pide:
                    continue
                self._evento(0, v.scan(t, d, pide, hab), "scara", t, d, activas)
        if self.pale.vacio != self.ventosa_p.vacio:
            propias = [a for a in self.en_c4 if a.pieza.forma == CERRADA]
            ev = self.ventosa_p.scan(t, d, self.pale.vacio, [a.cuerpo.body for a in propias])
            if ev is not None and ev[0] == "toma":
                a = next(x for x in propias if x.cuerpo.body == ev[1])
                self.en_c4.remove(a)
                self.errores_c4.append(float(np.dot(d.xpos[a.cuerpo.body][:2] - self._en_descarga(), self.ind_c3["tramo"].direccion)))
                self.en_palet.append(a)
            self._evento(1, ev, "paletizador", t, d, self.en_palet)

    def _evento(self, robot: int, ev, pegada: str, t: float, d: mujoco.MjData, cajas: list) -> None:
        if ev is None:
            return
        a = next(x for x in cajas if x.cuerpo.body == ev[1])
        a.estado, a.desde = (pegada if ev[0] == "toma" else "suelta"), t
        self.eventos[robot].append((t, ev[0], a.pieza.caja.id))
        if a.pieza.t[-1] != t:                               # el guion cambia de marco justo acá
            a.pieza.muestrear(t, d, a.cuerpo.body)

    def resultado(self, real) -> ResultadoFinal:
        """`real`: del tiempo de máquina al real. Los movimientos de los mecanismos van en el de máquina."""
        piezas = [piezas_scara(self.disp.scara, self.puntas, self.disp.r_ventosa_scara, self.u.rompecabezas), piezas_paletizador(self.disp.paletizador)]
        robots = [RobotGrabado(n, h.brazo, pz, *h.claves(), [(real(t), e) for t, e in h.plc.estados], ev)
                  for n, h, pz, ev in zip(("scara", "paletizador"), self.herr, piezas, self.eventos)]
        robots[0].ventosas = [(f"ventosa_{k}", (x, 0.0, dz), c.movimientos)
                              for k, ((x, dz), c) in enumerate(zip(self.puntas.values(), self.scara.cilindros))]
        cont = {"kits": self.scara.kits, "tomas_fallidas": self.scara.tomas_fallidas, "sin_apoyo": self.scara.sin_apoyo,
                "cajas_cerradas": len(self.cierres), "c4_error_mm": round(1000 * max(map(abs, self.errores_c4), default=0.0), 3),
                "cajas_incompletas": self.incompletas, "paletizadas": self.pale.cajas,
                "paletizador_fallidas": self.pale.tomas_fallidas, "palets": len(self.palets),
                "inclinacion_max_grados": round(math.degrees(self.inclinacion_max), 3),
                **self.circuito.contadores(),
                "cajas_formadas": self.formadora.plc.cajas, "formadora_fallidas": self.formadora.plc.tomas_fallidas,
                "planchas_quedan": self.formadora.plc.planchas}
        ci, fo = self.circuito, self.formadora
        dos = MecanismoGrabado.dos_posiciones
        mec = [*(ci.grabados() if self.por_puestos else
                 (dos(n, (0.0, 0.0, 1.0), ci.bajada, ci.plc.t_mov, ci.plc.movimientos, 1) for n in ("elevador_baja", "elevador_sube"))),
               dos("carro", (0.0, math.copysign(1.0, fo.recorrido), 0.0), abs(fo.recorrido), fo.plc.t_carro, fo.plc.carro)]
        dejadas, paletizadas = ([(real(t), n) for t, n in x.dejadas] for x in (self.scara, self.pale))
        r = ResultadoFinal(robots, mec, dejadas, self.cierres, paletizadas, self.palets, cont, self.c4.zonas)
        if self.por_puestos:
            r.tramos_cintas = ci.tramos_cintas(ci.plc.t)
            r.en_torre, r.aviso_torre = [(real(t), n) for t, n in ci.plc.en_torre], ci.t.aviso
        return r
