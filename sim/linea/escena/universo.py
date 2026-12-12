"""Lectura de un universo: configuración fija + semillas.

La configuración que ve el usuario está en mm, g y grados; acá se pasa todo al SI.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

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


def cargar(ruta: str | Path) -> Universo:
    ruta = Path(ruta)
    cfg = json.loads(ruta.read_text(encoding="utf-8"))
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
