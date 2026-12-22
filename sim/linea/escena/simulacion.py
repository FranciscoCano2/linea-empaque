"""Bucle de simulación con paso fijo para un universo.

Arma el modelo (la escena más un grupo de cuerpos de caja que se reciclan), corre el
universo de principio a fin y devuelve la trayectoria muestreada de cada caja. No escribe
archivos: eso es trabajo de linea.guion.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import mujoco
import numpy as np

from .cinta import Cintas
from .generador import Caja, secuencia
from .universo import Universo

PLANTILLA = "caja"
CAIDA = 0.10          # m por debajo de la cinta: la caja ya cayó a la tolva
V_MAX = 100.0         # m/s o rad/s: un vuelco normal llega a ~40 rad/s; una explosión pasa de 100


@dataclass
class Pieza:
    """Una caja durante su vida en la escena (del alta al retiro)."""

    caja: Caja
    forma: str
    aparece: float
    desaparece: float = math.nan
    destino: str = ""   # desde F1: retirada · rechazo · perdida; vacío si seguía en escena
    t: list[float] = field(default_factory=list)
    pos: list[np.ndarray] = field(default_factory=list)
    quat: list[np.ndarray] = field(default_factory=list)

    def muestrear(self, t: float, d: mujoco.MjData, cuerpo: int) -> None:
        self.t.append(t)
        self.pos.append(d.xpos[cuerpo].copy())
        self.quat.append(d.xquat[cuerpo].copy())

    def anotar(self, t: float, pos) -> None:
        """Para lo que mueve un mecanismo sin girar: la pose se calcula, no se lee de la simulación."""
        self.t.append(t)
        self.pos.append(np.array(pos, dtype=float))
        self.quat.append(np.array([1.0, 0.0, 0.0, 0.0]))


@dataclass
class Resultado:
    universo: Universo
    modelo: mujoco.MjModel
    piezas: list[Pieza]
    max_en_escena: int


def armar_modelo(u: Universo) -> tuple[mujoco.MjModel, list[int], np.ndarray]:
    """Compila la escena con `grupo` copias de la caja plantilla, estacionadas fuera de la línea."""
    spec = mujoco.MjSpec.from_file(str(u.escena))
    plantilla = spec.body(PLANTILLA)
    if plantilla is None:
        raise ValueError(f"la escena no tiene el cuerpo plantilla {PLANTILLA!r}")
    gp = plantilla.geoms[0]
    hx, hy, hz = u.formato.medias
    estacionamiento = np.array(
        [[-0.3 - 0.15 * (i % 10), 0.8 + 0.2 * (i // 10), hz] for i in range(u.generador.grupo)]
    )
    for i, p in enumerate(estacionamiento):
        b = spec.worldbody.add_body(name=f"caja{i:02d}", pos=p.tolist())
        b.add_freejoint()
        b.add_geom(
            name=f"caja{i:02d}",
            type=mujoco.mjtGeom.mjGEOM_BOX,
            size=[hx, hy, hz],
            mass=u.formato.peso,
            friction=gp.friction,
            rgba=gp.rgba,
        )
    spec.delete(plantilla)
    m = spec.compile()
    m.opt.timestep = u.paso
    cuerpos = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"caja{i:02d}") for i in range(u.generador.grupo)]
    return m, cuerpos, estacionamiento


def correr(u: Universo) -> Resultado:
    m, cuerpos, estacionamiento = armar_modelo(u)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    cintas = Cintas(m, u.cintas)
    entrada = next(c for c in cintas.cintas if c.nombre == u.generador.cinta)
    z_cinta = _cara_superior(m, d, entrada.geom)

    cajas = secuencia(u.generador, u.formato, entrada.velocidad, u.duracion)
    masa0 = m.body_mass[cuerpos[0]]
    inercia0 = m.body_inertia[cuerpos[0]].copy()

    libres = list(range(len(cuerpos)))          # índices del grupo, en orden fijo
    activas: dict[int, Pieza] = {}              # índice del grupo -> pieza
    caidas: dict[int, float] = {}               # índice del grupo -> cuándo cayó
    piezas: list[Pieza] = []
    proxima = 0
    max_en_escena = 0

    pasos = int(round(u.duracion / u.paso))
    cada = int(round(1.0 / (u.muestreo_hz * u.paso)))
    if cada < 1 or not math.isclose(cada * u.paso * u.muestreo_hz, 1.0, rel_tol=1e-9):
        raise ValueError("el muestreo tiene que ser un divisor entero de la frecuencia de paso")

    for k in range(pasos + 1):
        t = k * u.paso
        # mj_step deja xpos/xquat con el estado de antes de integrar: recalcularlos para
        # que lo que se muestrea y lo que se compara sea el estado en t
        mujoco.mj_kinematics(m, d)

        # altas: las cajas cuyo tiempo de entrada ya llegó
        while proxima < len(cajas) and cajas[proxima].t <= t + 1e-12:
            c = cajas[proxima]
            proxima += 1
            if not libres:
                raise RuntimeError(f"se acabó el grupo de cajas en t = {t:.3f} s: subir 'grupo'")
            i = libres.pop(0)
            b = cuerpos[i]
            m.body_mass[b] = c.peso
            m.body_inertia[b] = inercia0 * (c.peso / masa0)
            j = m.jnt_qposadr[m.body_jntadr[b]]
            dof = m.jnt_dofadr[m.body_jntadr[b]]
            d.qpos[j:j + 3] = [u.generador.entrada[0], u.generador.entrada[1] + c.y,
                               z_cinta + u.formato.medias[2] + 1e-4]
            d.qpos[j + 3:j + 7] = [math.cos(c.giro / 2), 0.0, 0.0, math.sin(c.giro / 2)]
            d.qvel[dof:dof + 6] = 0.0
            d.qvel[dof:dof + 2] = entrada.velocidad * entrada.direccion[:2]
            mujoco.mj_kinematics(m, d)
            p = Pieza(c, u.formato.nombre, t)
            p.muestrear(t, d, b)
            activas[i] = p
            piezas.append(p)

        max_en_escena = max(max_en_escena, len(activas))

        # retiros: las que cayeron a la tolva hace más de `retiro` segundos
        for i in sorted(activas):
            b = cuerpos[i]
            if i not in caidas and d.xpos[b][2] < z_cinta - CAIDA:
                caidas[i] = t
            if i in caidas and t - caidas[i] >= u.retiro:
                p = activas.pop(i)
                if p.t[-1] != t:
                    p.muestrear(t, d, b)
                p.desaparece = t
                del caidas[i]
                j = m.jnt_qposadr[m.body_jntadr[b]]
                dof = m.jnt_dofadr[m.body_jntadr[b]]
                d.qpos[j:j + 3] = estacionamiento[i]
                d.qpos[j + 3:j + 7] = [1.0, 0.0, 0.0, 0.0]
                d.qvel[dof:dof + 6] = 0.0
                libres.append(i)

        if k % cada == 0:
            for i, p in activas.items():
                if p.t[-1] != t:
                    p.muestrear(t, d, cuerpos[i])

        if k == pasos:
            break
        cintas.aplicar(d)
        mujoco.mj_step(m, d)
        if d.warning[mujoco.mjtWarning.mjWARN_BADQACC].number or np.abs(d.qvel).max() > V_MAX:
            raise RuntimeError(f"simulación inestable en t = {d.time:.3f} s: probar un paso más chico")

    # las que siguen en escena al final quedan abiertas hasta la duración
    for p in activas.values():
        p.desaparece = u.duracion
    return Resultado(u, m, piezas, max_en_escena)


def _cara_superior(m: mujoco.MjModel, d: mujoco.MjData, geom: int) -> float:
    if m.geom_type[geom] != mujoco.mjtGeom.mjGEOM_BOX:
        raise ValueError("la cinta tiene que ser un geom tipo box")
    return float(d.geom_xpos[geom][2] + m.geom_size[geom][2])
