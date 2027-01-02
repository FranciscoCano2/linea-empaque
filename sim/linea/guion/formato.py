"""Formato del guion: un encabezado JSON y las claves en binario. Hay dos versiones: la 1, de F0, y la 5,
de las líneas (la 2, la 3 y la 4 guardaban las claves como la 1 y ya no se leen).

    bytes 0-7    firma b"GUION\\0" + versión (u16, little endian)
    bytes 8-11   largo L del encabezado JSON en bytes (u32, little endian)

Versión 1, sin comprimir:

    12 .. 12+L   encabezado JSON en UTF-8, relleno con espacios hasta múltiplo de 4
    después      claves de todas las piezas, una detrás de otra, 24 bytes cada una:
                 t (f32, s) · x, y, z (f32, m) · qw, qx, qy, qz (i16, escala 32767)

Versión 5: lo que sigue a los 12 bytes va comprimido con zlib. Descomprimido:

    0 .. L       encabezado JSON en UTF-8
    después      por columnas: t, x, y, z, qw, qx, qy, qz de las claves de todas las piezas; paso y
                 los cuatro ejes de las del delta, y lo mismo de cada robot de `robots`, en ese orden

Cada columna son enteros: el valor dividido por su resolución (`resolucion` en el encabezado; los
cuaterniones, 1/32767). De cada uno se guarda la diferencia con el anterior (i32), y la columna va por
planos: primero el byte bajo de todas las diferencias, después el segundo, el tercero y el alto. Las
diferencias son chicas y se repiten, así que comprimen muy bien. En memoria las claves
son siempre las de CLAVE y CLAVE_DELTA.

El encabezado lleva la escena fija (geoms con forma, medidas, pose y color), las cintas
(para mover la textura), las formas de las piezas y, por cada pieza, su forma, peso,
cuándo aparece y desaparece, y cuántas claves tiene. Las claves de la pieza k empiezan
donde terminan las de la pieza k-1.

Todo se escribe de forma determinista: claves del JSON ordenadas, flotantes redondeados,
sin fechas ni rutas de la máquina. El mismo universo da el mismo archivo byte a byte.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import mujoco
import numpy as np

from ..escena.simulacion import Resultado
from ..optimizador.rompecabezas import Planificado, armados
from .reduccion import continuar_hemisferio, reducir, reducir_articular

FIRMA = b"GUION\0"
VERSION = 1           # F0: una cinta, un formato
VERSION_LINEA = 5     # las líneas, desde F1: ver armar_linea
RES_POS, RES_EJE = 1e-5, 1e-5      # m; rad (o m, en la caña del SCARA). La tolerancia de las claves es 50 veces mayor
CLAVE = np.dtype([("t", "<f4"), ("p", "<f4", 3), ("q", "<i2", 4)])
assert CLAVE.itemsize == 24
CLAVE_DELTA = np.dtype([("paso", "<u4"), ("q", "<f4", 4)])
assert CLAVE_DELTA.itemsize == 20
MUNDO, VENTOSA = 0, 1       # marco de las claves de un tramo de pieza; 2 en adelante, los robots de `robots`

TIPOS = {mujoco.mjtGeom.mjGEOM_PLANE: "plano", mujoco.mjtGeom.mjGEOM_BOX: "caja",
         mujoco.mjtGeom.mjGEOM_CYLINDER: "cilindro",      # cilindro: medias = (radio, medio largo, 0), eje z local
         mujoco.mjtGeom.mjGEOM_CAPSULE: "capsula"}        # como el cilindro, con las puntas redondas aparte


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
    claves_delta: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=CLAVE_DELTA))
    claves_robots: list[np.ndarray] = field(default_factory=list)

    def a_bytes(self) -> bytes:
        js = json.dumps(self.encabezado, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        version = self.encabezado["version"]
        if version == VERSION:
            js += b" " * (-len(js) % 4)
            cuerpo = js + self.claves.tobytes()
        else:
            res = self.encabezado["resolucion"]
            columnas = _enteros(self.claves, res)
            for c in (self.claves_delta, *self.claves_robots):
                columnas += _enteros_ejes(c, res)
            cuerpo = zlib.compress(js + b"".join(_por_planos(c) for c in columnas), 9)
        return FIRMA + struct.pack("<HI", version, len(js)) + cuerpo

    @classmethod
    def de_bytes(cls, datos: bytes) -> "Guion":
        if datos[:6] != FIRMA:
            raise ValueError("no es un guion")
        version, largo = struct.unpack_from("<HI", datos, 6)
        if version not in (VERSION, VERSION_LINEA):
            raise ValueError(f"versión de guion {version} no soportada")
        cuerpo = datos[12:] if version == VERSION else zlib.decompress(datos[12:])
        enc = json.loads(cuerpo[:largo].decode("utf-8"))
        n = sum(p["claves"] for p in enc["piezas"])
        if version == VERSION:
            if len(cuerpo) != largo + n * CLAVE.itemsize:
                raise ValueError("el guion está cortado o le sobran datos")
            return cls(enc, np.frombuffer(cuerpo, CLAVE, n, largo))
        ejes = [enc.get("delta", {}).get("claves", 0), *(r["claves"] for r in enc.get("robots", ()))]
        if len(cuerpo) != largo + 4 * (8 * n + 5 * sum(ejes)):
            raise ValueError("el guion está cortado o le sobran datos")
        fin = largo

        def columnas(cuantas: int, k: int) -> list[np.ndarray]:
            nonlocal fin
            salida = []
            for _ in range(cuantas):
                planos = np.frombuffer(cuerpo, np.uint8, 4 * k, fin).reshape(4, k)
                salida.append(np.cumsum(planos.T.copy().view("<i4")[:, 0], dtype=np.int64) if k else np.zeros(0, np.int64))
                fin += 4 * k
            return salida

        res = enc["resolucion"]
        claves = _claves_de(columnas(8, n), res)
        partes = [_ejes_de(columnas(5, k), res) for k in ejes]
        return cls(enc, claves, partes[0], partes[1:])


# --- columnas de la versión 5 -----------------------------------------------------------------

def _enteros(c: np.ndarray, res: dict) -> list[np.ndarray]:
    return [np.round(c["t"].astype(float) / res["t_s"]).astype(np.int64),
            *(np.round(c["p"][:, k].astype(float) / res["pos_m"]).astype(np.int64) for k in range(3)),
            *(c["q"][:, k].astype(np.int64) for k in range(4))]


def _enteros_ejes(c: np.ndarray, res: dict) -> list[np.ndarray]:
    return [c["paso"].astype(np.int64), *(np.round(c["q"][:, k].astype(float) / res["eje"]).astype(np.int64) for k in range(4))]


def _por_planos(x: np.ndarray) -> bytes:
    return np.diff(x, prepend=0).astype("<i4").view(np.uint8).reshape(-1, 4).T.tobytes()


def _claves_de(columnas: list[np.ndarray], res: dict) -> np.ndarray:
    c = np.zeros(len(columnas[0]), dtype=CLAVE)
    c["t"] = columnas[0] * res["t_s"]
    c["p"] = np.stack(columnas[1:4], axis=1) * res["pos_m"]
    c["q"] = np.stack(columnas[4:], axis=1)
    return c


def _ejes_de(columnas: list[np.ndarray], res: dict) -> np.ndarray:
    c = np.zeros(len(columnas[0]), dtype=CLAVE_DELTA)
    c["paso"], c["q"] = columnas[0], np.stack(columnas[1:], axis=1) * res["eje"]
    return c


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


def _claves(t, pos, quat, tol_posicion: float, tol_giro: float) -> np.ndarray:
    quat = continuar_hemisferio(quat)
    idx = reducir(t, pos, quat, tol_posicion, tol_giro)
    b = np.zeros(len(idx), dtype=CLAVE)
    b["t"] = t[idx]
    b["p"] = pos[idx]
    b["q"] = np.round(quat[idx] * 32767).astype(np.int16)
    return b


ID_SOPORTES = 1_000_000      # los soportes numeran aparte de las cajas


class _Ventosa:
    """La pose de la herramienta de un robot en cada muestra, para pasar una caja pegada a su marco."""

    def __init__(self, pasos, pos, giro, paso):
        self.pasos, self.pos, self.giro, self.paso = pasos, pos, giro, paso

    def relativa(self, t: np.ndarray, pos: np.ndarray, quat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        k = np.searchsorted(self.pasos, np.round(t / self.paso).astype(np.int64), side="right") - 1
        g = self.giro[k]
        c, s = np.cos(g), np.sin(g)
        dx, dy, dz = (pos - self.pos[k]).T
        c2, s2 = np.cos(g / 2), np.sin(g / 2)
        w, x, y, z = quat.T
        return (np.stack([c * dx + s * dy, -s * dx + c * dy, dz], axis=1),
                np.stack([c2 * w + s2 * z, c2 * x + s2 * y, c2 * y - s2 * x, c2 * z - s2 * w], axis=1))


def _bloques_caja(p, eventos: list[tuple[float, int]], ventosas: dict[int, _Ventosa], tol_posicion: float,
                  tol_giro: float) -> tuple[np.ndarray, list[list]]:
    """Las claves de una caja y sus tramos [marco, comienzo en s, claves]. `eventos`: (t, marco al
    que pasa: el de un robot al tomarla, el mundo al soltarla). Mientras va pegada a la
    ventosa, las claves son la pose en el marco de la plataforma, con la mitad de la tolerancia:
    la otra mitad es de los ángulos del delta."""
    t, pos, quat = np.asarray(p.t), np.asarray(p.pos), np.asarray(p.quat)
    cortes = [t[0], *(te for te, _ in eventos), t[-1]]
    marcos = [MUNDO] + [marco for _, marco in eventos]
    bloques, tramos = [], []
    for marco, a, b in zip(marcos, cortes, cortes[1:]):
        sel = (t >= a - 1e-9) & (t <= b + 1e-9)
        if marco != MUNDO:
            pr, qr = ventosas[marco].relativa(t[sel], pos[sel], quat[sel])
            bloques.append(_claves(t[sel], pr, qr, tol_posicion / 2, tol_giro / 2))
        else:
            bloques.append(_claves(t[sel], pos[sel], quat[sel], tol_posicion, tol_giro))
        tramos.append([marco, _r(a), len(bloques[-1])])
    return np.concatenate(bloques), tramos


def _delta_js(r, disp, claves: int) -> dict:
    """Lo que necesita el reproductor para la FK y para dibujar el delta, y las tomas y sueltas."""
    d, m = disp.delta, r.modelo
    piezas = {}
    for n in ("brazo_0", "barra_0_0", "plataforma"):
        b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"delta_{n}")
        piezas[n.split("_")[0]] = [
            {"nombre": mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g), "tipo": TIPOS[int(m.geom_type[g])],
             "medias": _r(m.geom_size[g]), "pos": _r(m.geom_pos[g]), "quat": _r(m.geom_quat[g]),
             "color": _r(m.geom_rgba[g], 3)}
            for g in range(m.ngeom) if m.geom_bodyid[g] == b]
    por_id = {p.caja.id: p for p in r.piezas}
    eventos = []
    for ev in r.eventos_delta:
        p = por_id[ev["id"]]
        x, y, _ = p.pos[int(np.searchsorted(p.t, ev["t"] - 1e-9))]
        pu = disp.pulmon
        en_pulmon = pu is not None and pu.x[0] <= x <= pu.x[1] and pu.y[0] <= y <= pu.y[1]
        eventos.append([_r(ev["t"]), ev["tipo"], ev["id"],
                        "pulmon" if en_pulmon else "c1" if ev["tipo"] == "toma" else "bandeja"])
    return {
        "claves": claves, "paso_s": r.universo.paso,
        "base": _r(d.base), "giro_base": _r(d.giro_base, 12), "radio_base": d.radio_base,
        "radio_plataforma": d.radio_plataforma, "brazo": d.brazo, "antebrazo": d.antebrazo,
        "separacion": d.separacion, "largo_ventosa": d.largo_ventosa,
        "piezas": piezas, "eventos": eventos,
    }


def armar_linea(r) -> Guion:
    """Guion de una línea (v5). El encabezado suma a v1:

    - formas de varios tipos: "caja" (maciza) y "caja_abierta" (fondo y paredes, con `pared`);
    - por pieza, formato, defecto inyectado y destino (retirada, rechazo, perdida o "");
    - cintas continuas (velocidad), indexadas (paso, perfil y comienzo de cada indexado), con
      arranques (rampa y órdenes al motor: las zonas de C1 y el retorno) o con `tramos` de aceleración
      constante [t, m/s, m/s²] (las de bandejas): el reproductor calcula la posición de cada cinta en
      el tiempo con el mismo perfil;
    - mecanismos: los empujadores (geom, pose en reposo, eje, perfil y disparos) y, si la
      disposición la tiene, la compuerta (pose cerrada, perfil de dos posiciones y movimientos).
      Los que tienen `pivote` (la L del volteador) no se corren: giran `carrera_rad` alrededor de
      `eje`, que pasa por ese punto, y pueden tardar distinto al volver (`t_vuelta_s`). Las horquillas
      tienen el perfil "posiciones": cada movimiento es [t, hasta dónde, s que tarda], en m;
    - con el rompecabezas, `rompecabezas`: cómo se fue llenando cada puesto (ver `_rompecabezas_js`)
    - con el delta: sus medidas, sus piezas, las tomas y sueltas (t, tipo, caja, lugar)
      y los kits (t, bandeja, cajas). Las cajas que tomó llevan `tramos`: [marco, comienzo,
      claves], con el marco 1 mientras van pegadas (la pose es relativa a la plataforma);
    - en modo pack, `packs`: t en que se selló, id, formato, [id, lugar] de sus cajas, si el film está entero
      y, si pasó por la revisión, [t, motivo del rechazo ("" si está bien)]. Las cajas desaparecen en ese momento
      con destino "pack", salvo con el film roto: siguen sueltas y ninguna pieza lleva el id del pack. Las
      formas "pack" llevan cuántas cajas tienen a lo largo y a lo ancho;
    - con el final de la línea, `robots` (SCARA y paletizador: medidas, piezas, estados y claves; las cajas que llevan
      usan los marcos 2 y 3) y los hitos (kits encajonados, cierres, palets). El SCARA suma
      `ventosas`: por cilindro, su pieza, dónde está adentro (en el marco de la herramienta) y sus
      movimientos [t, desde, hasta] hacia abajo, en m;
    - con torre de bandejas, `torre`: cuántas quedan [t, n] y con cuántas da la alerta (`aviso`);
    - `acomodo`: lo que eligió el optimizador para llenar la caja de envío y los tres candidatos;
    - flancos de los sensores (tiempos alternados, empezando por una subida), pesajes y
      métricas de la corrida;
    - `plc`: por estación, sus cambios de estado (t, estado, motivo); por señal de la tabla de
      E/S, sus flancos; las paradas de emergencia y los pesajes que interrumpieron.

    Con una parada, los perfiles (cintas, mecanismos) van en tiempo de máquina y todo lo demás en
    tiempo real: ver `plc/emergencia.py`.
    """
    from ..escena import danos
    from ..escena.indexada import PerfilIndexado
    from ..escena.linea import ResultadoLinea
    from ..plc.encajonado import A_CILINDRO, V_CILINDRO
    from ..plc.volteador import GIRO

    assert isinstance(r, ResultadoLinea)
    u, m = r.universo, r.modelo
    from ..escena.disposicion import cargar as cargar_disp
    disp = cargar_disp(u.disposicion)
    con_delta = r.delta_pasos is not None and len(r.delta_pasos) > 0
    ventosas: dict[int, _Ventosa] = {}
    tomadas: dict[int, list[tuple[float, int]]] = {}
    if con_delta:
        ventosas[VENTOSA] = _Ventosa(r.delta_pasos, disp.delta.fk_lote(r.delta_q[:, :3]) + np.asarray(disp.delta.base),
                                     r.delta_q[:, 3], u.paso)
    for ev in r.eventos_delta:
        tomadas.setdefault(ev["id"], []).append((ev["t"], VENTOSA if ev["tipo"] == "toma" else MUNDO))
    robots = r.final.robots if r.final is not None else []
    for k, rob in enumerate(robots):
        ventosas[2 + k] = _Ventosa(rob.pasos, rob.brazo.fk(rob.q), rob.brazo.giro(rob.q), u.paso)
        for t, tipo, i in rob.eventos:
            # el SCARA lleva cajas; el paletizador, cajas de envío (numeran aparte)
            i = i if rob.nombre == "scara" else ID_SOPORTES + i
            tomadas.setdefault(i, []).append((t, 2 + k if tipo == "toma" else MUNDO))
    piezas_js, bloques = [], []
    for p in r.piezas:
        b, tramos = _bloques_caja(p, tomadas.get(p.caja.id, []), ventosas, u.tol_posicion, u.tol_giro)
        bloques.append(b)
        piezas_js.append({
            **({"tramos": tramos} if len(tramos) > 1 else {}),
            "id": p.caja.id, "forma": p.forma, "peso_kg": _r(p.caja.peso, 7),
            "defecto": p.caja.defecto, "destino": p.destino,
            "aparece_s": _r(p.aparece), "desaparece_s": _r(p.desaparece), "claves": len(b),
        })
    for p in r.soportes:
        b, tramos = _bloques_caja(p, tomadas.get(ID_SOPORTES + p.caja.id, []), ventosas, u.tol_posicion, u.tol_giro)
        bloques.append(b)
        piezas_js.append({
            **({"tramos": tramos} if len(tramos) > 1 else {}),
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
        for forma in (x for dano in u.generador.danos for x in danos.FORMAS[dano]):
            js = danos.forma_js(f.medias, forma, m.geom_rgba[g].tolist())
            if "partes" in js:
                js["partes"] = [{k: _r(v, 4) for k, v in p.items()} for p in js["partes"]]
            formas[danos.grupo(n, forma)] = js | ({"vertices": [_r(v) for v in js["vertices"]], "color": _r(js["color"], 3)} if "vertices" in js else {})
    if u.pack is not None:
        from ..escena.linea import suelta
        for n in u.pack.grupo:
            g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{suelta(n)}_00")
            formas[suelta(n)] = {"tipo": "caja", "medias": _r(u.formatos_entrada[n].medias), "color": _r(m.geom_rgba[g], 3)}
            formas[n] |= {"tipo": "pack", "fila": u.pack.fila, "filas": u.pack.filas}
    for n, sop in u.soportes.items():
        medias = _r([v / 2 for v in sop.medidas])
        cuerpo = m.geom_bodyid[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{n}_00" if sop.pared == 0 else f"{n}_00_fondo")]
        if sop.pared == 0 and m.body_geomnum[cuerpo] > 1:            # la bandeja con alas
            formas[n] = {"tipo": "compuesta", "partes": [
                {"medias": _r(m.geom_size[g]), "pos": _r(m.geom_pos[g]), "color": _r(m.geom_rgba[g], 3)}
                for g in range(m.body_geomadr[cuerpo], m.body_geomadr[cuerpo] + m.body_geomnum[cuerpo])]}
        elif sop.pared == 0:
            g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{n}_00")
            formas[n] = {"tipo": "caja", "medias": medias, "color": _r(m.geom_rgba[g], 3)}
        else:
            g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{n}_00_fondo")
            formas[n] = {"tipo": "caja_abierta", "medias": medias, "pared": _r(sop.pared),
                         "color": _r(m.geom_rgba[g], 3)}

    if r.final is not None:
        from ..escena.final import CARTON, CERRADA
        formas[CERRADA] = {"tipo": "caja_cerrada", "color": CARTON,
                           "medias": _r([v / 2 for v in u.soportes["caja_envio"].medidas])}
        from ..escena import abastecimiento as ab
        plancha = ab.medidas_plancha(u.soportes["caja_envio"])
        formas[ab.PLANCHA] = {"tipo": "caja", "color": CARTON, "medias": _r([v / 2 for v in plancha])}
        for n, partes in ((ab.PALET, ab.partes_palet(disp)), (ab.CARGADOR, ab.partes_cargador(plancha))):
            formas[n] = {"tipo": "compuesta", "partes": [{k: _r(v, 4) for k, v in g.items()} for g in partes]}

    from ..escena.cinta import Cintas
    motores = {}
    if r.acumulacion is not None:
        for k, nz in enumerate(disp.acumuladoras["c1"].zonas):
            motores[nz] = {"rampa_m_s2": r.acumulacion.rampa, "inicial": 1,
                           "movimientos": [[_r(t), anda] for t, z, anda in r.acumulacion.movimientos if z == k]}
    if r.final is not None:
        for nz, z in zip(disp.acumuladoras["c4"].zonas, r.final.zonas_c4):
            motores[nz] = {"rampa_m_s2": z.rampa, "inicial": 0, "movimientos": [[_r(t), anda] for t, anda in z.motor]}
    if r.retorno is not None:
        motores[disp.retorno.cinta] = {"rampa_m_s2": r.retorno.rampa, "inicial": 0,
                                       "movimientos": [[_r(t), anda] for t, anda in r.retorno.movimientos]}
    if r.volteador is not None:
        motores[disp.volteador.cinta] = {"rampa_m_s2": r.volteador.rampa, "inicial": 1,
                                         "movimientos": [[_r(t), anda] for t, anda in r.volteador.motor]}
    if r.agrupadora is not None:
        a = disp.agrupadora
        for n, sec, inicial in ((a.carril, r.agrupadora.carril, 1), (a.grupo, r.agrupadora, 0), (a.tunel, r.tunel, 1), (a.revision, r.revision, 1)):
            motores[n] = {"rampa_m_s2": sec.rampa, "inicial": inicial, "movimientos": [[_r(t), anda] for t, anda in sec.motor]}
    cintas = []
    for c in Cintas(m, u.config_cintas()).cintas:
        cu = u.cintas[c.nombre]
        js = {"geom": c.nombre, "direccion": _r(c.direccion)}
        if cu.indexado is None:
            js["velocidad_m_s"] = cu.velocidad
            if c.nombre in motores:
                js["arranques"] = motores[c.nombre]
            if r.final is not None and c.nombre in r.final.tramos_cintas:
                js["tramos"] = [_r(x) for x in r.final.tramos_cintas[c.nombre]]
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

    # los empujadores, en reposo
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    quat = np.empty(4)
    empujadores = {"empujador": (disp.empujador, r.disparos)}
    de_pack = {"agrupador": r.agrupadora.empujes, "pack": r.revision.empujes} if r.agrupadora is not None else {}
    for n, e in disp.empujadores.items():
        empujadores[f"empujador_{n}"] = (e, de_pack[n] if n in de_pack else
                                         [t for t, k in r.retorno.disparos if k == n] if r.retorno else [])
    mecanismos = []
    for n, (de, disparos) in empujadores.items():
        ge = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, n)
        mujoco.mju_mat2Quat(quat, d.geom_xmat[ge])
        mecanismos.append({
            "nombre": n, "tipo": "caja", "medias": _r(m.geom_size[ge]), "pos": _r(d.geom_xpos[ge]),
            "quat": _r(quat), "color": _r(m.geom_rgba[ge], 3), "eje": _r([*de.hacia, 0.0]),
            "perfil": {"tipo": "ida_y_vuelta", "carrera_m": de.carrera, "t_salida_s": de.t_salida,
                       "t_espera_s": de.t_espera},
            "disparos_s": [_r(t) for t in disparos],
        })
    # la compuerta, cerrada (qpos = 0); sube `carrera` para abrir y empieza abierta. El tope del grupo es
    # igual, pero empieza cerrado
    puertas = [("compuerta", disp.compuerta, r.compuerta.movimientos, 1)] if r.compuerta is not None else []
    if r.agrupadora is not None:
        puertas.append(("tope_grupo", disp.agrupadora.tope, r.agrupadora.topes, 0))
    for nombre, dc, movimientos, inicial in puertas:
        gc = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, nombre)
        jc = m.body_jntadr[m.geom_bodyid[gc]]
        d.qpos[m.jnt_qposadr[jc]] = 0.0
        mujoco.mj_kinematics(m, d)
        mujoco.mju_mat2Quat(quat, d.geom_xmat[gc])
        mecanismos.append({
            "nombre": nombre, "tipo": "caja", "medias": _r(m.geom_size[gc]), "pos": _r(d.geom_xpos[gc]),
            "quat": _r(quat), "color": _r(m.geom_rgba[gc], 3), "eje": [0.0, 0.0, 1.0],
            "perfil": {"tipo": "dos_posiciones", "carrera_m": dc.carrera, "t_mov_s": dc.t_mov, "inicial": inicial},
            "movimientos": [[_r(t), k] for t, k in movimientos],
        })

    if r.volteador is not None:
        b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "volteador")
        j, vo = m.body_jntadr[b], r.volteador                # en reposo, qpos = 0
        for g in np.nonzero(m.geom_bodyid == b)[0].tolist():
            mujoco.mju_mat2Quat(quat, d.geom_xmat[g])
            mecanismos.append({
                "nombre": mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g), "tipo": TIPOS[int(m.geom_type[g])],
                "medias": _r(m.geom_size[g]), "pos": _r(d.geom_xpos[g]), "quat": _r(quat),
                "color": _r(m.geom_rgba[g], 3), "eje": _r(d.xaxis[j]), "pivote": _r(d.xanchor[j]),
                "perfil": {"tipo": "dos_posiciones", "carrera_rad": GIRO, "t_mov_s": vo.t_giro,
                           "t_vuelta_s": vo.t_vuelta, "inicial": 0},
                "movimientos": [[_r(t), k] for t, k in vo.movimientos],
            })

    # los del final (elevadores, puestos, torre, carro de la formadora): todas las piezas de cada uno van juntas
    for mg in (r.final.mecanismos if r.final is not None else ()):
        b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, mg.cuerpo)
        d.qpos[m.jnt_qposadr[m.body_jntadr[b]]] = mg.cero
        mujoco.mj_kinematics(m, d)
        for g in range(m.ngeom):
            if m.geom_bodyid[g] != b:
                continue
            mujoco.mju_mat2Quat(quat, d.geom_xmat[g])
            mecanismos.append({
                "nombre": mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g), "tipo": TIPOS[int(m.geom_type[g])],
                "medias": _r(m.geom_size[g]), "pos": _r(d.geom_xpos[g]), "quat": _r(quat),
                "color": _r(m.geom_rgba[g], 3), "eje": _r(mg.eje),
                "perfil": {k: _r(v) if isinstance(v, float) else v for k, v in mg.perfil.items()},
                "movimientos": [[_r(v) if isinstance(v, float) else v for v in mv] for mv in mg.movimientos],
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

    claves_delta = np.zeros(0, dtype=CLAVE_DELTA)
    extra = {}
    if u.generador.danos:
        # las que rechazó la cámara 1, con lo que les vio
        extra["danadas"] = [[ev.get("id", -1), ev["dano"]] for ev in r.eventos if ev["tipo"] == "pesaje" and "dano" in ev]
    if u.pack is not None:
        extra["packs"] = [{"t": _r(p["t"]), "id": p["id"], "formato": p["formato"], "cajas": [[c["id"], c["lugar"]] for c in p["cajas"]],
                           "film": p["film"]} | ({"revision": [_r(p["t_revision"]), p["motivo"]]} if p["motivo"] is not None else {})
                          for p in r.packs]
    if con_delta:
        idx = reducir_articular(r.delta_pasos * u.paso, r.delta_q, disp.delta.fk_lote,
                                u.tol_posicion / 2, u.tol_giro / 2)
        claves_delta = np.zeros(len(idx), dtype=CLAVE_DELTA)
        claves_delta["paso"], claves_delta["q"] = r.delta_pasos[idx], r.delta_q[idx]
        extra["delta"] = _delta_js(r, disp, len(idx))
        extra["kits"] = [[_r(k["t"]), ID_SOPORTES + k["bandeja"], [c["id"] for c in k["cajas"]]] for k in r.kits]
        en_kit = [c for k in r.kits for c in k["cajas"]]
        metricas["error_kit_max_mm"] = _r(max((float(np.hypot(*c["error"])) for c in en_kit), default=0.0) * 1000, 4)
        metricas["giro_kit_max_grados"] = _r(np.degrees(max((abs(c["giro"]) for c in en_kit), default=0.0)), 4)

    claves_robots = []
    if r.final is not None:
        extra["robots"] = []
        for rob in robots:
            idx = reducir_articular(rob.pasos * u.paso, rob.q, rob.brazo.fk, u.tol_posicion / 2, u.tol_giro / 2,
                                    rob.brazo.giro)
            c = np.zeros(len(idx), dtype=CLAVE_DELTA)
            c["paso"], c["q"] = rob.pasos[idx], rob.q[idx]
            claves_robots.append(c)
            medidas = {k: _r(v) if not isinstance(v, int) else v for k, v in dataclasses.asdict(rob.brazo).items()}
            extra["robots"].append({
                "nombre": rob.nombre, "tipo": rob.brazo.tipo, "medidas": medidas, "paso_s": u.paso, "claves": len(idx),
                "piezas": {n: [{**{c: v for c, v in g.items() if c != "blanda"}, "medias": _r(g["medias"]), "pos": _r(g["pos"]), "quat": _r(g["quat"]),
                                "color": _r(g["color"], 3)} for g in gs] for n, gs in rob.piezas.items()},
                "estados": [[_r(t), e] for t, e in rob.estados],
            })
            if rob.ventosas:
                extra["robots"][-1]["ventosas"] = {
                    "velocidad_m_s": V_CILINDRO, "aceleracion_m_s2": A_CILINDRO,
                    "cilindros": [{"pieza": n, "pos": _r(pos), "movimientos": [[_r(x) for x in mv] for mv in movs]}
                                  for n, pos, movs in rob.ventosas]}
        extra["final"] = {
            "kits_por_caja": u.encajonado.kits_por_caja,
            "encajonados_s": [_r(t) for t, _ in r.final.encajonados],
            "cierres_s": [_r(t) for t, _, _ in r.final.cierres],
            "paletizadas": [[_r(t), n] for t, n in r.final.paletizadas],
            "palets_s": [_r(t) for t in r.final.palets],
        }
        if r.final.en_torre:
            extra["torre"] = {"aviso": r.final.aviso_torre, "bandejas": [[_r(t), n] for t, n in r.final.en_torre]}

    if (rc := u.rompecabezas) is not None:
        extra["rompecabezas"] = _rompecabezas_js(r, rc)
    elif u.acomodo is not None:
        extra["acomodo"] = {
            "elegida": u.acomodo.elegido.orientacion, "descartada": u.acomodo.descartada,
            "candidatos": [{"orientacion": a.orientacion, "kits": a.kits, "filas": a.filas,
                            "intercalados": a.intercalados, "capas": a.capas} for a in u.acomodo.candidatos]}

    res = {"t_s": u.paso, "pos_m": RES_POS, "eje": RES_EJE}
    if r.senales is not None:
        extra["plc"] = _plc_js(r) if rc is None else carteles_en_bandejas(_plc_js(r))
    enc = {
        **extra,
        "version": VERSION_LINEA,
        "resolucion": res,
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
        "max_en_escena": r.max_en_escena + sum(s.grupo for s in u.soportes.values())
                         + (len(r.soportes) if u.encajonado is not None else 0),
        "piezas": piezas_js,
    }
    claves = np.concatenate(bloques) if bloques else np.zeros(0, dtype=CLAVE)
    # en memoria, los mismos valores que se van a leer del archivo
    return Guion(enc, _claves_de(_enteros(claves, res), res),
                 *(lambda d, *rs: (d, list(rs)))(*(_ejes_de(_enteros_ejes(c, res), res) for c in (claves_delta, *claves_robots))))


def _rompecabezas_js(r, rc) -> dict:
    """Cómo se fue llenando cada puesto: `cajas`, [t, puesto, formato, x, y, largo, ancho] en módulos, y `salidas`,
    [t, puesto]. `armados`: de cuántas formas se puede llenar una bandeja, si la regla las usa."""
    p, real = r.planificador, r.reloj.real
    out = {"modulos": list(rc.tablero.modulos), "modulo_m": rc.modulo, "luz_m": rc.luz, "regla": rc.regla, "puestos": len(p.centros),
           "cajas": [[_r(real(t)), k, z.formato, z.x, z.y, z.largo, z.ancho] for t, k, z in p.dejadas],
           "salidas": [[_r(real(t)), k] for t, k in p.salieron]}
    if rc.regla == Planificado.nombre:
        out["armados"] = len(armados(rc.tablero))
    return out


# En los rompecabezas no hay kits: cada bandeja lleva lo que le tocó. Los carteles del PLC lo dicen así
EN_BANDEJAS = {
    "falta un kit": "falta una bandeja llena",
    "faltan kits": "faltan bandejas llenas",
    "el kit no está completo": "la bandeja no está completa",
    "los kits no están completos": "las bandejas no están completas",
    "el kit está listo y C2 no puede avanzar": "la bandeja está lista y C2 no puede avanzar",
    "pasa un kit a C2": "pasa una bandeja a C2",
    "queda un kit sin tomar al final": "queda una bandeja sin vaciar al final",
    "toma el kit": "toma las cajas de la bandeja",
    "lleva el kit a la caja": "lleva las cajas a la caja de envío",
    "vuelve a buscar otro kit": "vuelve a buscar más cajas",
    "Hay un kit en la última bandeja y C2 está quieta": "Hay una bandeja llena al final de C2, que está quieta",
    "La caja del puesto de carga tiene todos sus kits": "La caja del puesto de carga está llena",
}


def en_bandejas(texto: str) -> str:
    texto = EN_BANDEJAS.get(texto, texto)
    texto = re.sub(r"^(lleva .+) al kit$", r"\1 a la bandeja", texto)
    return re.sub(r"^El kit del puesto (\d+) está completo", r"La bandeja del puesto \1 está completa", texto)


def carteles_en_bandejas(plc: dict) -> dict:
    """La sección `plc` de un rompecabezas, con los mismos tiempos y los carteles sin kits."""
    return {**plc,
            "estaciones": [{**e, "cambios": [[t, est, en_bandejas(m)] for t, est, m in e["cambios"]]} for e in plc["estaciones"]],
            "senales": [{**s, "descripcion": en_bandejas(s["descripcion"])} for s in plc["senales"]]}


def _plc_js(r) -> dict:
    from ..plc.senales import POR_NOMBRE
    senales = []
    for n, flancos in r.senales.flancos.items():
        s = POR_NOMBRE[n]
        senales.append({"nombre": n, "clase": s.clase, "estacion": s.estacion, "descripcion": s.descripcion,
                        "flancos": [_r(t) for t in flancos]})
    return {
        "estaciones": [{"nombre": e.nombre, "titulo": e.titulo, "cambios": [[_r(t), est, m] for t, est, m in e.cambios]}
                       for e in r.estaciones],
        "senales": senales,
        "paradas": [[p.t, p.suelta, p.rearme, p.marcha] for p in r.reloj.paradas],
        "rampa_s": r.reloj.rampa,
        "pesajes_interrumpidos": [ev.get("id", -1) for ev in r.eventos if ev.get("interrumpida")],
    }


def _cintas(r: Resultado):
    from ..escena.cinta import Cintas
    return Cintas(r.modelo, r.universo.cintas).cintas


def escribir(r, ruta: str | Path) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    g = armar(r) if isinstance(r, Resultado) else armar_linea(r)
    # de una vez: otro precálculo puede estar leyendo la carpeta para armar el catálogo
    nuevo = ruta.with_name(ruta.name + ".nuevo")
    nuevo.write_bytes(g.a_bytes())
    os.replace(nuevo, ruta)
    return ruta
