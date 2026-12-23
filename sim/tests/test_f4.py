"""Tests de F4: cinemática del SCARA y del paletizador, límites por articulación, cilindros de las
ventosas, eslabones que chocan y carrera de las ventosas en el guion.

Las simulaciones son `linea-corto` recortada, con las dos recetas: 4 kits por caja, con una parada
de emergencia mientras bajan los cilindros, y 2 kits (una sola capa). Corren a la vez, en dos
procesos.
"""

from __future__ import annotations

import base64
import dataclasses
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor

import mujoco
import numpy as np
import pytest

from linea.cinematica.brazos import Paletizador, Recorrido, Scara
from linea.cinematica.delta import FueraDeAlcance
from linea.escena import disposicion as disp_mod
from linea.escena.final import piezas_scara, ventosas_scara
from linea.escena.linea import _lugares_kit, armar_modelo, correr_linea
from linea.escena.universo import RAIZ, cargar
from linea.guion.formato import CLAVE, CLAVE_DELTA, RES_EJE, RES_POS, VERSION_LINEA, Guion, armar_linea
from linea.plc import estaciones as est
from linea.plc.emergencia import RAMPA, Parada, TiempoMaquina
from linea.plc.encajonado import (A_CILINDRO, CARRERA, EJES_SCARA, LIMITES_SCARA, V_CILINDRO, Cilindro, Encajonador,
                                  Lugar)
from linea.plc.estaciones import FALLA, TRABAJANDO

sys.path.insert(0, str(RAIZ / "scripts"))
from criterio_f4 import CAIDA_MAX, GIRO_MAX, LUGAR_MAX, LUZ_MIN, V_MAX, Mirada, ejes_medidos, lugar_esperado  # noqa: E402

DATOS_WEB = RAIZ / "web" / "src" / "reproductor" / "datos" / "brazos.json"
DT = 0.001


@pytest.fixture(scope="module")
def u():
    return cargar(RAIZ / "universos" / "linea-corto.json")


@pytest.fixture(scope="module")
def disp(u):
    return disp_mod.cargar(u.disposicion)


# --- IK y FK ---------------------------------------------------------------------------------------

def _puntos(brazo, n: int = 400, semilla: int = 3) -> np.ndarray:
    """(r, φ, z, giro) al azar dentro de lo que alcanza cada brazo."""
    rng = np.random.default_rng(semilla)
    r0, r1 = (0.05, 0.499) if brazo.tipo == "scara" else (0.55, 1.5)
    z0, z1 = (0.6, 1.1) if brazo.tipo == "scara" else (0.2, 1.1)
    return np.stack([rng.uniform(r0, r1, n), rng.uniform(-2 * math.pi, 2 * math.pi, n), rng.uniform(z0, z1, n),
                     rng.uniform(-math.pi, math.pi, n)], axis=1)


def _al_mundo(brazo, p) -> np.ndarray:
    return np.array([brazo.base[0] + p[0] * math.cos(p[1]), brazo.base[1] + p[0] * math.sin(p[1]), p[2]])


@pytest.mark.parametrize("cual", ["scara", "paletizador"])
def test_ik_y_fk_ida_y_vuelta(disp, cual):
    b = getattr(disp, cual)
    puntos = _puntos(b)
    q = np.array([b.ik(*p) for p in puntos])
    esperado = np.array([_al_mundo(b, p) for p in puntos])
    assert np.abs(b.fk(q) - esperado).max() < 1e-12
    dg = (b.giro(q) - puntos[:, 3] + math.pi) % (2 * math.pi) - math.pi
    assert np.abs(dg).max() < 1e-12
    # la herramienta que se dibuja y la que se simula están en el TCP
    for qi, e in zip(q[:50], esperado):
        assert b.poses(qi)["herramienta"][0] == pytest.approx(e, abs=1e-12)


