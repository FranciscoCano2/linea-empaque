"""Genera imágenes de las cámaras con sus etiquetas, para entrenar la red.

Pone cajas al azar sobre las cintas de la línea, sin simular: cambia su tamaño, color, lugar y giro, y también la
luz, el color de la cinta, el ruido y el desenfoque. La red aprende a marcar la cara de arriba de cada caja. El
formato no es una clase: sale de las medidas. Así no puede adivinarlo por el color, que es distinto en cada imagen.

Escribe en `~/linea-datos/vision/<nombre>/` (ver `rutas.py`): `images` y `labels` (formato YOLO-OBB, partidas en train y val), `data.yaml` y
`verdad.jsonl`, con la pose real de cada caja para medir el error en mm. Cada imagen depende solo de la semilla, la
cámara y su número.

Uso (desde la raíz del repo; usa el entorno de la simulación, no hace falta el de entrenar):
    sim/.venv/Scripts/python vision/generar.py prueba --por-camara 20
"""

from __future__ import annotations

import argparse
import colorsys
import json
import math
import shutil
import sys
import time
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "vision"))

from linea.cinematica.delta import FueraDeAlcance  # noqa: E402
from linea.escena.camaras import Camara, Ojo, agregar_luces, camaras, esquinas, visible  # noqa: E402
from linea.escena.linea import armar_modelo  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from png import escribir_png  # noqa: E402
from rutas import DATOS  # noqa: E402

CLASES = ("caja",)
# una planta con las cajas acostadas y otra con las cajas de canto: cambia lo que rodea a las cámaras 1 y 2
UNIVERSOS = ("linea-rompecabezas", "linea-canto")
# de dónde salen los tamaños del catálogo
FORMATOS = ("linea-rompecabezas", "linea-torre", "linea-canto", "linea-pack")
VISIBLE_MINIMO = 0.5        # parte de la cara de arriba: por debajo, la caja no se etiqueta
RETARDO_CAMARA1 = 0.02      # m que avanza la caja desde que corta el haz hasta la foto
CADA_VAL = 10               # una de cada tantas imágenes es de validación
CARTONES = ([0.93, 0.93, 0.92], [0.78, 0.63, 0.45], [0.66, 0.52, 0.37], [0.85, 0.87, 0.90])


