"""F0 · Estabilidad de una pila de cajas F1 en la tolva según las opciones del solver.

Deja caer 12 cajas desde 0,4 m (como si salieran de la cinta a 0,25 m/s) y mide la
velocidad angular máxima con la pila ya quieta (de 3 a 6 s). Una pila estable da ~0.
"""
import sys
import numpy as np, mujoco

ESCENA = "../modelos/escena-f0.xml"

def correr(opt: dict, flags: dict, n=12, dur=6.0, semilla=1):
    spec = mujoco.MjSpec.from_file(ESCENA)
    pl = spec.body("caja"); g = pl.geoms[0]
    rng = np.random.default_rng(semilla)
    for i in range(n):
        b = spec.worldbody.add_body(name=f"c{i}", pos=[2.1 + rng.uniform(-0.05, 0.15), rng.uniform(-0.05, 0.05), 0.8 + 0.05*i])
        b.add_freejoint(); b.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=g.size, mass=g.mass, friction=g.friction)
    spec.delete(pl)
    m = spec.compile()
    for k, v in opt.items(): setattr(m.opt, k, v)
    for k, v in flags.items():
        if v: m.opt.enableflags |= v
    d = mujoco.MjData(m)
    for i in range(n):
        d.qvel[6*i] = 0.25
    wmax = 0.0; pasos = int(dur/m.opt.timestep)
    for k in range(pasos):
        mujoco.mj_step(m, d)
        if d.time > 3.0:
            w = np.abs(d.qvel.reshape(n, 6)[:, 3:]).max(); wmax = max(wmax, w)
    z = d.qpos.reshape(n, 7)[:, 2]
    return wmax, z.min(), z.max()

casos = {
  "base (implicitfast, 2 ms)": ({}, {}),
  "cono elíptico": ({"cone": mujoco.mjtCone.mjCONE_ELLIPTIC}, {}),
  "paso 1 ms": ({"timestep": 0.001}, {}),
  "integrador Euler": ({"integrator": mujoco.mjtIntegrator.mjINT_EULER}, {}),
  "RK4": ({"integrator": mujoco.mjtIntegrator.mjINT_RK4}, {}),
  "dormir (sleep)": ({}, {"sleep": mujoco.mjtEnableBit.mjENBL_SLEEP}),
  "noslip 3": ({"noslip_iterations": 3}, {}),
}
for nombre, (o, f) in casos.items():
    res = [correr(o, f, semilla=s) for s in (1, 2, 3)]
    print(f"{nombre:28s} w_max quieta [rad/s] = {[round(r[0], 3) for r in res]}  z min/max = {[(round(r[1],3), round(r[2],3)) for r in res]}")
