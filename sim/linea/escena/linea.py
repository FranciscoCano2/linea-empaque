"""Simulación de la línea desde F1: escena armada desde la disposición y bucle de paso fijo.

El bucle hace, en cada paso y en este orden:
  1. altas de cajas nuevas sobre la entrada de C1 (si el lugar de alta está ocupado, la caja
     espera, y con ella las que vienen atrás: la línea de aguas arriba se detiene);
  2. estaciones (en F1: retiro desde arriba al final de C1);
  3. retiros de las cajas que cayeron (tolva de rechazo o perdidas);
  4. muestreo de las piezas activas;
  5. arrastre de las cintas y mj_step.

Hay dos tiempos: `t`, el real, con el que corren la física, el muestreo y los registros; y `tm`,
el de máquina, con el que corren el PLC y los perfiles. Son el mismo salvo que haya una parada de
emergencia (`plc/emergencia.py`). `ritmo` es cuánto avanza uno por cada segundo del otro.

Las cajas son cuerpos que se reciclan, un grupo por formato. Fuera de la línea quedan
estacionadas sin colisiones y con compensación de gravedad, así no cuestan contactos.
"""

from __future__ import annotations

import math
from array import array
import dataclasses
from dataclasses import dataclass, field

import mujoco
import numpy as np

from ..plc.acumulacion import Acumulacion
from ..plc.agrupadora import Agrupadora, Camino, GeometriaGrupo, GeometriaTunel, SenalesAgrupadora, Tunel, ciclo_fila
from ..plc.compuerta import Compuerta, perfil_tramos
from ..plc.emergencia import TiempoMaquina
from ..plc.entrada import Entrada, FormatoNominal, Geometria
from ..plc.planificador import Celda, Planificador
from ..plc.planificador_puestos import PlanificadorPuestos
from ..plc.planificador_rompecabezas import PlanificadorRompecabezas
from ..plc.rastreo import Rastreo
from ..plc.retorno import Retorno
from ..plc.revision import GeometriaRevision, Revision, VistaPack
from ..plc.volteador import SenalesVolteador, Volteador, ciclo_minimo
from ..plc import estaciones as est
from ..plc.senales import Registro
from . import disposicion as disp_mod
from .balanza import Balanza
from .cinta import Cintas
from . import danos
from .generador import Caja, DefectoPack, Lotes, Tandas, defectos_packs, flujo_linea
from .indexada import PerfilIndexado
from .sensores import Cercania, Haz
from .simulacion import CAIDA, V_MAX, Pieza
from .universo import UniversoLinea
from .ventosa import Ventosa, agregar_soldaduras
from . import final as final_mod, puestos

COLOR_FORMATO = {
    "F1": [0.85, 0.87, 0.90, 1.0],
    "F2": [0.62, 0.74, 0.92, 1.0],
    "F3": [0.93, 0.80, 0.55, 1.0],
    "F4": [0.60, 0.80, 0.66, 1.0],
    "F5": [0.80, 0.62, 0.70, 1.0],
    # las del rompecabezas: seis tonos que se distinguen de a pares, también con daltonismo; el panel usa los mismos
    "R1": [0.227, 0.557, 0.902, 1.0],
    "R2": [0.933, 0.373, 0.141, 1.0],
    "R3": [0.071, 0.722, 0.604, 1.0],
    "R4": [0.902, 0.643, 0.0, 1.0],
    "R5": [0.427, 0.22, 0.769, 1.0],
    "R6": [0.659, 0.173, 0.361, 1.0],
}
BANDEJA = [0.30, 0.34, 0.40, 1.0]
CARTON = final_mod.CARTON
ID_INICIALES = 900_000    # ids de las cajas que ya están sobre C2 al arrancar
REVISA_ATRAS = 3          # lotes: el que repone un pack rechazado es el tercero después de él (ver `Lotes`)
ID_PACKS = 500_000        # los packs numeran aparte de las cajas que llevan
MU_CAJA = 0.6
ALZADA = 0.12            # m que sube la caja en el retiro desde arriba
T_ALZADA = 0.25          # s que tarda
V_COLA = 0.02            # m/s: por debajo, la caja está quieta en la cola
ASIENTO_TOLVA = 1.0     # s: la tolva no se vacía hasta que la última caja lleva esto adentro
# Constante de tiempo del contacto (solref) en todos los geoms. La de MuJoCo por defecto (0,02 s)
# deja hundirse las cajas hasta 30 mm en los golpes del empujador y de la tolva; 0,004 s
# (4 pasos de 1 ms) las deja en pocos mm y sigue estable (MuJoCo pide al menos 2 pasos).
SOLREF_CONTACTO = 0.004
# m: la cámara 2 corrige una pista solo si lo que mide está a menos de esto de lo estimado
# (el resbalamiento del paso a C1 es de 15 a 21 mm; una caja es de 60 mm o más)
DISTANCIA_RECAPTURA = 0.035
HOLGURA_EMPUJADOR = 0.005   # m que deja la paleta, al volver, entre ella y la caja siguiente
RAIZ_2 = math.sqrt(0.5)
HUECO_ALTA = 0.02           # m libres que pide delante de una caja nueva en la entrada


@dataclass
class Cuerpo:
    """Un cuerpo del grupo de cajas, con sus direcciones en qpos y qvel."""

    formato: str
    body: int
    geoms: list[int]
    qpos: int
    dof: int
    estacion: np.ndarray        # dónde espera cuando no está en la línea
    grupo: str = ""             # los que son iguales a él: su formato, el de una caja dañada o, en modo pack, `suelta(formato)`
    dano: str = ""              # "abierta" o "aplastada"


def suelta(formato: str) -> str:
    """En modo pack, el grupo y la forma de las cajas sueltas: con el nombre del formato van los packs."""
    return f"{formato}_caja"


@dataclass
class Modelo:
    m: mujoco.MjModel
    disposicion: disp_mod.Disposicion
    cuerpos: dict[str, list[Cuerpo]]
    z_cinta: float

    def tomables(self, formato: str) -> list[Cuerpo]:
        """Los cuerpos de un formato que puede tomar un robot, también los dañados."""
        return [c for cs in self.cuerpos.values() for c in cs if c.formato == formato and (c.grupo == formato or c.dano)]


@dataclass
class ResultadoLinea:
    universo: UniversoLinea
    modelo: mujoco.MjModel
    piezas: list[Pieza]
    max_en_escena: int
    contadores: dict[str, int] = field(default_factory=dict)
    soportes: list[Pieza] = field(default_factory=list)
    # (cinta, error en m) de cada bandeja o caja de envío al terminar cada indexado
    errores_indexado: list[tuple[str, float]] = field(default_factory=list)
    eventos: list[dict] = field(default_factory=list)
    disparos: list[float] = field(default_factory=list)                 # s, cuándo salió el empujador
    compuerta: Compuerta | None = None
    rastreo: Rastreo | None = None
    # tomas y sueltas de la ventosa del delta: t, tipo, id de la caja y pose relativa a la plataforma
    eventos_delta: list[dict] = field(default_factory=list)
    # comienzos de cada indexado de las cintas a demanda (C2)
    inicios_indexado: dict[str, list[float]] = field(default_factory=dict)
    # cada bandeja con kit al salir de la zona del delta: t, id de la bandeja y, por caja,
    # formato, id y error respecto de su lugar (m, en el marco de la bandeja) y de giro (rad)
    kits: list[dict] = field(default_factory=list)
    planificador: Planificador | None = None
    # PLC de las zonas de C1, con las órdenes a cada motor (si C1 acumula sin presión)
    acumulacion: Acumulacion | None = None
    # PLC de la cinta de retorno, con las órdenes al motor y los disparos de los empujadores
    retorno: Retorno | None = None
    # PLC del volteador, con las órdenes a su cinta y a la L (si las cajas van de canto)
    volteador: Volteador | None = None
    # modo pack: PLC de la agrupadora y del túnel, y cada pack con lo que lleva: t, id, formato y, por caja,
    # id, error respecto de su lugar (m) y giro (rad)
    agrupadora: Agrupadora | None = None
    tunel: Tunel | None = None
    revision: Revision | None = None
    packs: list[dict] = field(default_factory=list)
    # delta: (n,) pasos de simulación en que cambió la pose y (n, 4) ángulos de los tres brazos y
    # giro. Entre dos pasos que no son seguidos estuvo quieto
    delta_pasos: np.ndarray | None = None
    delta_q: np.ndarray | None = None
    # SCARA, cerradora, paletizador y palet (si el universo encajona)
    final: final_mod.ResultadoFinal | None = None
    # estados de cada estación, flancos de las señales y paradas de emergencia
    estaciones: list[est.Estacion] = field(default_factory=list)
    senales: Registro | None = None
    reloj: TiempoMaquina = field(default_factory=TiempoMaquina)


