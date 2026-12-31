"""Prueba corta de F8: la cámara 3 (zona del delta) con imágenes renderizadas.

Contesta tres cosas antes de entrenar nada: cuánto tarda cada imagen, si se repite igual y con qué error
se podría medir la posición si la red marcara cada caja a la perfección.

Uso (desde la raíz del repo; `render` se corre dos veces para comparar dos procesos):
    sim/.venv/Scripts/python scripts/prueba_camara.py estados
    sim/.venv/Scripts/python scripts/prueba_camara.py render
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import math
import struct
import sys
import time
import zlib
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena import linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402

DESTINO = RAIZ / "salidas" / "prueba-camara"
ALTURA = 0.75               # m, de la cinta a la cámara
TAMANOS = ((640, 192), (1024, 320))


def _universo(duracion: float, nombre: str = "linea-rompecabezas"):
    return dataclasses.replace(cargar(RAIZ / "universos" / f"{nombre}.json"), duracion=duracion)


def estados(nombre: str, duracion: float, desde: float) -> None:
    """Simula y guarda la escena en cada instante en que la cámara 3 saca una imagen."""
    u = _universo(duracion, nombre)
    qpos, mpos, mquat, cajas = [], [], [], []

    def mirar(t, m, d, activas, _soportes):
        if t >= desde and round(t / u.paso) % cada == 0:
            qpos.append(d.qpos.copy())
            mpos.append(d.mocap_pos.copy())
            mquat.append(d.mocap_quat.copy())
            cajas.append([(a.cuerpo.body, a.pieza.caja.id) for a in activas if a.estado == "linea"])

    cada = round(linea.disp_mod.cargar(u.disposicion).periodo_camara3 / u.paso)
    t0 = time.perf_counter()
    linea.correr_linea(u, observador=mirar)
    print(f"{nombre}: simular {duracion:.0f} s: {time.perf_counter() - t0:.0f} s de reloj, {len(qpos)} imágenes por sacar")
    largo = max(map(len, cajas))
    DESTINO.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(DESTINO / f"{nombre}.npz", qpos=qpos, mpos=mpos, mquat=mquat,
                        cajas=[c + [(-1, -1)] * (largo - len(c)) for c in cajas])


def _png(ruta: Path, img: np.ndarray) -> None:
    alto, ancho, _ = img.shape
    crudo = b"".join(b"\0" + fila.tobytes() for fila in img)
    partes = ((b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)), (b"IDAT", zlib.compress(crudo)), (b"IEND", b""))
    ruta.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(x)) + n + x + struct.pack(">I", zlib.crc32(n + x)) for n, x in partes))


def _modelo(nombre: str):
    """El de la línea, con una luz que hace sombra: la escena no trae ninguna."""
    armar = linea.disp_mod.armar

    def con_luz(spec, disp):
        spec.worldbody.add_light(pos=[2.2, -0.8, 2.6], dir=[0.1, 0.4, -1.0], diffuse=[0.6, 0.6, 0.6], castshadow=True)
        return armar(spec, disp)

    linea.disp_mod.armar = con_luz
    try:
        return linea.armar_modelo(_universo(1.0, nombre))
    finally:
        linea.disp_mod.armar = armar


def render(nombre: str) -> None:
    from OpenGL import GL

    mod = _modelo(nombre)
    m, disp = mod.m, mod.disposicion
    est = np.load(DESTINO / f"{nombre}.npz")
    qpos, mpos, mquat, cajas = (est[k] for k in ("qpos", "mpos", "mquat", "cajas"))
    x0, x1, y0, y1 = disp.camara3
    # sin suavizado de bordes: junto con las sombras, cambia algún píxel entre una pasada y otra
    m.vis.quality.offsamples = 0
    geoms = {c.body: c.geoms[0] for f in _universo(1.0, nombre).generador.grupo for c in mod.cuerpos[f]}
    d = mujoco.MjData(m)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = [(x0 + x1) / 2, (y0 + y1) / 2, mod.z_cinta]
    cam.distance, cam.azimuth, cam.elevation = ALTURA, 90.0, -90.0

    def poner(k: int) -> None:
        d.qpos[:], d.mocap_pos[:], d.mocap_quat[:] = qpos[k], mpos[k], mquat[k]
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        mujoco.mj_camlight(m, d)

    for ancho, alto in TAMANOS:
        m.vis.global_.offwidth, m.vis.global_.offheight = ancho, alto
        m.vis.global_.fovy = math.degrees(2 * math.atan((x1 - x0) * alto / ancho / 2 / ALTURA))
        foco = alto / 2 / math.tan(math.radians(m.vis.global_.fovy) / 2)
        with mujoco.Renderer(m, alto, ancho) as r:
            print(f"\n{ancho} x {alto}: {1000 * (x1 - x0) / ancho:.2f} mm por píxel sobre la cinta, "
                  f"placa {GL.glGetString(GL.GL_RENDERER).decode()}")
            huellas, tiempos = [], {"color": 0.0, "profundidad": 0.0}
            for vuelta in range(2):
                h = {"color": hashlib.sha256(), "profundidad": hashlib.sha256()}
                for k in range(len(qpos)):
                    poner(k)
                    for tipo in h:
                        (r.enable_depth_rendering if tipo == "profundidad" else r.disable_depth_rendering)()
                        t0 = time.perf_counter()
                        r.update_scene(d, cam)
                        img = r.render()
                        tiempos[tipo] += time.perf_counter() - t0
                        h[tipo].update(img.tobytes())
                        if tipo == "color" and vuelta == 0 and k % (len(qpos) // 4) == 0:
                            _png(DESTINO / f"{ancho}-{k:04d}.png", img)
                huellas.append({t: x.hexdigest()[:16] for t, x in h.items()})
            for tipo in tiempos:
                ms = 1000 * tiempos[tipo] / 2 / len(qpos)
                print(f"  {tipo}: {ms:.2f} ms por imagen, {ms * 15.6:.0f} s las 15.600 de 13 min; "
                      f"huella {huellas[0][tipo]}, {'igual' if huellas[0][tipo] == huellas[1][tipo] else 'DISTINTA'} en la segunda vuelta")
            _posicion(r, d, cam, poner, cajas, geoms, m, foco, ancho, alto, disp.camara3)


def _posicion(r, d, cam, poner, cajas, geoms, m, foco, ancho, alto, campo) -> None:
    """Error del centro medido con la profundidad de la cara de arriba, con la caja separada a la perfección."""
    r.disable_depth_rendering()
    x0, x1, y0, y1 = campo
    errores, tapadas = [], 0
    for k in range(0, len(cajas), 5):
        poner(k)
        r.enable_segmentation_rendering()
        r.update_scene(d, cam)
        seg = r.render()
        r.disable_segmentation_rendering()
        r.enable_depth_rendering()
        r.update_scene(d, cam)
        prof = r.render()
        r.disable_depth_rendering()
        for b, _ in cajas[k]:
            if b not in geoms:
                continue
            p, medias = d.xpos[b], m.geom_size[geoms[b]]
            radio = math.hypot(medias[0], medias[1])
            if not (x0 + radio < p[0] < x1 - radio and y0 < p[1] < y1) or abs(p[2] - cam.lookat[2]) > 0.05:
                continue
            fila, col = np.nonzero((seg[..., 0] == geoms[b]) & (seg[..., 1] == mujoco.mjtObj.mjOBJ_GEOM))
            z = prof[fila, col]
            arriba = z < (z.min() + 0.002 if len(z) else 0)
            esperados = 4 * medias[0] * medias[1] * (foco / z[arriba].mean()) ** 2 if arriba.any() else 1
            if arriba.sum() < 0.95 * esperados:
                tapadas += 1
                continue
            z = z[arriba]
            x = cam.lookat[0] + ((col[arriba] + 0.5 - ancho / 2) * z / foco).mean()
            y = cam.lookat[1] - ((fila[arriba] + 0.5 - alto / 2) * z / foco).mean()
            errores.append(1000 * math.hypot(x - p[0], y - p[1]))
    e = np.array(errores)
    if len(e):
        print(f"  posición con separación perfecta: {len(e)} medidas, error medio {e.mean():.2f} mm, p99 {np.percentile(e, 99):.2f}, "
              f"máximo {e.max():.2f}; {tapadas} tapadas en parte ({100 * tapadas / (tapadas + len(e)):.0f} %)")


# desde dónde mirar la zona: (distancia en m, azimut, elevación en grados)
VISTAS = {"desde arriba": (0.75, 90.0, -90.0), "a 60° del costado": (0.75, 90.0, -60.0), "a 45° del costado": (0.75, 90.0, -45.0)}
ASIENTO = 0.2               # s quieta antes de medirla, como el PLC (ASIENTO_COLA)


def tapadas(nombre: str) -> None:
    """Cuánto tapa el delta las cajas quietas de la zona, y cuánto tarda en verse bien cada una."""
    mod = _modelo(nombre)
    m, disp = mod.m, mod.disposicion
    est = np.load(DESTINO / f"{nombre}.npz")
    qpos, mpos, mquat, cajas = (est[k] for k in ("qpos", "mpos", "mquat", "cajas"))
    x0, x1, y0, y1 = disp.camara3
    geoms = {c.body: c.geoms[0] for f in _universo(1.0, nombre).generador.grupo for c in mod.cuerpos[f]}
    # el delta va en un grupo aparte para poder sacarlo de la imagen
    for g in range(m.ngeom):
        if mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, m.geom_bodyid[g]).startswith("delta_"):
            m.geom_group[g] = 5
    con, sin = mujoco.MjvOption(), mujoco.MjvOption()
    con.geomgroup[:] = 1
    sin.geomgroup[:] = [1, 1, 1, 1, 1, 0]
    m.vis.quality.offsamples = 0          # el suavizado mezcla los números de los objetos
    m.vis.global_.offwidth, m.vis.global_.offheight = 480, 360
    m.vis.global_.fovy = 2 * math.degrees(math.atan((x1 - x0) * 360 / 480 / 2 / 0.7))
    d = mujoco.MjData(m)
    paso = disp.periodo_camara3
    visto: dict[str, dict] = {v: {} for v in VISTAS}      # vista -> (caja, detención) -> [(t desde que paró, parte visible)]
    previa: dict[int, tuple[np.ndarray, int]] = {}
    en_zona, pasaron, pararon = [], set(), set()
    with mujoco.Renderer(m, 360, 480) as r:
        r.enable_segmentation_rendering()
        for k in range(len(qpos)):
            d.qpos[:], d.mocap_pos[:], d.mocap_quat[:] = qpos[k], mpos[k], mquat[k]
            mujoco.mj_kinematics(m, d)
            mujoco.mj_comPos(m, d)
            quietas, ahora = [], {}
            for b, n in cajas[k]:
                if b not in geoms or not (x0 <= d.xpos[b][0] <= x1 and y0 <= d.xpos[b][1] <= y1) or abs(d.xpos[b][2] - mod.z_cinta) > 0.05:
                    continue
                p = d.xpos[b].copy()
                desde = previa[n][1] if n in previa and np.linalg.norm(p - previa[n][0]) < 2e-4 else k
                ahora[n] = (p, desde)
                if (k - desde) * paso >= ASIENTO:
                    quietas.append((b, n, desde))
            previa = ahora
            pasaron.update(ahora)
            pararon.update(n for _, n, _ in quietas)
            en_zona.append(len(ahora))
            if not quietas or k % 4:
                continue
            for v, (dist, az, el) in VISTAS.items():
                cam = mujoco.MjvCamera()
                cam.type = mujoco.mjtCamera.mjCAMERA_FREE
                cam.lookat[:] = [(x0 + x1) / 2, (y0 + y1) / 2, mod.z_cinta]
                cam.distance, cam.azimuth, cam.elevation = dist, az, el
                n_px = []
                for op in (con, sin):
                    r.update_scene(d, cam, op)
                    seg = r.render()
                    n_px.append(np.bincount(seg[..., 0][seg[..., 1] == mujoco.mjtObj.mjOBJ_GEOM], minlength=m.ngeom))
                for b, n, desde in quietas:
                    visto[v].setdefault((n, desde), []).append(((k - desde) * paso, n_px[0][geoms[b]] / max(n_px[1][geoms[b]], 1)))
    print(f"\n{nombre}: {len(qpos)} imágenes, {np.mean(en_zona):.1f} cajas en la zona en promedio, hasta {max(en_zona)}; "
          f"{len(pararon)} de {len(pasaron)} se detuvieron ahí")
    for v, casos in visto.items():
        partes = np.array([f for c in casos.values() for _, f in c])
        demora = [next((t - c[0][0] for t, f in c if f >= 0.98), None) for c in casos.values()]
        si = np.array([x for x in demora if x is not None])
        print(f"  {v}: enteras {100 * np.mean(partes >= 0.98):.0f} % de las veces, a la mitad o menos {100 * np.mean(partes <= 0.5):.0f} %; "
              f"{len(casos)} detenciones: {np.mean([x == 0 for x in demora if x is not None] + [False] * (len(casos) - len(si))) * 100:.0f} % se ven enteras enseguida, "
              f"demora p90 {np.percentile(si, 90):.2f} s, máx {si.max():.2f} s, nunca {len(casos) - len(si)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paso", choices=("estados", "render", "tapadas"))
    ap.add_argument("--universo", default="linea-rompecabezas")
    ap.add_argument("--duracion", type=float, default=110.0)
    ap.add_argument("--desde", type=float, default=50.0)
    a = ap.parse_args()
    estados(a.universo, a.duracion, a.desde) if a.paso == "estados" else {"render": render, "tapadas": tapadas}[a.paso](a.universo)