def test_el_codo_dobla_siempre_para_el_mismo_lado(disp):
    s = disp.scara
    q = np.array([s.ik(*p) for p in _puntos(s)])
    assert (np.sign(q[:, 1]) == s.codo).all()
    otro = dataclasses.replace(s, codo=-s.codo)
    q2 = np.array([otro.ik(*p) for p in _puntos(s)])
    assert np.abs(otro.fk(q2) - s.fk(q)).max() < 1e-12 and (np.sign(q2[:, 1]) == -s.codo).all()


def test_los_eslabones_se_tocan_en_el_codo(disp):
    s = disp.scara
    for p in _puntos(s, 50):
        poses = s.poses(s.ik(*p))
        R = np.empty(9)
        for desde, largo, hasta in (("brazo", s.l1, "antebrazo"), ("antebrazo", s.l2, "herramienta")):
            pos, quat = poses[desde]
            mujoco.mju_quat2Mat(R, quat)
            assert (pos + R.reshape(3, 3)[:, 0] * largo)[:2] == pytest.approx(poses[hasta][0][:2], abs=1e-12)


def test_fuera_de_alcance_avisa(disp):
    with pytest.raises(FueraDeAlcance):
        disp.scara.ik(disp.scara.l1 + disp.scara.l2 + 0.001, 0, 1, 0)
    with pytest.raises(FueraDeAlcance):
        disp.paletizador.ik(3.0, 0, 1, 0)


# --- datos para el test del reproductor ------------------------------------------------------------

def _guion_chico(con_ventosas: bool, scara: Scara, puntas) -> Guion:
    """Una caja que el SCARA lleva, con y sin la sección de ventosas (como los guiones de F3)."""
    q = np.array([scara.ik(0.4, 0.1 * k, 0.95 + 0.01 * k, 0.2 * k) for k in range(4)])
    ejes = np.zeros(4, dtype=CLAVE_DELTA)
    ejes["paso"], ejes["q"] = [0, 40, 80, 500], np.round(q / RES_EJE) * RES_EJE
    claves = np.zeros(2, dtype=CLAVE)
    claves["t"], claves["p"], claves["q"] = [0, 0.5], [[0.01, 0.02, -0.03], [0.01, 0.02, -0.05]], [[32767, 0, 0, 0]] * 2
    robot = {"nombre": "scara", "tipo": "scara", "paso_s": DT, "claves": 4, "estados": [],
             "medidas": {k: v for k, v in dataclasses.asdict(scara).items()}, "piezas": piezas_scara(scara, puntas)}
    if con_ventosas:
        robot["ventosas"] = {"velocidad_m_s": V_CILINDRO, "aceleracion_m_s2": A_CILINDRO,
                             "cilindros": [{"pieza": "ventosa_0", "pos": [0, 0, 0], "movimientos": [[0.1, 0, 0.02]]}]}
    enc = {"version": VERSION_LINEA, "resolucion": {"t_s": DT, "pos_m": RES_POS, "eje": RES_EJE}, "universo": "prueba",
           "duracion_s": 1, "robots": [robot],
           "piezas": [{"id": 0, "forma": "F1", "claves": 2, "aparece_s": 0, "desaparece_s": 0.5, "tramos": [[2, 0, 2]]}]}
    return Guion(enc, claves, claves_robots=[ejes])


def _cilindro_de_prueba() -> Cilindro:
    """Baja hasta apoyar, vuelve, baja entero, y se da vuelta a mitad de camino."""
    c = Cilindro()
    for t, que in ((0.5, CARRERA), (0.58, None), (1.0, 0.0), (1.5, CARRERA), (2.0, 0.0), (2.1, CARRERA)):
        c.frenar(t) if que is None else c.ir(t, que)
    return c