def armar_modelo(u: UniversoLinea, agregar=None) -> Modelo:
    """`agregar(spec)`, si se pasa, suma cosas a la escena antes de compilar (las luces de las cámaras)."""
    disp = disp_mod.cargar(u.disposicion)
    spec = mujoco.MjSpec()
    spec.modelname = u.nombre
    spec.option.timestep = u.paso
    spec.worldbody.add_geom(name="piso", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[6, 6, 0.1],
                            pos=[1.5, 1.2, 0], rgba=[0.19, 0.2, 0.22, 1.0],
                            contype=disp_mod.FIJO, conaffinity=disp_mod.FIJO)
    disp_mod.armar(spec, disp)

    nombres: dict[str, list[str]] = {}
    estaciones: dict[str, list[np.ndarray]] = {}
    fila = 0
    producto = [(f, f, u.formatos[f], n) for f, n in u.generador.grupo.items()]
    if u.pack is not None:
        producto += [(suelta(f), f, u.formatos_entrada[f], n) for f, n in u.pack.grupo.items()]
    formato_de = {g: f for g, f, _, _ in producto}
    for f, base, fmt, n in producto:
        nombres[f], estaciones[f] = [], []
        for i in range(n):
            nombre = f"{f}_{i:02d}"
            pos = np.array([-1.0 - 0.2 * (i % 10), -0.5 - 0.25 * (fila + i // 10), 0.3])
            b = spec.worldbody.add_body(name=nombre, pos=pos.tolist(), gravcomp=1.0)
            b.add_freejoint()
            b.add_geom(name=nombre, type=mujoco.mjtGeom.mjGEOM_BOX, size=list(fmt.medias), mass=fmt.peso,
                       friction=[MU_CAJA, 0.005, 0.0001], rgba=COLOR_FORMATO.get(base, [0.8, 0.8, 0.8, 1.0]),
                       contype=0, conaffinity=0)
            nombres[f].append(nombre)
            estaciones[f].append(pos)
        fila += (n + 9) // 10
    danadas: dict[str, list[str]] = {}           # formato -> sus grupos de cajas dañadas
    for f in u.generador.grupo if u.generador.danos else ():
        danadas[f] = [danos.grupo(f, forma) for dano in u.generador.danos for forma in danos.FORMAS[dano]]
        for g in danadas[f]:
            formato_de[g], nombres[g], estaciones[g] = f, [], []
            for i in range(u.generador.grupo_danadas):
                nombres[g].append(f"{g}_{i:02d}")
                estaciones[g].append(np.array([-1.0 - 0.2 * (i % 10), -0.5 - 0.25 * (fila + i // 10), 0.3]))
                danos.agregar_cuerpo(spec, nombres[g][-1], estaciones[g][-1], u.formatos[f].medias, g.removeprefix(f"{f}_"), u.formatos[f].peso,
                                     COLOR_FORMATO.get(f, [0.8, 0.8, 0.8, 1.0]), [MU_CAJA, 0.005, 0.0001])
            fila += (u.generador.grupo_danadas + 9) // 10
    grupos_soporte = dict(u.soportes)
    if u.encajonado is not None:
        grupos_soporte[final_mod.CERRADA] = dataclasses.replace(u.soportes["caja_envio"], pared=0.0,
                                                               grupo=u.encajonado.cajas_cerradas)
        # la plancha que lleva el carro y la que espera en el túnel
        grupos_soporte[final_mod.ab.PLANCHA] = dataclasses.replace(
            u.soportes["caja_envio"], medidas=final_mod.ab.medidas_plancha(u.soportes["caja_envio"]), pared=0.0, grupo=2)
    for nombre_s, sop in grupos_soporte.items():
        nombres[nombre_s], estaciones[nombre_s] = [], []
        for i in range(sop.grupo):
            nombre = f"{nombre_s}_{i:02d}"
            pos = np.array([-1.0 - 0.5 * (i % 4), -0.5 - 0.25 * fila - 0.5 * (i // 4), 0.3])
            b = spec.worldbody.add_body(name=nombre, pos=pos.tolist(), gravcomp=1.0)
            b.add_freejoint()
            if nombre_s == "bandeja" and disp.bandejas is not None:
                puestos.geoms_bandeja(b, nombre, sop, disp, BANDEJA, MU_CAJA)
            else:
                _geoms_soporte(b, nombre, sop, CARTON if nombre_s != "bandeja" else BANDEJA)
            nombres[nombre_s].append(nombre)
            estaciones[nombre_s].append(pos)
        fila += 2 * ((sop.grupo + 3) // 4)

    if disp.delta is not None:
        agregar_soldaduras(spec, "delta_plataforma", [n for f in u.generador.grupo for g in (f, *danadas.get(f, ())) for n in nombres[g]])
    if u.encajonado is not None:
        # el SCARA toma cualquier caja de la bandeja, también una dañada que nadie haya visto
        final_mod.agregar(spec, u, disp, nombres | {f: nombres[f] + [n for g in gs for n in nombres[g]] for f, gs in danadas.items()}, u.lugares_kit())
    if disp.bandejas is not None:
        puestos.agregar(spec, u, disp)
    for g in spec.geoms:
        g.solref = [SOLREF_CONTACTO, 1.0]
    if agregar is not None:
        agregar(spec)
    m = spec.compile()
    cuerpos = {}
    for f, ns in nombres.items():
        cuerpos[f] = []
        for nombre, est in zip(ns, estaciones[f]):
            b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, nombre)
            j = m.body_jntadr[b]
            geoms = [g for g in range(m.ngeom) if m.geom_bodyid[g] == b]
            cuerpos[f].append(Cuerpo(formato_de.get(f, f), b, geoms, m.jnt_qposadr[j], m.jnt_dofadr[j], est, f,
                                     danos.TIPO.get(f.removeprefix(f"{formato_de.get(f, f)}_"), "")))
    return Modelo(m, disp, cuerpos, disp.z_cinta)


class Grupo:
    """Altas y bajas de los cuerpos de caja: los pone en la línea y los guarda."""

    def __init__(self, mod: Modelo):
        self.mod = mod
        self.libres = {f: list(range(len(cs))) for f, cs in mod.cuerpos.items()}
        m = mod.m
        self.masa0 = {f: float(m.body_mass[cs[0].body]) for f, cs in mod.cuerpos.items()}
        self.inercia0 = {f: m.body_inertia[cs[0].body].copy() for f, cs in mod.cuerpos.items()}

    def alta(self, d: mujoco.MjData, caja: Caja, pos: np.ndarray, giro: float, vel: np.ndarray, volcada: bool = False,
             grupo: str | None = None, centro_masa=(0.0, 0.0)) -> Cuerpo:
        """`volcada`: caída hacia atrás 90°, como llega al volteador una caja que después va de canto.
        `grupo`: de dónde sale el cuerpo, si no es el del formato. `centro_masa`: m, corrido en el plano de la
        caja respecto de su centro."""
        m, g = self.mod.m, grupo or caja.formato
        if not self.libres[g]:
            raise RuntimeError(f"se acabó el grupo de cajas {g}: subir 'grupo'")
        c = self.mod.cuerpos[g][self.libres[g].pop(0)]
        m.body_mass[c.body] = caja.peso
        m.body_inertia[c.body] = self.inercia0[g] * (caja.peso / self.masa0[g])
        m.body_gravcomp[c.body] = 0.0
        if any(centro_masa) or m.body_ipos[c.body].any():
            m.body_ipos[c.body][:2] = centro_masa
            m.body_sameframe[c.body] = 0             # si no, MuJoCo da por hecho que coincide con el centro
        _colisiona(m, c, disp_mod.PIEZA)
        d.qpos[c.qpos:c.qpos + 3] = pos
        cg, sg = math.cos(giro / 2), math.sin(giro / 2)
        d.qpos[c.qpos + 3:c.qpos + 7] = [cg, 0.0, 0.0, sg] if not volcada else [cg * RAIZ_2, sg * RAIZ_2, -cg * RAIZ_2, sg * RAIZ_2]
        d.qvel[c.dof:c.dof + 6] = 0.0
        d.qvel[c.dof:c.dof + 2] = vel
        return c

    def suspender(self, c: Cuerpo) -> None:
        """Sin colisiones ni gravedad: para moverla a mano (retiro desde arriba)."""
        m = self.mod.m
        _colisiona(m, c, 0)
        m.body_gravcomp[c.body] = 1.0

    def baja(self, d: mujoco.MjData, c: Cuerpo) -> None:
        self.suspender(c)
        d.qpos[c.qpos:c.qpos + 3] = c.estacion
        d.qpos[c.qpos + 3:c.qpos + 7] = [1.0, 0.0, 0.0, 0.0]
        d.qvel[c.dof:c.dof + 6] = 0.0
        idx = self.mod.cuerpos[c.grupo].index(c)
        self.libres[c.grupo].append(idx)


def _geoms_soporte(b, nombre: str, sop, color: list[float]) -> None:
    """Bandeja: una placa. Caja de envío: fondo y cuatro paredes, abierta arriba."""
    lx, ly, lz = (v / 2 for v in sop.medidas)
    kw = dict(type=mujoco.mjtGeom.mjGEOM_BOX, friction=[MU_CAJA, 0.005, 0.0001], rgba=color,
              contype=0, conaffinity=0)
    if sop.pared == 0:
        b.add_geom(name=nombre, size=[lx, ly, lz], mass=sop.peso, **kw)
        return
    e = sop.pared / 2
    piezas = [
        ("fondo", [0, 0, -lz + e], [lx, ly, e]),
        ("pared_x0", [-lx + e, 0, e], [e, ly, lz - e]),
        ("pared_x1", [lx - e, 0, e], [e, ly, lz - e]),
        ("pared_y0", [0, -ly + e, e], [lx - 2 * e, e, lz - e]),
        ("pared_y1", [0, ly - e, e], [lx - 2 * e, e, lz - e]),
    ]
    vol = sum(np.prod(t) for _, _, t in piezas)
    for n, pos, t in piezas:
        b.add_geom(name=f"{nombre}_{n}", pos=pos, size=t, mass=sop.peso * float(np.prod(t)) / vol, **kw)


def _colisiona(m: mujoco.MjModel, c: Cuerpo, grupo: int) -> None:
    # el filtro de la fase amplia usa también el contype/conaffinity del cuerpo (el OR de sus
    # geoms, calculado al compilar): hay que cambiar los dos
    for g in c.geoms:
        m.geom_contype[g] = m.geom_conaffinity[g] = grupo
    m.body_contype[c.body] = m.body_conaffinity[c.body] = grupo


@dataclass
class Activa:
    pieza: Pieza
    cuerpo: Cuerpo
    estado: str = "linea"       # linea · alzada · caida · pegada (a la ventosa) · suelta (fuera de la línea)
    desde: float = 0.0          # cuándo empezó el estado
    origen: np.ndarray | None = None
    destino: str = ""           # cómo terminó: retirada · rechazo · rechazo_pack · sacada · perdida
    pack: int = -1              # en modo pack, su número desde que pasó por el túnel


def correr_linea(u: UniversoLinea, observador=None, mando_delta=None) -> ResultadoLinea:
    """`observador(t, m, d, activas, soportes)`, si se pasa, se llama en cada paso después de mj_step,
    con las cajas de producto y con lo que las lleva: bandejas, cajas de envío y planchas (para experimentos y mediciones; no cambia la simulación).

    `mando_delta(t, rastreo, vacio, c2_arranco)` manda el delta en cada paso: recibe lo que ve el
    PLC (el rastreo de las cajas, el sensor de vacío y si C2 arrancó) y devuelve un `OrdenDelta`
    (TCP, su velocidad, giro, velocidad del giro y vacío). Si el universo tiene el delta al final
    de C1 y no se pasa un mando, lo manda el planificador."""
    reloj = TiempoMaquina(u.paradas)
    mod = armar_modelo(u)
    m, disp = mod.m, mod.disposicion
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    config = u.config_cintas()
    if disp.elevadores is not None and u.encajonado is not None:
        config |= {n: {"velocidad_m_s": 0.0, "mu": u.mu_cinta} for n in ("elevador_baja", "elevador_sube")}
    cintas = Cintas(m, config, u.arrastre_en_la_base)
    grupo = Grupo(mod)

    entrada = disp.cintas[u.generador.cinta]
    v_entrada = u.cintas[u.generador.cinta].velocidad
    # con reposición, la secuencia sale de a una caja: la que sigue depende de lo que rechazó la balanza
    aguas_arriba: Lotes | Tandas | None = Tandas(u.generador, u.formatos_entrada, v_entrada, u.duracion) if u.generador.repone else None
    if u.generador.lote is not None:
        aguas_arriba = Lotes(u.generador, u.formatos_entrada, v_entrada, u.duracion, REVISA_ATRAS if u.pack is not None else 0)
    flujo = flujo_linea(u.generador, u.formatos_entrada, v_entrada, u.duracion) if aguas_arriba is None else iter(())
    espera_alta = next(flujo, None)
    lateral = np.array([-entrada.direccion[1], entrada.direccion[0]])

    c1 = disp.recta("c1")            # C1 entera, aunque esté partida en zonas
    x0, x1, y0, y1, _, _ = disp.tolva

    activas: list[Activa] = []
    piezas: list[Pieza] = []
    cont = {"entradas": 0, "retiradas": 0, "rechazo": 0, "perdidas": 0, "disparos_perdidos": 0,
            "altas_demoradas": 0}
    proxima = 0
    retraso_alta = 0.0          # s que se corrieron las altas porque la entrada estaba ocupada
    demora_alta = 0.0
    ultima_demorada = -1
    max_en_escena = 0
    proximo_retiro = 0.0

    # cintas indexadas: cada soporte (bandeja o caja de envío) ocupa un puesto; al empezar un
    # indexado se retira el del último puesto y al terminar entra uno nuevo en el primero
    por_nombre = {c.nombre: c for c in cintas.cintas}
    perfiles = {n: PerfilIndexado(c.indexado) for n, c in u.cintas.items() if c.indexado is not None}
    indexadas: dict[str, dict] = {}
    for nombre_s, sop in u.soportes.items():
        if sop.cinta not in perfiles:
            raise ValueError(f"los soportes {nombre_s} van en {sop.cinta}, que no es indexada")
        tr = disp.cintas[sop.cinta]
        paso_ix = perfiles[sop.cinta].ix.paso
        s0 = sop.medidas[0] / 2 + 0.01
        puesto_delta = -1
        zd = disp.zonas.get("delta")
        if disp.delta is not None and zd is not None:
            # si la cinta pasa por la zona del delta, un puesto queda frente al centro de la zona:
            # ahí se detiene la bandeja donde se arma el kit
            lat = np.array([-tr.direccion[1], tr.direccion[0]])
            s_d = tr.avance(zd.centro)
            if abs(np.dot(zd.centro - tr.desde, lat)) < zd.radio and s0 <= s_d <= tr.largo - s0:
                s0 = s_d - paso_ix * math.floor((s_d - s0) / paso_ix)
                puesto_delta = int(round((s_d - s0) / paso_ix))
        n_puestos = int((tr.largo - 2 * s0) // paso_ix) + 1
        puesto_scara = n_puestos - 1
        if disp.bandejas is not None and nombre_s == "bandeja":
            # los lugares de C2 los fijan las estaciones, y las bandejas las lleva `puestos.CircuitoPuestos`
            b_ = disp.bandejas
            en = [tr.avance(np.array([x_, tr.desde[1]])) for x_ in (b_.centros[0], b_.puesto_scara, b_.apilador)]
            s0, puesto_delta = en[0], 0
            puesto_scara, n_puestos = round((en[1] - s0) / paso_ix), round((en[2] - s0) / paso_ix) + 1
        indexadas[sop.cinta] = {"nombre": nombre_s, "sop": sop, "tramo": tr, "s0": s0, "paso": paso_ix,
                                "puestos": n_puestos, "k": 0, "entra": False, "vivos": [],
                                "puesto_delta": puesto_delta, "puesto_scara": puesto_scara}
    soportes: list[Pieza] = []
    errores_indexado: list[tuple[str, float]] = []

    # campo de la entrada: cámara 1, S1, S2, celda de carga, encoder y empujador
    emp = disp.empujador
    v_bal = u.cintas[disp.balanza].velocidad
    if not math.isclose(u.cintas[emp.cinta].velocidad, v_bal):
        raise ValueError("la balanza y la cinta del empujador tienen que ir a la misma velocidad (un solo encoder)")
    b_emp = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "empujador")
    q_emp = m.jnt_qposadr[m.body_jntadr[b_emp]]
    v_emp = m.jnt_dofadr[m.body_jntadr[b_emp]]
    # compuerta al final de c1_entrada (si la disposición la tiene)
    cp = disp.compuerta
    puerta = None
    if cp is not None:
        j_cp = m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "compuerta")]
        q_cp, v_cp = m.jnt_qposadr[j_cp], m.jnt_dofadr[j_cp]
        s0_cara = float(np.linalg.norm(disp.sensores["s0"].pos - cp.cara))
        puerta = Compuerta(u.periodo_compuerta, cp.t_mov,
                           adelanto=cp.t_mov / 2 + s0_cara / u.cintas[cp.cinta].velocidad)
    camara = Haz("camara1", entrada, disp.camara1, mod.z_cinta, b_emp)
    haces = {n: Haz(n, disp.cintas[sn.cinta], sn.pos, mod.z_cinta, b_emp, sn.altura, bool(sn.desde_arriba)) for n, sn in disp.sensores.items()}
    celda = Balanza(m, disp.balanza)
    tramo_bal = disp.cintas[disp.balanza]
    s1 = disp.sensores["s1"].pos
    plc = Entrada(
        Geometria(s2=float(np.linalg.norm(disp.sensores["s2"].pos - s1)),
                  empujador=float(np.linalg.norm(emp.pos - s1)),
                  asentamiento=u.asentamiento_pesaje,
                  ventana=u.ventana_pesaje,
                  adelanto=v_bal * emp.t_salida / 2),
        {n: FormatoNominal(2 * f.medias[0], f.peso, f.sigma) for n, f in u.formatos_entrada.items()},
        u.tolerancia_sigma,
    )
    formato_de_geom = {g: c.formato for cs in mod.cuerpos.values() for c in cs for g in c.geoms}
    # lo que ve la cámara 1 simulada: nunca se equivoca
    dano_de_geom = {g: c.dano for cs in mod.cuerpos.values() for c in cs if c.dano for g in c.geoms}
    if u.generador.danos:
        cont["danadas_camara2"] = 0             # las que se le escaparon a la cámara 1 o al empujador
    disparo = -math.inf
    ciclo_emp = 2 * emp.t_salida + emp.t_espera
    validar_campo(u, v_bal, emp, disp.cintas[emp.cinta].ancho, tramo_bal.largo)
    disparos: list[float] = []

    # rastreo: la línea de tramos desde la entrada hasta el final de C1, un encoder por tramo
    # (cada zona de C1 tiene el suyo). En modo pack empieza donde se arma el grupo: lo que se rastrea son packs
    linea_tramos = [entrada if disp.agrupadora is None else disp.cintas[disp.agrupadora.grupo]]
    while not np.allclose(linea_tramos[-1].hasta, c1.hasta):
        sig = [tr for tr in disp.cintas.values() if np.allclose(tr.desde, linea_tramos[-1].hasta)]
        if len(sig) != 1:
            raise ValueError(f"la línea no sigue después de {linea_tramos[-1].nombre!r}")
        linea_tramos.append(sig[0])
    # C1 acumulando sin presión: el PLC de las zonas manda sus motores y la compuerta le pide permiso
    acu = disp.acumuladoras.get("c1")
    acum = None
    if acu is not None and u.cintas[acu.zonas[0]].acumula:
        if "s3" not in disp.sensores or puerta is None:
            raise ValueError("para acumular en C1 hacen falta el sensor s3 a la entrada de C1 y la compuerta")
        vd, sale_de = disp.volteador, disp.sensores["s0" if disp.agrupadora is None else "t_llega"]
        acum = Acumulacion(c1.largo / len(acu.zonas), acu.pos_sensores, u.cintas[acu.zonas[0]].velocidad, acu.rampa,
                           zona_reingreso=disp.retorno.zona_reingreso if disp.retorno is not None else None,
                           t_transito=_transito(linea_tramos, u, sale_de, disp.sensores["s3"])
                           + (vd.t_giro + vd.t_vuelta if vd is not None else 0.0)
                           + (disp.empujadores["pack"].t_salida * 2 if disp.agrupadora is not None else 0.0))
    volt = None
    if disp.volteador is not None:
        volt = _volteador(u, disp, acum)
        j_v = m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "volteador")]
        q_volt, v_volt = m.jnt_qposadr[j_v], m.jnt_dofadr[j_v]
    agrup = tunel = rev = camara_pack = None
    visto = pose_p = None                    # el pack que miró la cámara: con la línea detenida, se decide en otro paso
    packs: list[dict] = []
    defectos: list[DefectoPack] = []         # el de cada pack que salió de la agrupadora
    en_tolva_packs, packs_caidos = 0, set()      # los que hay en su tolva ahora y todos los que cayeron ahí
    if u.pack is not None:
        rev = _revision(u, disp, acum)
        agrup, tunel = _agrupadora(u, disp, acum, rev)
        sorteo_packs = defectos_packs(u.pack.semilla_defectos, u.pack.tasa_defectos, u.pack.defectos, u.pack.cajas)
        j_tg = m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "tope_grupo")]
        q_tg, v_tg = m.jnt_qposadr[j_tg], m.jnt_dofadr[j_tg]
        camara_pack = Haz("camara_pack", disp.cintas[disp.agrupadora.revision], disp.agrupadora.camara, mod.z_cinta, b_emp)
    recibe = agrup if agrup is not None else acum          # la estación que le da permiso a la compuerta
    rastreo = Rastreo(linea_tramos, tope=c1.largo if "c1" in disp.topes else None,
                      resolucion=disp.resolucion_encoder, recta=c1, acumula=acu.zonas if acum is not None else ())
    encoders = {tr.nombre: 0.0 for tr in linea_tramos}
    # cinta de retorno: devuelve a C1 las cajas que el kit no necesita
    ret = None
    paletas: dict[str, tuple[int, int, object]] = {}       # empujador -> (qpos, qvel, Empujador)
    disparos_ret = {n: -math.inf for n in disp.empujadores}
    for n_e, e_e in disp.empujadores.items():
        j_e = m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"empujador_{n_e}")]
        paletas[n_e] = (m.jnt_qposadr[j_e], m.jnt_dofadr[j_e], e_e)
    if disp.retorno is not None and acum is not None and disp.retorno.cinta in u.cintas:
        tr_ret = disp.cintas[disp.retorno.cinta]
        e_d, e_r = disp.empujadores["desvio"], disp.empujadores["reingreso"]
        # la primera espera con su frente en C1 `frente_antes` antes del sensor de la zona
        zr = disp.retorno.zona_reingreso
        acu_recta = disp.recta("c1")
        frente = acum.pos[zr] - disp.retorno.frente_antes
        l_max = max(2 * f.medias[0] for f in u.formatos.values())
        if frente - l_max < (acum.pos[zr - 1] if zr > 0 else 0.0) + 0.005 or \
                tr_ret.avance(acu_recta.desde + acu_recta.direccion * frente) + l_max > tr_ret.largo:
            raise ValueError("la caja más larga no cabe entre los sensores del reingreso o se pasa del retorno")
        ret = Retorno(tr_ret, tr_ret.avance(acu_recta.desde + acu_recta.direccion * frente),
                      u.cintas[disp.retorno.cinta].velocidad, disp.retorno.rampa,
                      2 * e_d.t_salida + e_d.t_espera, 2 * e_r.t_salida + e_r.t_espera, tr_ret.avance(e_d.pos),
                      max(2 * f.medias[0] for f in u.formatos.values()), disp.retorno.zona_reingreso, acum)
        # donde queda la cara de la paleta del reingreso al final de su carrera
        cara_reingreso = e_r.pos - e_r.hacia * (tr_ret.ancho / 2 + 0.002) + e_r.hacia * e_r.carrera
    ruido_pos, ruido_giro = disp.ruido_camaras
    camara2 = Haz("camara2", c1, disp.camara2, mod.z_cinta, b_emp) if disp.camara2 is not None else None

    # la cámara 1, la cámara 2 y los haces, en el orden en que se leen
    rayos = [camara, *([camara2] if camara2 is not None else []), *haces.values(),
             *([camara_pack] if camara_pack is not None else [])]
    cercania = Cercania(m, rayos)

    def pose_medida(b: int) -> tuple[np.ndarray, float]:
        """Pose en el plano de una caja como la informa una cámara: centro y giro respecto del
        avance (la caja es simétrica a 180°), con ruido."""
        w, qx, qy, qz = d.xquat[b]
        if volt is not None and abs(d.xmat[b][8]) < 0.5:
            # todavía volcada: el avance de la cinta es perpendicular a su eje transversal
            giro = math.atan2(-d.xmat[b][1], d.xmat[b][4]) - entrada.angulo
        else:
            giro = math.atan2(2 * (w * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz)) - entrada.angulo
        giro = (giro + math.pi / 2) % math.pi - math.pi / 2
        ruido = rng_camara.normal(0.0, 1.0, 3)
        return d.xpos[b][:2] + ruido_pos * ruido[:2], giro + ruido_giro * ruido[2]
    rng_camara = np.random.Generator(np.random.PCG64(np.random.SeedSequence([u.generador.semilla, 1])))
    largo_formato = {n: 2 * f.medias[0] for n, f in u.formatos_entrada.items()}

    # cámara 3: cenital sobre la zona del delta, mide las cajas quietas en la cola
    rng_camara3 = np.random.Generator(np.random.PCG64(np.random.SeedSequence([u.generador.semilla, 3])))
    cada_camara3 = int(round(disp.periodo_camara3 / u.paso))

    def vistas_camara3() -> list[tuple[str, np.ndarray, float]]:
        x0c, x1c, y0c, y1c = disp.camara3
        out = []
        for a in activas:
            if a.estado != "linea":
                continue
            p = d.xpos[a.cuerpo.body]
            if x0c <= p[0] <= x1c and y0c <= p[1] <= y1c and abs(p[2] - mod.z_cinta) < 0.05:
                w, qx, qy, qz = d.xquat[a.cuerpo.body]
                giro = math.atan2(2 * (w * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz)) - c1.angulo
                giro = (giro + math.pi / 2) % math.pi - math.pi / 2
                ruido = rng_camara3.normal(0.0, 1.0, 3)
                out.append((a.cuerpo.formato, p[:2] + ruido_pos * ruido[:2], giro + ruido_giro * ruido[2]))
        return out

    # delta: piezas mocap ubicadas con la IK y la FK, y la ventosa
    dl = disp.delta
    ventosa = None
    eventos_delta: list[dict] = []
    delta_pasos, delta_q = array("q"), array("d")
    kits: list[dict] = []
    planificador = None
    ind_c2 = next((ind for ind in indexadas.values() if ind["puesto_delta"] >= 0), None)
    if u.final_c1 == "delta":
        if dl is None or ind_c2 is None or (disp.pulmon is None and disp.bandejas is None) or disp.camara3 is None:
            raise ValueError("el delta al final de C1 necesita el delta, el pulmón o los puestos de bandejas, la cámara 3 y una cinta "
                             "indexada que pase por su zona")
        nombre_c2 = ind_c2["tramo"].nombre
        if not perfiles[nombre_c2].ix.a_demanda:
            raise ValueError(f"{nombre_c2} tiene que indexar a demanda")
        if acum is None:
            raise ValueError("el delta al final de C1 necesita que C1 acumule sin presión")
        if disp.bandejas is not None:
            if mando_delta is not None or u.encajonado is None:
                raise ValueError("los puestos de bandejas van con el encajonado y los maneja el planificador")
        elif mando_delta is None:
            planificador = Planificador(_celda(u, disp, ind_c2, perfiles[nombre_c2]), acum, retorno=ret)
            mando_delta = planificador
    if dl is not None and (mando_delta is not None or disp.bandejas is not None):
        mocap_delta = {n: m.body_mocapid[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"delta_{n}")]
                       for n in disp_mod.PIEZAS_DELTA if n != "plataforma"}
        b_plat = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "delta_plataforma")
        j_plat = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "delta_plataforma")
        q_plat, v_plat = m.jnt_qposadr[j_plat], m.jnt_dofadr[j_plat]
        ventosa = Ventosa(m, b_plat, dl.largo_ventosa,
                          {c.body: np.array(u.formatos[f].medias) for f in u.generador.grupo for c in mod.tomables(f)})
        activa_de_cuerpo: dict[int, Activa] = {}
        pose_previa, piezas_delta = None, {}

    def alta_soporte(ind: dict, puesto: int, t: float) -> None:
        sop, tr = ind["sop"], ind["tramo"]
        plano = tr.desde + tr.direccion * (ind["s0"] + puesto * ind["paso"])
        caja = Caja(len(soportes), t, 0.0, 0.0, sop.peso, ind["nombre"])
        cu = grupo.alta(d, caja, np.array([*plano, mod.z_cinta + sop.medidas[2] / 2 + 1e-4]), tr.angulo, np.zeros(2))
        mujoco.mj_kinematics(m, d)
        p = Pieza(caja, ind["nombre"], t)
        p.muestrear(t, d, cu.body)
        soportes.append(p)
        ind["vivos"].append([Activa(p, cu, desde=t), puesto])

    encaj = None
    if u.encajonado is not None:
        if ventosa is None or (planificador is None and disp.bandejas is None):
            raise ValueError("el encajonado necesita el delta al final de C1")
        lugares = u.lugares_kit()
        encaj = final_mod.FinalDeLinea(u, mod, m, grupo, ind_c2, indexadas["c3"], perfiles[nombre_c2], perfiles["c3"],
                                     perfiles.get("vuelta"), soportes, lugares, lambda p_, cu_, t_: Activa(p_, cu_, desde=t_))
    por_puestos = encaj is not None and disp.bandejas is not None
    if por_puestos:
        celda_kit = _celda(u, disp, ind_c2, perfiles[nombre_c2])
        centros_ = [np.array([x_, disp.bandejas.y]) for x_ in disp.bandejas.centros]
        if (rc := u.rompecabezas) is not None:
            planificador = PlanificadorRompecabezas(celda_kit, acum, encaj.circuito.plc, rc.tablero, rc.modulo, rc.regla, centros_, ret)
        else:
            planificador = PlanificadorPuestos(celda_kit, acum, encaj.circuito.plc, u.lugares, centros_, ret)
        mando_delta = planificador
    # C2 a demanda: avanza con el kit completo, si se cumplen sus condiciones
    plc_c2 = None
    if ind_c2 is not None and planificador is not None and not por_puestos:
        plc_c2 = est.IndexadoC2(perfiles[ind_c2["tramo"].nombre], encaj.condiciones_c2 if encaj is not None else [])

    def kits_iniciales(t: float) -> None:
        """La línea arranca en marcha: con un kit en cada bandeja que ya pasó por el delta."""
        for a, puesto in ind_c2["vivos"]:
            if puesto <= ind_c2["puesto_delta"]:
                continue
            tr, centro = ind_c2["tramo"], d.xpos[a.cuerpo.body]
            for f, s_ in lugares.items():
                fm = u.formatos[f]
                caja = Caja(ID_INICIALES + len(activas), t, 0.0, 0.0, fm.peso, f)
                plano = centro[:2] + tr.direccion * s_
                z_ = mod.z_cinta + ind_c2["sop"].medidas[2] + fm.medias[2] + 2e-4
                cu = grupo.alta(d, caja, np.array([*plano, z_]), tr.angulo, np.zeros(2))
                mujoco.mj_kinematics(m, d)
                p = Pieza(caja, f, t)
                p.muestrear(t, d, cu.body)
                activas.append(Activa(p, cu, "suelta", t))
                activa_de_cuerpo[cu.body] = activas[-1]
                piezas.append(p)
            encaj.reg.c2[puesto] = True

    def sueltas_en(tr) -> list[Activa]:
        """Las cajas sueltas que están sobre una cinta."""
        return [a for a in activas if a.estado == "linea" and a.cuerpo.grupo != a.cuerpo.formato
                and 0.0 <= tr.avance(d.xpos[a.cuerpo.body]) <= tr.largo
                and abs(float(np.dot(d.xpos[a.cuerpo.body][:2] - tr.desde, lateral))) < tr.ancho / 2]

    def sacar_caja(tm: float, defecto: DefectoPack, formato: str) -> None:
        """Alguien saca una caja del grupo ya juntado y no la repone: el PLC no se entera."""
        tr = disp.cintas[disp.agrupadora.grupo]
        van = sueltas_en(tr)
        reg, _, _ = _medir_pack(d, van, tr, lateral, u.formatos_entrada[formato], u.pack)
        a = next(a for a, c in zip(van, reg) if c["lugar"] == defecto.lugar)
        a.estado, a.desde, a.destino = "alzada", tm, "sacada"
        a.origen = d.qpos[a.cuerpo.qpos:a.cuerpo.qpos + 7].copy()
        grupo.suspender(a.cuerpo)

    def envolver(t: float, formato: str) -> None:
        """Las cajas que están en el túnel pasan a ser un solo cuerpo, en el lugar que ocupan. Si el film se
        rompió no las sujeta: siguen sueltas."""
        nonlocal activas
        tr, pk, n = disp.cintas[disp.agrupadora.tunel], u.pack, len(packs)
        van = sueltas_en(tr)
        if not van:
            raise RuntimeError(f"t = {t:.3f} s: el túnel selló sin cajas")
        reg, centro, giro = _medir_pack(d, van, tr, lateral, u.formatos_entrada[formato], pk)
        packs.append({"t": t, "id": ID_PACKS + n, "formato": formato, "cajas": reg, "defecto": defectos[n].tipo,
                      "film": defectos[n].tipo != "film_roto", "motivo": None})
        for a in van:
            a.pack = n
        if not packs[n]["film"]:
            return
        pesos = np.array([a.pieza.caja.peso for a in van])
        caja = Caja(ID_PACKS + n, t, 0.0, giro, float(sum(pesos.tolist())), formato, defectos[n].tipo)
        medio = 2 * np.array(u.formatos_entrada[formato].medias[:2])
        # sin una caja, el film queda tenso sobre el hueco, pero el centro de masa se corre
        corrido = (0.0, 0.0) if len(van) == pk.cajas else tuple(
            pesos @ (np.array([_lugar(c["lugar"], pk) for c in reg]) * medio) / pesos.sum())
        for a in van:
            a.pieza.muestrear(t, d, a.cuerpo.body)
            a.pieza.desaparece, a.pieza.destino = t, "pack"
            grupo.baja(d, a.cuerpo)
        cu = grupo.alta(d, caja, np.array([*centro, mod.z_cinta + u.formatos[formato].medias[2]]), tr.angulo + giro, np.zeros(2),
                        centro_masa=corrido)
        mujoco.mj_kinematics(m, d)
        p = Pieza(caja, formato, t)
        p.muestrear(t, d, cu.body)
        piezas.append(p)
        nueva = Activa(p, cu, desde=t, pack=n)
        activa_de_cuerpo[cu.body] = nueva
        activas = [a for a in activas if a not in van] + [nueva]

    tm = 0.0
    t = 0.0
    pasos = int(round(u.duracion / u.paso))
    cada = int(round(1.0 / (u.muestreo_hz * u.paso)))
    if cada < 1 or not math.isclose(cada * u.paso * u.muestreo_hz, 1.0, rel_tol=1e-9):
        raise ValueError("el muestreo tiene que ser un divisor entero de la frecuencia de paso")

    tablero, senales = _tablero(u, plc, puerta, acum, ret, rastreo, planificador, plc_c2, encaj, perfiles, haces, camara,
                                camara2, acu, ventosa, volt, agrup, tunel, rev, camara_pack, reloj, lambda tm_: tm_ - disparo < ciclo_emp,
                                lambda n_, tm_: tm_ - disparos_ret[n_] < 2 * paletas[n_][2].t_salida + paletas[n_][2].t_espera,
                                lambda: cont["disparos_perdidos"], lambda: tm, lambda: t)
    cada_tablero, detenida_antes = max(int(round(est.REFRESCO / u.paso)), 1), False
    v_continua = {c.nombre: c.velocidad for c in cintas.cintas}
    ritmo_previo = 1.0

    for k in range(pasos + 1):
        t = k * u.paso
        tm = reloj.de(t)
        dtm, ritmo = u.paso, 1.0
        if u.paradas:
            dtm = reloj.de(t + u.paso) - tm
            ritmo = dtm / u.paso
            if abs(ritmo - 1.0) < 1e-9:
                dtm, ritmo = u.paso, 1.0
            plc.en_parada = reloj.irregular(t)
        mujoco.mj_kinematics(m, d)

        # 1. altas
        if aguas_arriba is not None and espera_alta is None:
            espera_alta = aguas_arriba.proxima(tm - retraso_alta)
        while espera_alta is not None and espera_alta.t + retraso_alta <= tm + 1e-12:
            c = espera_alta
            hx, _, hz = u.formatos_entrada[c.formato].medias
            hasta_alta = u.generador.borde_trasero + 2 * hx + HUECO_ALTA
            if any(a.estado == "linea" and entrada.avance(d.xpos[a.cuerpo.body])
                   - u.formatos_entrada[a.cuerpo.formato].medias[0] < hasta_alta
                   and abs(d.xpos[a.cuerpo.body][2] - mod.z_cinta) < 0.05 for a in activas):
                # la entrada está ocupada: esta caja y las que siguen esperan
                if ultima_demorada != proxima:
                    cont["altas_demoradas"] += 1
                    ultima_demorada = proxima
                retraso_alta = tm + dtm - c.t
                demora_alta += dtm
                break
            proxima += 1
            espera_alta = next(flujo, None)
            plano = entrada.desde + entrada.direccion * (u.generador.borde_trasero + hx) + lateral * c.y
            pos = np.array([*plano, mod.z_cinta + hz + 1e-4])
            forma = c.formato if agrup is None else suelta(c.formato)
            if c.defecto in danos.TIPO:
                forma = danos.grupo(c.formato, c.defecto)
            cu = grupo.alta(d, c, pos, entrada.angulo + c.giro, v_entrada * ritmo * entrada.direccion, volcada=volt is not None,
                            grupo=forma)
            mujoco.mj_kinematics(m, d)
            p = Pieza(c, forma, t)
            p.muestrear(t, d, cu.body)
            activas.append(Activa(p, cu, desde=t))
            if ventosa is not None:
                activa_de_cuerpo[cu.body] = activas[-1]
            piezas.append(p)
            cont["entradas"] += 1
        max_en_escena = max(max_en_escena, len(activas))

        # 1b. cintas indexadas
        for nombre_c, ind in indexadas.items():
            perfil = perfiles[nombre_c]
            if k == 0 and not (por_puestos and nombre_c == "c2"):
                # con encajonado, C3 arranca con una sola caja: la que se está por llenar
                for puesto in ([u.encajonado.puesto_carga] if encaj is not None and nombre_c == "c3" else range(ind["puestos"])):
                    alta_soporte(ind, puesto, t)
                if encaj is not None and nombre_c == "c3":
                    encaj.cargar(t, d)
            k_ix, tau = perfil.indice(tm)
            if k_ix > ind["k"]:
                # empieza un indexado: medir dónde quedó cada soporte (está quieto desde el anterior)
                tr = ind["tramo"]
                siguen_s = []
                if por_puestos and nombre_c == "c2":
                    errores_indexado += [(nombre_c, e_) for e_ in encaj.circuito.errores_c2(d)]
                for a, puesto in ind["vivos"]:
                    real = tr.avance(d.xpos[a.cuerpo.body])
                    if a.pieza.aparece < t - 1e-9 and ind["k"] > 0 and puesto > 0:
                        errores_indexado.append((nombre_c, real - (ind["s0"] + puesto * ind["paso"])))
                    if puesto == ind["puestos"] - 1 and encaj is not None and nombre_c == "c3":
                        encaj.en_c4.append(a)            # la caja llena pasa a C4 en este avance
                    elif puesto == ind["puestos"] - 1 and encaj is not None:
                        # la bandeja vacía sigue al elevador y entra la que esperaba en el otro
                        resto = len(_sobre(d, a, [x for x in activas if x.estado == "suelta"], ind["sop"]))
                        siguen_s.append([encaj.circuito.cambiar_en_c2(a, resto), 0])
                    elif puesto == ind["puestos"] - 1:
                        # al final de la cinta se va la bandeja, con las cajas que lleva encima
                        for b_ in _sobre(d, a, [x for x in activas if x.estado == "suelta"], ind["sop"]):
                            if b_.pieza.t[-1] != t:
                                b_.pieza.muestrear(t, d, b_.cuerpo.body)
                            b_.pieza.desaparece, b_.pieza.destino = t, "kit"
                            b_.estado = "kit"
                            cont["en_kit"] = cont.get("en_kit", 0) + 1
                            grupo.baja(d, b_.cuerpo)
                        activas = [x for x in activas if x.estado != "kit"]
                        if a.pieza.t[-1] != t:
                            a.pieza.muestrear(t, d, a.cuerpo.body)
                        a.pieza.desaparece = t
                        grupo.baja(d, a.cuerpo)
                    else:
                        siguen_s.append([a, puesto + 1])
                ind["vivos"] = siguen_s
                ind["k"], ind["entra"] = k_ix, True
            if ind["entra"] and tau >= perfil.duracion:
                if encaj is None:
                    alta_soporte(ind, 0, t)
                ind["entra"] = False

        if encaj is not None:
            if k == 0 and u.encajonado.kits_iniciales:
                kits_iniciales(t)
            # 1c. encajonado y paletizado: PLC y poses de las herramientas
            encaj.mover(k, t, tm, ritmo, d, activas, k % cada == 0, [haces[n].estado for n in disp.acumuladoras["c4"].sensores])
            if any(a.estado == "encajada" for a in activas):
                activas = [a for a in activas if a.estado != "encajada"]

        # 2. retiro desde arriba al final de C1: la primera de la cola, si la cola llegó al objetivo
        if u.final_c1 == "retiro" and tm >= proximo_retiro:
            cola = [a for a in activas if a.estado == "linea" and _en_cola(a, d, c1, mod.z_cinta)]
            if len(cola) > u.cola_objetivo:     # retira una y quedan cola_objetivo contra el tope
                a = max(cola, key=lambda a: c1.avance(d.xpos[a.cuerpo.body]))
                a.estado, a.desde = "alzada", tm
                if (pi := rastreo.primera()) is not None:
                    rastreo.quitar(pi)
                a.origen = d.qpos[a.cuerpo.qpos:a.cuerpo.qpos + 7].copy()
                grupo.suspender(a.cuerpo)
                proximo_retiro = tm + u.periodo_retiro
        for a in activas:
            if a.estado == "alzada":
                s = min((tm - a.desde) / T_ALZADA, 1.0)
                q = a.cuerpo.qpos
                d.qpos[q:q + 7] = a.origen
                d.qpos[q + 2] += ALZADA * s * s * (3 - 2 * s)
                d.qvel[a.cuerpo.dof:a.cuerpo.dof + 6] = 0.0
        # 2b. delta: ubicar las piezas con la IK de lo que pide el mando, y la ventosa
        if ventosa is not None:
            c2_arranca = plc_c2 is not None and plc_c2.scan(tm, planificador.kit_listo(tm))
            orden = mando_delta(tm, rastreo, ventosa.vacio, c2_arranca)
            for k_ in planificador.completados if por_puestos else ():
                kits.append(_medir_kit(t, d, encaj.circuito.en_puesto(d, k_), [a for a in activas if a.estado == "suelta"],
                                       planificador.esperadas(k_), ind_c2["sop"]) | {"puesto": k_})
            tcp, giro_tcp, pedir_vacio = orden.tcp, orden.giro, orden.vacio
            v_tcp, v_giro = orden.v_tcp * ritmo, orden.v_giro * ritmo
            if c2_arranca:
                bandeja = next(a for a, puesto in ind_c2["vivos"] if puesto == ind_c2["puesto_delta"])
                kits.append(_medir_kit(t, d, bandeja, [a for a in activas if a.estado == "suelta"],
                                       [(f_, s_, 0.0, 0.0) for f_, s_ in u.lugares_kit().items()], ind_c2["sop"]))
                if encaj is not None:
                    encaj.kit_completo()
            # con el delta quieto valen las piezas del paso anterior
            pose = (*np.asarray(tcp, dtype=float).tolist(), float(giro_tcp))
            movio = pose != pose_previa
            if movio:
                th = dl.ik(tcp)
                if delta_pasos and delta_pasos[-1] < k - 1:
                    delta_pasos.append(k - 1)              # hasta acá estuvo quieto
                    delta_q.extend(delta_q[-4:])
                delta_pasos.append(k)
                delta_q.extend((*th.tolist(), pose[3]))
                pose_previa, piezas_delta = pose, dl.poses(th, giro_tcp)
            for n, (pos, q) in piezas_delta.items():
                if n == "plataforma":
                    # pose y velocidad: la soldadura de la ventosa ve la velocidad real
                    d.qpos[q_plat:q_plat + 3], d.qpos[q_plat + 3:q_plat + 7] = pos, q
                    d.qvel[v_plat:v_plat + 3] = v_tcp
                    d.qvel[v_plat + 3:v_plat + 6] = (0.0, 0.0, v_giro)    # local; z local = z del mundo
                elif movio:
                    d.mocap_pos[mocap_delta[n]] = pos
                    d.mocap_quat[mocap_delta[n]] = q
            mujoco.mj_kinematics(m, d)
            libres = [a.cuerpo.body for a in activas if a.estado in ("linea", "suelta")]
            ev = ventosa.scan(t, d, pedir_vacio, libres)
            if ev is not None:
                a = activa_de_cuerpo[ev[1]]
                a.estado, a.desde = ("pegada" if ev[0] == "toma" else "suelta"), t
                reg = {"t": t, "tipo": ev[0], "id": a.pieza.caja.id}
                if ev[0] == "toma":
                    reg.update(relpos=ventosa.pegada.relpos.tolist(), relquat=ventosa.pegada.relquat.tolist())
                eventos_delta.append(reg)
                if a.pieza.t[-1] != t:                     # el guion cambia de marco justo acá
                    a.pieza.muestrear(t, d, a.cuerpo.body)
        mujoco.mj_kinematics(m, d)
        if encaj is not None:
            encaj.ventosas(t, d, activas)

        # 3. bajas: alzadas que terminaron y caídas que ya pasaron su tiempo en el piso
        vaciar_packs = False
        if en_tolva_packs:
            caidos = [a for a in activas if a.destino == "rechazo_pack"]
            en_tolva_packs = len({a.pack for a in caidos})
            vaciar_packs = en_tolva_packs >= u.pack.vaciar_tolva_con and all(t - a.desde >= ASIENTO_TOLVA for a in caidos)
        en_tolva = [a for a in activas if a.estado == "caida" and a.destino == "rechazo"]
        vaciar = len(en_tolva) >= u.vaciar_tolva_con and all(t - a.desde >= ASIENTO_TOLVA for a in en_tolva)
        siguen = []
        alturas = d.xpos[:, 2].tolist()
        for a in activas:
            b = a.cuerpo.body
            if a.estado in ("linea", "suelta") and alturas[b] < mod.z_cinta - CAIDA:
                x, y = d.xpos[b][:2]
                a.estado, a.desde = "caida", t
                a.destino = "rechazo" if (x0 <= x <= x1 and y0 <= y <= y1) else "perdida"
                if rev is not None and _en_tolva_packs(disp, x, y):
                    a.destino, en_tolva_packs = "rechazo_pack", en_tolva_packs + 1
                    packs_caidos.add(a.pack)
                else:
                    cont["rechazo" if a.destino == "rechazo" else "perdidas"] += 1
            # la tolva de rechazo se vacía entera cuando junta `vaciar_tolva_con` cajas
            # quietas; las perdidas se retiran solas después de `retiro_rechazo`
            fin = (a.estado == "alzada" and tm - a.desde >= T_ALZADA) or \
                  (a.estado == "caida" and a.destino == "perdida" and t - a.desde >= u.retiro_rechazo) or \
                  (a.estado == "caida" and a.destino == "rechazo" and vaciar) or \
                  (a.estado == "caida" and a.destino == "rechazo_pack" and vaciar_packs)
            if fin:
                if a.estado == "alzada" and not a.destino:
                    a.destino = "retirada"
                if a.pieza.t[-1] != t:
                    a.pieza.muestrear(t, d, b)
                a.pieza.desaparece = t
                a.pieza.destino = a.destino
                if a.destino == "retirada":
                    cont["retiradas"] += 1
                grupo.baja(d, a.cuerpo)
            else:
                siguen.append(a)
        activas = siguen

        # 3b. campo y PLC de la entrada
        lecturas = [h.leer(m, d) if cerca else h.libre() for h, cerca in zip(rayos, cercania.leer(d))]
        g_cam = lecturas[0]
        antes = camara.flanco_previo
        camara.flanco_previo = g_cam >= 0
        fmt_cam = formato_de_geom.get(g_cam) if (g_cam >= 0 and not antes) else None
        rastreo.scan(encoders, tm)
        if disp.camara3 is not None and k % cada_camara3 == 0:
            rastreo.medir_cola(tm, vistas_camara3(), DISTANCIA_RECAPTURA, disp.camara3)
        if fmt_cam is not None and agrup is None:
            # la cámara informa la pose de la caja que cortó el haz, con ruido
            b_cam = m.geom_bodyid[g_cam]
            caja_id = next((a.pieza.caja.id for a in activas if a.cuerpo.body == b_cam), -1)
            rastreo.captura(t, fmt_cam, largo_formato[fmt_cam], *pose_medida(b_cam), caja_id)
        if camara2 is not None:
            g2 = lecturas[1]
            if g2 >= 0 and not camara2.flanco_previo and g2 in formato_de_geom:
                rastreo.recaptura(formato_de_geom[g2], *pose_medida(m.geom_bodyid[g2]), DISTANCIA_RECAPTURA)
                if g2 in dano_de_geom:
                    cont["danadas_camara2"] += 1
            camara2.flanco_previo = g2 >= 0
        if camara_pack is not None:
            g_p = lecturas[-1]
            if g_p >= 0 and not camara_pack.flanco_previo and g_p in formato_de_geom and rev.mirando:
                b_p = m.geom_bodyid[g_p]
                visto = packs[activa_de_cuerpo[b_p].pack]
                pose_p = pose_medida(b_p)
                formatos_p = {c["formato"] for c in visto["cajas"]}          # los de las cajas, no el que supone el túnel
                rev.ver(VistaPack(formatos_p.pop() if len(formatos_p) == 1 else "mezclado", len(visto["cajas"]), visto["film"]))
            camara_pack.flanco_previo = g_p >= 0
            rev.haz, rev.delante = haces["r_pack"].estado, haces["r_fila"].estado
            decididos, empujes = len(rev.decisiones), len(rev.empujes)
            rev.scan(tm)
            if len(rev.empujes) > empujes:
                disparos_ret["pack"] = tm
            if len(rev.decisiones) > decididos:
                visto["motivo"], visto["t_revision"] = rev.decisiones[-1][1], t
                aguas_arriba.revisado(not visto["motivo"])
                if not visto["motivo"]:
                    # el rastreo sigue solo a los que van a llegar a C1
                    pista_p = rastreo.captura(t, visto["formato"], 2 * u.formatos[visto["formato"]].medias[0], *pose_p, visto["id"])
                    pista_p.aceptada, pista_p.empuje_resuelto = True, True
        if agrup is not None:
            agrup.e = SenalesAgrupadora(haces["g_fila"].estado, haces["g_tope"].estado)
            tunel.haz = haces["t_llega"].estado
            empujes, sellados, salieron = len(agrup.empujes), len(tunel.sellados), len(agrup.grupos)
            agrup.scan(tm)
            if len(agrup.grupos) > salieron:
                defectos.append(next(sorteo_packs))
                if defectos[-1].tipo == "incompleto":
                    sacar_caja(tm, defectos[-1], agrup.grupos[-1][1])
            if len(agrup.empujes) > empujes:
                disparos_ret["agrupador"] = tm
            tunel.scan(tm)
            if len(tunel.sellados) > sellados:
                envolver(t, tunel.sellados[-1][1])
            d.qpos[q_tg], v_t = perfil_tramos(tm, agrup.topes, disp.agrupadora.tope.carrera, disp.agrupadora.tope.t_mov, inicial=0)
            d.qvel[v_tg] = v_t * ritmo
        if volt is not None:
            volt.e = SenalesVolteador(haces["v_entrada"].estado, haces["v_tope"].estado, haces["v_de_canto"].estado)
            antes = volt.volteadas
            volt.scan(tm)
            if volt.volteadas != antes:
                rastreo.volteada(disp.volteador.esquina, {n: 2 * f.medias[0] for n, f in u.formatos.items()})
            d.qpos[q_volt], v_l = volt.angulo(tm)
            d.qvel[v_volt] = v_l * ritmo
        if acum is not None:
            acum.scan(tm, haces["s3"].estado, [haces[n].estado for n in acu.sensores])
        if ret is not None:
            ev_r = ret.scan(tm)
            if ev_r is not None:
                tipo_r, caja_r = ev_r
                disparos_ret[tipo_r] = tm
                if tipo_r == "reingreso":
                    # la caja cae en C1 contra la cara de la paleta al final de su carrera
                    p_r = tr_ret.desde + tr_ret.direccion * caja_r.s
                    p_r = p_r + e_r.hacia * (float(np.dot(cara_reingreso - p_r, e_r.hacia)) + caja_r.ancho / 2)
                    rastreo.reingreso(t, caja_r.formato, caja_r.largo, p_r, 0.0, caja_r.caja_id, caja_r.aceptada)
        for n_e, (q_e, v_e_, e_e) in paletas.items():
            x_e, v_e = _perfil_empujador(tm - disparos_ret[n_e], e_e)
            d.qpos[q_e], d.qvel[v_e_] = x_e, v_e * ritmo
        n_ev = len(plc.eventos)
        if plc.scan(tm, haces["s1"].estado, haces["s2"].estado, fmt_cam, celda.lectura(d), v_bal * tm,
                    dano_de_geom.get(g_cam, "") if fmt_cam is not None else ""):
            if tm - disparo >= ciclo_emp:
                disparo = tm
                disparos.append(tm)
            else:
                cont["disparos_perdidos"] += 1     # el empujador todavía no volvió: la caja sigue
                plc.eventos[-1]["tipo"] = "sin_empujar"
        for ev in plc.eventos[n_ev:]:
            ev["t"] = t
            if ev["tipo"] == "pesaje":
                if agrup is None:
                    rastreo.decidir(ev["aceptada"])
                elif ev["aceptada"]:
                    agrup.aceptada(ev["formato"])
                if aguas_arriba is not None:
                    aguas_arriba.decidir(ev["aceptada"])
                sobre = [a for a in activas if a.estado == "linea"
                         and 0.0 <= tramo_bal.avance(d.xpos[a.cuerpo.body]) <= tramo_bal.largo]
                if len(sobre) == 1:
                    ev["id"] = sobre[0].pieza.caja.id
                    ev["peso_real_kg"] = float(m.body_mass[sobre[0].cuerpo.body])
            elif ev["tipo"] in ("empujador", "sin_confirmar", "sin_empujar"):
                if agrup is None:
                    rastreo.empuje(ev["tipo"] == "empujador")
                if recibe is not None and ev["tipo"] == "empujador":
                    recibe.empujada()
        x_emp, v_e = _perfil_empujador(tm - disparo, emp)
        d.qpos[q_emp], d.qvel[v_emp] = x_emp, v_e * ritmo
        if puerta is not None:
            if puerta.scan(tm, haces["sa"].estado, haces["s0"].estado,
                           permiso=(recibe.permiso() if recibe is not None else True) and (volt is None or volt.lista)) and recibe is not None:
                recibe.liberada()
            x_cp, vel_cp = puerta.carrera(tm, cp.carrera)
            d.qpos[q_cp], d.qvel[v_cp] = x_cp, vel_cp * ritmo

        # 3c. estados y señales, con todo el PLC ya resuelto
        senales.scan(t)
        detenida = bool(u.paradas) and reloj.detenida(t)
        if k % cada_tablero == 0 or detenida != detenida_antes:
            detenida_antes = detenida
            for e_ in tablero:
                e_.scan(t, tm, detenida)

        # 4. muestreo
        if k % cada == 0:
            rastreo.registrar(t)
            for a in [*activas, *(v[0] for ind in indexadas.values() for v in ind["vivos"]),
                      *(encaj.sueltas if encaj is not None else ())]:
                if a.pieza.t[-1] != t:
                    a.pieza.muestrear(t, d, a.cuerpo.body)

        if k == pasos:
            break
        # 5. física
        if ritmo != ritmo_previo:
            for n_c, v_c in v_continua.items():
                por_nombre[n_c].velocidad = v_c * ritmo
            ritmo_previo = ritmo
        for nombre_c, perfil in perfiles.items():
            por_nombre[nombre_c].velocidad = perfil.velocidad(tm + 0.5 * dtm) * ritmo
        if acum is not None:
            for nz, v in zip(acu.zonas, acum.avanzar(dtm)):
                por_nombre[nz].velocidad = v * ritmo
        if ret is not None:
            por_nombre[disp.retorno.cinta].velocidad = ret.avanzar(dtm) * ritmo
        if volt is not None:
            por_nombre[disp.volteador.cinta].velocidad = volt.avanzar(dtm) * ritmo
        if agrup is not None:
            for nombre_c, sec in ((disp.agrupadora.carril, agrup.carril), (disp.agrupadora.grupo, agrup), (disp.agrupadora.tunel, tunel),
                                  (disp.agrupadora.revision, rev)):
                por_nombre[nombre_c].velocidad = sec.avanzar(dtm) * ritmo
        if encaj is not None:
            for n_c, z in zip(disp.acumuladoras["c4"].zonas, encaj.c4.zonas):
                por_nombre[n_c].velocidad = z.avanzar(dtm) * ritmo
        if por_puestos:
            for n_c, v_c in encaj.circuito.velocidades(tm + 0.5 * dtm).items():
                por_nombre[n_c].velocidad = v_c * ritmo
        elif encaj is not None:
            v_baja, v_sube = encaj.circuito.plc.velocidades(tm + 0.5 * dtm)
            por_nombre["elevador_baja"].velocidad, por_nombre["elevador_sube"].velocidad = v_baja * ritmo, v_sube * ritmo
        cintas.aplicar(d)
        for tr in linea_tramos:
            encoders[tr.nombre] += por_nombre[tr.nombre].velocidad * u.paso
        mujoco.mj_step(m, d)
        if d.warning[mujoco.mjtWarning.mjWARN_BADQACC].number or np.abs(d.qvel).max() > V_MAX:
            raise RuntimeError(f"simulación inestable en t = {d.time:.3f} s")
        if observador is not None:
            sop = [*(v[0] for ind in indexadas.values() for v in ind["vivos"]), *(encaj.sueltas if encaj is not None else ())]
            observador(d.time, m, d, activas, sop)

    for a in activas:
        a.pieza.desaparece = u.duracion
        if a.estado == "caida":
            a.pieza.destino = a.destino          # sigue en la tolva o en el piso
    for ind in indexadas.values():
        for a, _ in ind["vivos"]:
            a.pieza.desaparece = u.duracion
    if encaj is not None:
        for a in encaj.sueltas:
            a.pieza.desaparece = u.duracion
        for p in soportes:
            if math.isnan(p.desaparece):         # pilas de planchas y palets
                p.desaparece = u.duracion
        cont.update({f"final_{k_}": v_ for k_, v_ in encaj.resultado(reloj.real).contadores.items()})
    cont["en_linea"] = sum(a.estado != "caida" for a in activas)
    cont["en_tolva"] = sum(a.estado == "caida" and a.destino == "rechazo" for a in activas)
    cont.update({f"plc_{k_}": v_ for k_, v_ in plc.contadores.items()})
    cont.update(rastreo_sin_pista=rastreo.sin_pista, rastreo_otro_formato=rastreo.otro_formato,
                rastreo_cola_sin_caja=rastreo.cola_sin_caja)
    if ventosa is not None:
        cont["en_pulmon"] = int(sum(a.estado == "suelta" and disp.pulmon is not None and _en_pulmon(d, a, disp.pulmon) for a in activas))
        cont["pegada_al_final"] = int(ventosa.vacio)
    if planificador is not None:
        cont.update({f"delta_{k_}": v_ for k_, v_ in planificador.contadores.items()})
    if acum is not None:
        cont.update({f"zonas_{k_}": v_ for k_, v_ in acum.contadores.items()})
    if ret is not None:
        cont.update({f"retorno_{k_}": v_ for k_, v_ in ret.contadores.items()})
        cont["retorno_al_final"] = len(ret.cajas)
    if volt is not None:
        cont.update(volteador_volteadas=volt.volteadas, volteador_fallas=volt.fallas)
    if agrup is not None:
        cont.update(packs=len(packs), agrupadora_fallas=agrup.fallas, tunel_fallas=tunel.fallas,
                    revision_fallas=rev.fallas, packs_rechazados=rev.rechazados,
                    # contra lo que de verdad tenía cada pack, no contra lo que vio la cámara
                    packs_malos_aceptados=sum(bool(p["defecto"]) and p["motivo"] == "" for p in packs),
                    packs_buenos_rechazados=sum(not p["defecto"] and bool(p["motivo"]) for p in packs),
                    packs_en_tolva=len(packs_caidos))
    cont["demora_alta_s"] = round(demora_alta, 3)
    if puerta is not None:
        cont.update(compuerta_liberaciones=puerta.liberaciones, compuerta_dobles=puerta.dobles,
                    compuerta_cierres=puerta.cierres)
    # cruce entre la decisión del PLC y lo que pasó con cada caja
    pesajes = [ev for ev in plc.eventos if ev["tipo"] == "pesaje"]
    decision = {ev["id"]: ev["aceptada"] for ev in pesajes if "id" in ev}
    cont["pesajes_sin_id"] = len(pesajes) - len(decision)
    cont["sin_pesar"] = sum(p.caja.id not in decision for p in piezas if not ID_PACKS <= p.caja.id < ID_INICIALES)
    cont["rechazadas_retiradas"] = sum(decision.get(p.caja.id) is False and p.destino == "retirada" for p in piezas)
    cont["aceptadas_en_tolva"] = sum(decision.get(p.caja.id) is True and p.destino == "rechazo" for p in piezas)
    inicios = {n: list(p.inicios) for n, p in perfiles.items() if p.inicios is not None}
    return ResultadoLinea(u, m, piezas, max_en_escena, cont, soportes, errores_indexado, plc.eventos, disparos,
                          puerta, rastreo, eventos_delta, inicios, kits, planificador, acum, ret, volt,
                          agrup, tunel, rev, packs, np.array(delta_pasos, dtype=np.int64), np.array(delta_q).reshape(-1, 4),
                          encaj.resultado(reloj.real) if encaj is not None else None, tablero, senales, reloj)


