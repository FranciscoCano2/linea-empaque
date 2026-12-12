"""F0 · Comparación de dos formas de modelar una cinta transportadora en MuJoCo.

MuJoCo no tiene "velocidad de superficie": hay que fabricarla. Opciones:

A · arrastre: la cinta es un geom fijo sin fricción y a cada caja que la toca se le
    aplica una fuerza horizontal que imita la fricción de Coulomb contra una cinta que
    se mueve a v:  F = -c·(v_caja - v_cinta), recortada a mu·N.
B · cinta móvil: la cinta es un cuerpo con una junta prismática en x. Se le impone la
    velocidad v en cada paso y su posición se devuelve hacia atrás en un diente de sierra
    de amplitud chica (5 mm). La fricción de contacto de MuJoCo hace el resto. Como la
    fricción en MuJoCo depende de la velocidad relativa y no de un anclaje, el salto de
    posición no transmite impulso a las cajas.

(La opción "imponer la velocidad a las cajas" se descarta sin medir: atraviesa los topes
y no deja que la cinta patine debajo de una cola, que en F1 hace falta.)

Dos pruebas por opción:
  1. transporte: 5 cajas separadas viajan 1,5 m.
  2. cola: 10 cajas contra un tope fijo, la cinta sigue andando 6 s debajo.

Uso:  sim/.venv/Scripts/python sim/experimentos/f0_comparar_cinta.py

Resultado (mujoco 3.17.0, paso 2 ms, v = 0,25 m/s, 11/12/2026):
  transporte  A: error de velocidad 0,000 mm/s, desvío de z 0,0 µm
              B: error de velocidad 0,000 mm/s, desvío de z 0,0 µm
  cola        A: velocidad media en la cola 0,000 mm/s, solape máximo 0,27 mm
              B: velocidad media en la cola 9,3 mm/s, desvío de z 100 µm, solape 0,92 mm
  La cola de B sigue temblando con cono elíptico, noslip, paso de 1 ms, contactos más
  rígidos o amortiguados y otra fricción. Se elige A.
"""

from __future__ import annotations

import time

import mujoco
import numpy as np

V = 0.25            # m/s
LARGO = 2.0         # m
ALTO_CINTA = 0.8    # m, cara superior de la cinta
CAJA = (0.03, 0.05, 0.01)   # medias medidas (x, y, z): 60 × 100 × 20 mm, 60 mm en el sentido de avance
MASA = 0.025        # kg
MU = 0.6
AMPLITUD = 0.005    # m, diente de sierra de la opción B
PASO = 0.002        # s


def mjcf(opcion: str, n: int, tope: bool) -> str:
    hx, hy, hz = CAJA
    friccion_cinta = "0 0 0" if opcion == "A" else f"{MU} 0.005 0.0001"
    # en A la cinta manda sobre la caja (priority): si no, MuJoCo toma el condim y la
    # fricción más altos de los dos geoms y la caja frota contra una cinta quieta
    condim_cinta = '1" priority="1' if opcion == "A" else "3"
    if opcion == "B":
        # geom con el largo justo: el diente de sierra lo corre ±2,5 mm como mucho
        cinta = f"""
    <body name="cinta" pos="{LARGO/2} 0 {ALTO_CINTA - 0.01}">
      <joint name="cinta_x" type="slide" axis="1 0 0" damping="0"/>
      <geom name="cinta" type="box" size="{LARGO/2} 0.15 0.01" mass="50"
            friction="{friccion_cinta}" condim="{condim_cinta}"/>
    </body>"""
    else:
        cinta = f"""
    <geom name="cinta" type="box" pos="{LARGO/2} 0 {ALTO_CINTA - 0.01}" size="{LARGO/2} 0.15 0.01"
          friction="{friccion_cinta}" condim="{condim_cinta}"/>"""
    tope_xml = (
        f'<geom name="tope" type="box" pos="{LARGO - 0.2} 0 {ALTO_CINTA + 0.03}" size="0.005 0.15 0.03"/>'
        if tope else ""
    )
    cajas = []
    for i in range(n):
        x = 0.1 + i * 0.12 if not tope else 0.1 + i * 0.09
        cajas.append(f"""
    <body name="caja{i}" pos="{x} 0 {ALTO_CINTA + hz + 0.0005}">
      <freejoint/>
      <geom type="box" size="{hx} {hy} {hz}" mass="{MASA}" friction="{MU} 0.005 0.0001"/>
    </body>""")
    return f"""
<mujoco>
  <option timestep="{PASO}" integrator="implicitfast"/>
  <worldbody>
    <geom type="plane" size="5 5 0.1"/>
    {cinta}
    {tope_xml}
    {''.join(cajas)}
  </worldbody>
</mujoco>"""


