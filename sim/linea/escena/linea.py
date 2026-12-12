"""Simulación de la línea desde F1: escena armada desde la disposición y bucle de paso fijo.

El bucle hace, en cada paso y en este orden:
  1. altas de cajas nuevas sobre la entrada de C1;
  2. estaciones (en F1: retiro desde arriba al final de C1);
  3. retiros de las cajas que cayeron (tolva de rechazo o perdidas);
  4. muestreo de las piezas activas;
  5. arrastre de las cintas y mj_step.

Las cajas son cuerpos que se reciclan, un grupo por formato. Fuera de la línea quedan
estacionadas sin colisiones y con compensación de gravedad, así no cuestan contactos.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import mujoco
import numpy as np

from . import disposicion as disp_mod
from .cinta import Cintas
from .generador import Caja, secuencia_linea
from .simulacion import CAIDA, V_MAX, Pieza
from .universo import UniversoLinea

COLOR_FORMATO = {
    "F1": [0.85, 0.87, 0.90, 1.0],
    "F2": [0.62, 0.74, 0.92, 1.0],
    "F3": [0.93, 0.80, 0.55, 1.0],
}
MU_CAJA = 0.6
ALZADA = 0.12            # m que sube la caja en el retiro desde arriba
T_ALZADA = 0.25          # s que tarda
V_COLA = 0.02            # m/s: por debajo, la caja está quieta en la cola


@dataclass
class Cuerpo:
    """Un cuerpo del grupo de cajas, con sus direcciones en qpos y qvel."""

    formato: str
    body: int
    geom: int
    qpos: int
    dof: int
    estacion: np.ndarray        # dónde espera cuando no está en la línea


@dataclass
class Modelo:
    m: mujoco.MjModel
    disposicion: disp_mod.Disposicion
    cuerpos: dict[str, list[Cuerpo]]
    z_cinta: float


@dataclass
class ResultadoLinea:
    universo: UniversoLinea
    modelo: mujoco.MjModel
    piezas: list[Pieza]
    max_en_escena: int
    contadores: dict[str, int] = field(default_factory=dict)


def armar_modelo(u: UniversoLinea) -> Modelo:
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
    for f, n in u.generador.grupo.items():
        fmt = u.formatos[f]
        nombres[f], estaciones[f] = [], []
        for i in range(n):
            nombre = f"{f}_{i:02d}"
            pos = np.array([-1.0 - 0.2 * (i % 10), -0.5 - 0.25 * (fila + i // 10), 0.3])
            b = spec.worldbody.add_body(name=nombre, pos=pos.tolist(), gravcomp=1.0)
            b.add_freejoint()
            b.add_geom(name=nombre, type=mujoco.mjtGeom.mjGEOM_BOX, size=list(fmt.medias), mass=fmt.peso,
                       friction=[MU_CAJA, 0.005, 0.0001], rgba=COLOR_FORMATO.get(f, [0.8, 0.8, 0.8, 1.0]),
                       contype=0, conaffinity=0)
            nombres[f].append(nombre)
            estaciones[f].append(pos)
        fila += (n + 9) // 10

    m = spec.compile()
    cuerpos = {}
    for f, ns in nombres.items():
        cuerpos[f] = []
        for nombre, est in zip(ns, estaciones[f]):
            b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, nombre)
            j = m.body_jntadr[b]
            cuerpos[f].append(Cuerpo(f, b, mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, nombre),
                                     m.jnt_qposadr[j], m.jnt_dofadr[j], est))
    return Modelo(m, disp, cuerpos, disp.z_cinta)


class Grupo:
    """Altas y bajas de los cuerpos de caja: los pone en la línea y los guarda."""

    def __init__(self, mod: Modelo):
        self.mod = mod
        self.libres = {f: list(range(len(cs))) for f, cs in mod.cuerpos.items()}
        m = mod.m
        self.masa0 = {f: float(m.body_mass[cs[0].body]) for f, cs in mod.cuerpos.items()}
        self.inercia0 = {f: m.body_inertia[cs[0].body].copy() for f, cs in mod.cuerpos.items()}

    def alta(self, d: mujoco.MjData, caja: Caja, pos: np.ndarray, giro: float, vel: np.ndarray) -> Cuerpo:
        m = self.mod.m
        if not self.libres[caja.formato]:
            raise RuntimeError(f"se acabó el grupo de cajas {caja.formato}: subir 'grupo'")
        c = self.mod.cuerpos[caja.formato][self.libres[caja.formato].pop(0)]
        m.body_mass[c.body] = caja.peso
        m.body_inertia[c.body] = self.inercia0[caja.formato] * (caja.peso / self.masa0[caja.formato])
        m.body_gravcomp[c.body] = 0.0
        _colisiona(m, c, disp_mod.PIEZA)
        d.qpos[c.qpos:c.qpos + 3] = pos
        d.qpos[c.qpos + 3:c.qpos + 7] = [math.cos(giro / 2), 0.0, 0.0, math.sin(giro / 2)]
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
        idx = self.mod.cuerpos[c.formato].index(c)
        self.libres[c.formato].append(idx)


def _colisiona(m: mujoco.MjModel, c: Cuerpo, grupo: int) -> None:
    # el filtro de la fase amplia usa también el contype/conaffinity del cuerpo (el OR de sus
    # geoms, calculado al compilar): hay que cambiar los dos
    m.geom_contype[c.geom] = m.geom_conaffinity[c.geom] = grupo
    m.body_contype[c.body] = m.body_conaffinity[c.body] = grupo


@dataclass
class Activa:
    pieza: Pieza
    cuerpo: Cuerpo
    estado: str = "linea"       # linea · alzada · caida
    desde: float = 0.0          # cuándo empezó el estado
    origen: np.ndarray | None = None
    destino: str = ""           # cómo terminó: retirada · rechazo · perdida


def correr_linea(u: UniversoLinea, observador=None) -> ResultadoLinea:
    """`observador(t, m, d, activas)`, si se pasa, se llama en cada paso después de mj_step
    (para experimentos y mediciones; no cambia la simulación)."""
    mod = armar_modelo(u)
    m, disp = mod.m, mod.disposicion
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    cintas = Cintas(m, u.config_cintas())
    grupo = Grupo(mod)

    entrada = disp.cintas[u.generador.cinta]
    v_entrada = u.cintas[u.generador.cinta].velocidad
    cajas = secuencia_linea(u.generador, u.formatos, v_entrada, u.duracion)
    lateral = np.array([-entrada.direccion[1], entrada.direccion[0]])

    c1 = disp.cintas["c1"]
    x0, x1, y0, y1, _, _ = disp.tolva

    activas: list[Activa] = []
    piezas: list[Pieza] = []
    cont = {"entradas": 0, "retiradas": 0, "rechazo": 0, "perdidas": 0}
    proxima = 0
    max_en_escena = 0
    proximo_retiro = 0.0

    pasos = int(round(u.duracion / u.paso))
    cada = int(round(1.0 / (u.muestreo_hz * u.paso)))
    if cada < 1 or not math.isclose(cada * u.paso * u.muestreo_hz, 1.0, rel_tol=1e-9):
        raise ValueError("el muestreo tiene que ser un divisor entero de la frecuencia de paso")

    for k in range(pasos + 1):
        t = k * u.paso
        mujoco.mj_kinematics(m, d)

        # 1. altas
        while proxima < len(cajas) and cajas[proxima].t <= t + 1e-12:
            c = cajas[proxima]
            proxima += 1
            f = u.formatos[c.formato]
            hx, _, hz = f.medias
            plano = entrada.desde + entrada.direccion * (u.generador.borde_trasero + hx) + lateral * c.y
            pos = np.array([*plano, mod.z_cinta + hz + 1e-4])
            cu = grupo.alta(d, c, pos, entrada.angulo + c.giro, v_entrada * entrada.direccion)
            mujoco.mj_kinematics(m, d)
            p = Pieza(c, c.formato, t)
            p.muestrear(t, d, cu.body)
            activas.append(Activa(p, cu, desde=t))
            piezas.append(p)
            cont["entradas"] += 1
        max_en_escena = max(max_en_escena, len(activas))

        # 2. retiro desde arriba al final de C1: la primera de la cola, si la cola llegó al objetivo
        if t >= proximo_retiro:
            cola = [a for a in activas if a.estado == "linea" and _en_cola(a, d, c1, mod.z_cinta)]
            if len(cola) >= u.cola_objetivo:
                a = max(cola, key=lambda a: c1.avance(d.xpos[a.cuerpo.body]))
                a.estado, a.desde = "alzada", t
                a.origen = d.qpos[a.cuerpo.qpos:a.cuerpo.qpos + 7].copy()
                grupo.suspender(a.cuerpo)
                proximo_retiro = t + u.periodo_retiro
        for a in activas:
            if a.estado == "alzada":
                s = min((t - a.desde) / T_ALZADA, 1.0)
                q = a.cuerpo.qpos
                d.qpos[q:q + 7] = a.origen
                d.qpos[q + 2] += ALZADA * s * s * (3 - 2 * s)
                d.qvel[a.cuerpo.dof:a.cuerpo.dof + 6] = 0.0
        mujoco.mj_kinematics(m, d)

        # 3. bajas: alzadas que terminaron y caídas que ya pasaron su tiempo en el piso
        siguen = []
        for a in activas:
            b = a.cuerpo.body
            if a.estado == "linea" and d.xpos[b][2] < mod.z_cinta - CAIDA:
                x, y = d.xpos[b][:2]
                a.estado, a.desde = "caida", t
                a.destino = "rechazo" if (x0 <= x <= x1 and y0 <= y <= y1) else "perdida"
            fin = (a.estado == "alzada" and t - a.desde >= T_ALZADA) or \
                  (a.estado == "caida" and t - a.desde >= u.retiro_rechazo)
            if fin:
                if a.estado == "alzada":
                    a.destino = "retirada"
                if a.pieza.t[-1] != t:
                    a.pieza.muestrear(t, d, b)
                a.pieza.desaparece = t
                cont[{"retirada": "retiradas", "rechazo": "rechazo", "perdida": "perdidas"}[a.destino]] += 1
                grupo.baja(d, a.cuerpo)
            else:
                siguen.append(a)
        activas = siguen

        # 4. muestreo
        if k % cada == 0:
            for a in activas:
                if a.pieza.t[-1] != t:
                    a.pieza.muestrear(t, d, a.cuerpo.body)

        if k == pasos:
            break
        # 5. física
        cintas.aplicar(d)
        mujoco.mj_step(m, d)
        if d.warning[mujoco.mjtWarning.mjWARN_BADQACC].number or np.abs(d.qvel).max() > V_MAX:
            raise RuntimeError(f"simulación inestable en t = {d.time:.3f} s")
        if observador is not None:
            observador(d.time, m, d, activas)

    for a in activas:
        a.pieza.desaparece = u.duracion
    cont["en_linea"] = len(activas)
    return ResultadoLinea(u, m, piezas, max_en_escena, cont)


def _en_cola(a: Activa, d: mujoco.MjData, c1, z_cinta: float) -> bool:
    """Quieta sobre el último tramo de C1."""
    b = a.cuerpo.body
    p = d.xpos[b]
    s = c1.avance(p)
    if not (0.0 <= s <= c1.largo) or abs(p[2] - z_cinta) > 0.05:
        return False
    v = d.qvel[a.cuerpo.dof:a.cuerpo.dof + 2]
    return float(np.hypot(*v)) < V_COLA