def _volteador(u: UniversoLinea, disp, acum) -> Volteador:
    """El PLC del volteador, y lo que tiene que cumplir la línea para que ande."""
    vd, tr = disp.volteador, disp.cintas[disp.volteador.cinta]
    v, acu = u.cintas[vd.cinta].velocidad, disp.acumuladoras.get("c1")
    if acum is None or not np.allclose(tr.hasta, acu.recta.desde):
        raise ValueError("el volteador va justo antes de C1, y C1 acumula sin presión")
    if not math.isclose(v, u.cintas[acu.zonas[0]].velocidad):
        raise ValueError("la cinta del volteador va a la velocidad de C1: con un salto, las cajas de canto vuelcan")
    if not u.arrastre_en_la_base:
        raise ValueError("con cajas de canto, el arrastre de las cintas va en la base (\"arrastre_en_la_base\": true)")
    esquina = tr.avance(vd.esquina)
    ciclo = ciclo_minimo(v, vd.rampa, vd.t_giro, vd.t_vuelta, vd.frente, esquina - tr.avance(disp.sensores["v_entrada"].pos))
    if u.periodo_compuerta < ciclo:
        raise ValueError(f"el volteador tarda {ciclo:.2f} s por caja y la compuerta libera una cada {u.periodo_compuerta:.2f} s")
    altos = [2 * u.formatos[f].medias[2] for f, p in u.generador.mezcla.items() if p > 0]
    gruesos = [2 * u.formatos[f].medias[0] for f, p in u.generador.mezcla.items() if p > 0]
    if max(altos) > esquina or not max(gruesos) < disp.sensores["v_de_canto"].altura < min(altos):
        raise ValueError("alguna caja no entra en el volteador o el haz de arriba no la distingue de una acostada")
    return Volteador(v, vd.rampa, vd.t_giro, vd.t_vuelta, vd.frente)


