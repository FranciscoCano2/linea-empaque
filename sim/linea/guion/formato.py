"""Formato del guion, versión 1: un encabezado JSON y un bloque binario de claves.

    bytes 0-7    firma b"GUION\\0" + versión (u16, little endian)
    bytes 8-11   largo L del encabezado JSON en bytes (u32, little endian)
    12 .. 12+L   encabezado JSON en UTF-8, relleno con espacios hasta múltiplo de 4
    después      claves de todas las piezas, una detrás de otra, 24 bytes cada una:
                 t (f32, s) · x, y, z (f32, m) · qw, qx, qy, qz (i16, escala 32767)

El encabezado lleva la escena fija (geoms con forma, medidas, pose y color), las cintas
(para mover la textura), las formas de las piezas y, por cada pieza, su forma, peso,
cuándo aparece y desaparece, y cuántas claves tiene. Las claves de la pieza k empiezan
donde terminan las de la pieza k-1.

Todo se escribe de forma determinista: claves del JSON ordenadas, flotantes redondeados,
sin fechas ni rutas de la máquina. El mismo universo da el mismo archivo byte a byte.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path

import mujoco
import numpy as np

from ..escena.simulacion import Resultado
from .reduccion import continuar_hemisferio, reducir

FIRMA = b"GUION\0"
VERSION = 1
CLAVE = np.dtype([("t", "<f4"), ("p", "<f4", 3), ("q", "<i2", 4)])
assert CLAVE.itemsize == 24

TIPOS = {mujoco.mjtGeom.mjGEOM_PLANE: "plano", mujoco.mjtGeom.mjGEOM_BOX: "caja"}


def _r(x, nd: int = 6):
    """Redondeo para el JSON: listas y números."""
    if isinstance(x, (list, tuple, np.ndarray)):
        return [_r(v, nd) for v in x]
    return round(float(x), nd)


def escena_fija(m: mujoco.MjModel) -> list[dict]:
    """Geoms del mundo que dibuja el reproductor."""
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    geoms = []
    for g in range(m.ngeom):
        if m.geom_bodyid[g] != 0:
            continue
        tipo = TIPOS.get(int(m.geom_type[g]))
        if tipo is None:
            raise ValueError(f"geom {g}: el reproductor todavía no dibuja el tipo {m.geom_type[g]}")
        quat = np.empty(4)
        mujoco.mju_mat2Quat(quat, d.geom_xmat[g])
        geoms.append({
            "nombre": mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or f"geom{g}",
            "tipo": tipo,
            "medias": _r(m.geom_size[g]),
            "pos": _r(d.geom_xpos[g]),
            "quat": _r(quat),
            "color": _r(m.geom_rgba[g], 3),
        })
    return geoms


@dataclass
class Guion:
    encabezado: dict
    claves: np.ndarray          # arreglo estructurado con dtype CLAVE

    def a_bytes(self) -> bytes:
        js = json.dumps(self.encabezado, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        js += b" " * (-len(js) % 4)
        return FIRMA + struct.pack("<H", VERSION) + struct.pack("<I", len(js)) + js + self.claves.tobytes()

    @classmethod
    def de_bytes(cls, datos: bytes) -> "Guion":
        if datos[:6] != FIRMA:
            raise ValueError("no es un guion")
        (version,) = struct.unpack_from("<H", datos, 6)
        if version != VERSION:
            raise ValueError(f"versión de guion {version} no soportada")
        (largo,) = struct.unpack_from("<I", datos, 8)
        enc = json.loads(datos[12:12 + largo].decode("utf-8"))
        claves = np.frombuffer(datos, dtype=CLAVE, offset=12 + largo)
        return cls(enc, claves)


def armar(r: Resultado) -> Guion:
    u = r.universo
    m = r.modelo
    piezas_js = []
    bloques = []
    for p in r.piezas:
        t = np.asarray(p.t)
        pos = np.asarray(p.pos)
        quat = continuar_hemisferio(np.asarray(p.quat))
        idx = reducir(t, pos, quat, u.tol_posicion, u.tol_giro)
        b = np.zeros(len(idx), dtype=CLAVE)
        b["t"] = t[idx]
        b["p"] = pos[idx]
        b["q"] = np.round(quat[idx] * 32767).astype(np.int16)
        bloques.append(b)
        piezas_js.append({
            "id": p.caja.id,
            "forma": p.forma,
            "peso_kg": _r(p.caja.peso, 7),
            "aparece_s": _r(p.aparece),
            "desaparece_s": _r(p.desaparece),
            "claves": len(idx),
        })
    hx, hy, hz = u.formato.medias
    caja = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "caja00")
    enc = {
        "version": VERSION,
        "universo": u.nombre,
        "config": u.config,
        "mujoco": mujoco.__version__,
        "duracion_s": u.duracion,
        "escena": escena_fija(m),
        "cintas": [
            {"geom": c.nombre, "velocidad_m_s": c.velocidad, "direccion": _r(c.direccion)}
            for c in _cintas(r)
        ],
        "formas": {
            u.formato.nombre: {"tipo": "caja", "medias": _r([hx, hy, hz]), "color": _r(m.geom_rgba[caja], 3)}
        },
        "max_en_escena": r.max_en_escena,
        "piezas": piezas_js,
    }
    claves = np.concatenate(bloques) if bloques else np.zeros(0, dtype=CLAVE)
    return Guion(enc, claves)


def _cintas(r: Resultado):
    from ..escena.cinta import Cintas
    return Cintas(r.modelo, r.universo.cintas).cintas


def escribir(r: Resultado, ruta: str | Path) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(armar(r).a_bytes())
    return ruta
