"""Tests de F0: carga del modelo, cinta, generador, reducción, formato y determinismo."""

from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path

import mujoco
import numpy as np
import pytest

from linea.escena.cinta import Cintas
from linea.escena.generador import secuencia
from linea.escena.simulacion import armar_modelo, correr
from linea.escena.universo import RAIZ, cargar
from linea.guion.formato import CLAVE, Guion, armar
from linea.guion.reduccion import continuar_hemisferio, reducir

UNIVERSO = RAIZ / "universos" / "f0-prueba.json"


@pytest.fixture(scope="module")
def u():
    return cargar(UNIVERSO)


@pytest.fixture(scope="module")
def corto(u):
    """El universo de prueba recortado a 12 s: alcanza para que caigan cajas a la tolva."""
    return dataclasses.replace(u, duracion=12.0)


@pytest.fixture(scope="module")
def resultado(corto):
    return correr(corto)


# --- modelo y universo ---------------------------------------------------------------

def test_carga_la_escena(u):
    m = mujoco.MjModel.from_xml_path(str(u.escena))
    assert m.opt.timestep == pytest.approx(0.001)
    assert mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "cinta_c1") >= 0


def test_universo_en_si(u):
    assert u.formato.medias == pytest.approx((0.03, 0.05, 0.01))
    assert u.formato.peso == pytest.approx(0.025)
    assert u.paso == pytest.approx(0.001)


def test_armar_modelo_clona_el_grupo(u):
    m, cuerpos, estacionamiento = armar_modelo(u)
    assert len(cuerpos) == u.generador.grupo
    assert mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "caja") == -1   # la plantilla se borra
    assert m.geom_size[m.body_geomadr[cuerpos[0]]] == pytest.approx(u.formato.medias)
    assert len({tuple(p) for p in estacionamiento}) == len(cuerpos)


# --- generador -------------------------------------------------------------------------

def test_secuencia_misma_semilla_misma_secuencia(u):
    a = secuencia(u.generador, u.formato, 0.25, 30)
    b = secuencia(u.generador, u.formato, 0.25, 30)
    assert a == b


def test_secuencia_no_depende_de_la_duracion(u):
    corta = secuencia(u.generador, u.formato, 0.25, 10)
    larga = secuencia(u.generador, u.formato, 0.25, 30)
    assert larga[: len(corta)] == corta


def test_secuencia_respeta_la_separacion(u):
    cajas = secuencia(u.generador, u.formato, 0.25, 60)
    sep = np.diff([c.t for c in cajas]) * 0.25
    assert sep.min() >= u.generador.separacion[0] - 1e-9
    assert sep.max() <= u.generador.separacion[1] + 1e-9


def test_otra_semilla_otra_secuencia(u):
    otro = dataclasses.replace(u.generador, semilla=u.generador.semilla + 1)
    assert secuencia(otro, u.formato, 0.25, 10) != secuencia(u.generador, u.formato, 0.25, 10)


# --- cinta -----------------------------------------------------------------------------

def _una_caja_en_cinta(x0: float, tope: bool = False):
    xml = f"""
    <mujoco><option timestep="0.001"/><worldbody>
      <geom name="cinta" type="box" pos="1 0 0.78" size="1 0.1 0.02" friction="0 0 0" condim="1" priority="1"/>
      {'<geom type="box" pos="1.5 0 0.83" size="0.005 0.1 0.03"/>' if tope else ''}
      <body pos="{x0} 0 0.8101"><freejoint/><geom type="box" size="0.03 0.05 0.01" mass="0.025"/></body>
    </worldbody></mujoco>"""
    m = mujoco.MjModel.from_xml_string(xml)
    return m, mujoco.MjData(m), Cintas(m, {"cinta": {"velocidad_m_s": 0.25, "mu": 0.6}})


def test_cinta_lleva_la_caja_a_su_velocidad():
    m, d, c = _una_caja_en_cinta(0.2)
    for _ in range(1000):
        c.aplicar(d)
        mujoco.mj_step(m, d)
    assert d.qvel[0] == pytest.approx(0.25, abs=1e-4)
    assert abs(d.qvel[1]) < 1e-6
    assert d.qpos[2] == pytest.approx(0.81, abs=5e-4)       # no atraviesa la cinta


def test_cola_contra_tope_queda_quieta():
    m, d, c = _una_caja_en_cinta(1.3, tope=True)
    for _ in range(3000):
        c.aplicar(d)
        mujoco.mj_step(m, d)
    assert abs(d.qvel[0]) < 1e-3
    assert d.qpos[0] < 1.5 - 0.005 - 0.03 + 5e-4             # no atraviesa el tope


def test_cinta_rechaza_geom_con_friccion():
    m = mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom name="c" type="box" size="1 1 .1"/></worldbody></mujoco>')
    with pytest.raises(ValueError):
        Cintas(m, {"c": {"velocidad_m_s": 0.25, "mu": 0.6}})