def _en_tolva_packs(disp, x: float, y: float) -> bool:
    x0, x1, y0, y1, _, _ = disp.tolva_packs
    # las que caen pegadas al borde de la cinta todavía están por entrar
    return x0 <= x <= x1 and y0 <= y <= y1 + 0.03


def _lugar(n: int, pk) -> tuple[float, float]:
    """Lugar `n` de la grilla del pack, en cajas desde su centro: a lo largo y a lo ancho."""
    return n // pk.filas - (pk.fila - 1) / 2, n % pk.filas - (pk.filas - 1) / 2


def _revision(u: UniversoLinea, disp, acum) -> Revision:
    """El PLC de la revisión de packs, y lo que tiene que cumplir la planta para que el empujador los saque enteros."""
    a, e = disp.agrupadora, disp.empujadores["pack"]
    if acum is None:
        raise ValueError("el modo pack necesita que C1 acumule sin presión")
    tr, tunel, v = disp.cintas[a.revision], disp.cintas[a.tunel], u.cintas[a.revision].velocidad
    caja = next(u.formatos_entrada[f] for f, p in u.generador.mezcla.items() if p > 0)
    L, W = 2 * caja.medias[0] * u.pack.fila, 2 * caja.medias[1] * u.pack.filas
    camara, haz, centro = tr.avance(a.camara), tr.avance(disp.sensores["r_pack"].pos), tr.avance(e.pos)
    # con el film roto puede quedar una sola caja: cada una de las que van a lo largo necesita un haz que la vea
    haces = [tr.avance(disp.sensores[s].pos) - centro for s in ("r_pack", "r_fila")]
    if any(min(abs(x - (k - (u.pack.fila - 1) / 2) * 2 * caja.medias[0]) for x in haces) > caja.medias[0] - 0.005 for k in range(u.pack.fila)):
        raise ValueError("los haces del empujador de packs no ven todas las cajas del pack centrado")
    if e.largo < L or abs(haz - centro) > L / 2 - 0.01 or centro + L / 2 > tr.avance(disp.sensores["s3"].pos):
        raise ValueError("el empujador de packs no cubre el pack, o su haz no lo ve cuando está centrado")
    # la paleta tiene que dejar afuera de la cinta el centro de la última fila: con el film roto van sueltas
    if e.carrera - 0.002 + caja.medias[1] < tr.ancho + 0.005 or W > tr.ancho:
        raise ValueError("la carrera del empujador de packs no alcanza a sacar la última fila")
    g = GeometriaRevision(tunel.largo - tunel.avance(disp.sensores["t_llega"].pos) + camara, haz - camara,
                          centro + L / 2 - haz, L, tr.largo - haz, 2 * e.t_salida + e.t_espera)
    return Revision(g, v, a.rampa, u.pack.cajas, acum.empujada)


