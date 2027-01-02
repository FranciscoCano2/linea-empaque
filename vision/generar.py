"""Genera imágenes de las cámaras con sus etiquetas, para entrenar la red.

Pone cajas al azar sobre las cintas de la línea, sin simular: cambia su tamaño, color, lugar y giro, y también la
luz, el color de la cinta, el ruido y el desenfoque. La red aprende a marcar la cara de arriba de cada caja y a decir
si está sana, abierta o aplastada; de los packs, el contorno y si están sanos, incompletos o con el film roto. El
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
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "vision"))

from linea.cinematica.delta import FueraDeAlcance  # noqa: E402
from linea.escena import danos, film  # noqa: E402
from linea.escena.camaras import RETARDO, Camara, Ojo, agregar_luces, camaras, esquinas, visible  # noqa: E402
from linea.escena.disposicion import cargar as cargar_disposicion  # noqa: E402
from linea.escena.linea import armar_modelo  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from png import escribir_png  # noqa: E402
from rutas import DATOS  # noqa: E402

CLASES = ("caja", "abierta", "aplastada", "pack", "incompleto", "film_roto")
PACK, INCOMPLETO, FILM_ROTO = 3, 4, 5
PACKS_SANOS = 0.7           # en las cámaras 2 y 3: a C1 llegan después de la revisión
FILMS = 48                  # pedazos de film para repartir: uno por pack sano, seis por pack roto
NUMERO = {"camara1": 1, "camara2": 2, "camara3": 3, "camara_pack": 4}       # para la semilla de cada imagen
PARTE_DANADAS = 0.2         # de cada daño: muchas más que en la línea, para que la red tenga de dónde aprender
ABIERTAS = 12               # cuerpos de caja abierta, a los que se les cambia la medida en cada imagen
DANO_VISIBLE = 0.4          # parte de la solapa o de la esquina hundida: por debajo, la etiqueta dice que está sana
APLASTADAS = 120            # mallas de caja aplastada: la medida y el golpe de cada una quedan fijos
# una planta con las cajas acostadas, otra con las cajas de canto y la de los packs: cambia lo que rodea a las cámaras. En la
# última, las cámaras 2 y 3 ven packs
CON_PACKS = "linea-pack"
UNIVERSOS = ("linea-rompecabezas", "linea-canto", CON_PACKS)
# de dónde salen los tamaños del catálogo
FORMATOS = ("linea-rompecabezas", "linea-torre", "linea-canto", "linea-pack")
VISIBLE_MINIMO = 0.5        # parte de la cara de arriba: por debajo, la caja no se etiqueta
TANDA = 50                  # imágenes que hace un proceso de una vez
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


def _se_ve(c: Camara, prof: np.ndarray, puntos: np.ndarray, tol: float = 0.004) -> float:
    """Qué parte de unos puntos del mundo está en la imagen y sin nada delante."""
    px, z = c.proyectar(puntos)
    k = np.floor(px).astype(int)
    dentro = np.all((k >= 0) & (k < c.pixeles), axis=1)
    k = np.where(dentro[:, None], k, 0)
    return float(np.mean(dentro & (np.abs(prof[k[:, 1], k[:, 0]] - z) < tol)))


def _grilla(a: np.ndarray, b: np.ndarray, c: np.ndarray, triangulo: bool) -> np.ndarray:
    """Puntos repartidos en el paralelogramo (o el triángulo) de esquina `a` y lados hacia `b` y `c`."""
    u, v = (x.ravel()[:, None] for x in np.meshgrid((np.arange(12) + 0.5) / 12, (np.arange(12) + 0.5) / 12))
    p = a + u * (b - a) + v * (c - a)
    return p[(u + v < 1).ravel()] if triangulo else p


class Escena:
    """La línea de un universo, con sus cajas a disposición para ponerlas donde haga falta."""

    def __init__(self, nombre: str, tamanos: list[np.ndarray]) -> None:
        self.u = cargar(RAIZ / "universos" / f"{nombre}.json")
        self.tamanos = tamanos
        self.de_pack = [np.array(f.medias) for f in self.u.formatos_entrada.values()] if self.u.pack is not None else []
        self.mod = armar_modelo(self.u, self._agregar)
        self.m, self.disp = self.mod.m, self.mod.disposicion
        self.d = mujoco.MjData(self.m)
        self.ojo = Ojo(self.m)
        self.camaras = camaras(self.disp)
        self.cuerpos = [c for f in self.u.generador.grupo for c in self.mod.cuerpos[f]]
        de = lambda clase, n: [self.m.body(f"{clase}_{i}") for i in range(n)]  # noqa: E731
        self.danadas = {c: [(int(self.m.jnt_qposadr[b.jntadr[0]]), range(b.geomadr[0], b.geomadr[0] + b.geomnum[0])) for b in de(c, n)]
                        for c, n in (("abierta", ABIERTAS), ("aplastada", APLASTADAS))}
        # lo que se corre dentro de su cuerpo en cada imagen: si al compilar coincidía con él, MuJoCo ignora el cambio
        for b in range(self.m.nbody):
            if (mujoco.mj_id2name(self.m, mujoco.mjtObj.mjOBJ_BODY, b) or "").startswith(("film_", "abierta_")):
                self.m.geom_sameframe[self.m.body_geomadr[b]:self.m.body_geomadr[b] + self.m.body_geomnum[b]] = mujoco.mjtSameFrame.mjSAMEFRAME_NONE
        self.films = [] if self.u.pack is None else [(b.geomadr[0], int(self.m.jnt_qposadr[b.jntadr[0]])) for b in de("film", FILMS)]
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

    def _agregar(self, spec: mujoco.MjSpec) -> None:
        """Las luces y, lejos de las cámaras, las cajas dañadas. Las mallas no se pueden estirar después: se sortean acá."""
        agregar_luces(spec)
        rng = np.random.Generator(np.random.PCG64(20270102))
        self.medias_aplastadas, self.hundidas = [], []
        kw = dict(contype=0, conaffinity=0)
        for i in range(ABIERTAS):
            b = spec.worldbody.add_body(name=f"abierta_{i}", pos=[-4.0, -4.0 - 0.3 * i, 0.3], gravcomp=1.0)
            b.add_freejoint()
            for p in danos.partes(self.tamanos[0], [0.8, 0.8, 0.8, 1.0]):
                b.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=p["medias"], pos=p["pos"], quat=p["quat"], rgba=p["color"], **kw)
        for i in range(APLASTADAS):
            medias = self._medidas(rng)
            v = danos.vertices(medias, int(rng.choice([-1, 1])), rng.uniform(0.25, 0.6), tuple(rng.uniform(-0.3, 0.5, 2)))
            spec.add_mesh(name=f"aplastada_{i}", uservert=v.ravel().tolist())
            b = spec.worldbody.add_body(name=f"aplastada_{i}", pos=[-4.5 - 0.3 * (i // 20), -4.0 - 0.3 * (i % 20), 0.3], gravcomp=1.0)
            b.add_freejoint()
            b.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH, meshname=f"aplastada_{i}", **kw)
            self.medias_aplastadas.append(medias)
            self.hundidas.append(_grilla(v[9], v[7], v[8], True))                 # la cara que baja hasta la esquina
        if self.u.pack is not None:
            # entero o, si está roto, un pedazo por caja
            spec.add_material(name="film", specular=0.8, shininess=0.7, rgba=film.COLOR)
            for i in range(FILMS):
                b = spec.worldbody.add_body(name=f"film_{i}", pos=[-4.0 - 0.3 * (i // 12), 4.0 + 0.3 * (i % 12), 0.3], gravcomp=1.0)
                b.add_freejoint()
                b.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.02, 0.02, 0.02], material="film", rgba=film.COLOR, **kw)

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

    def _caja(self, rng: np.random.Generator, packs: bool) -> tuple[np.ndarray, int, int]:
        """Una caja o, con `packs`, un pack: medias medidas, clase y, si es una aplastada, cuál de las mallas es."""
        if packs:
            clase = PACK if rng.random() < PACKS_SANOS else int(rng.choice([INCOMPLETO, FILM_ROTO]))
            return self._medidas_pack(rng) * [self.u.pack.fila, self.u.pack.filas, 1], clase, -1
        azar = rng.random()
        if azar < PARTE_DANADAS:
            k = int(rng.integers(APLASTADAS))
            return self.medias_aplastadas[k], 2, k
        return self._medidas(rng), int(azar < 2 * PARTE_DANADAS), -1

    def _hay_packs(self, c: Camara) -> bool:
        return self.u.pack is not None and c.nombre != "camara1"

    def _medidas(self, rng: np.random.Generator) -> np.ndarray:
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

    def _fila(self, rng: np.random.Generator, c: Camara, ancho: float) -> list[tuple[np.ndarray, np.ndarray, float, int, int]]:
        """Cajas en fila sobre la cinta: (medias, centro, giro, clase, malla). A veces pegadas, a veces con aire entre una y otra."""
        x_izq, x_der = c.centro[0] - c.campo / 2, c.centro[0] + c.campo / 2
        cajas = []
        packs = self._hay_packs(c)

        def lugar(medias, giro):
            libre = ancho / 2 - _alcance(medias, giro)[1]
            return None if libre < 0 else c.centro[1] + rng.uniform(-libre, libre)

        def primera():
            while True:
                (medias, *que), giro = self._caja(rng, packs), self._desvio(rng)
                if (y := lugar(medias, giro)) is not None:
                    break
            if c.nombre == "camara3":
                x = rng.uniform(x_izq, x_der)
            elif rng.random() < 0.8:
                # la foto se dispara cuando el frente de la caja corta el haz, debajo de la cámara. La cámara 1 espera que
                # avance un poco más: si no, la compuerta le tapa la cola
                x = c.centro[0] - _alcance(medias, giro)[0] + RETARDO.get(c.nombre, 0.0) + rng.uniform(-0.01, 0.01)
            else:
                x = rng.uniform(x_izq + 0.03, x_der - 0.03)
            return medias, np.array([x, y]), giro, *que

        if rng.random() < 0.04:
            return cajas                      # la cinta vacía
        cajas.append(primera())
        for sentido in (1, -1):
            medias, p, giro = cajas[0][:3]
            while len(cajas) < 12:
                (otra, *que), azar = self._caja(rng, packs), rng.random()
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
                cajas.append((medias, p, giro, *que))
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

    def _ver(self, c: Camara) -> tuple[np.ndarray, np.ndarray]:
        mujoco.mj_kinematics(self.m, self.d)
        mujoco.mj_comPos(self.m, self.d)
        mujoco.mj_camlight(self.m, self.d)
        return self.ojo.mirar(self.d, c)

    def _medidas_pack(self, rng: np.random.Generator) -> np.ndarray:
        """Medias de las cajas de un pack: casi siempre de un formato de la línea."""
        if rng.random() < 0.65:
            return self.de_pack[rng.integers(len(self.de_pack))]
        return np.array([rng.uniform(0.040, 0.056), rng.uniform(0.036, 0.050), rng.uniform(0.012, 0.060)]) / 2

    def _armar_pack(self, rng: np.random.Generator, clase: int, p: np.ndarray, giro: float, medias: np.ndarray, cuerpos, films) -> tuple[np.ndarray, np.ndarray, list]:
        """Pone las cajas y el film. Devuelve el centro y las medias de su contorno, y los lugares vacíos."""
        m, d, pk = self.m, self.d, self.u.pack
        caja, R = medias / [pk.fila, pk.filas, 1], _giro(giro)
        # con las cajas del color de la cinta, el hueco de la que falta no se vería
        color = self._color(rng)
        while np.abs(m.geom_rgba[self.cintas, :3] - color).mean(1).min() < 0.15:
            color = self._color(rng)
        faltan = list(rng.choice(pk.cajas, 1 if rng.random() < 0.85 else 2, replace=False)) if clase == INCOMPLETO else []
        sueltas = clase == FILM_ROTO and rng.random() < 0.5         # en la línea llegan alineadas; después de un golpe, no
        transparente = np.array([*np.clip(np.array(film.COLOR[:3]) * rng.uniform(0.85, 1.05), 0, 1), rng.uniform(0.2, 0.42)])
        puestas = []
        for n in range(pk.cajas):
            if n in faltan:
                continue
            q, med = film.caja_en_pack(caja, n, pk.fila, pk.filas)
            g = giro
            if sueltas:
                # nunca se meten una en otra: se separan desde el centro
                q, g = q * (1 + rng.uniform(0.0, 0.08)), giro + math.radians(rng.uniform(-2, 2))
            donde = p + R @ q
            cu = next(cuerpos)
            k = cu.geoms[0]
            m.geom_size[k], m.geom_rbound[k], m.geom_rgba[k, :3] = med, np.linalg.norm(med), color * rng.uniform(0.96, 1.04)
            d.qpos[cu.qpos:cu.qpos + 7] = [*donde, math.cos(g / 2), 0.0, 0.0, math.sin(g / 2)]
            puestas.append((donde, g))
            if clase == FILM_ROTO:
                self._poner_film(next(films), donde, g, *film.roto(caja, n, pk.fila, pk.filas, rng.uniform(0.3, 0.9)), transparente)
        if clase != FILM_ROTO:
            self._poner_film(next(films), p, giro, np.zeros(3), film.entero(caja, pk.fila, pk.filas), transparente)
        if sueltas:
            # el contorno de las cajas, en la dirección del pack
            e = np.array([R.T @ (o + _giro(g) @ (caja * s) - p) for o, g in puestas for s in ([1, 1, 1], [1, -1, 1], [-1, 1, 1], [-1, -1, 1])])
            a, b = e.min(0), e.max(0)
            p = p + R @ np.array([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0.0])
            medias = np.array([(b[0] - a[0]) / 2, (b[1] - a[1]) / 2, caja[2]])
        return p, medias, faltan

    def _pack(self, c: Camara, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, list[dict]]:
        """La cámara de packs: uno por vez, porque el túnel no entrega otro hasta que termina la revisión."""
        self.d.qpos[:] = self.qpos0
        self._apariencia(rng)
        if rng.random() < 0.04:
            return *self._ver(c), []                                # la cinta vacía
        clase = PACK + int(rng.integers(3))
        while True:
            medias = self._medidas_pack(rng) * [self.u.pack.fila, self.u.pack.filas, 1]
            giro = math.radians(rng.normal(0.0, 1.0) if rng.random() < 0.7 else rng.uniform(-12, 12))
            largo, ancho = _alcance(medias, giro)
            libre = 0.098 - ancho
            if libre < 0:
                continue
            x = RETARDO[c.nombre] - largo + rng.uniform(-0.01, 0.01) if rng.random() < 0.8 else rng.uniform(-0.06, 0.13)
            p = np.array([c.centro[0] + x, c.centro[1] + float(np.clip(rng.normal(0.0, 0.006), -libre, libre)), self.mod.z_cinta + medias[2]])
            if _entra_bien(c, p, giro, medias):
                break
        contorno, tamano, faltan = self._armar_pack(rng, clase, p, giro, medias, iter(self.cuerpos), iter(self.films))
        img, prof = self._ver(c)
        return img, prof, self._etiquetar(c, prof, [(clase, contorno, giro, tamano)], {}, {0: [(p, medias, n) for n in faltan]})

    def _etiquetar(self, c: Camara, prof: np.ndarray, puestas: list, golpes: dict, huecos: dict) -> list[dict]:
        """La verdad de lo que se ve. `puestas`: (clase, centro, giro, medias). Si el defecto no está a la vista, va como sano."""
        verdad = []
        for i, (clase, p, giro, medias) in enumerate(puestas):
            R = _giro(giro)
            v = visible(c, prof, p, R, medias)
            if i in golpes and _se_ve(c, prof, p + golpes[i] @ R.T) < DANO_VISIBLE:
                clase = 0
            if huecos.get(i) and max(self._hueco_a_la_vista(c, prof, o, R, med, n) for o, med, n in huecos[i]) < DANO_VISIBLE:
                clase = PACK
            if v >= VISIBLE_MINIMO:
                verdad.append({"clase": clase, "centro": p, "giro": giro, "medias": medias, "visible": v, "esquinas": esquinas(c, p, R, medias)})
        return verdad

    def _poner_film(self, cual: tuple[int, int], p: np.ndarray, giro: float, centro: np.ndarray, medias: np.ndarray, color: np.ndarray) -> None:
        g, q = cual
        self.m.geom_size[g], self.m.geom_rbound[g], self.m.geom_pos[g], self.m.geom_rgba[g] = medias, np.linalg.norm(medias), centro, color
        self.d.qpos[q:q + 7] = [*p, math.cos(giro / 2), 0.0, 0.0, math.sin(giro / 2)]

    def _hueco_a_la_vista(self, c: Camara, prof: np.ndarray, p: np.ndarray, R: np.ndarray, medias: np.ndarray, n: int) -> float:
        """Qué parte del lugar vacío está en la imagen y sin nada delante. Se ve el fondo, o el film que lo tapa."""
        caja = medias / [self.u.pack.fila, self.u.pack.filas, 1]
        o = film.caja_en_pack(caja, n, self.u.pack.fila, self.u.pack.filas)[0] + [0.0, 0.0, caja[2]]
        px, z = c.proyectar(p + _grilla(o - caja * [1, 1, 0], o + caja * [1, -1, 0], o + caja * [-1, 1, 0], False) @ R.T)
        k = np.floor(px).astype(int)
        dentro = np.all((k >= 0) & (k < c.pixeles), axis=1)
        k = np.where(dentro[:, None], k, 0)
        return float(np.mean(dentro & (prof[k[:, 1], k[:, 0]] > z - 0.004)))

    def imagen(self, camara: str, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, list[dict]]:
        """Color, profundidad y la verdad de cada caja, o pack, que se ve."""
        if camara == "camara_pack":
            return self._pack(self.camaras[camara], rng)
        m, d, c = self.m, self.d, self.camaras[camara]
        d.qpos[:] = self.qpos0
        self._apariencia(rng)
        tcp = self._delta(rng)
        # las guías dejan 180 mm en C1; en la espaciadora manda el ancho de la cinta
        ancho = 0.18 if camara != "camara1" else 0.19
        while True:
            fila = self._fila(rng, c, ancho)
            mallas = [f[4] for f in fila if f[4] >= 0]
            if all(_entra_bien(c, np.array([*p, self.mod.z_cinta + med[2]]), g, med) for med, p, g, *_ in fila) and len(set(mallas)) == len(mallas):
                break
        puestas = []
        if camara == "camara3" and rng.random() < 0.3:
            packs = self._hay_packs(c)
            medias, clase, _ = self._caja(rng, True) if packs else (self._medidas(rng), 0, -1)
            giro = rng.uniform(-math.pi, math.pi)
            alzada = np.array([*tcp[:2], tcp[2] - medias[2]])                # la que lleva la ventosa
            if _entra_bien(c, alzada, giro, medias):
                puestas.append((medias, alzada, giro, PACK if clase else 0, -1))              # a un pack roto no lo puede levantar
            fila = [f for f in fila if abs(f[1][0] - tcp[0]) > (0.15 if packs else 0.12) or abs(f[1][1] - tcp[1]) > 0.17 or tcp[2] - 2 * medias[2] > self.mod.z_cinta + 2 * f[0][2]]
        # la compuerta: abierta si tiene una caja debajo; si no, en cualquier punto de su carrera
        cp = self.disp.compuerta
        debajo = any(abs(p[0] - cp.cara[0] - cp.espesor / 2) < _alcance(med, g)[0] + cp.espesor / 2 + 0.002 for med, p, g, *_ in fila)
        d.qpos[self.compuerta.qposadr[0]] = (1.0 if debajo else rng.choice([0.0, 1.0, rng.random()])) * cp.carrera
        puestas += [(med, np.array([*p, self.mod.z_cinta + med[2]]), g, *que) for med, p, g, *que in fila]
        golpes, huecos = {}, {}                        # de cada dañada, puntos sobre el daño, en su marco; de cada pack, lo que falta
        sanas, abiertas, films = iter(self.cuerpos), iter(self.danadas["abierta"]), iter(self.films)
        for i, (medias, p, giro, clase, malla) in enumerate(puestas):
            if clase >= PACK:
                contorno, tamano, faltan = self._armar_pack(rng, clase, p, giro, medias, sanas, films)
                puestas[i], huecos[i] = (tamano, contorno, giro, clase, malla), [(p, medias, n) for n in faltan]
                continue
            color = self._color(rng)
            if clase == 0:
                cu = next(sanas)
                q, g = cu.qpos, cu.geoms[0]
                m.geom_size[g], m.geom_rbound[g] = medias, np.linalg.norm(medias)
                m.geom_rgba[g, :3] = color
            elif clase == 1:
                q, geoms = next(abiertas)
                for g, parte in zip(geoms, danos.partes(medias, [*color, 1.0], rng.uniform(0.012, 0.030), math.radians(rng.uniform(-35, 75)))):
                    m.geom_size[g], m.geom_rbound[g] = parte["medias"], np.linalg.norm(parte["medias"])
                    m.geom_pos[g], m.geom_quat[g], m.geom_rgba[g] = parte["pos"], parte["quat"], parte["color"]
                # la última parte es la solapa: su cara de arriba
                (sx, sy, sz), (w, x, _, _), o = parte["medias"], parte["quat"], np.array(parte["pos"])
                eje, normal = np.array([0.0, w * w - x * x, 2 * w * x]), np.array([0.0, -2 * w * x, w * w - x * x])
                o = o + normal * sz - eje * sy - [sx, 0.0, 0.0]
                golpes[i] = _grilla(o, o + [2 * sx, 0.0, 0.0], o + 2 * sy * eje, False)
            else:
                q, geoms = self.danadas["aplastada"][malla]
                m.geom_rgba[geoms[0], :3] = color
                golpes[i] = self.hundidas[malla]
            if clase:
                giro += math.pi * (rng.random() < 0.5)               # la punta dañada, para cualquiera de los dos lados
                puestas[i] = (medias, p, giro, clase, malla)
            d.qpos[q:q + 7] = [*p, math.cos(giro / 2), 0.0, 0.0, math.sin(giro / 2)]
        color, prof = self._ver(c)
        return color, prof, self._etiquetar(c, prof, [(clase, p, giro, medias) for medias, p, giro, clase, _ in puestas], golpes, huecos)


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


_escenas: list[Escena] = []          # las de este proceso: se arman una sola vez


def _tanda(destino: Path, camara: str, cuales: range, semilla: int) -> tuple[list[str], int]:
    """Escribe unas imágenes de una cámara. Devuelve sus renglones de `verdad.jsonl` y cuántas etiquetas tienen."""
    if not _escenas:
        tamanos = [f.medias for n in FORMATOS for f in cargar(RAIZ / "universos" / f"{n}.json").formatos_entrada.values()]
        tamanos = [np.array(t) for t in dict.fromkeys(tamanos)]
        _escenas.extend(Escena(n, tamanos) for n in UNIVERSOS)
    posibles = [e for e in _escenas if camara in e.camaras]
    renglones, total = [], 0
    for k in cuales:
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([semilla, NUMERO[camara], k])))
        e = posibles[int(rng.integers(len(posibles)))]
        c = e.camaras[camara]
        color, _, verdad = e.imagen(camara, rng)
        parte, nombre = "val" if k % CADA_VAL == 0 else "train", f"{camara}-{k:05d}"
        escribir_png(destino / "images" / parte / f"{nombre}.png", sensor(color, rng, c.campo / c.pixeles[0]))
        (destino / "labels" / parte / f"{nombre}.txt").write_text("".join(etiqueta(v, c) + "\n" for v in verdad), encoding="utf-8", newline="\n")
        renglones.append(json.dumps({"imagen": nombre, "universo": e.u.nombre, "cajas": [
            {"clase": CLASES[v["clase"]], "centro_m": [round(float(x), 6) for x in v["centro"]], "giro_rad": round(v["giro"], 6),
             "medidas_m": [round(2 * float(x), 6) for x in v["medias"]], "visible": round(v["visible"], 3)} for v in verdad]}))
        total += len(verdad)
    return renglones, total


def opticas(cuales: tuple[str, ...]) -> dict:
    """Lo que hace falta para pasar píxeles a mm: son iguales en todas las plantas."""
    de = camaras(cargar_disposicion(cargar(RAIZ / "universos" / f"{CON_PACKS}.json").disposicion))
    return {n: {"altura_m": de[n].altura, "foco_px": de[n].foco, "pixeles": de[n].pixeles} for n in cuales}


def generar(destino: Path, por_camara: int, semilla: int, cuales: tuple[str, ...], procesos: int) -> None:
    for parte in ("train", "val"):
        for que in ("images", "labels"):
            (destino / que / parte).mkdir(parents=True)
    t0 = time.perf_counter()
    tandas = [(camara, range(a, min(a + TANDA, por_camara))) for camara in cuales for a in range(0, por_camara, TANDA)]
    with ProcessPoolExecutor(min(procesos, len(tandas))) as ex:
        hechas = list(ex.map(_tanda, *zip(*[(destino, camara, r, semilla) for camara, r in tandas])))
    (destino / "verdad.jsonl").write_text("".join(x + "\n" for renglones, _ in hechas for x in renglones), encoding="utf-8", newline="\n")
    (destino / "data.yaml").write_text("path: .\ntrain: images/train\nval: images/val\nnames:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(CLASES)),
                                       encoding="utf-8", newline="\n")
    (destino / "camaras.json").write_text(json.dumps(opticas(cuales), indent=1), encoding="utf-8", newline="\n")
    n, s = por_camara * len(cuales), time.perf_counter() - t0
    print(f"{n} imágenes con {sum(t for _, t in hechas)} etiquetas en {s:.0f} s ({1000 * s / n:.0f} ms cada una) -> {destino}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("nombre", help="carpeta dentro de los datos de visión")
    ap.add_argument("--por-camara", type=int, default=1000)
    ap.add_argument("--semilla", type=int, default=20270101)
    ap.add_argument("--camaras", nargs="+", default=list(NUMERO), choices=list(NUMERO))
    ap.add_argument("--procesos", type=int, default=4, help="a la vez; cada uno reserva 1,6 GB de memoria y ocupa 0,2")
    ap.add_argument("--rehacer", action="store_true", help="borra la carpeta si ya existe")
    a = ap.parse_args()
    destino = DATOS / a.nombre
    if destino.exists():
        if not a.rehacer:
            sys.exit(f"{destino} ya existe: pasá --rehacer para reemplazarla")
        shutil.rmtree(destino)
    generar(destino, a.por_camara, a.semilla, tuple(a.camaras), a.procesos)