def datos_para_la_web(disp, u) -> dict:
    puntas = ventosas_scara(u, _lugares_kit(u, u.soportes["bandeja"]))
    casos = []
    for b in (disp.scara, disp.paletizador):
        medidas = {k: v for k, v in dataclasses.asdict(b).items()}
        for p in _puntos(b, 25, 8):
            q = b.ik(*p)
            casos.append({"tipo": b.tipo, "medidas": medidas, "q": [float(x) for x in q],
                          "poses": {n: [*map(float, pos), *map(float, quat)] for n, (pos, quat) in b.poses(q).items()}})
    c = _cilindro_de_prueba()
    s = disp.scara
    q = s.ik(0.4, 0.1, 0.96, 0.2)
    return {
        "casos": casos,
        "ventosas": {"velocidad_m_s": V_CILINDRO, "aceleracion_m_s2": A_CILINDRO,
                     "cilindros": [{"pieza": "ventosa_0", "pos": [0, 0, 0], "movimientos": c.movimientos}]},
        "carreras": [[k * 0.01, _carrera_en(c, k * 0.01)] for k in range(260)],
        "caja": {"t": 0.04, "pos": [*_al_mundo(s, (0.4, 0.1, 0.96, 0.2)).tolist()], "giro": 0.2, "q": [float(x) for x in q]},
        "guion_b64": base64.b64encode(_guion_chico(True, s, puntas).a_bytes()).decode(),
        "guion_f3_b64": base64.b64encode(_guion_chico(False, s, puntas).a_bytes()).decode(),
    }


def _carrera_en(c: Cilindro, t: float) -> float:
    """La posición en cualquier instante, con los movimientos ya terminados de grabar."""
    otro = Cilindro()
    otro.movimientos = [mv for mv in c.movimientos if mv[0] <= t]
    return otro.estado(t)[0]


def test_datos_de_la_web_al_dia(disp, u):
    """Si cambia la FK, el cilindro o el formato, este test falla y hay que regenerar el archivo:
    `python -c "import sys; sys.path[:0]=['sim','sim/tests']; import test_f4; test_f4.escribir_datos_web()"`"""
    guardado, ahora = json.loads(DATOS_WEB.read_text(encoding="utf-8")), datos_para_la_web(disp, u)
    for a, b in zip(guardado["casos"], ahora["casos"], strict=True):
        assert a["medidas"].keys() == b["medidas"].keys() and a["q"] == pytest.approx(b["q"], abs=1e-12)
        for n in b["poses"]:
            assert a["poses"][n] == pytest.approx(b["poses"][n], abs=1e-12)
    assert np.array(guardado["carreras"]) == pytest.approx(np.array(ahora["carreras"]), abs=1e-12)
    for n in ("guion_b64", "guion_f3_b64"):
        g, h = (Guion.de_bytes(base64.b64decode(x[n])) for x in (guardado, ahora))
        assert np.array_equal(g.claves, h.claves) and np.array_equal(g.claves_robots[0], h.claves_robots[0])
        assert g.encabezado["robots"][0].get("ventosas") == h.encabezado["robots"][0].get("ventosas")


def escribir_datos_web() -> None:
    u = cargar(RAIZ / "universos" / "linea-corto.json")
    DATOS_WEB.write_text(json.dumps(datos_para_la_web(disp_mod.cargar(u.disposicion), u)) + "\n", encoding="utf-8")


def test_un_guion_de_f3_se_sigue_leyendo(disp, u):
    puntas = ventosas_scara(u, _lugares_kit(u, u.soportes["bandeja"]))
    viejo = Guion.de_bytes(_guion_chico(False, disp.scara, puntas).a_bytes())
    assert "ventosas" not in viejo.encabezado["robots"][0] and len(viejo.claves_robots[0]) == 4


# --- límites por articulación ----------------------------------------------------------------------