def _agrupadora(u: UniversoLinea, disp, acum, rev: Revision) -> tuple[Agrupadora, Tunel]:
    """El PLC de la agrupadora y el del túnel, y lo que tiene que cumplir la planta para el pack del universo."""
    a, pk = disp.agrupadora, u.pack
    fmts = [u.formatos_entrada[f] for f, p in u.generador.mezcla.items() if p > 0]
    largo, ancho = 2 * fmts[0].medias[0], 2 * fmts[0].medias[1]
    if any(not (math.isclose(2 * f.medias[0], largo) and math.isclose(2 * f.medias[1], ancho)) for f in fmts):
        raise ValueError("la agrupadora trabaja con cajas de un solo largo y un solo ancho")
    carril, cinta, tunel, e = disp.cintas[a.carril], disp.cintas[a.grupo], disp.cintas[a.tunel], disp.empujadores["agrupador"]
    lat = np.array([-cinta.direccion[1], cinta.direccion[0]])
    tope = carril.largo                                      # avance de la cara del tope del carril
    L, W = pk.fila * largo, pk.filas * ancho
    # la paleta termina en el borde del pack y cubre la fila sin tocar a la que sigue
    cara = float(np.dot(e.pos - cinta.desde, lat)) - carril.ancho / 2 - 0.002 + e.carrera
    if not math.isclose(cara, -W / 2, abs_tol=5e-4) or not math.isclose(carril.avance(e.pos), tope - L / 2, abs_tol=5e-4) \
            or not L - 0.02 <= e.largo <= L:
        raise ValueError("el empujador de la agrupadora no corresponde a la fila del pack")
    s_fila, s_tope = (carril.avance(disp.sensores[n].pos) for n in ("g_fila", "g_tope"))
    if not (tope - L < s_fila < tope - L + largo and tope - largo < s_tope < tope):
        raise ValueError("las fotocélulas de la agrupadora no miran al último y al primer lugar de la fila")
    if not np.isclose(cinta.avance(a.tope.cara), cinta.avance(carril.hasta)):
        raise ValueError("el tope del carril y el del grupo van a la misma altura")
    v_c, v_g, v_t, v_r = (u.cintas[n].velocidad for n in (a.carril, a.grupo, a.tunel, a.revision))
    if not math.isclose(v_g, v_t) or not math.isclose(v_t, v_r):
        raise ValueError("la cinta del grupo, la del túnel y la de revisión van a la misma velocidad")
    espera = cinta.largo - cinta.avance(a.tope.cara)         # m entre el tope y el final de la cinta
    if v_g * v_g / (2 * a.rampa) > espera:
        raise ValueError("la cinta del grupo no llega a su velocidad antes de que la primera caja pise la del túnel")
    s_llega = tunel.avance(disp.sensores["t_llega"].pos)
    frena = v_t * v_t / (2 * a.rampa)
    if s_llega + frena > tunel.largo or s_llega + frena - L < 0.01:
        raise ValueError("el pack no queda entero en el túnel")
    pase = disp.pase[0] + disp.pase[1] / 2 if disp.pase is not None else 0.0
    g = GeometriaGrupo(pk.fila, pk.filas, largo, L + max(espera + pase, a.tope.espesor) + 0.01, 2 * e.t_salida + e.t_espera, a.tope.t_mov)
    if u.periodo_compuerta * pk.fila < (necesita := ciclo_fila(g, v_c, a.rampa_carril)):
        raise ValueError(f"la agrupadora ocupa {necesita:.2f} s por fila y la compuerta manda una cada {u.periodo_compuerta * pk.fila:.2f} s")
    # la balanza decide con la caja entera adentro: a `asentar + pesar` desde que su borde trasero libró S1
    bal, sal = disp.cintas[disp.balanza], disp.cintas[disp.empujador.cinta]
    v_s = u.cintas[sal.nombre].velocidad
    if not np.allclose(bal.hasta, sal.desde) or not np.allclose(sal.hasta, carril.desde):
        raise ValueError("el carril sigue a la salida, y la salida a la balanza")
    decide = bal.avance(disp.sensores["s1"].pos) + v_s * (u.asentamiento_pesaje + u.ventana_pesaje) + largo / 2
    camino = Camino(bal.largo - decide + sal.largo, s_fila - largo / 2, v_s)

    def sale_uno(formato: str) -> None:
        rev.viene(formato)
        acum.liberada()
    tn = Tunel(GeometriaTunel(espera + s_llega, tunel.largo - s_llega), v_t, a.rampa, pk.t_sellado,
               lambda: rev.lista and acum.permiso(), sale_uno)
    return Agrupadora(g, v_g, a.rampa, v_c, a.rampa_carril, tn, camino), tn


