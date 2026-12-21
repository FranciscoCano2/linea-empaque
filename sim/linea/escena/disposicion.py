"""Disposición en planta: dónde va cada cinta, estación y zona de robot.

La disposición es un dato (`modelos/disposiciones/*.json`, en mm) y la escena se arma desde
ahí con MjSpec. Así la misma línea puede tener más de una disposición sin tocar el código.

Regla que se verifica al cargar: cada robot tiene dentro de su zona de trabajo el final de
la cinta que lo alimenta (donde están el tope y la cola).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import mujoco
import numpy as np

# grupos de colisión (contype/conaffinity): lo fijo choca con las piezas; la paleta del
# empujador choca solo con las piezas, no con las cintas que tiene debajo
FIJO = 1
PALETA = 2
PIEZA = FIJO | PALETA

GRIS_CINTA = [0.12, 0.13, 0.14, 1.0]
GRIS_ESTRUCTURA = [0.55, 0.58, 0.62, 1.0]
VERDE_ESTACION = [0.11, 0.62, 0.46, 1.0]
GUARDA = [0.62, 0.72, 0.80, 0.28]          # policarbonato de la tolva: deja ver el empujador
LARGO_CON_PATAS = 0.4                      # m: los tramos más cortos se apoyan en los vecinos


@dataclass(frozen=True)
class Tramo:
    """Un tramo de cinta recto: avanza de `desde` a `hasta`."""

    nombre: str
    desde: np.ndarray        # m, (x, y)
    hasta: np.ndarray        # m, (x, y)
    ancho: float             # m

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


@dataclass(frozen=True)
class Zona:
    nombre: str
    centro: np.ndarray
    radio: float
    alimenta: str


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
    guias: dict[str, tuple[float, float]]                     # cinta -> (separación, alto) de las guías laterales
    zonas: dict[str, Zona]
    palet: tuple[float, float, float, float]
    config: dict


def _mm(v) -> np.ndarray:
    return np.asarray(v, dtype=float) / 1000.0


def cargar(ruta: str | Path) -> Disposicion:
    cfg = json.loads(Path(ruta).read_text(encoding="utf-8"))
    cintas = {
        n: Tramo(n, _mm(c["desde_mm"]), _mm(c["hasta_mm"]), c["ancho_mm"] / 1000)
        for n, c in cfg["cintas"].items()
    }
    e = cfg["empujador"]
    hacia = np.asarray(e["empuja_hacia"], dtype=float)
    t = cfg["tolva_rechazo"]
    p = cfg["palet_mm"]
    disp = Disposicion(
        nombre=cfg["nombre"],
        z_cinta=cfg["z_cinta_mm"] / 1000,
        espesor=cfg["espesor_cinta_mm"] / 1000,
        cintas=cintas,
        balanza=cfg["balanza"],
        camara1=_mm(cfg["camara1_mm"]),
        sensores={n: Sensor(n, s["cinta"], _mm(s["pos_mm"])) for n, s in cfg["sensores"].items()},
        empujador=Empujador(e["cinta"], _mm(e["pos_mm"]), e["largo_mm"] / 1000, e["alto_mm"] / 1000,
                            e["carrera_mm"] / 1000, e["t_salida_ms"] / 1000, e["t_espera_ms"] / 1000,
                            hacia / np.linalg.norm(hacia)),
        tolva=(t["x_mm"][0] / 1000, t["x_mm"][1] / 1000, t["y_mm"][0] / 1000, t["y_mm"][1] / 1000,
               t["piso_mm"] / 1000, t["alto_pared_mm"] / 1000),
        topes={n: v["alto_mm"] / 1000 for n, v in cfg["topes"].items()},
        guias={n: (v["separacion_mm"] / 1000, v["alto_mm"] / 1000) for n, v in cfg.get("guias", {}).items()},
        zonas={n: Zona(n, _mm(z["centro_mm"]), z["radio_mm"] / 1000, z["alimenta"]) for n, z in cfg["zonas"].items()},
        palet=(p["x"][0] / 1000, p["x"][1] / 1000, p["y"][0] / 1000, p["y"][1] / 1000),
        config=cfg,
    )
    verificar(disp)
    return disp


def verificar(disp: Disposicion) -> None:
    """Errores de armado que conviene atrapar al cargar, no en la simulación."""
    for n in [disp.balanza, disp.empujador.cinta, *disp.topes, *disp.guias, *(s.cinta for s in disp.sensores.values())]:
        if n not in disp.cintas:
            raise ValueError(f"disposición {disp.nombre}: no hay una cinta {n!r}")
    for z in disp.zonas.values():
        if z.alimenta not in disp.cintas:
            raise ValueError(f"zona {z.nombre}: no hay una cinta {z.alimenta!r}")
        fin = disp.cintas[z.alimenta].hasta
        dist = float(np.linalg.norm(fin - z.centro))
        if dist > z.radio:
            raise ValueError(
                f"zona {z.nombre}: el final de {z.alimenta} queda a {dist * 1000:.0f} mm del centro, "
                f"fuera del alcance de {z.radio * 1000:.0f} mm"
            )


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

    for t in disp.cintas.values():
        centro = (t.desde + t.hasta) / 2
        # la cinta: sin fricción, condim 1 y con prioridad (el avance lo pone cinta.py)
        caja_fija(t.nombre, [*centro, zc - esp / 2], [t.largo / 2, t.ancho / 2, esp / 2], t.angulo,
                  rgba=GRIS_CINTA, friction=[0, 0, 0], condim=1, priority=1)
        caja_fija(f"bastidor_{t.nombre}", [*centro, zc - esp - 0.02], [t.largo / 2, t.ancho / 2 + 0.012, 0.02],
                  t.angulo, choca=False)
        for k, s in enumerate((0.04, t.largo - 0.04) if t.largo >= LARGO_CON_PATAS else ()):
            pie = t.desde + t.direccion * s
            caja_fija(f"pata_{t.nombre}_{k}", [*pie, (zc - esp - 0.04) / 2],
                      [0.02, t.ancho / 2 - 0.01, (zc - esp - 0.04) / 2], t.angulo, choca=False)

    for n, alto in disp.topes.items():
        t = disp.cintas[n]
        fin = t.hasta + t.direccion * 0.006
        caja_fija(f"tope_{n}", [*fin, zc + alto / 2 - 0.002], [0.006, t.ancho / 2 + 0.01, alto / 2], t.angulo,
                  rgba=VERDE_ESTACION)

    # guías laterales: contienen la cola contra el tope, que si no se abre hacia los costados
    for n, (sep, alto_g) in disp.guias.items():
        t = disp.cintas[n]
        lateral = np.array([-t.direccion[1], t.direccion[0]])
        centro = (t.desde + t.hasta) / 2
        for k, lado in enumerate((1, -1)):
            p = centro + lateral * lado * (sep / 2 + 0.002)
            caja_fija(f"guia_{n}_{k}", [*p, zc + 0.002 + alto_g / 2], [t.largo / 2, 0.002, alto_g / 2], t.angulo,
                      rgba=GRIS_ESTRUCTURA, friction=[0.15, 0.005, 0.0001], priority=1)

    x0, x1, y0, y1, zp, alto = disp.tolva
    cx, cy, mx, my = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    caja_fija("tolva_piso", [cx, cy, zp - 0.01], [mx, my, 0.01])
    for k, (px, py) in enumerate(((x0 + 0.02, y0 + 0.02), (x1 - 0.02, y0 + 0.02), (x0 + 0.02, y1 - 0.02), (x1 - 0.02, y1 - 0.02))):
        caja_fija(f"tolva_pata_{k}", [px, py, (zp - 0.02) / 2], [0.015, 0.015, (zp - 0.02) / 2], choca=False)
    caja_fija("tolva_pared_x0", [x0 - 0.01, cy, zp + alto / 2], [0.01, my + 0.02, alto / 2], rgba=GUARDA)
    caja_fija("tolva_pared_x1", [x1 + 0.01, cy, zp + alto / 2], [0.01, my + 0.02, alto / 2], rgba=GUARDA)
    caja_fija("tolva_pared_y0", [cx, y0 - 0.01, zp + alto / 2], [mx, 0.01, alto / 2], rgba=GUARDA)
    # la pared del lado de la cinta llega hasta debajo de ella, para que la caja empujada caiga adentro
    caja_fija("tolva_pared_y1", [cx, y1 + 0.01, zp + (zc - esp - 0.05 - zp) / 2], [mx, 0.01, (zc - esp - 0.05 - zp) / 2])

    # sensores de haz: emisor y receptor a los costados de la cinta, solo visuales
    for s in disp.sensores.values():
        t = disp.cintas[s.cinta]
        lateral = np.array([-t.direccion[1], t.direccion[0]])
        for k, lado in enumerate((1, -1)):
            p = s.pos + lateral * lado * (t.ancho / 2 + 0.02)
            # del bastidor de la cinta hasta 5 cm sobre la superficie
            z0, z1 = zc - esp - 0.04, zc + 0.05
            caja_fija(f"sensor_{s.nombre}_{k}", [*p, (z0 + z1) / 2], [0.008, 0.008, (z1 - z0) / 2], t.angulo,
                      rgba=VERDE_ESTACION, choca=False)

    # pórtico de la cámara 1, solo visual
    t = disp.cintas["c1_entrada"] if "c1_entrada" in disp.cintas else next(iter(disp.cintas.values()))
    lateral = np.array([-t.direccion[1], t.direccion[0]])
    for k, lado in enumerate((1, -1)):
        p = disp.camara1 + lateral * lado * (t.ancho / 2 + 0.03)
        caja_fija(f"camara1_poste_{k}", [*p, (zc + 0.32) / 2], [0.012, 0.012, (zc + 0.32) / 2], t.angulo, choca=False)
    caja_fija("camara1_viga", [*disp.camara1, zc + 0.31], [0.012, t.ancho / 2 + 0.045, 0.012], t.angulo, choca=False)
    caja_fija("camara1", [*disp.camara1, zc + 0.28], [0.03, 0.03, 0.02], t.angulo, rgba=VERDE_ESTACION, choca=False)

    # empujador: paleta en una junta prismática, movida en forma cinemática por el simulador
    e = disp.empujador
    t = disp.cintas[e.cinta]
    reposo = e.pos - e.hacia * (t.ancho / 2 + 0.012)
    b = w.add_body(name="empujador", pos=[*map(float, reposo), zc + e.alto / 2 + 0.002],
                   quat=[math.cos(t.angulo / 2), 0.0, 0.0, math.sin(t.angulo / 2)])
    # el eje de la junta va en ejes del cuerpo (girado como la cinta)
    ca, sa = math.cos(t.angulo), math.sin(t.angulo)
    eje = [ca * e.hacia[0] + sa * e.hacia[1], -sa * e.hacia[0] + ca * e.hacia[1], 0.0]
    b.add_joint(name="empujador", type=mujoco.mjtJoint.mjJNT_SLIDE, axis=list(map(float, eje)),
                range=[0.0, e.carrera], limited=mujoco.mjtLimited.mjLIMITED_TRUE)
    b.add_geom(name="empujador", type=mujoco.mjtGeom.mjGEOM_BOX, size=[e.largo / 2, 0.01, e.alto / 2],
               mass=2.0, rgba=VERDE_ESTACION, contype=PALETA, conaffinity=PALETA, friction=[0.3, 0.005, 0.0001])
    cuerpo_fijo = reposo - e.hacia * 0.06
    z_cil = zc + e.alto / 2 + 0.002
    caja_fija("empujador_cilindro", [*cuerpo_fijo, z_cil], [0.03, 0.05, 0.02], t.angulo, choca=False)
    caja_fija("empujador_soporte", [*cuerpo_fijo, (z_cil - 0.02) / 2], [0.015, 0.015, (z_cil - 0.02) / 2], t.angulo,
              choca=False)

    return {"empujador": "empujador", "balanza": disp.balanza}