def _picos(rec: Recorrido, reloj=lambda t: t, hasta: float | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Velocidad y aceleración mayores de cada eje, y la aceleración sumando la de frenar en el peor momento."""
    dt = 1e-3
    q = np.array([rec.brazo.ik(*rec.estado(reloj(x))[0]) for x in np.arange(rec.t0, hasta or rec.t1, dt)])
    v, a = np.abs(np.diff(q, axis=0)) / dt, np.abs(np.diff(q, 2, axis=0)) / dt ** 2
    return v.max(axis=0), a.max(axis=0), (a + v[1:] / RAMPA).max(axis=0)


def test_ningun_movimiento_pasa_los_limites_de_los_ejes(disp):
    s = disp.scara
    rng = np.random.default_rng(5)
    alargados = 0
    for _ in range(60):
        # radios casi en los extremos: ahí un punto de trabajo lento pide ejes rápidos
        a, b = (( float(rng.uniform(0.06, 0.495)), float(rng.uniform(-math.pi, 0)), float(rng.uniform(0.85, 1.0)),
                  float(rng.uniform(-math.pi, math.pi))) for _ in range(2))
        libre, rec = Recorrido(s, LIMITES_SCARA, a), Recorrido(s, LIMITES_SCARA, a, EJES_SCARA)
        T0, T = libre.ir(0, b), rec.ir(0, b)
        v, ac, con_freno = _picos(rec)
        assert (v <= np.array(EJES_SCARA.v) * 1.002).all() and (con_freno <= np.array(EJES_SCARA.a) * 1.01).all()
        assert (ac <= con_freno).all()
        assert T >= T0 - 1e-12
        if T > T0 * 1.001:
            alargados += 1
            v0, _, a0 = _picos(libre)                         # se alargó porque hacía falta
            assert (v0 > np.array(EJES_SCARA.v) * 0.998).any() or (a0 > np.array(EJES_SCARA.a) * 0.99).any()
    assert 5 < alargados < 60


def test_frenarlo_a_mitad_de_camino_tampoco_pasa_los_limites(disp):
    """El traslado más exigente del ciclo, con la parada cayendo en cualquier momento."""
    s = disp.scara
    rec = Recorrido(s, LIMITES_SCARA, (0.31, -math.pi / 2, 1.03, math.pi), EJES_SCARA)
    T = rec.ir(0, (0.4, -1.4 * math.pi, 1.03, 0.0))
    peor = 0.0
    for k in range(1, 20):
        t0 = k * T / 20
        reloj = TiempoMaquina((Parada(t0, t0 + 1, t0 + 1.5, t0 + 2),))
        v, a, _ = _picos(rec, reloj.de, t0 + 2.6 + T)
        assert (v <= np.array(EJES_SCARA.v) * 1.002).all() and (a <= np.array(EJES_SCARA.a) * 1.002).all()
        peor = max(peor, float((a / EJES_SCARA.a).max()))
    assert peor > 0.9                                        # el caso pide casi todo: si no, no prueba nada


def test_recorrido_de_los_ejes():
    q = np.zeros((3, 4))
    assert EJES_SCARA.fuera_de_recorrido(q) is None
    q[2, 0] = math.radians(269)
    assert EJES_SCARA.fuera_de_recorrido(q) is None
    q[2, 0] = math.radians(271)
    assert "eje 1" in EJES_SCARA.fuera_de_recorrido(q)
    q[2, 0], q[:, 1] = 0, math.radians(146)                  # el codo tiene los topes a los dos lados del cero
    assert "eje 2" in EJES_SCARA.fuera_de_recorrido(q)


# --- cilindros y apoyo -------------------------------------------------------------------------------

def test_cilindro_arranca_con_rampa_y_frena_donde_apoya():
    c = Cilindro()
    assert c.estado(1.0) == (0.0, 0.0) and c.quieto(1.0)
    c.ir(1.0, CARRERA)
    xs = [c.estado(1.0 + k * DT) for k in range(400)]
    assert max(v for _, v in xs) == pytest.approx(V_CILINDRO) and V_CILINDRO <= V_MAX
    assert all(0 <= b[0] - a[0] <= V_CILINDRO * DT + 1e-12 for a, b in zip(xs, xs[1:]))
    assert all(abs(b[1] - a[1]) <= A_CILINDRO * DT + 1e-12 for a, b in zip(xs[:100], xs[1:100]))
    assert xs[-1] == (CARRERA, 0.0) and c.quieto(1.4)
    c.ir(2.0, 0.0)
    c.frenar(2.08)
    x = c.estado(2.08)[0]
    assert 0 < x < CARRERA and c.estado(9.0) == (x, 0.0) and c.quieto(2.08)
    antes = len(c.movimientos)
    c.ir(3.0, x), c.frenar(3.0)
    assert len(c.movimientos) == antes                       # ir a donde está no es un movimiento


class _Libre:
    def ik(self, r, phi, z, giro):
        return r, phi, z, giro


def _encajonador() -> Encajonador:
    toma, destino = Lugar(0.45, 0.3, 0.95, 0.0), Lugar(0.45, 1.0, 0.95, 0.0)
    sc = Encajonador(_Libre(), toma, [destino] * 2, 1.2, 3)
    sc.e.kit = sc.e.caja = True
    sc.e.tomadas = 3
    return sc


def _girar(sc, desde: float, hasta: float, alturas, mirar=lambda t: None) -> None:
    """`alturas`: a qué carrera apoya la caja de cada ventosa."""
    for k in range(round(desde / DT), round(hasta / DT)):
        t = k * DT
        sc.e.apoyadas = [sc.bajar and c.estado(t)[0] >= h for c, h in zip(sc.cilindros, alturas)]
        sc.scan(t)
        mirar(t)


def test_suelta_solo_cuando_apoyaron_las_tres():
    sc = _encajonador()
    alturas, visto, cortes = (0.001, 0.011, 0.021), [False] * 3, []

    def mirar(t):
        for k, a in enumerate(sc.e.apoyadas):
            visto[k] = visto[k] or a
        if visto != [False] * 3 and sc.vacio is False and not cortes:
            cortes.append((t, list(visto), [c.estado(t)[0] for c in sc.cilindros]))
    _girar(sc, 0, 2.6, alturas, mirar)
    (_, apoyadas, carreras), = cortes
    assert apoyadas == [True] * 3
    for x, h in zip(carreras, alturas):                      # cada una frenó donde apoyó la suya
        assert h <= x <= h + 2 * V_CILINDRO * DT
    assert sc.sin_apoyo == 0


def test_sin_apoyo_falla_no_suelta_y_reintenta():
    sc = _encajonador()
    m = est.secuencia(sc, est.PASOS_SCARA)
    nunca = (0.001, 0.011, 1.0)
    _girar(sc, 0, 4.0, nunca)
    assert m(4)[0] == FALLA and "sin apoyar" in m(4)[1]
    assert sc.vacio and sc.kits == 0 and sc.sin_apoyo == 1
    sc.rearme = True
    _girar(sc, 4.0, 6.0, nunca)                              # la rearman sin arreglar nada
    assert m(6)[0] == FALLA and sc.vacio and sc.sin_apoyo == 2
    sc.rearme = True
    fases = []
    _girar(sc, 6.0, 6.6, (0.001, 0.011, 0.021), lambda t: fases.append(sc.cilindros[2].estado(t)[0]))
    assert min(fases) == 0.0 and not sc.vacio                # subió los cilindros antes de probar de nuevo
    _girar(sc, 6.6, 8.0, (0.001, 0.011, 0.021))
    assert sc.kits == 1 and all(c.estado(8.0)[0] == 0 for c in sc.cilindros)


def test_si_una_pierde_el_apoyo_sigue_bajando_y_no_suelta():
    sc = _encajonador()
    alturas = [0.001, 0.011, 0.021]
    t = 0.0
    while not (sc.estado == "apoyando" and sc.cilindros[0].quieto(t) and sc.cilindros[0].estado(t)[0] > 0.0005):
        _girar(sc, t, t + DT, alturas)
        t = round(t + DT, 6)
    alturas[0] = 0.005                                       # lo que tenía abajo la primera cedió 4 mm
    _girar(sc, t, t + 0.5, alturas)
    x = sc.cilindros[0].movimientos
    assert not sc.vacio and sc.sin_apoyo == 0
    assert max(b for _, _, b in x) == pytest.approx(0.005, abs=5e-4)


def test_apoyar_en_la_punta_misma_no_es_una_falla():
    sc = _encajonador()
    _girar(sc, 0, 4.0, (0.001, 0.011, CARRERA))
    assert sc.sin_apoyo == 0 and sc.kits == 1


def test_detenida_en_el_tiempo_los_cilindros_no_se_mueven():
    sc = _encajonador()
    alturas = (0.001, 0.011, 0.021)
    t = 0.0
    while not (sc.estado == "apoyando" and sc.cilindros[2].estado(t)[0] > 0.005):
        _girar(sc, t, t + DT, alturas)
        t += DT
    sc.scan(t)
    antes = [c.estado(t) for c in sc.cilindros]
    sc.e.apoyadas = [True] * 3                               # apoyan con la línea ya detenida
    for _ in range(3000):                                    # con la parada, el tiempo de máquina no avanza
        sc.scan(t)
    assert [c.estado(t) for c in sc.cilindros] == antes and sc.vacio and sc.estado == "apoyando"


# --- la línea, con las dos recetas -------------------------------------------------------------------

PARADA = Parada(19.2, 20.0, 20.5, 21.0)                      # la capa de arriba, con los cilindros bajando


class _Parados(Mirada):
    """Además guarda la carrera de cada cilindro mientras la línea está detenida."""

    def __init__(self, u):
        super().__init__(u)
        self.carreras: list[tuple[float, ...]] = []

    def __call__(self, t, m, d, activas, soportes=()):
        super().__call__(t, m, d, activas, soportes)
        if self.u.paradas and PARADA.t + RAMPA + 2 * DT < t < PARADA.marcha:
            self.carreras.append(tuple(float(d.qpos[m.jnt_qposadr[m.body_jntadr[b]]]) for b in self.ventosas))


def _correr(kits: int) -> dict:
    u = cargar(RAIZ / "universos" / "linea-corto.json")
    u = dataclasses.replace(u, encajonado=dataclasses.replace(u.encajonado, kits_por_caja=kits),
                            duracion=31.0 if kits == 4 else 21.0, paradas=(PARADA,) if kits == 4 else ())
    mira = _Parados(u)
    r = correr_linea(u, observador=mira)
    g = armar_linea(r)
    return {"kits": kits, "u": u, "cajas": list(mira.cajas.values()), "choques": mira.choques, "luz": mira.luz, "cede": mira.cede, "mide": mira.mide,
            "carreras": mira.carreras, "contadores": r.contadores, "cierres": r.final.cierres, "eventos": r.final.robots[0].eventos,
            "ejes": ejes_medidos(r.final.robots[0], u.paso), "encabezado": g.encabezado, "flancos": r.senales.flancos,
            "fallas": [x for e in r.estaciones for x in e.cambios if x[1] == FALLA],
            "encajonados": r.final.encajonados, "c3": [r.reloj.real(t) for t in r.inicios_indexado["c3"]]}


@pytest.fixture(scope="module")
def corridas():
    with ProcessPoolExecutor(1) as otro:
        dos = otro.submit(_correr, 2)
        return {4: _correr(4), 2: dos.result()}


@pytest.fixture(params=[4, 2], ids=["4 kits", "2 kits"])
def corrida(request, corridas):
    return corridas[request.param]


def test_cada_caja_de_envio_lleva_su_receta(corrida, disp):
    c = corrida
    assert len(c["cierres"]) >= 1 and c["contadores"]["final_cajas_incompletas"] == 0
    for a, b in zip([-1.0, *c["c3"]], c["c3"]):
        assert sum(a < t <= b for t, _ in c["encajonados"]) == c["kits"]
    u = c["u"]
    lugares = _lugares_kit(u, u.soportes["bandeja"])
    sueltas = sorted((x for x in c["cajas"] if x["suelta"]), key=lambda x: x["suelta"])
    con_pose = [(j, x) for j, x in enumerate(sueltas) if x["pose"] is not None]
    assert len(con_pose) >= 3 * c["kits"]
    for j, x in con_pose:
        p, giro, inclina, giro_envio = x["pose"]
        lugar, g = lugar_esperado(u, disp, lugares, (j // 3) % c["kits"], x["formato"], giro_envio)
        dg = (giro - g + math.pi / 2) % math.pi - math.pi / 2
        assert np.linalg.norm(p[:2] - lugar) < LUGAR_MAX and max(math.degrees(abs(dg)), math.degrees(inclina)) < GIRO_MAX


def test_ninguna_caja_cae(corrida):
    sueltas = [x for x in corrida["cajas"] if x["suelta"]]
    assert len(sueltas) >= 3 * corrida["kits"]
    assert max(x["cae"] for x in sueltas) < CAIDA_MAX and 0 < max(x["v"] for x in sueltas) <= V_MAX
    assert corrida["cede"] < 5e-4                            # la unión sigue firme mientras el cilindro se mueve


def test_el_scara_no_choca_y_respeta_sus_ejes(corrida):
    assert corrida["choques"] == {} and all(n > 1000 for n in corrida["mide"].values())
    assert all(LUZ_MIN <= x[0] < 0.5 for x in corrida["luz"].values())
    e = corrida["ejes"]
    assert (e["v"] <= np.array(EJES_SCARA.v) * 1.001).all() and (e["a"] <= np.array(EJES_SCARA.a) * 1.001).all()
    assert corrida["fallas"] == [] and corrida["contadores"]["final_sin_apoyo"] == 0


def test_parada_con_los_cilindros_bajando(corridas):
    c = corridas[4]
    assert len(c["carreras"]) > 1000
    primera = c["carreras"][0]
    assert 0.001 < max(primera) < 0.019                      # si la línea cambia de tiempos, elegir otro instante
    assert np.abs(np.array(c["carreras"]) - primera).max() < 1e-9
    assert not [t for t, tipo, _ in c["eventos"] if tipo == "suelta" and PARADA.t < t < PARADA.marcha]
    assert [t for t, tipo, _ in c["eventos"] if tipo == "suelta" and PARADA.marcha < t < PARADA.marcha + 1]


def test_el_guion_lleva_la_carrera_de_cada_ventosa(corridas):
    c = corridas[4]
    scara = c["encabezado"]["robots"][0]
    v = scara["ventosas"]
    assert [x["pieza"] for x in v["cilindros"]] == ["ventosa_0", "ventosa_1", "ventosa_2"]
    assert all(x["pieza"] in scara["piezas"] for x in v["cilindros"]) and "ventosas" not in c["encabezado"]["robots"][1]
    # la capa de arriba: la primera apoya enseguida y las otras bajan 10 y 20 mm más
    largos = [max(b - a for _, a, b in x["movimientos"]) for x in v["cilindros"]]
    assert largos == pytest.approx([0.001, 0.011, 0.021], abs=1e-3)
    for x in v["cilindros"]:
        assert all(m1[2] == m2[1] for m1, m2 in zip(x["movimientos"], x["movimientos"][1:]))


def test_un_eslabon_que_toca_una_caja_se_ve(u):
    """Que el criterio de los choques pueda dar mal: se baja el antebrazo sobre una caja."""
    mod = armar_modelo(u)
    m, d = mod.m, mujoco.MjData(mod.m)
    c = mod.cuerpos["F1"][0]
    for n in c.geoms:
        m.geom_contype[n] = m.geom_conaffinity[n] = disp_mod.PIEZA
    m.body_contype[c.body] = m.body_conaffinity[c.body] = disp_mod.PIEZA
    d.qpos[c.qpos:c.qpos + 3] = (0.0, -1.0, 1.0)
    i = m.body_mocapid[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "scara_antebrazo")]
    d.mocap_pos[i] = (-0.1, -1.0, 0.99)
    mujoco.mj_forward(m, d)
    mira = Mirada(u)
    mira(0.0, m, d, [])
    assert any("scara_antebrazo" in a + b and "F1_00" in (a, b) for a, b in mira.choques)
