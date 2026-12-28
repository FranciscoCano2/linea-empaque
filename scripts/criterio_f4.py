"""Criterio de cierre de F4 sobre la simulación: el SCARA y la caja de envío.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/criterio_f4.py universos/linea-suelto.json [--duracion 45]

Corre el universo mirando cada paso y compara con el guion de salidas/guiones/. `--duracion` sirve
para comprobaciones cortas. Los criterios de F3, la referencia de movimientos de F1 y F2, el
tiempo de precálculo y los fps van aparte.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "scripts"))

from criterio_f3 import ANOMALIAS  # noqa: E402
from linea.escena import disposicion  # noqa: E402
from linea.escena.final import APOYO_VERTICAL  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.optimizador.rompecabezas import Planificado  # noqa: E402
from linea.plc.encajonado import EJES_SCARA  # noqa: E402
from linea.plc.estaciones import BLOQUEADA, FALLA  # noqa: E402

CAIDA_MAX, V_MAX = 1e-3, 0.15        # m y m/s, al dejar una caja
LUGAR_MAX, GIRO_MAX = 3e-3, 1.0      # m y grados, dentro de la caja de envío
ASENTADA = 0.3                       # s después de soltarla en que se mira cómo la dejó el SCARA
LUZ_MIN = 0.010                      # m entre el SCARA y lo que no toca
C2_MAX = 1.5                         # mm, una bandeja o caja de envío respecto de su lugar en C2, C3 y C4
RITMO_MIN = 10.0                     # kits por minuto
RITMO_DE = "linea-suelto"            # la consigna de F4 lo pide ahí; los demás tienen otra entrada de cajas
EJES = ("θ1", "θ2", "h", "θ4")
NO_VA = "no corresponde"             # una fila que no aplica a esta corrida


class Mirada:
    """Lo que se mide en cada paso: cómo se apoya cada caja, qué toca el SCARA y a cuánto pasa de
    lo demás. Todo sale de los cuerpos y los contactos de la simulación, no de las señales del PLC."""

    # pasos entre mediciones de distancia, con el SCARA en marcha y quieto (en 2 ms, la punta de la
    # placa recorre 5 mm), y entre las de la pose de cada caja
    CADA_LUZ, CADA_LUZ_QUIETO, CADA_POSE = 2, 10, 50
    ROBOT = "scara"
    # de donde toma el kit y donde lo deja: ahí la carga llega a propósito
    DESTINOS = ("c2", "c3")

    def __init__(self, u):
        self.u = u
        self.k = 0
        self.scara = None                                # por cuerpo, si es del SCARA
        self.cajas: dict[int, dict] = {}                 # por id: lo que se midió de cada caja que llevó
        self.choques: dict[tuple[str, str], tuple[int, float]] = {}      # par de geoms -> (pasos, primer instante)
        self.tocadas: dict[tuple[str, str], set[int]] = {}      # por par, las cajas ya soltadas que tocó (-1: otra cosa)
        self.luz = {self.ROBOT: (math.inf, "", "", 0.0), "carga": (math.inf, "", "", 0.0)}      # m, entre qué geoms y cuándo
        self.mide = {self.ROBOT: 0, "carga": 0}          # cuántas veces se midió
        self.cede = 0.0                                  # m que se corre una caja respecto de su ventosa
        self._previa = None

    def _preparar(self, m, activas, soportes) -> None:
        nombre = lambda tipo, i: mujoco.mj_id2name(m, tipo, i) or ""
        cuerpo, geom = mujoco.mjtObj.mjOBJ_BODY, mujoco.mjtObj.mjOBJ_GEOM
        self.nombre = [nombre(geom, g) for g in range(m.ngeom)]
        cuerpos = [nombre(cuerpo, b) for b in range(m.nbody)]
        self.scara = np.array([n.startswith(f"{self.ROBOT}_") for n in cuerpos])
        self.ventosas = [b for b, n in enumerate(cuerpos) if n.startswith("scara_ventosa_")]
        # lo que no tiene que tocar: la estructura, los mecanismos y los otros robots. Quedan afuera las
        # piezas (los choques con ellas se cuentan aparte), el piso y su propia columna
        libres = {b for b in range(m.nbody) if m.body_jntnum[b] == 1 and m.jnt_type[m.body_jntadr[b]] == mujoco.mjtJoint.mjJNT_FREE
                  and not cuerpos[b].endswith(("_herramienta", "_plataforma"))}
        self.propios = np.array([g for g in range(m.ngeom) if self.scara[m.geom_bodyid[g]]])
        self.ajenos = np.array([g for g in range(m.ngeom) if not self.scara[m.geom_bodyid[g]] and m.geom_bodyid[g] not in libres
                                and m.geom_type[g] != mujoco.mjtGeom.mjGEOM_PLANE and not self.nombre[g].startswith(f"{self.ROBOT}_")])
        self.para_la_carga = np.array([g for g in self.ajenos if not self.nombre[g].startswith(self.DESTINOS)])

    def _luces(self, que: str, a, b, t, m, d) -> None:
        """La menor distancia entre los geoms `a` y los `b`. Primero se descartan los pares lejanos
        por sus esferas."""
        self.mide[que] += 1
        cerca = (np.linalg.norm(d.geom_xpos[a][:, None] - d.geom_xpos[b][None], axis=2)
                 - m.geom_rbound[a][:, None] - m.geom_rbound[b][None])
        tope = min(self.luz[que][0], 0.5)
        for i, j in np.argwhere(cerca < tope):
            x = mujoco.mj_geomDistance(m, d, int(a[i]), int(b[j]), tope, None)
            if x < tope:
                self.luz[que], tope = (x, self.nombre[a[i]], self.nombre[b[j]], t), x

    def _chocar(self, a: str, b: str, t: float, caja: int = -1) -> None:
        par = tuple(sorted((a, b)))
        self.tocadas.setdefault(par, set()).add(caja)
        n, desde = self.choques.get(par, (0, t))
        self.choques[par] = (n + 1, desde)

    def _apoyos(self, t, m, d, llevadas: dict[int, dict]) -> None:
        """Las cajas que lleva: a qué velocidad venía cada una cuando tocó algo por debajo después
        de ir por el aire, y si roza algo de costado."""
        c = d.contact
        cuerpos = m.geom_bodyid[c.geom] if d.ncon else np.zeros((0, 2), dtype=int)
        for b, caja in llevadas.items():
            suyos = np.nonzero((cuerpos == b).any(axis=1))[0]
            vertical = [i for i in suyos if abs(c.frame[i, 2]) > APOYO_VERTICAL and c.pos[i, 2] < d.xpos[b, 2]]
            for i in set(suyos) - set(vertical):
                self._chocar(self.nombre[c.geom[i, 0]], self.nombre[c.geom[i, 1]], t)
            if vertical and caja["aire"] and not caja["apoyada"]:
                caja["v"], caja["toques"] = max(caja["v"], caja["v_previa"]), caja["toques"] + 1
            caja["apoyada"] = bool(vertical)
            caja["aire"] = caja["aire"] or not vertical

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        if self.scara is None:
            self._preparar(m, activas, soportes)
        self.k += 1
        if d.ncon:
            propio = self.scara[m.geom_bodyid[d.contact.geom]].any(axis=1)
            sueltas = {a.cuerpo.body: a.pieza.caja.id for a in activas if a.estado == "suelta" and a.pieza.caja.id in self.cajas} if propio.any() else {}
            for i in np.nonzero(propio)[0]:
                caja = next((sueltas[b] for b in m.geom_bodyid[d.contact.geom[i]] if b in sueltas), -1)
                self._chocar(*(self.nombre[g] for g in d.contact.geom[i]), t, caja)
        llevadas = {}
        for a in activas:
            i, b = a.pieza.caja.id, a.cuerpo.body
            if a.estado == "scara":
                c = self.cajas.get(i)
                if c is None:
                    c = self.cajas[i] = {"formato": a.cuerpo.formato, "v": 0.0, "v_previa": 0.0, "cae": 0.0, "suelta": None,
                                         "dejada": None, "pose": None, "envio": None, "aire": False, "apoyada": True, "toques": 0}
                    v = min(self.ventosas, key=lambda v: float(np.linalg.norm(d.xpos[v][:2] - d.xpos[b][:2])))
                    c["ventosa"], c["rel"] = v, d.xpos[b] - d.xpos[v]
                rel = d.xpos[b] - d.xpos[c["ventosa"]]
                self.cede = max(self.cede, abs(float(rel[2] - c["rel"][2])),
                                abs(math.hypot(rel[0], rel[1]) - math.hypot(c["rel"][0], c["rel"][1])))
                c["z"] = float(d.xpos[b][2])
                llevadas[b] = c
            elif a.estado == "suelta" and i in self.cajas:
                c = self.cajas[i]
                c["suelta"] = c["suelta"] or t
                if t < c["suelta"] + 1.0:
                    c["cae"] = max(c["cae"], c["z"] - float(d.xpos[b][2]))
                    c["v"] = max(c["v"], abs(float(d.qvel[a.cuerpo.dof + 2])))
                if self.k % self.CADA_POSE == 0:
                    c["pose"], c["envio"] = self._en_su_caja(d, b, soportes)
                    if c["dejada"] is None and t >= c["suelta"] + ASENTADA:
                        c["dejada"] = c["pose"]
        if llevadas:
            self._apoyos(t, m, d, llevadas)
            for b, c in llevadas.items():
                c["v_previa"] = abs(float(d.qvel[m.body_dofadr[b] + 2]))
        if self.k % self.CADA_LUZ == 0:
            pose = d.xpos[self.ventosas].tobytes()
            if pose != self._previa or self.k % self.CADA_LUZ_QUIETO == 0:
                self._previa = pose
                self._luces("scara", self.propios, self.ajenos, t, m, d)
                if llevadas:
                    self._luces("carga", np.array([m.body_geomadr[b] for b in llevadas]), self.para_la_carga, t, m, d)

    def _en_su_caja(self, d, b, soportes):
        """Posición (m), giro e inclinación (rad) de la caja en el marco de la de envío que la lleva,
        y cuál es. Si no está adentro de ninguna, None."""
        for s in soportes:
            if s.pieza.forma != "caja_envio":
                continue
            R = d.xmat[s.cuerpo.body].reshape(3, 3)
            p = R.T @ (d.xpos[b] - d.xpos[s.cuerpo.body])
            if np.all(np.abs(p) < np.array(self.u.soportes["caja_envio"].medidas) / 2):
                Q = R.T @ d.xmat[b].reshape(3, 3)
                giro_envio = math.atan2(R[1, 0], R[0, 0])
                return (p, math.atan2(Q[1, 0], Q[0, 0]), math.acos(min(abs(float(Q[2, 2])), 1.0)), giro_envio), s.pieza.caja.id
        return None, None


def lugar_esperado(u, disp, lugar: tuple[float, float, float], n: int, giro_envio: float) -> tuple[np.ndarray, float]:
    """Dónde va una caja del kit `n` de la receta: (x, y) y giro en el marco de la caja de envío. `lugar`: lo mismo, en la bandeja."""
    l = u.acomodo.elegido.lugares[n]
    dir_c3 = disp.cintas["c3"].direccion
    lat = np.array([-dir_c3[1], dir_c3[0]])
    giro = disp.cintas["c2"].angulo - math.pi * l.girado - math.pi / 2 * l.cruzado
    p = lat * l.ancho + dir_c3 * l.largo
    p = p + lugar[0] * np.array([math.cos(giro), math.sin(giro)]) + lugar[1] * np.array([-math.sin(giro), math.cos(giro)])
    c, s = math.cos(giro_envio), math.sin(giro_envio)
    return np.array([c * p[0] + s * p[1], -s * p[0] + c * p[1]]), giro + lugar[2] - giro_envio


def ejes_medidos(rob, paso: float) -> dict[str, np.ndarray]:
    """Lo más rápido que fue cada eje, por diferencias entre pasos seguidos, y lo que recorrió."""
    dt = np.diff(rob.pasos) * paso
    seguidos = dt < 1.5 * paso
    v = np.diff(rob.q, axis=0) / dt[:, None]
    a = np.diff(v, axis=0)[seguidos[1:] & seguidos[:-1]] / paso
    return {"v": np.abs(v[seguidos]).max(axis=0), "a": np.abs(a).max(axis=0), "recorrido": np.ptp(rob.q, axis=0)}


def coma(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def filas_scara(u, disp, mira: Mirada, r) -> list[tuple]:
    """El criterio del SCARA y la caja de envío sobre una corrida: qué se pide, lo medido y si cumple."""
    f, lugares = coma, u.lugares_kit()
    cfg, cont, rob = u.encajonado, r.contadores, r.final.robots[0]

    # los kits, en el orden en que los dejó: el n.º dentro de la caja sale de la receta
    por_id = sorted(((i, c) for i, c in mira.cajas.items() if c["suelta"]), key=lambda x: x[1]["suelta"])
    por_kit = [c for _, c in por_id]
    if u.rompecabezas is not None:                                       # cada bandeja lleva las suyas, y las suelta todas juntas
        lugar = {c["id"]: c["lugar"] for k in r.kits for c in k["cajas"]}
        kit = {t: n for n, t in enumerate(sorted({c["suelta"] for c in por_kit}))}
        en_kit, ventosas = [kit[c["suelta"]] for c in por_kit], 1
        donde = [lugar.get(i, (math.inf, 0.0, 0.0)) for i, _ in por_id]
    else:
        ventosas = len(u.recetas[0])
        en_kit, donde = [j // ventosas for j in range(len(por_kit))], [(lugares[c["formato"]], 0.0, 0.0) for c in por_kit]
    # si las bandejas salen con huecos, las cajas de arriba caen en los de abajo: de esas se dice cuántas son y se mide el resto
    firmes, arriba = por_kit, ""
    if u.rompecabezas is not None and u.rompecabezas.regla != Planificado.nombre:
        planas = cfg.kits_por_caja // u.acomodo.elegido.capas
        for c, n in zip(por_kit, en_kit):
            c["arriba"] = n % cfg.kits_por_caja >= planas
        firmes = [c for c in por_kit if not c["arriba"]]
        arriba = f"; sin contar {len(por_kit) - len(firmes)} apoyadas sobre bandejas con huecos"
    # las del último instante todavía no se midieron: la pose se mira cada CADA_POSE pasos
    medibles = [c for c in por_kit if c["suelta"] < u.duracion - 2 * mira.CADA_POSE * u.paso]
    lejos, torcida, medidas, corridas = 0.0, 0.0, 0, 0.0
    for j, c in enumerate(medibles):
        if c["pose"] is None or c.get("arriba"):
            continue
        # con huecos, una que cae después puede empujar a esta: su lugar se mide como la dejó el SCARA, y lo que se corre se dice aparte
        p, giro, inclina, giro_envio = c["dejada"] or c["pose"] if arriba else c["pose"]
        corridas = max(corridas, float(np.linalg.norm(c["pose"][0][:2] - p[:2])))
        q, g = lugar_esperado(u, disp, donde[j], en_kit[j] % cfg.kits_por_caja, giro_envio)
        dg = (giro - g + math.pi / 2) % math.pi - math.pi / 2        # girada media vuelta es la misma caja
        lejos = max(lejos, float(np.linalg.norm(p[:2] - q)))
        torcida = max(torcida, math.degrees(abs(dg)), math.degrees(inclina))
        medidas += 1
    cae = max((c["cae"] for c in firmes), default=math.nan)
    v = max((c["v"] for c in firmes), default=math.nan)

    # C3: en cada avance, la caja que se va tiene todas las cajas de la receta adentro, y las que se
    # dejan después van a otra, que estaba vacía
    inicios = [r.reloj.real(t) for t in r.inicios_indexado.get("c3", [])]
    a_medias, vistas = [], set()
    for a, b in zip([-1.0, *inicios], inicios):
        dejadas = [c["envio"] for c in medibles if a < c["suelta"] <= b]
        kits = {k for c, k in zip(por_kit, en_kit) if a < c["suelta"] <= b}
        if len(kits) != cfg.kits_por_caja or u.rompecabezas is None and len(dejadas) != cfg.kits_por_caja * ventosas or len(set(dejadas)) != 1 or dejadas[0] is None or dejadas[0] in vistas:
            a_medias.append(b)
        vistas |= set(dejadas)

    # el vacío se corta con las tres cajas apoyadas de verdad, y con las tres señales puestas
    fl = r.senales.flancos
    activa = lambda n, t: sum(x <= t + 1e-9 for x in fl[n]) % 2 == 1
    cortes = fl["scara_vacio"][1::2]
    sin_apoyo = [c["suelta"] for c in firmes if not c["apoyada"] or not c["toques"]]
    sin_apoyo += [t for t in cortes if not all(activa(f"scara_apoyo_{k + 1}", t) for k in range(ventosas))]

    e = ejes_medidos(rob, u.paso)
    lim = EJES_SCARA
    pasa = [n for k, n in enumerate(EJES) if e["v"][k] > lim.v[k] * 1.001 or e["a"][k] > lim.a[k] * 1.001]
    recorrido = lim.fuera_de_recorrido(rob.q)
    en_grados = lambda x: [f(x[k] if k == 2 else math.degrees(x[k]), 2 if k == 2 else 0) for k in range(4)]
    luces = {q: f"{f(x[0] * 1000, 1)} mm ({x[1]} y {x[2]}, {f(x[3])} s)" for q, x in mira.luz.items()}

    fallas = [(x.nombre, t, m) for x in r.estaciones for t, est, m in x.cambios if est == FALLA]
    anom = {k: cont[k] for k in (*ANOMALIAS, "final_sin_apoyo") if cont.get(k)}
    # una caja soltada sobre un hueco se vuelca, y el borde que levanta puede rozar la placa que sube: se cuenta aparte
    en_hueco = {i for i, c in mira.cajas.items() if c.get("arriba")}
    roces = {p for p in mira.choques if mira.tocadas[p] <= en_hueco}
    choques = {p: x for p, x in mira.choques.items() if p not in roces}
    rozan = len({i for p in roces for i in mira.tocadas[p]})
    return [
        ("Las cajas cerradas llevan los kits de la receta", f"{len(r.final.cierres)} cerradas, {cont['final_cajas_incompletas']} incompletas",
         cont["final_cajas_incompletas"] == 0 if r.final.cierres else None),
        ("C3 saca cada caja llena y trae una vacía", f"{len(inicios)} avances, {len(a_medias)} mal", not a_medias if inicios else None),
        ("El vacío se corta con las cajas apoyadas", f"{len(cortes)} veces, {len(sin_apoyo)} sin apoyar", bool(cortes) and not sin_apoyo),
        ("Ninguna caja cae más de 1 mm", f"{f(cae * 1000)} mm en {len(firmes)} cajas{arriba}", cae < CAIDA_MAX),
        ("Ninguna apoya a más de 0,15 m/s", f"{f(v, 3)} m/s", v <= V_MAX),
        ("Cada caja en su lugar (< 3 mm, < 1°)", f"{f(lejos * 1000)} mm, {f(torcida)}° en {medidas} de {len(medibles)} cajas{arriba}{f', que después las corren hasta {f(corridas * 1000)} mm' if arriba else ''}",
         lejos < LUGAR_MAX and torcida < GIRO_MAX and medidas == sum(not c.get("arriba") for c in medibles) if medibles else None),
        ("Ningún eje pasa sus límites", f"velocidad {' / '.join(en_grados(e['v']))}; aceleración {' / '.join(f(x, 1) for x in e['a'])}; "
         f"recorrido {' / '.join(en_grados(e['recorrido']))}", not pasa and recorrido is None),
        ("El SCARA no choca con nada", ", ".join(f"{a}–{b}: {n} pasos desde {f(t, 3)} s" for (a, b), (n, t) in choques.items()) or "0 contactos"
         + (f"; {rozan} {'caja rozó' if rozan == 1 else 'cajas rozaron'} la placa al volcarse en un hueco" if roces else ""), not choques),
        ("El SCARA pasa a 10 mm o más de lo demás", luces["scara"],
         mira.luz["scara"][0] >= LUZ_MIN if mira.mide["scara"] else None),
        ("El kit que lleva, también", luces["carga"], mira.luz["carga"][0] >= LUZ_MIN if mira.mide["carga"] else None),
        ("Ninguna falla ni anomalía", f"{fallas or 'sin fallas'}, {anom or 'sin anomalías'}", not fallas and not anom),
    ]


def filas_c4(u, r) -> list[tuple]:
    """Lo que tarda una caja de envío desde que C3 la suelta hasta que la toma el paletizador."""
    salidas = [r.reloj.real(t) for t in r.inicios_indexado["c3"]]
    tomas = {i: t for t, tipo, i in r.final.robots[1].eventos if tipo == "toma"}
    demoras = sorted(tomas[cerrada] - max(s for s in salidas if s < t) for t, _, cerrada in r.final.cierres if cerrada in tomas)
    c3 = next(e for e in r.estaciones if e.nombre == "c3").cambios
    frenada = sum(b - a for (a, estado, _), b in zip(c3, [*(c[0] for c in c3[1:]), u.duracion]) if estado == BLOQUEADA)
    medio, error = demoras[len(demoras) // 2] if demoras else math.nan, r.contadores["final_c4_error_mm"]
    return [
        ("Una caja llena llega al robot en menos de 10 s", f"{coma(medio, 1)} s la del medio, {coma(demoras[-1] if demoras else math.nan, 1)} s la que más; {len(demoras)} cajas",
         medio < 10 if demoras else None),
        ("Nada de C4 en adelante frena a C3", f"{coma(frenada, 1)} s frenada", frenada == 0 if demoras else None),
        ("Cada caja de envío para en su lugar en C4 (< 1,5 mm)", f"{coma(error)} mm", error < C2_MAX if demoras else None),
    ]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--duracion", type=float)
    args = ap.parse_args()
    u = cargar(args.universo)
    if args.duracion is not None:
        u = dataclasses.replace(u, duracion=args.duracion)
    disp = disposicion.cargar(u.disposicion)
    mira = Mirada(u)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=mira)
    reloj = time.perf_counter() - t0
    datos = armar_linea(r).a_bytes()
    sha = hashlib.sha256(datos).hexdigest()
    ref = RAIZ / "salidas" / "guiones" / f"{u.nombre}.guion"
    igual = NO_VA if args.duracion is not None else None if not ref.exists() else hashlib.sha256(ref.read_bytes()).hexdigest() == sha
    f, cont = coma, r.contadores

    fallas = [(x.nombre, t, m) for x in r.estaciones for t, est, m in x.cambios if est == FALLA]
    ritmo = len(r.kits) / (u.duracion / 60)
    mb = len(datos) / 1e6 / (u.duracion / 60)
    filas = [
        *filas_scara(u, disp, mira, r),
        (f"Al menos 10 kits por minuto, en `{RITMO_DE}`", f"{f(ritmo, 1)}", ritmo >= RITMO_MIN if u.nombre == RITMO_DE else NO_VA),
        ("Guion < 0,5 MB por minuto", f"{f(mb, 3)} MB", mb < 0.5),
        ("Guion idéntico al repetir", sha[:16], igual),
    ]
    print(f"{u.nombre}, {f(u.duracion, 0)} s, {reloj:.0f} s de reloj\n\n| Criterio | Medido | ¿Cumple? |\n| --- | --- | --- |")
    for a, b, ok in filas:
        print(f"| {a} | {b} | {ok if ok == NO_VA else '**sin medir**' if ok is None else 'sí' if ok else '**no**'} |")
    print(f"\nUna caja se corre hasta {f(mira.cede * 1000, 3)} mm respecto de su ventosa.")
    sal = RAIZ / "salidas" / "criterio" / f"{u.nombre}-f4{'-corta' if args.duracion is not None else ''}.json"
    sal.write_text(json.dumps({"criterio": filas, "fallas": fallas, "contadores": cont}, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return 0 if all(ok for _, _, ok in filas) else 1         # lo que no se midió no está cumplido


if __name__ == "__main__":
    sys.exit(main())
