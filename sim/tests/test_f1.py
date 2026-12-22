"""Tests de F1: generador por formato, cinta indexada, empujador, PLC de la entrada, balanza,
guion v2 y determinismo.

Los de simulación corren `f1-corto` recortado a 20 s y con más defectos (30 %), para que haya
rechazos seguro. Subir la tasa solo cambia qué cajas son defectuosas: el generador saca los
mismos números en el mismo orden.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math

import numpy as np
import pytest

from linea.escena import disposicion as disp_mod
from linea.escena.generador import secuencia_linea
from linea.escena.indexada import PerfilIndexado
from linea.escena.linea import _perfil_empujador, correr_linea, validar_campo
from linea.escena.universo import RAIZ, Indexado, cargar
from linea.guion.formato import CLAVE, VERSION_LINEA, Guion, armar_linea
from linea.plc.entrada import Entrada, FormatoNominal, Geometria

UNIVERSO = RAIZ / "universos" / "f1-corto.json"
SUELTO = RAIZ / "universos" / "f1-suelto.json"


@pytest.fixture(scope="module")
def u():
    return cargar(UNIVERSO)


@pytest.fixture(scope="module")
def corto(u):
    gen = dataclasses.replace(u.generador, tasa_defectos=0.3)
    return dataclasses.replace(u, duracion=20.0, generador=gen)


@pytest.fixture(scope="module")
def resultado(corto):
    return correr_linea(corto)


@pytest.fixture(scope="module")
def guion(resultado):
    return armar_linea(resultado)


# --- universo y generador ----------------------------------------------------------------

def test_suelto_y_corto_son_el_mismo_universo():
    a, b = cargar(SUELTO), cargar(UNIVERSO)
    assert a.duracion == 600 and b.duracion == 60
    assert dataclasses.replace(a, nombre="", duracion=0, config={}) == dataclasses.replace(b, nombre="", duracion=0, config={})


def test_universo_en_si(u):
    assert u.formatos["F2"].medias == pytest.approx((0.04, 0.06, 0.015))
    assert u.formatos["F1"].peso == pytest.approx(0.025)
    assert u.formatos["F1"].sigma == pytest.approx(0.001)
    assert u.generador.hueco == pytest.approx((0.03, 0.07))
    assert u.ventana_pesaje == pytest.approx(0.1)


def test_generador_determinista_e_independiente_de_la_duracion(u):
    a = secuencia_linea(u.generador, u.formatos, 0.25, 60)
    assert a == secuencia_linea(u.generador, u.formatos, 0.25, 60)
    larga = secuencia_linea(u.generador, u.formatos, 0.25, 120)
    assert larga[: len(a)] == a


def test_generador_respeta_el_hueco(u):
    cajas = secuencia_linea(u.generador, u.formatos, 0.25, 120)
    for prev, c in zip(cajas, cajas[1:]):
        hueco = (c.t - prev.t) * 0.25 - 2 * u.formatos[c.formato].medias[0]
        assert u.generador.hueco[0] - 1e-9 <= hueco <= u.generador.hueco[1] + 1e-9


def test_generador_mezcla_y_defectos(u):
    cajas = secuencia_linea(u.generador, u.formatos, 0.25, 3600)
    n = len(cajas)
    assert n > 5000
    assert sum(c.formato == "F1" for c in cajas) / n == pytest.approx(0.5, abs=0.03)
    defectuosas = [c for c in cajas if c.defecto]
    assert len(defectuosas) / n == pytest.approx(0.05, abs=0.01)
    rel = {d.nombre: d.peso_relativo for d in u.generador.defectos}
    assert {c.defecto for c in defectuosas} == set(rel)
    for c in cajas:
        f = u.formatos[c.formato]
        esperado = f.peso * (1 + rel.get(c.defecto, 0.0))
        assert abs(c.peso - esperado) < 5 * f.sigma


# --- cinta indexada y empujador (mismos valores que web/src/reproductor/movimientos.test.ts) ---

def test_indexado_trapecio():
    p = PerfilIndexado(Indexado(0.36, 2.0, 0.6, 2.0, 0.0))
    assert p.duracion == pytest.approx(0.9)
    for tau, s in [(0.15, 0.0225), (0.45, 0.18), (0.75, 0.3375), (0.9, 0.36), (1.5, 0.36)]:
        assert p._tramo(tau)[0] == pytest.approx(s, abs=1e-12)
    assert p.posicion(2.45) == pytest.approx(0.36 + 0.18)
    assert p.velocidad(0.45) == pytest.approx(0.6)
    assert not p.en_movimiento(1.0)


def test_indexado_triangulo():
    p = PerfilIndexado(Indexado(0.05, 2.0, 0.6, 2.0, 1.0))
    assert p.v_pico == pytest.approx(math.sqrt(0.1))
    assert p.posicion(0.5) == 0.0
    assert p.posicion(1.0 + p.t_acel) == pytest.approx(0.025)
    assert p.posicion(1.0 + 2 * p.t_acel) == pytest.approx(0.05)


def test_indexado_que_no_entra_en_el_periodo():
    with pytest.raises(ValueError):
        PerfilIndexado(Indexado(0.36, 0.5, 0.6, 2.0, 0.0))


def test_perfil_empujador():
    emp = dataclasses.make_dataclass("E", ["carrera", "t_salida", "t_espera"])(0.2, 0.07, 0.01)
    for tau, s in [(-0.1, 0.0), (0.035, 0.1), (0.075, 0.2), (0.115, 0.1), (0.16, 0.0)]:
        assert _perfil_empujador(tau, emp)[0] == pytest.approx(s, abs=1e-12)
    assert _perfil_empujador(0.035, emp)[1] == pytest.approx(0.2 * 1.5 / 0.07)     # pico de smoothstep


# --- PLC de la entrada, con señales armadas a mano -----------------------------------------

GEO = Geometria(s2=0.32, empujador=0.44, asentamiento=0.005, ventana=0.1, adelanto=0.0175)
NOM = {"F1": FormatoNominal(0.06, 0.025, 0.001)}
V = 0.5      # m/s de la balanza


def _pasar_caja(plc: Entrada, peso_kg: float, t0: float = 0.0, formato: str | None = "F1",
                hasta: float = 2.0, dt: float = 0.001):
    """Una caja F1 de 60 mm que entra a S1 en t0: devuelve los disparos."""
    disparos = []
    for k in range(int(hasta / dt)):
        t = k * dt
        enc = V * t
        frente = V * (t - t0)                         # frente de la caja medido desde S1
        s1 = 0.0 <= frente < 0.06
        s2 = GEO.s2 <= frente < GEO.s2 + 0.06
        cam = formato if k == int(round((t0 - 0.2) / dt)) else None
        celda = peso_kg if 0.06 <= frente < 0.14 else 0.0
        if plc.scan(t, s1, s2, cam, celda, enc):
            disparos.append(t)
    return disparos


def test_plc_acepta_dentro_de_tolerancia():
    plc = Entrada(GEO, NOM, 3.0)
    assert _pasar_caja(plc, 0.0251, t0=0.5) == []
    c = plc.contadores
    assert (c["pesadas"], c["aceptadas"], c["rechazadas"], c["disparos"]) == (1, 1, 0, 0)
    pes = [e for e in plc.eventos if e["tipo"] == "pesaje"][0]
    assert pes["peso_kg"] == pytest.approx(0.0251)


def test_plc_rechaza_y_dispara_cuando_el_centro_llega_al_empujador():
    plc = Entrada(GEO, NOM, 3.0)
    disparos = _pasar_caja(plc, 0.025 * 0.6, t0=0.5)           # sin blíster
    assert len(disparos) == 1
    # el centro está a 30 mm del frente; dispara `adelanto` antes del centro del empujador
    centro_en_s1 = (GEO.empujador - GEO.adelanto + 0.03) / V
    assert disparos[0] == pytest.approx(0.5 + centro_en_s1, abs=0.002)
    assert plc.contadores["rechazadas"] == 1 and plc.contadores["sin_confirmar"] == 0


def test_plc_no_dispara_si_s2_no_confirma():
    plc = Entrada(dataclasses.replace(GEO, s2=0.2), NOM, 3.0)    # S2 ve la caja donde no se la espera
    assert _pasar_caja(plc, 0.030, t0=0.5) == []
    assert plc.contadores["sin_confirmar"] == 1


def test_plc_caja_sin_formato_se_cuenta():
    plc = Entrada(GEO, NOM, 3.0)
    _pasar_caja(plc, 0.025, t0=0.5, formato=None)
    assert plc.contadores["sin_formato"] == 1 and plc.contadores["pesadas"] == 0


def test_plc_ventana_invadida_va_a_rechazo():
    plc = Entrada(GEO, NOM, 3.0)
    dt, t0, t1 = 0.001, 0.5, 0.5 + 0.06 / V + 0.03     # la segunda entra 30 ms después de liberar S1
    for k in range(int(1.5 / dt)):
        t = k * dt
        s1 = any(0.0 <= V * (t - ti) < 0.06 for ti in (t0, t1))
        cam = "F1" if k in (int((t0 - 0.2) / dt), int((t1 - 0.2) / dt)) else None
        plc.scan(t, s1, False, cam, 0.025, V * t)
    assert plc.contadores["ventana_invadida"] >= 1
    primero = [e for e in plc.eventos if e["tipo"] == "pesaje"][0]
    assert primero["aceptada"] is False and primero["invadida"] is True


def test_validar_campo(u):
    disp = disp_mod.cargar(u.disposicion)
    emp, largo = disp.empujador, disp.cintas[disp.balanza].largo
    validar_campo(u, 0.5, emp, 0.2, largo)
    chico = dataclasses.replace(u, generador=dataclasses.replace(u.generador, hueco=(0.001, 0.07)))
    with pytest.raises(ValueError, match="hueco mínimo sobre la balanza"):
        validar_campo(dataclasses.replace(chico, cintas={**u.cintas, "c1_entrada": dataclasses.replace(
            u.cintas["c1_entrada"], velocidad=0.5)}), 0.5, emp, 0.2, largo)
    with pytest.raises(ValueError, match="tarda"):           # vuelve después de que llega la siguiente
        validar_campo(u, 0.5, dataclasses.replace(emp, t_espera=0.2), 0.2, largo)
    with pytest.raises(ValueError, match="no volvió"):       # la siguiente choca la paleta que vuelve
        validar_campo(u, 0.5, dataclasses.replace(emp, t_salida=0.14), 0.2, largo)
    with pytest.raises(ValueError, match="acortar la ventana"):    # la F3 no está entera los 105 ms (F2)
        f2 = cargar(RAIZ / "universos" / "f2-corto.json")
        validar_campo(dataclasses.replace(f2, ventana_pesaje=0.1), 0.5, emp, 0.2, largo)


# --- simulación ------------------------------------------------------------------------------

def test_balanza_lee_con_error_menor_a_0_2_g(resultado):
    pesajes = [e for e in resultado.eventos if e["tipo"] == "pesaje"]
    assert len(pesajes) >= 30
    assert resultado.contadores["pesajes_sin_id"] == 0
    errores = [abs(e["peso_kg"] - e["peso_real_kg"]) for e in pesajes]
    assert max(errores) < 0.2e-3


def test_balanza_clasifica_por_el_peso_real(corto, resultado):
    for e in resultado.eventos:
        if e["tipo"] != "pesaje":
            continue
        f = corto.formatos[e["formato"]]
        margen = abs(e["peso_real_kg"] - f.peso) - corto.tolerancia_sigma * f.sigma
        if abs(margen) < 0.2e-3:
            continue                                   # demasiado cerca del límite
        assert e["aceptada"] == (margen < 0)


def test_rechazadas_van_a_la_tolva_y_aceptadas_no(corto, resultado):
    c = resultado.contadores
    assert c["plc_rechazadas"] >= 3
    # de la decisión al disparo pasan ~0,7 s: las decididas en el último segundo pueden seguir en camino
    en_camino = sum(e["tipo"] == "pesaje" and not e["aceptada"] and e["t"] > corto.duracion - 1.0
                    for e in resultado.eventos)
    assert c["plc_disparos"] <= c["plc_rechazadas"] <= c["plc_disparos"] + en_camino
    assert c["plc_sin_confirmar"] == 0 and c["disparos_perdidos"] == 0
    assert c["rechazadas_retiradas"] == 0 and c["aceptadas_en_tolva"] == 0
    decision = {e["id"]: e for e in resultado.eventos if e["tipo"] == "pesaje"}
    for p in resultado.piezas:
        e = decision.get(p.caja.id)
        if e is not None and not e["aceptada"] and e["t"] < corto.duracion - 1.0:
            assert p.destino == "rechazo"
        if p.destino == "rechazo":
            assert e is not None and not e["aceptada"]


def test_contadores_coherentes(resultado):
    c = resultado.contadores
    assert c["perdidas"] == 0
    assert c["entradas"] == c["retiradas"] + c["rechazo"] + c["perdidas"] + c["en_linea"]
    assert c["entradas"] == c["plc_aceptadas"] + c["plc_rechazadas"] + c["sin_pesar"]
    assert c["plc_sin_formato"] == 0 and c["plc_ventana_invadida"] == 0
    assert c["plc_pesadas"] <= c["plc_camara"] <= c["entradas"]


def test_cola_y_retiro(resultado):
    assert resultado.contadores["retiradas"] > 0


def test_cintas_indexadas_sin_resbalar(resultado):
    errores = [abs(e) for _, e in resultado.errores_indexado]
    assert len(errores) > 10
    assert max(errores) < 0.5e-3


def test_cajas_no_se_hunden_en_la_cinta(corto, resultado):
    z = 0.80                                           # cara de arriba de las cintas
    for p in resultado.piezas:
        pos = np.asarray(p.pos)
        hz = corto.formatos[p.caja.formato].medias[2]
        en = (pos[:, 0] > 0.05) & (pos[:, 0] < 2.75) & (np.abs(pos[:, 1]) < 0.1) & (pos[:, 2] > z)
        if p.destino == "rechazo":
            en &= pos[:, 0] < 1.05                     # frente al empujador se inclina al salir de la cinta
        if en.any():
            assert (pos[en, 2] - (z + hz)).min() > -1e-3


# --- guion v2 ------------------------------------------------------------------------------

def test_guion_v2_ida_y_vuelta(guion):
    datos = guion.a_bytes()
    h = Guion.de_bytes(datos)
    assert h.encabezado == guion.encabezado
    assert h.encabezado["version"] == VERSION_LINEA
    assert h.claves.dtype == CLAVE and np.array_equal(h.claves, guion.claves)
    assert sum(p["claves"] for p in h.encabezado["piezas"]) == len(h.claves)


def test_guion_v2_trae_lo_del_reproductor(resultado, guion):
    enc = guion.encabezado
    ix = {c["geom"]: c for c in enc["cintas"] if "indexado" in c}
    assert set(ix) == {"c2", "c3"}
    assert ix["c3"]["indexado"]["inicios_s"][0] == pytest.approx(1.0)
    emp = enc["mecanismos"][0]
    assert emp["nombre"] == "empujador" and emp["perfil"]["carrera_m"] == pytest.approx(0.2)
    assert emp["disparos_s"] == pytest.approx(resultado.disparos)
    assert len(enc["pesajes"]) == resultado.contadores["plc_pesadas"]
    assert len(enc["flancos"]["camara"]) == resultado.contadores["plc_camara"]
    # flancos alternados: subidas y bajadas
    assert len(enc["flancos"]["s1"]) - 2 * resultado.contadores["plc_pesadas"] in (0, 1, 2)
    assert enc["metricas"]["error_pesaje_max_g"] < 0.2
    destinos = {p["destino"] for p in enc["piezas"]}
    assert destinos <= {"", "retirada", "rechazo", "perdida"}


def test_guion_v2_determinista(corto, guion):
    otra = armar_linea(correr_linea(corto)).a_bytes()
    assert hashlib.sha256(otra).hexdigest() == hashlib.sha256(guion.a_bytes()).hexdigest()