class Cinta:
    def __init__(self, opcion: str, n: int, tope: bool):
        self.opcion = opcion
        self.m = mujoco.MjModel.from_xml_string(mjcf(opcion, n, tope))
        self.d = mujoco.MjData(self.m)
        self.cajas = [mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_BODY, f"caja{i}") for i in range(n)]
        self.geom_cinta = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_GEOM, "cinta")
        self.qadr = [self.m.jnt_dofadr[self.m.body_jntadr[b]] for b in self.cajas]
        for a in self.qadr:   # entran a la velocidad de la cinta, como si vinieran de otra cinta
            self.d.qvel[a] = V
        self._f = np.zeros(6)

    def paso(self):
        m, d = self.m, self.d
        if self.opcion == "B":
            j = m.jnt_qposadr[0]
            d.qvel[0] = V
            if d.qpos[j] > AMPLITUD / 2:
                d.qpos[j] -= AMPLITUD
        else:
            d.xfrc_applied[:] = 0
            for k in range(d.ncon):
                c = d.contact[k]
                if self.geom_cinta not in (c.geom1, c.geom2):
                    continue
                otro = c.geom2 if c.geom1 == self.geom_cinta else c.geom1
                b = m.geom_bodyid[otro]
                mujoco.mj_contactForce(m, d, k, self._f)
                n = abs(self._f[0])
                a = self.qadr[self.cajas.index(b)]
                vx, vy = d.qvel[a] - V, d.qvel[a + 1]
                fx, fy = -200.0 * MASA * vx, -200.0 * MASA * vy
                lim = MU * n
                mod = np.hypot(fx, fy)
                if mod > lim and mod > 0:
                    fx, fy = fx * lim / mod, fy * lim / mod
                d.xfrc_applied[b, 0] += fx
                d.xfrc_applied[b, 1] += fy
        mujoco.mj_step(m, d)


def medir(opcion: str, prueba: str) -> dict:
    tope = prueba == "cola"
    n = 5 if not tope else 10
    s = Cinta(opcion, n, tope)
    dur = 5.0 if not tope else 10.0
    desde = 1.0 if not tope else 6.0     # en la cola, medir con la cola ya formada
    pasos = int(dur / PASO)
    z, vx_err, vx_cola, yaw, solape, y = [], [], [], [], [], []
    t0 = time.perf_counter()
    for k in range(pasos):
        s.paso()
        t = (k + 1) * PASO
        if t < desde:
            continue
        for b, a in zip(s.cajas, s.qadr):
            pos = s.d.xpos[b]
            if pos[0] > LARGO - 0.1:     # llegando al final: puede volcar
                continue
            z.append(pos[2] - (ALTO_CINTA + CAJA[2]))
            y.append(pos[1])
            q = s.d.xquat[b]
            yaw.append(2 * np.arctan2(q[3], q[0]))
            if tope:
                vx_cola.append(abs(s.d.qvel[a]))
            else:
                vx_err.append(abs(s.d.qvel[a] - V))
        if tope:
            xs = sorted(s.d.xpos[b][0] for b in s.cajas)
            solape.append(max(0.0, max(2 * CAJA[0] - (b - a) for a, b in zip(xs, xs[1:]))))
    reloj = time.perf_counter() - t0
    z = np.array(z)
    r = {
        "opcion": opcion,
        "prueba": prueba,
        "z_media_mm": 1e3 * z.mean(),
        "z_desvio_um": 1e6 * z.std(),
        "yaw_max_grados": np.degrees(np.max(np.abs(yaw))),
        "deriva_y_mm": 1e3 * np.max(np.abs(y)),
        "reloj_por_s_sim_ms": 1e3 * reloj / dur,
    }
    if tope:
        r["v_cola_media_mm_s"] = 1e3 * np.mean(vx_cola)
        r["solape_max_mm"] = 1e3 * max(solape)
    else:
        r["error_v_medio_mm_s"] = 1e3 * np.mean(vx_err)
    return r


if __name__ == "__main__":
    print(f"mujoco {mujoco.__version__}, paso {PASO * 1e3:.0f} ms, v = {V} m/s")
    for prueba in ("transporte", "cola"):
        for opcion in ("A", "B"):
            r = medir(opcion, prueba)
            print(" | ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in r.items()))
