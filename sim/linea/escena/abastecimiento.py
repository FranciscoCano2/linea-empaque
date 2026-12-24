"""Escena y simulación de lo que abastece al final de la línea: elevadores de bandejas,
formadora de cajas de envío y transportador de palets. La lógica está en `plc/abastecimiento.py`.

Las plataformas de los elevadores, el carro y los palets son cuerpos con una junta por eje, movidos
en forma cinemática como los empujadores; lo que llevan encima (bandejas, cajas) se mueve por
contacto. La pila de planchas la mueve el cargador: sus poses se calculan, y cada plancha pasa a
ser un cuerpo de la simulación cuando la toma el carro.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import mujoco
import numpy as np

from ..plc.abastecimiento import Elevadores, Formadora
from ..plc.compuerta import perfil_tramos
from . import disposicion as dm
from .generador import Caja
from .simulacion import Pieza
from .ventosa import Ventosa, agregar_soldaduras

PLANCHA = "plancha"
PALET = "palet"
CARGADOR = "cargador"
MADERA = [0.66, 0.52, 0.36, 1.0]
MASA_MECANISMO = 50.0        # kg: mucho más que lo que lleva, que así no lo mueve
SENSOR_TOPE = 0.0015         # m entre la bandeja y el tope a los que el sensor la da por apoyada
GROSOR_TOPE = 0.01
ALTO_TABLA = 0.022

_CAJA, _CIL = mujoco.mjtGeom.mjGEOM_BOX, mujoco.mjtGeom.mjGEOM_CYLINDER


def medidas_plancha(envio) -> tuple[float, float, float]:
    """La plancha desplegada: el fondo de la caja más una solapa de cada lado."""
    largo, ancho, alto = envio.medidas
    return largo + 2 * alto, ancho + 2 * alto, envio.pared


def partes_palet(disp) -> list[dict]:
    """Tablero y tres tirantes, con el origen en el centro del palet y en su apoyo."""
    x0, x1, y0, y1 = disp.palet
    hx, hy, h = (x1 - x0) / 2, (y1 - y0) / 2, disp.alto_palet
    oscura = [c * 0.85 for c in MADERA[:3]] + [1.0]
    return [{"medias": [hx, hy, ALTO_TABLA / 2], "pos": [0.0, 0.0, h - ALTO_TABLA / 2], "color": MADERA}] + [
        {"medias": [hx, 0.05, (h - ALTO_TABLA) / 2], "pos": [0.0, (k - 1) * (hy - 0.05), (h - ALTO_TABLA) / 2],
         "color": oscura} for k in range(3)]


def partes_cargador(plancha: tuple[float, float, float]) -> list[dict]:
    """Bandeja que empuja la pila desde abajo; el origen, en su cara de arriba."""
    hx, hy = plancha[0] / 2 - 0.06, plancha[1] / 2 - 0.06
    return [{"medias": [hx, hy, 0.008], "pos": [0.0, 0.0, -0.008], "color": dm.GRIS_BRAZO},
            {"medias": [0.03, 0.03, 0.2], "pos": [0.0, 0.0, -0.216], "color": dm.ACERO}]


# --- escena -----------------------------------------------------------------------------------


def agregar(spec: mujoco.MjSpec, u, disp, nombres: dict[str, list[str]]) -> None:
    w = spec.worldbody
    fijo = dict(contype=0, conaffinity=0)
    zc = disp.z_cinta

    def adorno(nombre, pos, medias, color=dm.GRIS_ESTRUCTURA, tipo=_CAJA, padre=w):
        padre.add_geom(name=nombre, type=tipo, pos=list(map(float, pos)), size=list(map(float, medias)), rgba=color,
                       **({"mass": 0.0} if padre is not w else {}), **fijo)

    def mecanismo(nombre, pos, **ejes):
        b = w.add_body(name=nombre, pos=list(map(float, pos)), gravcomp=1.0)
        for n, (eje, desde, hasta) in ejes.items():
            b.add_joint(name=f"{nombre}_{n}", type=mujoco.mjtJoint.mjJNT_SLIDE, axis=eje, range=[desde, hasta],
                        limited=mujoco.mjtLimited.mjLIMITED_TRUE)
        return b

    if disp.elevadores is not None:
        _agregar_elevadores(u, disp, mecanismo, adorno)

    # formadora: túnel al comienzo de C3, abierto del lado del cargador para que entre la plancha
    f, c3 = disp.formadora, disp.cintas["c3"]
    px, py, pe = medidas_plancha(u.soportes["caja_envio"])
    xf, yf = f.cargador[0], c3.desde[1]
    ancho, medio = c3.ancho / 2 + 0.03, f.largo / 2
    z_techo = (zc + f.techo[0] + zc + f.techo[1]) / 2
    adorno("formadora_techo", (xf, yf, z_techo), (medio, ancho + 0.012, (f.techo[1] - f.techo[0]) / 2), dm.VERDE_ESTACION)
    adorno("formadora_lado_0", (xf, yf - ancho, (zc + f.techo[0]) / 2), (medio, 0.012, (zc + f.techo[0]) / 2), dm.GRIS_MOTOR)
    adorno("formadora_lado_1", (xf, yf + ancho, (zc - 0.02) / 2), (medio, 0.012, (zc - 0.02) / 2), dm.GRIS_MOTOR)
    # rieles del carro, del túnel al cargador, y las guías de la pila
    z_riel, x_riel, y_fin = zc + f.techo[0] - 0.02, medio - 0.02, f.cargador[1] + 0.20
    for k, lado in enumerate((-1, 1)):
        adorno(f"formadora_riel_{k}", (xf + lado * x_riel, (yf - ancho + y_fin) / 2, z_riel),
               (0.01, (y_fin - yf + ancho) / 2, 0.01), dm.ACERO)
        adorno(f"formadora_poste_{k}", (xf + lado * (px / 2 + 0.016), y_fin - 0.02, z_riel / 2), (0.012, 0.012, z_riel / 2))
        adorno(f"formadora_poste_t{k}", (xf + lado * (px / 2 + 0.018), yf + ancho, zc + f.techo[0] / 2 - 0.01),
               (0.012, 0.012, f.techo[0] / 2 + 0.01), dm.GRIS_MOTOR)
    for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        # terminan debajo de la plancha que lleva el carro
        adorno(f"cargador_guia_{k}", (xf + sx * 0.18, f.cargador[1] + sy * (py / 2 + 0.008), (zc - 0.005) / 2),
               (0.02, 0.005, (zc - 0.005) / 2))
    adorno("cargador_base", (xf, f.cargador[1], 0.10), (0.12, 0.12, 0.10), dm.GRIS_MOTOR)
    # carro: viga entre los rieles y placa con cuatro ventosas; qpos = 0 sobre el cargador
    z_v = zc + f.luz + pe
    b = mecanismo("carro", (xf, f.cargador[1], z_v), y=([0, 1, 0], yf - f.cargador[1] - 0.001, 0.001))
    b.add_geom(name="carro_viga", type=_CAJA, pos=[0, 0, z_riel - z_v], size=[x_riel - 0.012, 0.03, 0.014],
               mass=MASA_MECANISMO, rgba=dm.GRIS_BRAZO, **fijo)
    z_placa = 0.034
    adorno("carro_placa", (0, 0, z_placa), (0.13, 0.10, 0.006), dm.GRIS_BRAZO, padre=b)
    adorno("carro_cilindro", (0, 0, (z_placa + z_riel - z_v) / 2), (0.03, 0.03, (z_riel - z_v - z_placa) / 2), dm.GRIS_MOTOR, padre=b)
    for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        adorno(f"carro_ventosa_{k}", (sx * 0.11, sy * 0.08, 0.014), (0.018, 0.014, 0), dm.GOMA, _CIL, padre=b)
    agregar_soldaduras(spec, "carro", nombres[PLANCHA], "carro")

    # palets: uno en la estación y la pila de vacíos un puesto antes; todos corren sobre las cadenas
    tp = disp.transportador
    x0, x1, y0, y1 = disp.palet
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for k in range(u.encajonado.palets_vacios + 1):
        b = mecanismo(f"palet_{k}", (*_inicio_palet(disp, k), ), x=([1, 0, 0], 0.0, 2 * tp.paso),
                      z=([0, 0, 1], -k * disp.alto_palet - 0.001, 0.001))
        for i, g in enumerate(partes_palet(disp)):
            choca = dict(contype=dm.PALETA, conaffinity=dm.PALETA, friction=[0.6, 0.005, 0.0001]) if i == 0 else fijo
            b.add_geom(name=f"palet_{k}_{i}", type=_CAJA, pos=g["pos"], size=g["medias"], rgba=g["color"],
                       mass=MASA_MECANISMO if i == 0 else 0.0, **choca)
    largo = (2 * tp.paso + x1 - x0) / 2
    for k in range(3):
        yc = cy + (k - 1) * ((y1 - y0) / 2 - 0.05)
        adorno(f"transportador_{k}", (cx, yc, (tp.alto - 0.01) / 2), (largo, 0.04, (tp.alto - 0.01) / 2))
        adorno(f"transportador_cadena_{k}", (cx, yc, tp.alto - 0.005), (largo, 0.015, 0.005), dm.GOMA)
    # la pila va entre cuatro columnas, con las uñas que sostienen los de arriba mientras sale el de abajo
    alto = tp.alto + (u.encajonado.palets_vacios + 1) * disp.alto_palet
    for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        adorno(f"pila_columna_{k}", (cx - tp.paso + sx * 0.40, cy + sy * ((y1 - y0) / 2 + 0.035), alto / 2), (0.03, 0.02, alto / 2),
               dm.VERDE_ESTACION)


def _agregar_elevadores(u, disp, mecanismo, adorno) -> None:
    """Plataforma con una cinta corta y un tope en la punta de afuera; qpos = 0 arriba."""
    e, c2, vuelta, zc = disp.elevadores, disp.cintas["c2"], disp.cintas["vuelta"], disp.z_cinta
    y, bajada = c2.desde[1], zc - vuelta.z
    medio_b = u.soportes["bandeja"].medidas[0] / 2
    for n, x_b, afuera, fin in (("elevador_baja", e.x_baja, -1, c2.hasta[0]), ("elevador_sube", e.x_sube, 1, c2.desde[0])):
        cara = x_b + afuera * medio_b                                # donde apoya la bandeja
        x_in = fin + afuera * 0.012                                  # 12 mm de luz con C2 y con la vuelta
        xm, hx = (cara + x_in) / 2, abs(cara - x_in) / 2
        b = mecanismo(n, (xm, y, zc), z=([0, 0, 1], -bajada - 0.001, 0.001))
        b.add_geom(name=n, type=_CAJA, pos=[0, 0, -0.01], size=[hx, e.ancho / 2, 0.01], mass=MASA_MECANISMO,
                   rgba=dm.GRIS_CINTA, contype=dm.PALETA, conaffinity=dm.PALETA, friction=[0, 0, 0], condim=1, priority=1)
        b.add_geom(name=f"{n}_tope", type=_CAJA, pos=[afuera * (hx + GROSOR_TOPE / 2), 0, 0.005],
                   size=[GROSOR_TOPE / 2, e.ancho / 2, 0.02], mass=0.1, rgba=dm.VERDE_ESTACION, contype=dm.PALETA,
                   conaffinity=dm.PALETA, friction=[dm.MU_PALETA, 0.005, 0.0001], priority=2)
        adorno(f"{n}_bastidor", (0, 0, -0.035), (hx, e.ancho / 2 + 0.012, 0.015), padre=b)
        adorno(f"{n}_carro", (afuera * (hx + GROSOR_TOPE + 0.012), 0, -0.03), (0.012, 0.07, 0.03), dm.GRIS_MOTOR, padre=b)
        x_m = cara + afuera * (GROSOR_TOPE + 0.05)
        for k, lado in enumerate((-1, 1)):
            adorno(f"{n}_guia_{k}", (x_m, y + lado * 0.09, zc / 2 + 0.01), (0.018, 0.018, zc / 2 + 0.01))
        adorno(f"{n}_cabezal", (x_m, y, zc + 0.035), (0.03, 0.12, 0.015), dm.GRIS_MOTOR)


def _inicio_palet(disp, k: int) -> tuple[float, float, float]:
    """El 0 arranca en la estación; los demás, en la pila."""
    tp = disp.transportador
    x0, x1, y0, y1 = disp.palet
    return (x0 + x1) / 2 - (tp.paso if k else 0.0), (y0 + y1) / 2, tp.alto + max(k - 1, 0) * disp.alto_palet


# --- simulación -------------------------------------------------------------------------------


class _Junta:
    def __init__(self, m: mujoco.MjModel, nombre: str):
        j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, nombre)
        self.q, self.v = m.jnt_qposadr[j], m.jnt_dofadr[j]

    def poner(self, d: mujoco.MjData, x: float, v: float) -> None:
        d.qpos[self.q], d.qvel[self.v] = x, v


@dataclass
class MecanismoGrabado:
    """Lo que el guion necesita de un cuerpo con una junta deslizante."""
    cuerpo: str
    eje: tuple[float, float, float]
    perfil: dict                                 # como va en el guion
    movimientos: list[tuple]                     # t de máquina, destino y, si no es de dos posiciones, s que tarda
    cero: float = 0.0                            # valor de la junta en la posición 0 del perfil

    @classmethod
    def dos_posiciones(cls, cuerpo: str, eje, carrera: float, t_mov: float, movimientos: list, inicial: int = 0, **extra) -> MecanismoGrabado:
        """Con `inicial` 1 la junta está en 0 al empezar, así que la posición 0 queda una carrera más atrás."""
        return cls(cuerpo, eje, {"tipo": "dos_posiciones", "carrera_m": carrera, "t_mov_s": t_mov, "inicial": inicial, **extra},
                   movimientos, -carrera if inicial else 0.0)


class CircuitoBandejas:
    """Los dos elevadores y la cinta de vuelta. `alta(forma, pos, giro, t)` pone una bandeja."""

    def __init__(self, u, disp, m, ind_c2: dict, perfil_c2, perfil_vuelta, alta):
        e, sop = disp.elevadores, ind_c2["sop"]
        self.disp, self.e, self.ind = disp, e, ind_c2
        self.medio = sop.medidas[0] / 2
        x = [float((ind_c2["tramo"].desde + ind_c2["tramo"].direccion * (ind_c2["s0"] + k * ind_c2["paso"]))[0])
             for k in (0, ind_c2["puestos"] - 1)]
        paso, paso_v = ind_c2["paso"], perfil_vuelta.ix.paso
        n = (e.x_sube - e.arrimo - e.x_baja) / paso_v
        if abs(e.x_sube - paso - x[0]) > 1e-6 or abs(x[1] - paso - e.x_baja - e.arrimo) > 1e-6 or abs(n - round(n)) > 1e-6:
            raise ValueError("los elevadores no coinciden con los puestos de C2 y de la cinta de vuelta")
        self.plc = Elevadores(perfil_c2, perfil_vuelta, e.t_mov, e.v_arrimo)
        self.juntas = [_Junta(m, f"{n_}_z") for n_ in ("elevador_baja", "elevador_sube")]
        self.bajada = disp.z_cinta - disp.cintas["vuelta"].z
        self.por_vuelta = round(n) - 1
        self.alta = alta
        self.baja = self.sube = None                 # bandeja en cada elevador
        self.vuelta: list = []                       # en la cinta de vuelta, la primera es la próxima en salir
        self.con_resto = 0
        self.paso_v = paso_v

    def cargar(self, t: float) -> None:
        """Al arrancar: la cinta de vuelta llena y una bandeja esperando en el elevador que sube."""
        y, h = self.ind["tramo"].desde[1], self.ind["sop"].medidas[2] / 2 + 1e-4
        ang = self.ind["tramo"].angulo
        z = self.disp.cintas["vuelta"].z
        for k in range(self.por_vuelta, 0, -1):
            self.vuelta.append(self.alta("bandeja", (self.e.x_baja + k * self.paso_v, y, z + h), ang, t))
        self.sube = self.alta("bandeja", (self.e.x_sube, y, self.disp.z_cinta + h), ang, t)

    @property
    def bandejas(self) -> list:
        return [a for a in (self.baja, self.sube, *self.vuelta) if a is not None]

    def cambiar_en_c2(self, sale, resto: int):
        """C2 empieza a indexar: entrega su última bandeja y se lleva la que esperaba arriba."""
        self.plc.c2_arranca()
        self.con_resto += resto > 0
        entra, self.sube, self.baja = self.sube, None, sale
        return entra

    def senales(self) -> tuple[list[str], object]:
        p = self.plc
        return (["tope_baja", "tope_sube", "elevadores_arriba", "elevadores_listos"],
                lambda: [p.tope_baja, p.tope_sube, not p.movimientos or p.movimientos[-1][1] == 1, p.lista])

    def contadores(self) -> dict[str, float]:
        return {"vueltas_bandejas": self.plc.vueltas, "bandejas_con_resto": self.con_resto}

    def mover(self, tm: float, ritmo: float, d: mujoco.MjData) -> None:
        p = self.plc
        p.tope_baja = self.baja is not None and \
            d.xpos[self.baja.cuerpo.body][0] <= self.e.x_baja + SENSOR_TOPE
        p.tope_sube = self.sube is not None and \
            d.xpos[self.sube.cuerpo.body][0] >= self.e.x_sube - SENSOR_TOPE
        antes = p.estado
        p.scan(tm)
        if p.estado != antes and p.estado == "cambiando_en_la_vuelta":
            self.sube = self.vuelta.pop(0)
            self.vuelta.append(self.baja)
            self.baja = None
        z, v = perfil_tramos(tm, p.movimientos, self.bajada, p.t_mov, 1)
        for j in self.juntas:
            j.poner(d, z - self.bajada, v * ritmo)


class FormadoraDeCajas:
    def __init__(self, u, disp, m, mod, grupo, alta, anotar_pieza):
        f, self.envio = disp.formadora, u.soportes["caja_envio"]
        self.f, self.disp, self.grupo, self.alta = f, disp, grupo, alta
        self.medidas = medidas_plancha(self.envio)
        e = self.medidas[2]
        self.z_v = disp.z_cinta + f.luz + e          # punta de las ventosas del carro
        self.plc = Formadora(u.encajonado.planchas, lambda n: self.z_v - n * e, f.despegue, f.t_carro, f.t_cargador, f.t_forma)
        self.junta = _Junta(m, "carro_y")
        self.recorrido = float(disp.cintas["c3"].desde[1] - f.cargador[1])
        body = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "carro")
        self.ventosa = Ventosa(m, body, 0.0, {c.body: np.array(self.medidas) / 2 for c in mod.cuerpos[PLANCHA]},
                               prefijo="carro", punta=np.zeros(3))
        self.pila = [anotar_pieza(PLANCHA, self.envio.peso) for _ in range(u.encajonado.planchas)]
        self.cargador = anotar_pieza(CARGADOR, 0.0)
        self.plancha = None                          # la que lleva el carro o espera en el túnel
        self._quieta = False
        self._anotar(0.0, 0.0)

    def _anotar(self, t: float, tm: float) -> None:
        z, e = self.plc.altura(tm), self.medidas[2]
        x, y = self.f.cargador
        for p, pos in ((self.cargador, (x, y, z)), *((p, (x, y, z + (k + 0.5) * e)) for k, p in enumerate(self.pila))):
            if not p.t or p.t[-1] != t:
                p.anotar(t, pos)

    def mover(self, t: float, tm: float, ritmo: float, d: mujoco.MjData, puesto_libre: bool, muestrear: bool):
        """Devuelve la pose (posición, giro) de la plancha en el paso en que queda armada la caja."""
        p = self.plc
        p.puesto_libre, p.tomada = puesto_libre, self.ventosa.vacio
        n_mov = len(p.pila)
        p.scan(tm)
        if len(p.pila) != n_mov:
            self._anotar(t, tm)                      # hasta acá estuvo quieta
        en_marcha = bool(p.pila) and tm < p.pila[-1][0] + p.t_cargador + 1e-9
        if en_marcha and muestrear or self._quieta != (not en_marcha):
            self._anotar(t, tm)
        self._quieta = not en_marcha
        if p.tomar:
            p.tomar = False
            z = p.altura(tm) + (len(self.pila) - 0.5) * self.medidas[2]
            self.plancha = self.alta(PLANCHA, (*self.f.cargador, z), 0.0, t, self.pila.pop())
        y, v = perfil_tramos(tm, p.carro, 1.0, p.t_carro, 0)
        self.junta.poner(d, y * self.recorrido, v * self.recorrido * ritmo)
        if p.formada:
            p.formada = False
            a, self.plancha = self.plancha, None
            b = a.cuerpo.body
            pos, R = d.xpos[b].copy(), d.xmat[b].reshape(3, 3)
            giro = math.atan2(R[1, 0], R[0, 0])
            if a.pieza.t[-1] != t:
                a.pieza.muestrear(t, d, b)
            a.pieza.desaparece, a.pieza.destino = t, "caja_envio"
            self.grupo.baja(d, a.cuerpo)
            return pos, giro
        return None

    def ventosas(self, t: float, d: mujoco.MjData) -> None:
        if self.plc.vacio != self.ventosa.vacio and self.plancha is not None:
            self.ventosa.scan(t, d, self.plc.vacio, [self.plancha.cuerpo.body])


class TransportadorDePalets:
    def __init__(self, u, disp, m, anotar_pieza):
        tp = disp.transportador
        self.tp, self.disp = tp, disp
        n = u.encajonado.palets_vacios + 1
        self.juntas = [(_Junta(m, f"palet_{k}_x"), _Junta(m, f"palet_{k}_z")) for k in range(n)]
        self.piezas = [anotar_pieza(PALET, 0.0) for _ in range(n)]
        self.base = [np.zeros(2) for _ in range(n)]  # corrimiento en x y en z al terminar el último avance
        self.estacion = 0                            # cuál está en la estación
        self.desde: float | None = None              # comienzo del avance en curso
        self.salida_libre = True
        self._q = np.array([[a.q, b.q] for a, b in self.juntas]).ravel()
        self._v = np.array([[a.v, b.v] for a, b in self.juntas]).ravel()
        for k, p in enumerate(self.piezas):
            p.anotar(0.0, _inicio_palet(disp, k))

    @property
    def quedan(self) -> int:
        return len(self.piezas) - 1 - self.estacion

    @property
    def en_marcha(self) -> bool:
        return self.desde is not None

    def avanzar(self, t: float, tm: float) -> None:
        if not self.salida_libre or self.quedan == 0 or self.desde is not None:
            raise RuntimeError(f"t = {t:.3f} s: el transportador de palets no puede avanzar")
        self.desde, self.salida_libre = tm, False
        self._anotar(t, [np.append(b, (0.0, 0.0)) for b in self.base])

    def _anotar(self, t: float, xs) -> None:
        for k, (p, x) in enumerate(zip(self.piezas, xs)):
            if p.t[-1] != t:
                x0, y0, z0 = _inicio_palet(self.disp, k)
                p.anotar(t, (x0 + x[0], y0, z0 + x[1]))

    def _tramo(self, t: float, t0: float, dur: float, carrera: float) -> tuple[float, float]:
        return perfil_tramos(t, [(t0, 1)], carrera, dur, 0)

    def mover(self, t: float, tm: float, ritmo: float, d: mujoco.MjData, muestrear: bool) -> None:
        if self.desde is None:                       # frenados: las cajas no los corren
            d.qpos[self._q], d.qvel[self._v] = np.concatenate(self.base), 0.0
            return
        tp, e, xs = self.tp, self.estacion, []
        fin = self.desde + tp.t_paso + tp.t_baja
        for k, b in enumerate(self.base):
            x = vx = z = vz = 0.0
            if k in (e, e + 1):                      # el lleno sale y el de abajo de la pila entra
                x, vx = self._tramo(tm, self.desde, tp.t_paso, tp.paso)
            elif k > e + 1:                          # la pila baja un lugar cuando el de abajo ya salió
                z, vz = self._tramo(tm, self.desde + tp.t_paso, tp.t_baja, self.disp.alto_palet)
            xs.append(np.array([b[0] + x, b[1] - z, vx, -vz]))
        if muestrear or tm >= fin:
            self._anotar(t, xs)
        todo = np.array(xs)
        d.qpos[self._q], d.qvel[self._v] = todo[:, :2].ravel(), todo[:, 2:].ravel() * ritmo
        if tm >= fin:
            self.base, self.desde, self.estacion = [x[:2].copy() for x in xs], None, e + 1


def nueva_pieza(soportes: list, forma: str, peso: float, t: float = 0.0) -> Pieza:
    p = Pieza(Caja(len(soportes), t, 0.0, 0.0, peso, forma), forma, t)
    soportes.append(p)
    return p