def _medir_pack(d: mujoco.MjData, van: list[Activa], tr, lateral: np.ndarray, caja, pk) -> tuple[list[dict], np.ndarray, float]:
    """Cada caja del grupo con su lugar en la grilla, y el centro y el giro del pack."""
    pos = np.array([d.xpos[a.cuerpo.body][:2] for a in van])
    giros = []
    for a in van:
        w, qx, qy, qz = d.xquat[a.cuerpo.body]
        g = math.atan2(2 * (w * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz)) - tr.angulo
        giros.append((g + math.pi / 2) % math.pi - math.pi / 2)
    # el centro de la grilla sale de los bordes: con una caja de menos, el promedio no es el centro
    s, y = (pos - tr.desde) @ tr.direccion, (pos - tr.desde) @ lateral
    c_s, c_y = (s.min() + s.max()) / 2, (y.min() + y.max()) / 2
    largo, ancho = 2 * caja.medias[0], 2 * caja.medias[1]
    lugares = [(i * largo, j * ancho) for i, j in (_lugar(n, pk) for n in range(pk.cajas))]
    reg = []
    for a, si, yi, g in zip(van, s - c_s, y - c_y, giros):
        n = min(range(len(lugares)), key=lambda n: math.hypot(si - lugares[n][0], yi - lugares[n][1]))
        reg.append({"id": a.pieza.caja.id, "formato": a.cuerpo.formato, "lugar": n,
                    "error": [float(si - lugares[n][0]), float(yi - lugares[n][1])], "giro": float(g)})
    return reg, tr.desde + tr.direccion * c_s + lateral * c_y, float(np.mean(giros))