# --- reducción -------------------------------------------------------------------------

def test_reduccion_tramo_recto_queda_en_dos_claves():
    t = np.linspace(0, 8, 801)
    pos = np.stack([0.25 * t, np.zeros_like(t), np.full_like(t, 0.81)], axis=1)
    quat = np.tile([1.0, 0, 0, 0], (len(t), 1))
    assert list(reducir(t, pos, quat, 5e-4, np.radians(0.5))) == [0, 800]


def test_reduccion_respeta_la_tolerancia():
    t = np.linspace(0, 2, 201)
    pos = np.stack([t, 0.05 * np.sin(6 * t), np.zeros_like(t)], axis=1)
    ang = 3 * t
    quat = np.stack([np.cos(ang / 2), 0 * t, 0 * t, np.sin(ang / 2)], axis=1)
    idx = reducir(t, pos, quat, 5e-4, np.radians(0.5))
    assert 2 < len(idx) < len(t)
    # error de interpolar entre claves en todas las muestras
    for a, b in zip(idx, idx[1:]):
        k = np.arange(a, b + 1)
        f = (t[k] - t[a]) / (t[b] - t[a])
        p = pos[a] + f[:, None] * (pos[b] - pos[a])
        assert np.linalg.norm(p - pos[k], axis=1).max() <= 5e-4 + 1e-12


def test_hemisferio_continuo():
    q = np.array([[1.0, 0, 0, 0], [-0.999, 0, 0, -0.0447], [0.998, 0, 0, 0.063]])
    c = continuar_hemisferio(q)
    assert np.all(np.einsum("ij,ij->i", c[:-1], c[1:]) > 0)


# --- simulación y guion ----------------------------------------------------------------

def test_cajas_viajan_sin_atravesar_ni_temblar(resultado):
    z_cinta = 0.80
    for p in resultado.piezas:
        t, pos = np.asarray(p.t), np.asarray(p.pos)
        en = (pos[:, 0] > 0.1) & (pos[:, 0] < 1.9) & (t > p.aparece + 0.05)
        if en.sum() < 10:
            continue
        z = pos[en, 2] - (z_cinta + 0.01)
        assert z.min() > -5e-4                                # no se hunde más de 0,5 mm
        assert z.std() < 1e-5                                 # sin temblar
        v = np.diff(pos[en, 0]) / np.diff(t[en])
        assert v == pytest.approx(0.25, abs=1e-3)


def test_cajas_caen_a_la_tolva_y_se_retiran(resultado):
    retiradas = [p for p in resultado.piezas if p.desaparece < resultado.universo.duracion]
    assert retiradas
    for p in retiradas:
        x, y, z = p.pos[-1]
        assert 1.96 < x < 2.44 and abs(y) < 0.21 and z < 0.6


def test_guion_ida_y_vuelta(resultado):
    g = armar(resultado)
    datos = g.a_bytes()
    h = Guion.de_bytes(datos)
    assert h.encabezado == g.encabezado
    assert h.claves.dtype == CLAVE
    assert np.array_equal(h.claves, g.claves)
    assert sum(p["claves"] for p in h.encabezado["piezas"]) == len(h.claves)
    assert (12 + len(datos[12:]) - len(h.claves) * 24) % 4 == 0


def test_guion_determinista(corto):
    a = armar(correr(corto)).a_bytes()
    b = armar(correr(corto)).a_bytes()
    assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()


def test_guion_no_depende_de_la_carpeta(corto, tmp_path: Path):
    a = armar(correr(corto)).a_bytes()
    assert str(RAIZ).encode() not in a
    assert b"\\Users" not in a and b"/home/" not in a


def test_reduccion_no_deja_claves_en_hemisferios_opuestos():
    # giro de 270° a velocidad constante, sin traslación: el slerp entre los extremos
    # iría por el camino corto y giraría al revés
    t = np.linspace(0, 3, 301)
    ang = np.radians(270) * t / 3
    quat = continuar_hemisferio(np.stack([np.cos(ang / 2), 0 * t, 0 * t, np.sin(ang / 2)], axis=1))
    pos = np.zeros((len(t), 3))
    idx = reducir(t, pos, quat, 5e-4, np.radians(0.5))
    q = quat[idx]
    assert np.all(np.einsum("ij,ij->i", q[:-1], q[1:]) >= 0)


def test_muestras_en_el_instante_que_dicen(resultado):
    # la pose muestreada en t es la del estado en t, no la del paso anterior
    for p in resultado.piezas[:5]:
        t, x = np.asarray(p.t), np.asarray(p.pos)[:, 0]
        en = (x > 0.1) & (x < 1.9) & (t > p.aparece + 0.05)
        x0 = resultado.universo.generador.entrada[0]
        assert x[en] - (x0 + 0.25 * (t[en] - p.aparece)) == pytest.approx(0, abs=2e-5)
