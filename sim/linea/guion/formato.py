"""Formato del guion (v1 en F0, v2 en F1, v3 con el delta, v4 con la línea completa): un encabezado JSON y bloques binarios de
claves.

    bytes 0-7    firma b"GUION\\0" + versión (u16, little endian)
    bytes 8-11   largo L del encabezado JSON en bytes (u32, little endian)
    12 .. 12+L   encabezado JSON en UTF-8, relleno con espacios hasta múltiplo de 4
    después      claves de todas las piezas, una detrás de otra, 24 bytes cada una:
                 t (f32, s) · x, y, z (f32, m) · qw, qx, qy, qz (i16, escala 32767)
    al final     desde v3, claves del delta (`delta.claves` en el encabezado), 20 bytes cada una:
                 paso (u32, pasos de `paso_s`) · θ0, θ1, θ2, giro (f32, rad)
                 y, desde v4, las de cada robot de `robots`, en ese orden y con el mismo formato:
                 paso · los cuatro ejes de cinematica/brazos.py (rad, o m la caña del SCARA)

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
import struct
from dataclasses import dataclass, field
from pathlib import Path

import mujoco
import numpy as np

from ..escena.simulacion import Resultado
from .reduccion import continuar_hemisferio, reducir, reducir_articular

FIRMA = b"GUION\0"
VERSION = 1           # F0: una cinta, un formato
VERSION_LINEA = 3     # desde F1 (v2; v3 suma el delta): ver armar_linea
VERSION_FINAL = 4     # suma el SCARA, la cerradora y el paletizador
VERSIONES = (1, 2, 3, 4)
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
        js += b" " * (-len(js) % 4)
        return FIRMA + struct.pack("<H", self.encabezado["version"]) + struct.pack("<I", len(js)) + js + \
            self.claves.tobytes() + self.claves_delta.tobytes() + b"".join(c.tobytes() for c in self.claves_robots)

    @classmethod
    def de_bytes(cls, datos: bytes) -> "Guion":
        if datos[:6] != FIRMA:
            raise ValueError("no es un guion")
        (version,) = struct.unpack_from("<H", datos, 6)
        if version not in VERSIONES:
            raise ValueError(f"versión de guion {version} no soportada")
        (largo,) = struct.unpack_from("<I", datos, 8)
        enc = json.loads(datos[12:12 + largo].decode("utf-8"))
        n, n_delta = sum(p["claves"] for p in enc["piezas"]), enc.get("delta", {}).get("claves", 0)
        fin = 12 + largo + n * CLAVE.itemsize
        partes = []
        for k in (n_delta, *(r["claves"] for r in enc.get("robots", ()))):
            if len(datos) < fin + k * CLAVE_DELTA.itemsize:
                raise ValueError("el guion está cortado o le sobran datos")
            partes.append(np.frombuffer(datos, CLAVE_DELTA, k, fin))
            fin += k * CLAVE_DELTA.itemsize
        if len(datos) != fin:
            raise ValueError("el guion está cortado o le sobran datos")
        return cls(enc, np.frombuffer(datos, CLAVE, n, 12 + largo), partes[0], partes[1:])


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
    """Guion v3, desde F2 (v2 en F1). El encabezado suma a v1:

    - formas de varios tipos: "caja" (maciza) y "caja_abierta" (fondo y paredes, con `pared`);
    - por pieza, formato, defecto inyectado y destino (retirada, rechazo, perdida o "");
    - cintas continuas (velocidad), indexadas (paso, perfil y comienzo de cada indexado) o con
      arranques (rampa y órdenes al motor: las zonas de C1 y el retorno): el reproductor calcula
      la posición de cada cinta en el tiempo con el mismo perfil;
    - mecanismos: los empujadores (geom, pose en reposo, eje, perfil y disparos) y, si la
      disposición la tiene, la compuerta (pose cerrada, perfil de dos posiciones y movimientos);
    - desde v3, con el delta: sus medidas, sus piezas, las tomas y sueltas (t, tipo, caja, lugar)
      y los kits (t, bandeja, cajas). Las cajas que tomó llevan `tramos`: [marco, comienzo,
      claves], con el marco 1 mientras van pegadas (la pose es relativa a la plataforma);
    - desde v4, `robots` (SCARA y paletizador: medidas, piezas, estados y claves; las cajas que llevan
      usan los marcos 2 y 3), el palet entre los mecanismos y los hitos del final de la línea;
    - flancos de los sensores (tiempos alternados, empezando por una subida), pesajes y
      métricas de la corrida.
    """
    from ..escena.indexada import PerfilIndexado
    from ..escena.linea import ResultadoLinea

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
    for n, sop in u.soportes.items():
        medias = _r([v / 2 for v in sop.medidas])
        if sop.pared == 0:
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
    if r.retorno is not None:
        motores[disp.retorno.cinta] = {"rampa_m_s2": r.retorno.rampa, "inicial": 0,
                                       "movimientos": [[_r(t), anda] for t, anda in r.retorno.movimientos]}
    cintas = []
    for c in Cintas(m, u.config_cintas()).cintas:
        cu = u.cintas[c.nombre]
        js = {"geom": c.nombre, "direccion": _r(c.direccion)}
        if cu.indexado is None:
            js["velocidad_m_s"] = cu.velocidad
            if c.nombre in motores:
                js["arranques"] = motores[c.nombre]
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
    for n, e in disp.empujadores.items():
        empujadores[f"empujador_{n}"] = (e, [t for t, k in r.retorno.disparos if k == n] if r.retorno else [])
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
    # la compuerta, cerrada (qpos = 0); sube `carrera` para abrir y empieza abierta
    if r.compuerta is not None:
        gc = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "compuerta")
        jc = m.body_jntadr[m.geom_bodyid[gc]]
        d.qpos[m.jnt_qposadr[jc]] = 0.0
        mujoco.mj_kinematics(m, d)
        mujoco.mju_mat2Quat(quat, d.geom_xmat[gc])
        dc = disp.compuerta
        mecanismos.append({
            "nombre": "compuerta", "tipo": "caja", "medias": _r(m.geom_size[gc]), "pos": _r(d.geom_xpos[gc]),
            "quat": _r(quat), "color": _r(m.geom_rgba[gc], 3), "eje": [0.0, 0.0, 1.0],
            "perfil": {"tipo": "dos_posiciones", "carrera_m": dc.carrera, "t_mov_s": dc.t_mov, "inicial": 1},
            "movimientos": [[_r(t), k] for t, k in r.compuerta.movimientos],
        })

    # los elevadores de bandejas y el carro de la formadora: todas las piezas de cada uno van juntas
    for n, eje, carrera, t_mov, inicial, movs in (r.final.mecanismos if r.final is not None else ()):
        b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, n)
        j0 = m.jnt_qposadr[m.body_jntadr[b]]
        # la posición 0 del guion: los elevadores, abajo; el carro, sobre el cargador
        d.qpos[j0] = -carrera if inicial else 0.0
        mujoco.mj_kinematics(m, d)
        for g in range(m.ngeom):
            if m.geom_bodyid[g] != b:
                continue
            mujoco.mju_mat2Quat(quat, d.geom_xmat[g])
            mecanismos.append({
                "nombre": mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g), "tipo": TIPOS[int(m.geom_type[g])],
                "medias": _r(m.geom_size[g]), "pos": _r(d.geom_xpos[g]), "quat": _r(quat),
                "color": _r(m.geom_rgba[g], 3), "eje": _r(eje),
                "perfil": {"tipo": "dos_posiciones", "carrera_m": _r(carrera), "t_mov_s": t_mov, "inicial": inicial},
                "movimientos": [[_r(t), k] for t, k in movs],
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
                "piezas": {n: [{**g, "medias": _r(g["medias"]), "pos": _r(g["pos"]), "quat": _r(g["quat"]),
                                "color": _r(g["color"], 3)} for g in gs] for n, gs in rob.piezas.items()},
                "estados": [[_r(t), e] for t, e in rob.estados],
            })
        extra["final"] = {
            "kits_por_caja": u.encajonado.kits_por_caja,
            "encajonados_s": [_r(t) for t, _ in r.final.encajonados],
            "cierres_s": [_r(t) for t, _, _ in r.final.cierres],
            "paletizadas": [[_r(t), n] for t, n in r.final.paletizadas],
            "palets_s": [_r(t) for t in r.final.palets],
        }

    enc = {
        **extra,
        "version": VERSION_LINEA if r.final is None else VERSION_FINAL,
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
    return Guion(enc, claves, claves_delta, claves_robots)


def _cintas(r: Resultado):
    from ..escena.cinta import Cintas
    return Cintas(r.modelo, r.universo.cintas).cintas


def escribir(r, ruta: str | Path) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    g = armar(r) if isinstance(r, Resultado) else armar_linea(r)
    ruta.write_bytes(g.a_bytes())
    return ruta