def _transito(tramos: list, u: UniversoLinea, desde, hasta) -> float:
    """s que puede tardar como mucho una caja entre dos sensores de la línea, con 1 s de margen."""
    total, dentro = 1.0, False
    for tr in tramos:
        a = tr.avance(desde.pos) if tr.nombre == desde.cinta else 0.0
        b = tr.avance(hasta.pos) if tr.nombre == hasta.cinta else tr.largo
        dentro = dentro or tr.nombre == desde.cinta
        if dentro:
            total += max(b - a, 0.0) / u.cintas[tr.nombre].velocidad
        if tr.nombre == hasta.cinta:
            break
    return total


def _tablero(u, plc, puerta, acum, ret, rastreo, plan, plc_c2, encaj, perfiles, haces, camara, camara2, acu, ventosa, volt, agrup, tunel, rev, camara_pack, reloj,
             empujando, en_ciclo, perdidos, tm, t) -> tuple[list[est.Estacion], Registro]:
    """Las estaciones y las señales que tiene este universo. `tm` y `t` dan los tiempos del scan."""
    de_entrada = [camara, *(haces[n] for n in ("sa", "s0", "s1", "s2") if n in haces)]
    miran = {"entrada": est.entrada(plc, de_entrada, haces.get("sa"), empujando, puerta, acum if agrup is None else agrup, perdidos, volt,
                                 *([] if agrup is None else [lambda: f"la agrupadora {'está detenida' if agrup.motivo_falla else 'no tiene lugar'}"]))}
    nombres = [n for n in haces if n in ("sa", "s0", "s1", "s2", "s3")]
    rayos = [haces[n] for n in nombres]
    if acum is not None:
        nombres += [f"zona_{k + 1:02d}" for k in range(len(acu.sensores))]
        rayos += [haces[n] for n in acu.sensores]
    lee = [(nombres, lambda: [h.estado for h in rayos])]
    if volt is not None:
        miran["volteador"] = est.secuencia(volt, est.PASOS_VOLTEADOR)
        lee.append((["volteador_entrada", "volteador_tope", "volteador_de_canto", "volteador_cinta", "volteador_girar"],
                    lambda: [volt.e.entrada, volt.e.tope, volt.e.de_canto, volt.marcha, bool(volt.movimientos and volt.movimientos[-1][1])]))
    if agrup is not None:
        miran["agrupadora"] = est.agrupadora(agrup)
        miran["tunel"] = est.secuencia(tunel, est.PASOS_TUNEL)
        lee.append((["grupo_fila", "grupo_tope", "carril_cinta", "grupo_empujar", "grupo_cinta", "grupo_tope_subir", "permiso_grupo",
                     "tunel_llega", "tunel_cinta", "tunel_calor", "tunel_listo"],
                    lambda: [agrup.e.fila, agrup.e.tope, agrup.carril.marcha, en_ciclo("agrupador", tm()), agrup.marcha,
                             bool(agrup.topes and agrup.topes[-1][1]), agrup.permiso(), tunel.haz, tunel.marcha,
                             bool(tunel.sellando and tunel.sellando[-1][1]), tunel.lista]))
        miran["revision"] = est.revision(rev)
        lee.append((["camara_packs", "pack_en_empujador", "pack_adelante", "revision_cinta", "pack_empujar", "revision_lista"],
                    lambda: [camara_pack.flanco_previo, rev.haz, rev.delante, rev.marcha, en_ciclo("pack", tm()), rev.lista]))
    if u.paradas:
        def botones() -> list[bool]:
            paso = reloj.paso(t())
            return [paso in ("frenando", "parada"), paso == "rearmada", paso == "arrancando"]
        lee.append((["emergencia", "rearme", "marcha"], botones))
    if puerta is not None:
        lee.append((["compuerta_abrir"], lambda: [puerta.abierta]))
    if camara2 is not None:
        lee.append((["camara1", "camara2"], lambda: [camara.flanco_previo, camara2.flanco_previo]))
    else:
        lee.append((["camara1"], lambda: [camara.flanco_previo]))
    if u.generador.danos:
        lee.append((["camara1_dano"], lambda: [camara.flanco_previo and bool(plc.dano_camara)]))
    if acum is not None:
        miran["c1"] = est.c1(acum, rastreo, ret)
        lee += [([f"motor_{k + 1:02d}" for k in range(len(acu.sensores))], lambda: acum.e.marcha),
                (["permiso_c1"], lambda: [acum.permiso()])]
    if ret is not None:
        lee.append((["motor_retorno", "empujador", "desvio", "reingreso"],
                    lambda: [ret.marcha, empujando(tm()), en_ciclo("desvio", tm()), en_ciclo("reingreso", tm())]))
    else:
        lee.append((["empujador"], lambda: [empujando(tm())]))
    if plan is not None:
        miran["delta"] = est.delta(plan) if plc_c2 is not None else est.delta_puestos(plan)
        lee.append((["delta_vacio", "delta_tomada", "kit_completo"],
                    lambda: [plan.vacio, ventosa.vacio, plc_c2.kit if plc_c2 is not None else bool(plan.completados)]))
    c2, c3 = perfiles["c2"], perfiles["c3"]
    if encaj is None:
        miran["c2"] = est.c2(plc_c2) if plc_c2 is not None else est.por_reloj(c2)
        miran["c3"] = est.por_reloj(c3)
    else:
        miran |= encaj.estaciones(plc_c2)
        lee.append(encaj.senales())

    def indexadas() -> list[bool]:
        a, b = c2.en_movimiento(tm()), c3.en_movimiento(tm())
        return [not a, a, not b, b]
    lee.append((["c2_quieta", "c2_indexar", "c3_quieta", "c3_indexar"], indexadas))
    otros = {"c2": "C2"} if "puestos" in miran else {}       # ahí no hay elevadores
    return [est.Estacion(n, miran[n], otros.get(n)) for n in est.ESTACIONES if n in miran], Registro(lee)


