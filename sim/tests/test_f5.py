"""F5: optimizador de acomodo, paletizador con límites por eje y brazo entero, y volteador."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import mujoco
import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "scripts"))

from criterio_f4 import LUZ_MIN  # noqa: E402
from criterio_f5 import MiradaPalet  # noqa: E402
from linea.cinematica.brazos import Recorrido  # noqa: E402
from linea.escena import disposicion as dm  # noqa: E402
from linea.escena import final  # noqa: E402
from linea.escena.cinta import Cintas  # noqa: E402
from linea.escena.indexada import PerfilIndexado  # noqa: E402
from linea.escena.linea import Grupo, armar_modelo, correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.optimizador import acomodo as aco  # noqa: E402
from linea.plc import volteador as vol  # noqa: E402
from linea.plc.compuerta import perfil_tramos  # noqa: E402
from linea.plc.emergencia import RAMPA, Parada  # noqa: E402
from linea.plc.encajonado import EJES_PALETIZADOR, LIMITES_PALETIZADOR  # noqa: E402

MM = 1e-3
ACTUALES = {"F1": (0.060, 0.100, 0.020), "F2": (0.080, 0.120, 0.030), "F3": (0.100, 0.140, 0.040)}
FINOS = {"F1": (0.060, 0.100, 0.032), "F2": (0.080, 0.120, 0.032), "F3": (0.090, 0.140, 0.032)}
LUGARES = {"F1": 0.105, "F2": 0.0, "F3": -0.105}
SEPARADOS = {"F1": 0.120, "F2": 0.0, "F3": -0.120}           # dejan intercalar tres kits de 32 mm


@pytest.fixture(scope="module")
def u():
    return cargar(RAIZ / "universos/linea-suelto.json")


# --- optimizador ------------------------------------------------------------------------------


def test_orientar_conserva_la_caja():
    for o in aco.ORIENTACIONES:
        assert sorted(aco.orientar((1, 2, 3), o)) == [1, 2, 3]
    assert aco.orientar((90, 140, 32), "acostada") == (90, 140, 32)
    assert aco.orientar((90, 140, 32), "canto") == (32, 140, 90)
    assert aco.orientar((90, 140, 32), "parada") == (32, 90, 140)


@pytest.mark.parametrize("formatos, interior, kits, elige", [
    # resueltos a mano (docs/fase-5.md)
    (ACTUALES, (382, 312, 76), (4, 0, 0), "acostada"),       # la de hoy: de canto la F3 mide 100 y no entra
    (ACTUALES, (382, 312, 106), (6, 4, 0), "acostada"),      # con más alto, tampoco conviene
    (ACTUALES, (382, 312, 146), (8, 4, 4), "acostada"),      # parada entra: dos filas de 100 y dos intercalados
    (FINOS, (382, 312, 146), (8, 6, 9), "acostada"),         # parada mete más, pero el volteador no la hace
    (FINOS, (382, 312, 93), (4, 6, 0), "canto"),             # el universo de canto
    (FINOS, (382, 312, 64), (4, 0, 0), "acostada"),
])
def test_casos_resueltos_a_mano(formatos, interior, kits, elige):
    lugares = SEPARADOS if formatos is FINOS else LUGARES
    e = aco.elegir(formatos, dict.fromkeys(aco.ORIENTACIONES, lugares), tuple(v * MM for v in interior))
    assert tuple(c.kits for c in e.candidatos) == kits
    assert e.elegido.orientacion == elige
    assert e.descartada == ("parada" if kits[2] > max(kits[:2]) else None)


def test_si_empatan_gana_la_mas_baja():
    cubos = {"A": (0.04, 0.10, 0.05), "B": (0.04, 0.10, 0.05)}
    e = aco.elegir(cubos, dict.fromkeys(aco.ORIENTACIONES, {"A": 0.03, "B": -0.03}), (0.30, 0.10, 0.05))
    assert e.candidatos[0].kits == e.candidatos[1].kits > 0
    assert e.elegido.orientacion == "canto" and e.elegido.alto_max == pytest.approx(0.04)


def test_nada_entra():
    with pytest.raises(ValueError, match="ningún kit"):
        aco.elegir(ACTUALES, dict.fromkeys(aco.ORIENTACIONES, LUGARES), (0.382, 0.312, 0.030))


def _cajas(formatos, lugares, a: aco.Acomodo) -> list[np.ndarray]:
    """[mín, máx] de cada caja del acomodo lleno, desde el centro del fondo de la de envío."""
    cajas = []
    pisos = {}                                               # de cada capa, las cajas de abajo
    for l in a.lugares:
        for f, x in lugares.items():
            m = np.array(aco.orientar(formatos[f], a.orientacion))
            c = np.array([l.largo + (-x if l.girado else x), l.ancho])
            lo, hi = c - m[:2] / 2, c + m[:2] / 2
            debajo = [z for (p, q, z) in pisos.get(l.capa - 1, []) if (np.minimum(hi, q) - np.maximum(lo, p) > 1e-6).all()]
            z = max(debajo, default=0.0)
            pisos.setdefault(l.capa, []).append((lo, hi, z + m[2]))
            cajas.append(np.array([[*lo, z], [*hi, z + m[2]]]))
    return cajas


@pytest.mark.parametrize("formatos, alto", [(ACTUALES, 76), (ACTUALES, 106), (ACTUALES, 146), (FINOS, 93), (FINOS, 160), (FINOS, 200)])
def test_el_acomodo_entra_y_no_se_pisa(formatos, alto):
    """Se apilan las cajas de verdad, una por una: ninguna se mete en otra ni sale de la de envío."""
    interior = np.array([382, 312, alto]) * MM
    lugares = SEPARADOS if formatos is FINOS else LUGARES
    for o in aco.VOLTEABLES:
        a = aco.acomodar(formatos, lugares, lugares["F1"], tuple(interior), o)
        cajas = _cajas(formatos, lugares, a)
        assert len(cajas) == 3 * a.kits
        for c in cajas:
            assert (c[0, :2] >= -interior[:2] / 2 - 1e-9).all() and (c[1, :2] <= interior[:2] / 2 + 1e-9).all()
            assert c[1, 2] <= interior[2] + 1e-9
        for i, c in enumerate(cajas):
            for b in cajas[:i]:
                assert (np.minimum(c[1], b[1]) - np.maximum(c[0], b[0])).min() <= 1e-9


def test_los_intercalados_quedan_con_luz_pareja():
    """Con 3 mm, el SCARA terminó bajando una caja sobre otra (docs/fase-5.md)."""
    a = aco.acomodar(FINOS, SEPARADOS, 0.120, (0.382, 0.312, 0.093), "canto")
    largo = sorted(l.largo + x for l in a.lugares if l.ancho > 0 for x in SEPARADOS.values())
    luces = np.diff(largo) - 0.032
    assert len(largo) == 9 and luces == pytest.approx(0.008)
    assert 0.191 - (largo[-1] + 0.016) > 0.008               # y contra la pared
    # donde no hay lugar para la luz mínima, entra uno menos
    assert aco.acomodar(FINOS, LUGARES, 0.105, (0.382, 0.312, 0.093), "canto").intercalados == 2


def test_cada_orientacion_se_compara_con_su_pinza():
    """Con 120 mm entre ventosas, las cajas acostadas no entran en la bandeja: van repartidas."""
    l = aco.lugares_por_orientacion(FINOS, 0.320, 0.120)
    assert l["canto"] == pytest.approx(SEPARADOS)
    assert aco.paso_entre_lugares(l["acostada"]) == pytest.approx(0.090 + 0.050 / 4)
    # si acostadas no entran de ninguna forma, esa orientación no suma kits y las otras siguen
    l = aco.lugares_por_orientacion(FINOS, 0.250, 0.100)
    e = aco.elegir(FINOS, l, (0.382, 0.312, 0.093))
    assert l["acostada"] is None and e.candidatos[0].kits == 0 and e.elegido.orientacion == "canto" and e.elegido.kits == 4


def test_un_kit_solo_no_necesita_luz_entre_intercalados():
    """Con 104 mm entre ventosas y cajas de 100 no entra otro en el medio, pero uno sí."""
    lugares = {"F1": 0.104, "F2": 0.0, "F3": -0.104}
    a = aco.acomodar(ACTUALES, lugares, 0.104, (0.382, 0.312, 0.076), "acostada")
    assert (a.filas, a.intercalados, a.capas) == (2, 1, 2)


def test_desnivel_de_la_segunda_capa():
    assert aco.desnivel(ACTUALES, LUGARES) == pytest.approx(0.020)       # la F1 queda sobre la F3 y al revés
    canto = {f: aco.orientar(m, "canto") for f, m in FINOS.items()}
    assert aco.desnivel(canto, SEPARADOS) == pytest.approx(0.030)


def test_los_universos_de_hoy_siguen_acostados(u):
    e = u.acomodo
    assert e.elegido.orientacion == "acostada" and e.elegido.kits == u.encajonado.kits_por_caja == 4
    assert [(l.capa, l.girado) for l in e.elegido.lugares] == [(0, False), (0, False), (1, True), (1, True)]


def test_separacion_pareja():
    assert aco.paso_entre_lugares(LUGARES) == pytest.approx(0.105)
    with pytest.raises(ValueError):
        aco.paso_entre_lugares({"A": 0.1, "B": 0.0, "C": -0.2})


# --- paletizador ------------------------------------------------------------------------------


def test_los_limites_del_paletizador_se_respetan_y_no_lo_frenan(u):
    """Movimientos de esquina a esquina de su zona: ninguno pasa, y el ciclo de hoy no se alarga."""
    p = dm.cargar(u.disposicion).paletizador
    puntos = [(r, phi, z, 0.0) for r in (0.75, 1.55) for phi in (math.pi / 2, math.pi) for z in (0.45, 0.98)]
    for a in puntos:
        for b in puntos:
            if a == b:
                continue
            libre, rec = Recorrido(p, LIMITES_PALETIZADOR, a), Recorrido(p, LIMITES_PALETIZADOR, a, EJES_PALETIZADOR)
            T0, T = libre.ir(0, b), rec.ir(0, b)
            t = np.arange(0, T, 1e-3)
            q = np.array([p.ik(*rec.estado(x)[0]) for x in t])
            v, ac = np.abs(np.diff(q, axis=0)) / 1e-3, np.abs(np.diff(q, 2, axis=0)) / 1e-6
            assert (v.max(axis=0) <= np.array(EJES_PALETIZADOR.v) * 1.002).all()
            assert ((ac + v[1:] / EJES_PALETIZADOR.rampa).max(axis=0) <= np.array(EJES_PALETIZADOR.a) * 1.01).all()
            assert T >= T0 - 1e-12
            if a[2] == b[2] == 0.98:                         # los traslados de verdad van por arriba
                assert T == T0
            assert EJES_PALETIZADOR.fuera_de_recorrido(q) is None


def _escena_del_paletizador(nombre: str):
    """La escena recién arrancada y el paletizador con su PLC, tal como los arma la línea."""
    visto = {}

    class Espia(final._Herramienta):
        def __init__(self, m, robot, *resto):
            super().__init__(m, robot, *resto)
            visto[robot] = self

    def guardar(t, m, d, activas, soportes=()):
        visto["m"], visto["d"] = m, d

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(final, "_Herramienta", Espia)
        r = correr_linea(dataclasses.replace(cargar(RAIZ / f"universos/{nombre}.json"), duracion=0.01), observador=guardar)
    return r.universo, visto["m"], visto["d"], visto["paletizador"]


@pytest.mark.parametrize("nombre, cajas", [("linea-suelto", 18), ("linea-canto", 9)])
def test_el_paletizador_arma_un_palet_sin_chocar(nombre, cajas):
    """Un palet entero, con su PLC y la caja colgada de la ventosa, sin simular el resto de la línea."""
    u, m, d, herr = _escena_del_paletizador(nombre)
    pale, mira = herr.plc, MiradaPalet(u, dm.cargar(u.disposicion))
    b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "caja_cerrada_00")
    q, colgada = m.jnt_qposadr[m.body_jntadr[b]], u.soportes["caja_envio"].medidas[2] / 2 + 0.0005
    lejos = d.qpos[q:q + 3].copy()
    caja = NS(pieza=NS(forma=final.CERRADA, caja=NS(id=0)), cuerpo=NS(body=b), estado="paletizador")
    pale.e.caja, k, recorrido = True, 0, []
    while pale.palets == 0:
        t = k * 0.01
        assert t < 200
        pale.e.tomada = pale.vacio
        pale.scan(t)
        herr.mover(k, t, 1.0, d)
        d.qpos[q:q + 3] = d.qpos[herr.q:herr.q + 3] - (0, 0, colgada) if pale.vacio else lejos
        d.qvel[:] = 0.0
        mujoco.mj_fwdPosition(m, d)
        mira(t, m, d, [], [caja] if pale.vacio else [])
        k += 1
    assert pale.cajas == cajas == len(mira.lugares) and pale.tomas_fallidas == 0
    assert mira.choques == {} and all(n > 500 for n in mira.mide.values())
    assert all(LUZ_MIN <= luz[0] < 0.5 for luz in mira.luz.values())
    assert EJES_PALETIZADOR.fuera_de_recorrido(np.array(herr.angulos).reshape(-1, 4)) is None


def test_un_choque_del_paletizador_se_ve():
    """Que el criterio pueda dar mal. Contra la estructura se mide la distancia: se baja la herramienta
    sobre C4. Contra las cajas se cuentan los contactos: se pone una adentro del brazo."""
    u, m, d, herr = _escena_del_paletizador("linea-canto")
    mira = MiradaPalet(u, dm.cargar(u.disposicion))
    c4 = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "c4_z03")
    d.qpos[herr.q:herr.q + 3] = d.geom_xpos[c4] + (0.0, 0.0, m.geom_size[c4][2] - 0.002)
    mujoco.mj_fwdPosition(m, d)
    for _ in range(2):
        mira(0.0, m, d, [], [])
    assert mira.luz["paletizador"][0] < 0 and "c4_z03" in mira.luz["paletizador"][1:3] and mira.choques == {}

    b, brazo = (mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, n) for n in ("caja_cerrada_00", "paletizador_brazo"))
    geoms = range(m.body_geomadr[b], m.body_geomadr[b] + m.body_geomnum[b])
    for g in geoms:
        m.geom_contype[g] = m.geom_conaffinity[g] = dm.PIEZA
    m.body_contype[b] = m.body_conaffinity[b] = dm.PIEZA
    q = m.jnt_qposadr[m.body_jntadr[b]]
    d.qpos[q:q + 3] = d.geom_xpos[m.body_geomadr[brazo]]
    mujoco.mj_fwdPosition(m, d)
    mira(0.0, m, d, [], [])
    assert any("paletizador_brazo" in x + y and "caja_cerrada_00" in x + y for x, y in mira.choques)


# --- volteador: el PLC ------------------------------------------------------------------------

DT = 1e-3
V, A, T_GIRO, T_VUELTA, DEDOS = 0.25, 1.5, 0.8, 0.3, 0.030


class _Volteador:
    """El PLC con una caja ideal: `n` pasos, con los haces que diga `haces(t, volteador)`."""

    def __init__(self):
        self.v, self.k, self.log = vol.Volteador(V, A, T_GIRO, T_VUELTA, DEDOS), 0, []

    def correr(self, hasta: float, haces) -> None:
        while self.k * DT < hasta - 1e-9:
            t = self.k * DT
            self.v.e = vol.SenalesVolteador(**haces(t, self.v))
            self.v.scan(t)
            self.v.avanzar(DT)
            self.log.append((t, self.v.vel, self.v.angulo(t)[0], self.v.estado, self.v.avance))
            self.k += 1


def _caja_buena(t, v) -> dict:
    """Llega al tope al segundo 1; parada, corta el haz alto hasta que avanza 25 mm."""
    girada = bool(v.movimientos) and t >= v.movimientos[0][0] + T_GIRO
    salio = girada and len(v.motor) > 1 and t > v.motor[1][0] + 0.18
    return {"tope": t >= 1.0 and not girada, "de_canto": girada and not salio}


def test_volteador_ciclo():
    b = _Volteador()
    b.correr(4.0, _caja_buena)
    v, log = b.v, np.array([x[:3] + x[4:] for x in b.log])
    assert v.volteadas == 1 and v.fallas == 0 and v.lista and v.estado == "espera"
    t, vel, ang, avance = log.T
    gira, vuelve = v.movimientos[0][0], v.movimientos[1][0]
    assert [k for _, k in v.movimientos] == [1, 0] and [k for _, k in v.motor] == [0, 1]
    assert gira == pytest.approx(1.0 + vol.T_ASIENTO, abs=2 * DT)
    assert ang.max() == pytest.approx(math.pi / 2)
    # la cinta no se mueve hasta que la L terminó y la caja está quieta
    quieta = (t > v.motor[0][0] + V / A + DT) & (t < v.motor[1][0])
    assert (vel[quieta] == 0).all() and v.motor[1][0] >= gira + T_GIRO + vol.T_QUIETA - 1e-9
    # y la L no baja hasta que la caja libró los dedos
    libre = avance[np.searchsorted(t, vuelve)] - avance[np.searchsorted(t, v.motor[1][0])]
    assert libre >= DEDOS + vol.HOLGURA_DEDOS - 1e-9
    # el ciclo que se usa para elegir el período de la compuerta es el de verdad
    fin = next(x[0] for x in b.log if x[0] > vuelve and x[3] == "espera")
    assert vol.ciclo_minimo(V, A, T_GIRO, T_VUELTA, DEDOS, 0.087) - 0.087 / V == pytest.approx(fin - 1.0, abs=0.01)


def test_volteador_falla_si_la_caja_no_queda_de_canto():
    b = _Volteador()
    acostada = lambda t, v: {**_caja_buena(t, v), "de_canto": False}
    b.correr(3.0, acostada)
    v = b.v
    assert not v.lista and "canto" in v.motivo_falla and v.vel == 0 and v.volteadas == 0
    assert v.angulo(3.0)[0] == pytest.approx(math.pi / 2)    # la L sostiene la caja
    v.rearme = True                                          # la rearman sin arreglarla
    b.correr(3.5, acostada)
    assert not v.lista and v.fallas == 2 and v.vel == 0
    v.rearme = True                                          # ahora sí la pararon
    b.correr(3.52, lambda t, v: {"de_canto": True})
    b.correr(3.8, lambda t, v: {"de_canto": t < 3.68})       # avanza y libera el haz
    assert v.lista and v.volteadas == 1
    b.correr(5.0, lambda t, v: {})
    assert v.estado == "espera" and v.angulo(5.0)[0] == 0 and v.vel == pytest.approx(V)


def test_volteador_ve_a_la_que_se_cae_al_arrancar():
    """Estaba parada cuando la miró, pero el haz se libera antes de que la caja avance 10 mm."""
    b = _Volteador()
    b.correr(3.0, lambda t, v: {**_caja_buena(t, v), "de_canto": _caja_buena(t, v)["de_canto"] and (len(v.motor) < 2 or t < v.motor[1][0] + 0.05)})
    v = b.v
    assert not v.lista and "canto" in v.motivo_falla and v.vel == 0 and v.angulo(3.0)[0] == pytest.approx(math.pi / 2)


def test_volteador_no_baja_sobre_otra_caja():
    b = _Volteador()
    b.correr(3.0, lambda t, v: {**_caja_buena(t, v), "entrada": t > 1.9})
    v = b.v
    assert "otra caja" in v.motivo_falla and v.vel == 0 and v.angulo(3.0)[0] == pytest.approx(math.pi / 2)
    v.rearme = True
    b.correr(4.0, lambda t, v: {})
    assert v.lista and v.angulo(4.0)[0] == 0


def test_con_el_volteador_en_falla_la_entrada_avisa():
    from linea.plc import estaciones as est
    v = _Volteador()
    v.correr(3.0, lambda t, v: {**_caja_buena(t, v), "de_canto": False})
    ver = est.secuencia(v.v, est.PASOS_VOLTEADOR)
    assert ver(3.0) == (est.FALLA, "la caja no quedó de canto")


# --- volteador: lo que tiene que cumplir la línea ----------------------------------------------


@pytest.fixture(scope="module")
def canto():
    return cargar(RAIZ / "universos/linea-canto.json")


def test_el_universo_de_canto(canto, u):
    assert canto.acomodo.elegido.orientacion == "canto" and canto.encajonado.kits_por_caja == 6
    for f, fm in canto.formatos.items():
        assert fm.medias == aco.orientar(canto.formatos_entrada[f].medias, "canto")
        assert fm.medias[0] == pytest.approx(0.016)
    assert u.formatos is u.formatos_entrada                  # sin volteador es la misma caja


def _con(canto, **cambios) -> dict:
    cfg = json.loads(json.dumps(canto.config))
    for ruta, x in cambios.items():
        d = cfg
        *previos, ultimo = ruta.split("__")
        for k in previos:
            d = d[k]
        d[ultimo] = x
    return cfg


@pytest.mark.parametrize("cambio, error", [
    ({"disposicion": "modelos/disposiciones/en-u-torre.json"}, "no tiene volteador"),
    ({"soportes__caja_envio__medidas_mm__alto": 80}, "acostadas"),
    ({"compuerta__periodo_min_s": 1.5}, "por caja"),
    ({"cintas__volteador__velocidad_m_s": 0.5}, "velocidad de C1"),
    ({"arrastre_en_la_base": False}, "base"),
    ({"soportes__caja_envio__medidas_mm__alto": 164}, "desnivel"),       # dos capas de canto: 24 mm más lo que suelta, y los cilindros tienen 25
])
def test_configuraciones_que_no_pueden_andar(canto, cambio, error):
    from linea.escena.universo import _cargar_linea
    cfg = _con(canto, **cambio)
    if "disposicion" in cambio:
        del cfg["cintas"]["volteador"]
    with pytest.raises(ValueError, match=error):
        correr_linea(dataclasses.replace(_cargar_linea(cfg), duracion=0.01))


# --- volteador en la línea, con una parada de emergencia a medio giro ---------------------------

PARADA = Parada(6.10, 7.4, 7.6, 7.8)


class _Mira:
    """Lo que pasa con la L y las cajas en cada paso, sacado de la simulación."""

    def __init__(self):
        self.t, self.ang, self.cajas, self.geom, self.hundida = [], [], {}, [], []

    def __call__(self, t, m, d, activas, soportes=()):
        b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "volteador")
        g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "volteador_frente_0")
        self.t.append(t)
        self.ang.append(float(d.qpos[m.jnt_qposadr[m.body_jntadr[b]]]))
        self.geom.append(np.concatenate([d.geom_xpos[g], d.geom_xmat[g]]))
        self.hundida.append(min((float(c.dist) for c in d.contact if b in m.geom_bodyid[c.geom]), default=0.0))
        for a in activas:
            self.cajas.setdefault(a.pieza.caja.id, []).append((t, a.estado, *d.xpos[a.cuerpo.body], float(d.xmat[a.cuerpo.body][8])))


@pytest.fixture(scope="module")
def con_parada(canto):
    mira = _Mira()
    r = correr_linea(dataclasses.replace(canto, duracion=11.4, paradas=(PARADA,)), observador=mira)
    return r, mira


def test_la_parada_agarra_una_caja_a_medio_girar(con_parada):
    """Si la línea cambia de tiempos hay que elegir otro instante: sin esto, lo demás no prueba nada."""
    _, mira = con_parada
    k = np.searchsorted(mira.t, PARADA.t + RAMPA + 0.01)
    assert math.radians(20) < mira.ang[k] < math.radians(80)


def test_la_caja_a_medio_girar_aguanta_la_parada_y_termina_de_canto(con_parada):
    r, mira = con_parada
    t, ang = np.array(mira.t), np.array(mira.ang)
    frenada = (t > PARADA.t + RAMPA + 0.01) & (t < PARADA.marcha)
    assert np.ptp(ang[frenada]) < 1e-6
    # la L es firme: con el tope de la bisagra mal puesto, la caja se hundía 3 mm en los dedos y rebotaba
    assert min(np.array(mira.hundida)[frenada]) > -1e-4
    c = r.contadores
    assert c["volteador_fallas"] == 0 and c["volteador_volteadas"] >= 2 and c["perdidas"] == 0 and c["rastreo_sin_pista"] == 0
    girando = 0
    for h in mira.cajas.values():
        h = np.array([(x[0], *x[2:]) for x in h if x[1] == "linea"])
        en_parada = h[(h[:, 0] > PARADA.t + RAMPA + 0.3) & (h[:, 0] < PARADA.marcha)]
        if len(en_parada) and 0.05 < en_parada[0, 4] < 0.95:
            girando += 1
            assert np.ptp(en_parada[:, 1:4], axis=0).max() < 5e-5        # no resbala de los dedos ni rebota
        paso = h[h[:, 1] > 1.32]                             # ya en C1
        if len(paso):
            assert paso[:, 4].min() > math.cos(math.radians(8))
    assert girando == 1


def test_el_guion_repite_la_l(con_parada):
    """Con el perfil y el pivote del guion, y el tiempo de máquina, se llega a la pose simulada."""
    r, mira = con_parada
    enc = armar_linea(r).encabezado
    mec = next(x for x in enc["mecanismos"] if x["nombre"] == "volteador_frente_0")
    p, eje, piv = mec["perfil"], np.array(mec["eje"]), np.array(mec["pivote"])
    for k in range(3900, len(mira.t), 97):
        tm = r.reloj.de(mira.t[k] - r.universo.paso)         # la L se ubica antes de dar el paso
        movs = [(a, b) for a, b in mec["movimientos"] if a <= tm + 1e-9]
        t_mov = p["t_mov_s"] if movs and movs[-1][1] else p["t_vuelta_s"]
        x = perfil_tramos(tm, movs, p["carrera_rad"], t_mov, p["inicial"])[0]
        K = np.array([[0, -eje[2], eje[1]], [eje[2], 0, -eje[0]], [-eje[1], eje[0], 0]])
        R = np.eye(3) + math.sin(x) * K + (1 - math.cos(x)) * K @ K
        assert np.abs(piv + R @ (np.array(mec["pos"]) - piv) - mira.geom[k][:3]).max() < 1e-4
    cinta = next(c for c in enc["cintas"] if c["geom"] == "volteador")
    assert "volteador" in [e["nombre"] for e in enc["plc"]["estaciones"]]
    assert len(cinta["arranques"]["movimientos"]) == 2 * len([1 for _, k in mec["movimientos"] if k])
    assert enc["acomodo"]["elegida"] == "canto" and [c["kits"] for c in enc["acomodo"]["candidatos"]] == [4, 6, 0]


def test_las_bandejas_no_se_inclinan_en_los_elevadores(u):
    """El arrastre se aplica en la base, a la altura de la cinta, y las de los elevadores van en un cuerpo que
    se mueve. Una bandeja pasa del último puesto de C2 al elevador que baja y se arrima al tope."""
    mod = armar_modelo(u)
    m, d, disp = mod.m, mujoco.MjData(mod.m), mod.disposicion
    mujoco.mj_forward(m, d)
    cfg = u.config_cintas() | {n: {"velocidad_m_s": 0.0, "mu": u.mu_cinta} for n in ("elevador_baja", "elevador_sube")}
    cintas = Cintas(m, cfg, en_la_base=True)
    por = {c.nombre: c for c in cintas.cintas}
    e, c2, sop = disp.elevadores, disp.cintas["c2"], u.soportes["bandeja"]
    perfil = PerfilIndexado(u.cintas["c2"].indexado)
    x0 = e.x_baja + e.arrimo + perfil.ix.paso
    b = Grupo(mod).alta(d, NS(formato="bandeja", peso=sop.peso), np.array([x0, c2.desde[1], mod.z_cinta + sop.medidas[2] / 2 + 1e-4]),
                        c2.angulo, np.zeros(2)).body
    perfil.arrancar(0.0)
    peor, en_tope = 0.0, False
    for k in range(2500):
        t = k * u.paso
        avanza = perfil.en_movimiento(t)
        en_tope = en_tope or not avanza and d.xpos[b][0] <= e.x_baja + 0.0015
        v = perfil.velocidad(t + u.paso / 2) if avanza else 0.0
        por["c2"].velocidad = v
        por["elevador_baja"].velocidad = -v if v else 0.0 if en_tope else -e.v_arrimo
        cintas.aplicar(d)
        mujoco.mj_step(m, d)
        peor = max(peor, math.degrees(math.acos(min(1.0, abs(d.xmat[b][8])))))
    assert en_tope and peor < 0.3                            # con la altura mal tomada, casi 5°


# --- cajas giradas en C1 (docs/fase-5.md, "Entrada desde el retorno") ----------------------------


def test_el_empujador_del_reingreso_deja_la_caja_pasada_la_guia(canto):
    """Si no, la esquina se engancha donde la guía se reanuda y la caja gira."""
    from linea.escena.disposicion import cargar as cargar_disposicion
    d = cargar_disposicion(canto.disposicion)
    e, ret, c1 = d.empujadores["reingreso"], d.cintas["retorno"], d.recta("c1")
    cara = (e.pos - e.hacia * (ret.ancho / 2 + 0.002) + e.hacia * e.carrera)[1]
    guia = c1.desde[1] - d.guias["c1"].separacion / 2
    assert cara - guia >= 0.010
    ancha = max(2 * f.medias[1] for f in canto.formatos.values())
    assert cara + ancha <= c1.desde[1] + d.guias["c1"].separacion / 2 - 0.010      # ni toca la de enfrente


@pytest.mark.parametrize("giro", [0.0, -32.3, 38.4, 90.0])
def test_una_caja_girada_en_la_ultima_zona_no_traba_la_linea(con_parada, giro):
    """A 32°, una F3 de canto ocupa 102 mm de C1 y no 32: el PLC de la primera versión creía que su
    zona estaba por arrancar y no tomaba más ninguna caja quieta."""
    from linea.escena.disposicion import cargar as cargar_disposicion
    from test_f2 import PlantaDeJuguete
    r, _ = con_parada
    p = PlantaDeJuguete(cargar_disposicion(r.universo.disposicion), r.planificador.celda,
                        ["F3", "F3", "F3", "F1", "F2", "F1", "F2"], {1: math.radians(giro)}).correr(45)
    assert len(p.kits) == 2 and p.plan.contadores["tomas_fallidas"] == 0
