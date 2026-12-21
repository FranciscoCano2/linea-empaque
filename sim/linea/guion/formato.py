"""Formato del guion (v1 en F0, v2 desde F1): un encabezado JSON y un bloque binario de claves.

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
VERSION = 1           # F0: una cinta, un formato
VERSION_LINEA = 2     # desde F1: ver armar_linea
CLAVE = np.dtype([("t", "<f4"), ("p", "<f4", 3), ("q", "<i2", 4)])
assert CLAVE.itemsize == 24

TIPOS = {mujoco.mjtGeom.mjGEOM_PLANE: "plano", mujoco.mjtGeom.mjGEOM_BOX: "caja",
         mujoco.mjtGeom.mjGEOM_CYLINDER: "cilindro"}      # cilindro: medias = (radio, medio largo, 0), eje z local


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
        return FIRMA + struct.pack("<H", self.encabezado["version"]) + struct.pack("<I", len(js)) + js + self.claves.tobytes()

    @classmethod
    def de_bytes(cls, datos: bytes) -> "Guion":
        if datos[:6] != FIRMA:
            raise ValueError("no es un guion")
        (version,) = struct.unpack_from("<H", datos, 6)
        if version not in (VERSION, VERSION_LINEA):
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


def _bloque(p, tol_posicion: float, tol_giro: float) -> np.ndarray:
    t = np.asarray(p.t)
    pos = np.asarray(p.pos)
    quat = continuar_hemisferio(np.asarray(p.quat))
    idx = reducir(t, pos, quat, tol_posicion, tol_giro)
    b = np.zeros(len(idx), dtype=CLAVE)
    b["t"] = t[idx]
    b["p"] = pos[idx]
    b["q"] = np.round(quat[idx] * 32767).astype(np.int16)
    return b


ID_SOPORTES = 1_000_000      # los soportes numeran aparte de las cajas


def armar_linea(r) -> Guion:
    """Guion v2, desde F1. Mismo bloque de claves que v1; el encabezado suma:

    - formas de varios tipos: "caja" (maciza) y "caja_abierta" (fondo y paredes, con `pared`);
    - por pieza, formato, defecto inyectado y destino (retirada, rechazo, perdida o "");
    - cintas continuas (velocidad) o indexadas (paso, perfil y comienzo de cada indexado): el
      reproductor calcula la posición de cada cinta en el tiempo con el mismo perfil;
    - mecanismos: el empujador (geom, pose en reposo, eje, perfil y disparos) y, si la
      disposición la tiene, la compuerta (pose cerrada, perfil de dos posiciones y movimientos);
    - flancos de los sensores (tiempos alternados, empezando por una subida), pesajes y
      métricas de la corrida.
    """
    from ..escena.indexada import PerfilIndexado
    from ..escena.linea import ResultadoLinea

    assert isinstance(r, ResultadoLinea)
    u, m = r.universo, r.modelo
    piezas_js, bloques = [], []
    for p in r.piezas:
        b = _bloque(p, u.tol_posicion, u.tol_giro)
        bloques.append(b)
        piezas_js.append({
            "id": p.caja.id, "forma": p.forma, "peso_kg": _r(p.caja.peso, 7),
            "defecto": p.caja.defecto, "destino": p.destino,
            "aparece_s": _r(p.aparece), "desaparece_s": _r(p.desaparece), "claves": len(b),
        })
    for p in r.soportes:
        b = _bloque(p, u.tol_posicion, u.tol_giro)
        bloques.append(b)
        piezas_js.append({
            "id": ID_SOPORTES + p.caja.id, "forma": p.forma, "peso_kg": _r(p.caja.peso, 7),
            "defecto": "", "destino": p.destino,
            "aparece_s": _r(p.aparece), "desaparece_s": _r(p.desaparece), "claves": len(b),
        })

    formas = {}
    for n, f in u.formatos.items():
        if n not in u.generador.grupo:
            continue
        g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{n}_00")
        formas[n] = {"tipo": "caja", "medias": _r(f.medias), "color": _r(m.geom_rgba[g], 3)}
    for n, sop in u.soportes.items():
        medias = _r([v / 2 for v in sop.medidas])
        if sop.pared == 0:
            g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{n}_00")
            formas[n] = {"tipo": "caja", "medias": medias, "color": _r(m.geom_rgba[g], 3)}
        else:
            g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{n}_00_fondo")
            formas[n] = {"tipo": "caja_abierta", "medias": medias, "pared": _r(sop.pared),
                         "color": _r(m.geom_rgba[g], 3)}

    from ..escena.cinta import Cintas
    cintas = []
    for c in Cintas(m, u.config_cintas()).cintas:
        cu = u.cintas[c.nombre]
        js = {"geom": c.nombre, "direccion": _r(c.direccion)}
        if cu.indexado is None:
            js["velocidad_m_s"] = cu.velocidad
        else:
            ix, perfil = cu.indexado, PerfilIndexado(cu.indexado)
            inicios = []
            if ix.a_demanda:
                inicios = [_r(t0) for t0 in r.inicios_indexado.get(c.nombre, [])]
            k = 0
            while not ix.a_demanda and ix.desfase + k * ix.periodo < u.duracion:
                inicios.append(_r(ix.desfase + k * ix.periodo))
                k += 1
            js["velocidad_m_s"] = 0.0
            js["indexado"] = {"paso_m": ix.paso, "velocidad_m_s": perfil.v_pico,
                              "aceleracion_m_s2": ix.aceleracion, "inicios_s": inicios}
        cintas.append(js)

    # el empujador, en reposo
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    ge = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "empujador")
    quat = np.empty(4)
    mujoco.mju_mat2Quat(quat, d.geom_xmat[ge])
    from ..escena.disposicion import cargar as cargar_disp
    de = cargar_disp(u.disposicion).empujador
    mecanismos = [{
        "nombre": "empujador", "tipo": "caja", "medias": _r(m.geom_size[ge]), "pos": _r(d.geom_xpos[ge]),
        "quat": _r(quat), "color": _r(m.geom_rgba[ge], 3), "eje": _r([*de.hacia, 0.0]),
        "perfil": {"tipo": "ida_y_vuelta", "carrera_m": de.carrera, "t_salida_s": de.t_salida,
                   "t_espera_s": de.t_espera},
        "disparos_s": [_r(t) for t in r.disparos],
    }]
    # la compuerta, cerrada (qpos = 0); sube `carrera` para abrir y empieza abierta
    if r.compuerta is not None:
        gc = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "compuerta")
        jc = m.body_jntadr[m.geom_bodyid[gc]]
        d.qpos[m.jnt_qposadr[jc]] = 0.0
        mujoco.mj_kinematics(m, d)
        mujoco.mju_mat2Quat(quat, d.geom_xmat[gc])
        dc = cargar_disp(u.disposicion).compuerta
        mecanismos.append({
            "nombre": "compuerta", "tipo": "caja", "medias": _r(m.geom_size[gc]), "pos": _r(d.geom_xpos[gc]),
            "quat": _r(quat), "color": _r(m.geom_rgba[gc], 3), "eje": [0.0, 0.0, 1.0],
            "perfil": {"tipo": "dos_posiciones", "carrera_m": dc.carrera, "t_mov_s": dc.t_mov, "inicial": 1},
            "movimientos": [[_r(t), k] for t, k in r.compuerta.movimientos],
        })

    flancos: dict[str, list[float]] = {"s1": [], "s2": []}
    pesajes = []
    for ev in r.eventos:
        if ev["tipo"] in flancos:
            flancos[ev["tipo"]].append(_r(ev["t"]))
        elif ev["tipo"] == "pesaje":
            pesajes.append([_r(ev["t"]), ev["formato"], _r(ev["peso_kg"] * 1000, 4), int(ev["aceptada"]),
                            ev.get("id", -1)])
    flancos["camara"] = [_r(ev["t"]) for ev in r.eventos if ev["tipo"] == "camara"]

    errores = [abs(ev["peso_kg"] - ev["peso_real_kg"]) for ev in r.eventos if "peso_real_kg" in ev]
    metricas = dict(sorted(r.contadores.items()))
    metricas["error_pesaje_max_g"] = _r(max(errores) * 1000 if errores else 0.0, 4)
    ei = [abs(e) for _, e in r.errores_indexado]
    metricas["error_indexado_max_mm"] = _r(max(ei) * 1000 if ei else 0.0, 4)

    enc = {
        "version": VERSION_LINEA,
        "universo": u.nombre,
        "config": u.config,
        "mujoco": mujoco.__version__,
        "duracion_s": u.duracion,
        "escena": escena_fija(m),
        "cintas": cintas,
        "formas": formas,
        "mecanismos": mecanismos,
        "flancos": flancos,
        "pesajes": pesajes,
        "metricas": metricas,
        "max_en_escena": r.max_en_escena + sum(s.grupo for s in u.soportes.values()),
        "piezas": piezas_js,
    }
    claves = np.concatenate(bloques) if bloques else np.zeros(0, dtype=CLAVE)
    return Guion(enc, claves)


def _cintas(r: Resultado):
    from ..escena.cinta import Cintas
    return Cintas(r.modelo, r.universo.cintas).cintas


def escribir(r, ruta: str | Path) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    g = armar(r) if isinstance(r, Resultado) else armar_linea(r)
    ruta.write_bytes(g.a_bytes())
    return ruta