def _celda(u: UniversoLinea, disp, ind: dict, perfil: PerfilIndexado) -> Celda:
    c1, c2 = disp.recta("c1"), ind["tramo"]
    acu = disp.acumuladoras.get("c1")
    v_c1 = u.cintas[acu.zonas[0] if acu is not None else "c1"].velocidad
    zd = disp.zonas["delta"]
    # con varios puestos, los lugares del kit van respecto del centro de cada uno, y los rieles un poco más arriba que C2
    pb = disp.bandejas
    centro_bandeja = np.zeros(2) if pb is not None else c2.desde + c2.direccion * (ind["s0"] + ind["puesto_delta"] * ind["paso"])
    kit = {f: centro_bandeja + c2.direccion * s for f, s in u.lugares_kit().items()}
    return Celda(
        c1=c1, v_c1=v_c1, tope=c1.largo, centro=zd.centro, radio=zd.radio,
        z_cinta=disp.z_cinta, altos={f: 2 * fm.medias[2] for f, fm in u.formatos.items()},
        largos={f: 2 * fm.medias[0] for f, fm in u.formatos.items()},
        anchos={f: 2 * fm.medias[1] for f, fm in u.formatos.items()},
        lugares_pulmon=disp.pulmon.lugares if disp.pulmon is not None else (), kit=kit, giro_bandeja=c2.angulo,
        z_bandeja=disp.z_cinta + ind["sop"].medidas[2] + (pb.escalon if pb is not None else 0.0), duracion_indexado=perfil.duracion,
    )


def _local(d: mujoco.MjData, b: int, p: np.ndarray) -> np.ndarray:
    return d.xmat[b].reshape(3, 3).T @ (p - d.xpos[b])


def _sobre(d: mujoco.MjData, soporte: Activa, cajas: list[Activa], sop) -> list[Activa]:
    """Las cajas apoyadas sobre una bandeja."""
    lx, ly, lz = (v / 2 for v in sop.medidas)
    out = []
    for a in cajas:
        q = _local(d, soporte.cuerpo.body, d.xpos[a.cuerpo.body])
        if abs(q[0]) <= lx and abs(q[1]) <= ly and lz < q[2] < lz + 0.1:
            out.append(a)
    return out


def _en_pulmon(d: mujoco.MjData, a: Activa, pu) -> bool:
    p = d.xpos[a.cuerpo.body]
    return pu.x[0] <= p[0] <= pu.x[1] and pu.y[0] <= p[1] <= pu.y[1]


def _medir_kit(t: float, d: mujoco.MjData, bandeja: Activa, cajas: list[Activa],
               esperadas: list[tuple[str, float, float, float]], sop) -> dict:
    """Qué lleva la bandeja que sale de la zona del delta, dónde va cada caja y cuánto se aparta de ahí.
    `esperadas`: formato, lugar en la bandeja (m) y giro de cada una; si hay varias del mismo formato, vale la más cercana."""
    b = bandeja.cuerpo.body
    w, qx, qy, qz = d.xquat[b]
    giro_b = math.atan2(2 * (w * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz))
    out = []
    for a in _sobre(d, bandeja, cajas, sop):
        q = _local(d, b, d.xpos[a.cuerpo.body])
        f = a.cuerpo.formato
        w, qx, qy, qz = d.xquat[a.cuerpo.body]
        _, x, y, giro = min((e for e in esperadas if e[0] == f), key=lambda e: math.hypot(q[0] - e[1], q[1] - e[2]), default=(f, math.nan, 0.0, 0.0))
        g = math.atan2(2 * (w * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz)) - giro_b - giro
        out.append({"formato": f, "id": a.pieza.caja.id,
                    "lugar": (x, y, giro), "error": [float(q[0] - x), float(q[1] - y)],
                    "giro": float((g + math.pi / 2) % math.pi - math.pi / 2)})
    return {"t": t, "bandeja": bandeja.pieza.caja.id, "cajas": out}


def validar_campo(u: UniversoLinea, v_bal: float, emp, ancho_cinta: float, largo_balanza: float) -> None:
    """Que la ventana de pesaje termine con la caja más larga todavía entera sobre la balanza
    (la ventana abre cuando su borde trasero entra), y que la balanza y el empujador den abasto
    con los huecos más chicos que puede sortear el generador. Con factor f = v_bal / v_entrada,
    una caja de largo L seguida por un hueco h en la entrada deja sobre los tramos rápidos un hueco (f − 1)·L + f·h y llega al empujador
    (L + h) / v_entrada después que la anterior. Además, la paleta tiene que estar de vuelta
    fuera del camino de la caja siguiente cuando esta llega a su borde."""
    ciclo_emp = 2 * emp.t_salida + emp.t_espera
    g = u.generador
    v_in = u.cintas[g.cinta].velocidad
    f = v_bal / v_in
    largos = [2 * u.formatos_entrada[n].medias[0] for n, p in g.mezcla.items() if p > 0]
    entera = (largo_balanza - max(largos)) / v_bal
    if u.asentamiento_pesaje + u.ventana_pesaje > entera + 1e-9:
        raise ValueError(f"la caja más larga está entera sobre la balanza {entera * 1000:.0f} ms y asentar y "
                         f"pesar lleva {(u.asentamiento_pesaje + u.ventana_pesaje) * 1000:.0f} ms: acortar la "
                         f"ventana o bajar la velocidad de la balanza")
    hueco_rapido = min((f - 1) * L + f * g.hueco[0] for L in largos)
    necesita = v_bal * (u.asentamiento_pesaje + u.ventana_pesaje)
    if hueco_rapido < necesita:
        raise ValueError(f"el hueco mínimo sobre la balanza ({hueco_rapido * 1000:.0f} mm) no alcanza para "
                         f"asentar y pesar ({necesita * 1000:.0f} mm): subir el hueco o la espaciadora")
    paso_t = min((L + g.hueco[0]) / v_in for L in largos)
    if paso_t < ciclo_emp:
        raise ValueError(f"llegan cajas cada {paso_t * 1000:.0f} ms y el empujador tarda "
                         f"{ciclo_emp * 1000:.0f} ms en volver")
    # El disparo centra la caja rechazada en la paleta a mitad de la salida; la siguiente
    # (hueco mínimo detrás) llega al borde de la paleta cuando v_bal·τ = v_bal·ts/2 + L/2 + hueco − largo/2.
    cara_reposo = ancho_cinta / 2 + 0.002           # la cara de la paleta en reposo, desde el eje
    media_ancho = max(u.formatos_entrada[n].medias[1] for n, p in g.mezcla.items() if p > 0)
    for L in largos:
        hueco = (f - 1) * L + f * g.hueco[0]
        llega = (v_bal * emp.t_salida / 2 + L / 2 + hueco - emp.largo / 2) / v_bal
        for tau in np.arange(max(llega, 0.0), ciclo_emp, 0.001):
            if cara_reposo - _perfil_empujador(tau, emp)[0] < media_ancho + HOLGURA_EMPUJADOR:
                raise ValueError(f"la caja que sigue a una rechazada llega a la paleta {llega * 1000:.0f} ms "
                                 f"después del disparo y el empujador todavía no volvió")


def _perfil_empujador(tau: float, emp) -> tuple[float, float]:
    """(carrera, velocidad) del empujador tau segundos después del disparo: sale con
    smoothstep, espera y vuelve igual."""
    ts, te = emp.t_salida, emp.t_espera
    if not (0.0 <= tau < 2 * ts + te):
        return 0.0, 0.0
    if tau < ts:
        s, signo = tau / ts, 1.0
    elif tau < ts + te:
        return emp.carrera, 0.0
    else:
        s, signo = 1.0 - (tau - ts - te) / ts, -1.0
    return emp.carrera * s * s * (3 - 2 * s), signo * emp.carrera * 6 * s * (1 - s) / ts


def _en_cola(a: Activa, d: mujoco.MjData, c1, z_cinta: float) -> bool:
    """Quieta sobre el último tramo de C1."""
    b = a.cuerpo.body
    p = d.xpos[b]
    s = c1.avance(p)
    if not (0.0 <= s <= c1.largo) or abs(p[2] - z_cinta) > 0.05:
        return False
    v = d.qvel[a.cuerpo.dof:a.cuerpo.dof + 2]
    return float(np.hypot(*v)) < V_COLA