def _giro(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _alcance(medias: np.ndarray, giro: float) -> tuple[float, float]:
    """Cuánto ocupa la caja girada desde su centro, a lo largo y a lo ancho de la cinta."""
    c, s = abs(math.cos(giro)), abs(math.sin(giro))
    return medias[0] * c + medias[1] * s, medias[0] * s + medias[1] * c


def _entra_bien(c: Camara, centro: np.ndarray, giro: float, medias: np.ndarray) -> bool:
    """Falso si el borde de la imagen corta una caja muy girada: lo que queda no es un rectángulo y no hay etiqueta que le calce."""
    e = esquinas(c, centro, _giro(giro), medias)
    dentro = np.all((e >= 0) & (e <= c.pixeles), axis=1)
    return abs(math.sin(2 * giro)) < math.sin(math.radians(16)) or bool(dentro.all() or not dentro.any())


class Escena:
    """La línea de un universo, con sus cajas a disposición para ponerlas donde haga falta."""

    def __init__(self, nombre: str, tamanos: list[np.ndarray]) -> None:
        self.u = cargar(RAIZ / "universos" / f"{nombre}.json")
        self.mod = armar_modelo(self.u, agregar_luces)
        self.m, self.disp, self.tamanos = self.mod.m, self.mod.disposicion, tamanos
        self.d = mujoco.MjData(self.m)
        self.ojo = Ojo(self.m)
        self.camaras = camaras(self.disp)
        self.cuerpos = [c for f in self.u.generador.grupo for c in self.mod.cuerpos[f]]
        self.qpos0 = self.d.qpos.copy()
        self.luz0 = (self.m.light_pos.copy(), self.m.light_dir.copy(), self.m.light_diffuse.copy(), self.m.vis.headlight.diffuse.copy(),
                     self.m.vis.headlight.ambient.copy())
        nombre_de = lambda tipo, i: mujoco.mj_id2name(self.m, tipo, i) or ""  # noqa: E731
        self.cintas = [g for g in range(self.m.ngeom) if nombre_de(mujoco.mjtObj.mjOBJ_GEOM, g) in self.disp.cintas]
        self.color_cintas = self.m.geom_rgba[self.cintas].copy()
        self.compuerta = self.m.joint("compuerta")
        self.plataforma = self.m.jnt_qposadr[self.m.joint("delta_plataforma").id]
        self.piezas = {n[6:]: self.m.body_mocapid[b] for b in range(self.m.nbody)
                       if (n := nombre_de(mujoco.mjtObj.mjOBJ_BODY, b)).startswith("delta_") and self.m.body_mocapid[b] >= 0}

    # lo que cambia en cada imagen ------------------------------------------------------------------------------

    def _apariencia(self, rng: np.random.Generator) -> None:
        m = self.m
        pos, dir_, dif, h_dif, h_amb = self.luz0
        m.light_pos[:] = pos + rng.uniform(-0.8, 0.8, pos.shape) * [1, 1, 0.3]
        m.light_dir[:] = dir_ + rng.uniform(-0.35, 0.35, dir_.shape) * [1, 1, 0]
        m.light_diffuse[:] = dif * rng.uniform(0.3, 1.5, (len(dif), 1)) * rng.uniform(0.9, 1.1, (len(dif), 3))
        m.vis.headlight.diffuse[:] = h_dif * rng.uniform(0.4, 1.3)
        m.vis.headlight.ambient[:] = h_amb * rng.uniform(0.5, 2.5)
        m.geom_rgba[self.cintas] = self.color_cintas
        if rng.random() < 0.7:
            m.geom_rgba[self.cintas, :3] = np.clip(rng.uniform(0.03, 0.4) + rng.uniform(-0.05, 0.05, 3), 0, 1)

    def _color(self, rng: np.random.Generator) -> np.ndarray:
        if rng.random() < 0.35:
            return np.clip(np.array(CARTONES[rng.integers(len(CARTONES))]) * rng.uniform(0.8, 1.05), 0, 1)
        return np.array(colorsys.hsv_to_rgb(rng.random(), rng.uniform(0.0, 0.95), rng.uniform(0.15, 1.0)))

    def _tamano(self, rng: np.random.Generator) -> np.ndarray:
        """Medias medidas: casi siempre de un formato del catálogo; si no, uno cualquiera, para que no los memorice."""
        if rng.random() < 0.65:
            return self.tamanos[rng.integers(len(self.tamanos))]
        return np.array([rng.uniform(0.030, 0.100), rng.uniform(0.040, 0.150), rng.uniform(0.015, 0.085)]) / 2

    @staticmethod
    def _desvio(rng: np.random.Generator) -> float:
        azar = rng.random()
        if azar < 0.6:
            return math.radians(rng.normal(0.0, 2.0))
        return math.radians(rng.uniform(-15, 15) if azar < 0.9 else rng.uniform(-90, 90))

    def _fila(self, rng: np.random.Generator, c: Camara, ancho: float) -> list[tuple[np.ndarray, np.ndarray, float]]:
        """Cajas en fila sobre la cinta: (medias, centro, giro). A veces pegadas, a veces con aire entre una y otra."""
        x_izq, x_der = c.centro[0] - c.campo / 2, c.centro[0] + c.campo / 2
        cajas = []

        def lugar(medias, giro):
            libre = ancho / 2 - _alcance(medias, giro)[1]
            return None if libre < 0 else c.centro[1] + rng.uniform(-libre, libre)

        def primera():
            while True:
                medias, giro = self._tamano(rng), self._desvio(rng)
                if (y := lugar(medias, giro)) is not None:
                    break
            if c.nombre == "camara3":
                x = rng.uniform(x_izq, x_der)
            elif rng.random() < 0.8:
                # la foto se dispara cuando el frente de la caja corta el haz, debajo de la cámara. La cámara 1 espera que
                # avance un poco más: si no, la compuerta le tapa la cola
                x = c.centro[0] - _alcance(medias, giro)[0] + (RETARDO_CAMARA1 if c.nombre == "camara1" else 0.0) + rng.uniform(-0.01, 0.01)
            else:
                x = rng.uniform(x_izq + 0.03, x_der - 0.03)
            return medias, np.array([x, y]), giro

        if rng.random() < 0.04:
            return cajas                      # la cinta vacía
        cajas.append(primera())
        for sentido in (1, -1):
            medias, p, giro = cajas[0]
            while len(cajas) < 12:
                otra, azar = self._tamano(rng), rng.random()
                if c.nombre != "camara3" and azar > 0.75:
                    break
                if azar < 0.35:
                    # pegada: misma orientación, cara contra cara
                    g2, q = giro, p + (_giro(giro)[:2, :2] @ [sentido * (medias[0] + otra[0] + rng.uniform(0, 0.002)), rng.uniform(-0.02, 0.02)])
                    if abs(giro) > math.radians(20) or abs(q[1] - c.centro[1]) + _alcance(otra, g2)[1] > ancho / 2:
                        continue
                else:
                    g2 = self._desvio(rng)
                    if (y := lugar(otra, g2)) is None:
                        continue
                    q = np.array([p[0] + sentido * (_alcance(medias, giro)[0] + _alcance(otra, g2)[0] + rng.uniform(0.002, 0.06 if azar < 0.75 else 0.2)), y])
                medias, p, giro = otra, q, g2
                if not x_izq - 0.05 < p[0] < x_der + 0.05:
                    break
                cajas.append((medias, p, giro))
        return cajas

    def _delta(self, rng: np.random.Generator) -> np.ndarray:
        """Lleva el delta a una pose cualquiera de su zona y devuelve dónde quedó la ventosa."""
        dl = self.disp.delta
        while True:
            a, r = rng.uniform(0, 2 * math.pi), 0.43 * math.sqrt(rng.random())
            tcp = np.array([dl.base[0] + r * math.cos(a), dl.base[1] + r * math.sin(a), rng.uniform(dl.zona_z[0] + 0.02, dl.zona_z[1])])
            try:
                poses = dl.poses(dl.ik(tcp), rng.uniform(-math.pi, math.pi))
                break
            except FueraDeAlcance:
                continue
        for n, (pos, q) in poses.items():
            if n == "plataforma":
                self.d.qpos[self.plataforma:self.plataforma + 7] = [*pos, *q]
            else:
                self.d.mocap_pos[self.piezas[n]], self.d.mocap_quat[self.piezas[n]] = pos, q
        return tcp

    def imagen(self, camara: str, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, list[dict]]:
        """Color, profundidad y la verdad de cada caja que se ve."""
        m, d, c = self.m, self.d, self.camaras[camara]
        d.qpos[:] = self.qpos0
        self._apariencia(rng)
        tcp = self._delta(rng)
        # las guías dejan 180 mm en C1; en la espaciadora manda el ancho de la cinta
        ancho = 0.18 if camara != "camara1" else 0.19
        while True:
            fila = self._fila(rng, c, ancho)
            if all(_entra_bien(c, np.array([*p, self.mod.z_cinta + med[2]]), g, med) for med, p, g in fila):
                break
        puestas = []
        if camara == "camara3" and rng.random() < 0.3:
            medias, giro = self._tamano(rng), rng.uniform(-math.pi, math.pi)
            alzada = np.array([*tcp[:2], tcp[2] - medias[2]])                # la que lleva la ventosa
            if _entra_bien(c, alzada, giro, medias):
                puestas.append((medias, alzada, giro))
            fila = [f for f in fila if abs(f[1][0] - tcp[0]) > 0.12 or abs(f[1][1] - tcp[1]) > 0.17 or tcp[2] - 2 * medias[2] > self.mod.z_cinta + 2 * f[0][2]]
        # la compuerta: abierta si tiene una caja debajo; si no, en cualquier punto de su carrera
        cp = self.disp.compuerta
        debajo = any(abs(p[0] - cp.cara[0] - cp.espesor / 2) < _alcance(med, g)[0] + cp.espesor / 2 + 0.002 for med, p, g in fila)
        d.qpos[self.compuerta.qposadr[0]] = (1.0 if debajo else rng.choice([0.0, 1.0, rng.random()])) * cp.carrera
        puestas += [(med, np.array([*p, self.mod.z_cinta + med[2]]), g) for med, p, g in fila]
        for cu, (medias, p, giro) in zip(self.cuerpos, puestas):
            g = cu.geoms[0]
            m.geom_size[g], m.geom_rbound[g] = medias, np.linalg.norm(medias)
            m.geom_rgba[g, :3] = self._color(rng)
            d.qpos[cu.qpos:cu.qpos + 7] = [*p, math.cos(giro / 2), 0.0, 0.0, math.sin(giro / 2)]
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        mujoco.mj_camlight(m, d)
        color, prof = self.ojo.mirar(d, c)
        verdad = []
        for medias, p, giro in puestas:
            v = visible(c, prof, p, _giro(giro), medias)
            if v >= VISIBLE_MINIMO:
                verdad.append({"clase": 0, "centro": p, "giro": giro, "medias": medias, "visible": v,
                               "esquinas": esquinas(c, p, _giro(giro), medias)})
        return color, prof, verdad


def _filtro(img: np.ndarray, nucleo: np.ndarray, eje: int) -> np.ndarray:
    n = len(nucleo) // 2
    borde = [(0, 0)] * 3
    borde[eje] = (n, n)
    x = np.pad(img, borde, mode="edge")
    largo = img.shape[eje]
    return sum(k * np.take(x, range(i, i + largo), axis=eje) for i, k in enumerate(nucleo))


def sensor(img: np.ndarray, rng: np.random.Generator, mm_px: float) -> np.ndarray:
    """Lo que le agrega una cámara de verdad: movimiento, foco, exposición y ruido."""
    x = img.astype(np.float32)
    movido = 0.25 * rng.uniform(0.0, 0.004) / mm_px                     # píxeles que avanza la cinta a 0,25 m/s con hasta 4 ms
    if movido > 0.3:
        k = np.array([movido / 2, 1.0, movido / 2] if movido <= 2 else [(movido - 1) / 4, 1.0, 1.0, 1.0, (movido - 1) / 4], dtype=np.float32)
        x = _filtro(x, k / k.sum(), 1)
    s = rng.uniform(0.0, 1.1)
    if s > 0.3:
        k = np.exp(-0.5 * (np.arange(-2, 3) / s) ** 2).astype(np.float32)
        x = _filtro(_filtro(x, k / k.sum(), 0), k / k.sum(), 1)
    x = 255 * np.clip(x / 255 * np.float32(rng.uniform(0.7, 1.35)), 0, 1) ** np.float32(rng.uniform(0.75, 1.3))
    x += rng.standard_normal(x.shape, dtype=np.float32) * np.float32(rng.uniform(0.0, 7.0))
    return np.clip(np.rint(x), 0, 255).astype(np.uint8)


def _recortar(e: np.ndarray, pixeles: tuple[int, int]) -> np.ndarray:
    """La parte de un rectángulo que queda en la imagen, con cuatro esquinas: se corta siguiendo sus lados."""
    puntos = [np.asarray(p, dtype=float) for p in e]
    for eje, borde, signo in ((0, 0.0, 1), (0, pixeles[0], -1), (1, 0.0, 1), (1, pixeles[1], -1)):
        nuevos = []
        for a, b in zip(puntos, puntos[1:] + puntos[:1]):
            da, db = signo * (a[eje] - borde), signo * (b[eje] - borde)
            if da >= 0:
                nuevos.append(a)
            if da * db < 0:
                nuevos.append(a + (b - a) * da / (da - db))
        puntos = nuevos
    # si el borde le saca solo una punta quedan más de cuatro: alcanza con llevar esa esquina al borde
    return np.clip(np.array(puntos) if len(puntos) == 4 else e, 0, pixeles)


def etiqueta(v: dict, c: Camara) -> str:
    """`clase x1 y1 ... x4 y4`, de 0 a 1."""
    return " ".join([str(v["clase"]), *(f"{x:.6f}" for x in (_recortar(v["esquinas"], c.pixeles) / c.pixeles).ravel())])


def generar(destino: Path, por_camara: int, semilla: int, cuales: tuple[str, ...]) -> None:
    tamanos = [f.medias for n in FORMATOS for f in cargar(RAIZ / "universos" / f"{n}.json").formatos_entrada.values()]
    tamanos = [np.array(t) for t in dict.fromkeys(tamanos)]
    escenas = [Escena(n, tamanos) for n in UNIVERSOS]
    for parte in ("train", "val"):
        for que in ("images", "labels"):
            (destino / que / parte).mkdir(parents=True)
    total, t0 = 0, time.perf_counter()
    with (destino / "verdad.jsonl").open("w", encoding="utf-8", newline="\n") as verdades:
        for camara in cuales:
            for k in range(por_camara):
                rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([semilla, int(camara[-1]), k])))
                e = escenas[int(rng.integers(len(escenas)))]
                c = e.camaras[camara]
                color, _, verdad = e.imagen(camara, rng)
                parte, nombre = "val" if k % CADA_VAL == 0 else "train", f"{camara}-{k:05d}"
                escribir_png(destino / "images" / parte / f"{nombre}.png", sensor(color, rng, c.campo / c.pixeles[0]))
                (destino / "labels" / parte / f"{nombre}.txt").write_text("".join(etiqueta(v, c) + "\n" for v in verdad), encoding="utf-8", newline="\n")
                verdades.write(json.dumps({"imagen": nombre, "universo": e.u.nombre, "cajas": [
                    {"clase": CLASES[v["clase"]], "centro_m": [round(float(x), 6) for x in v["centro"]], "giro_rad": round(v["giro"], 6),
                     "medidas_m": [round(2 * float(x), 6) for x in v["medias"]], "visible": round(v["visible"], 3)} for v in verdad]}) + "\n")
                total += len(verdad)
    (destino / "data.yaml").write_text("path: .\ntrain: images/train\nval: images/val\nnames:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(CLASES)),
                                       encoding="utf-8", newline="\n")
    n = por_camara * len(cuales)
    s = time.perf_counter() - t0
    print(f"{n} imágenes con {total} cajas en {s:.0f} s ({1000 * s / n:.0f} ms cada una) -> {destino}")
    for e in escenas:
        e.ojo.cerrar()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("nombre", help="carpeta dentro de los datos de visión")
    ap.add_argument("--por-camara", type=int, default=1000)
    ap.add_argument("--semilla", type=int, default=20270101)
    ap.add_argument("--camaras", nargs="+", default=["camara1", "camara2", "camara3"])
    ap.add_argument("--rehacer", action="store_true", help="borra la carpeta si ya existe")
    a = ap.parse_args()
    destino = DATOS / a.nombre
    if destino.exists():
        if not a.rehacer:
            sys.exit(f"{destino} ya existe: pasá --rehacer para reemplazarla")
        shutil.rmtree(destino)
    generar(destino, a.por_camara, a.semilla, tuple(a.camaras))
