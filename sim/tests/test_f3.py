"""Tests de F3: tiempo de máquina, estados de las estaciones, C2 por señales, tabla de E/S,
parada de emergencia y sección `plc` del guion.

La lógica se prueba con señales armadas a mano. La simulación es `linea-emergencia` recortada a
30 s con tres paradas seguidas: en pleno traslado de los dos robots, en pleno indexado de C2 y en
pleno pesaje. Corre dos veces a la vez, en dos procesos, para comprobar que el guion se repite.
"""

from __future__ import annotations

import bisect
import dataclasses
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from types import SimpleNamespace as NS

import pytest

from linea.escena.indexada import PerfilIndexado
from linea.escena.linea import correr_linea
from linea.escena.universo import RAIZ, Indexado, cargar
from linea.guion.formato import Guion, armar_linea
from linea.plc import estaciones as est
from linea.plc.abastecimiento import T_ARRIMO_MAX, Elevadores, Formadora
from linea.plc.acumulacion import Acumulacion
from linea.plc.emergencia import RAMPA, Parada, TiempoMaquina
from linea.plc.encajonado import Encajonador, Final, Lugar, Paletizado
from linea.plc.entrada import Entrada, FormatoNominal, Geometria
from linea.plc.estaciones import BLOQUEADA, ESPERA, FALLA, PARADA, T_FALLA, TRABAJANDO
from linea.plc.rastreo import Rastreo
from linea.plc.senales import ESTACIONES, GRABADAS, POR_NOMBRE, SENALES, Registro, tabla_md

sys.path.insert(0, str(RAIZ / "scripts"))
from criterio_f3 import QUIETA_MM, Quietud  # noqa: E402

DATOS_WEB = RAIZ / "web" / "src" / "reproductor" / "datos" / "tiempo-maquina.json"
DT = 0.001


# --- tiempo de máquina -----------------------------------------------------------------------------

DOS = (Parada(10, 12, 13, 14), Parada(20, 21, 22, 23))


def test_sin_paradas_es_el_tiempo_real_bit_a_bit():
    r = TiempoMaquina()
    assert all(r.de(k * DT) == k * DT == r.real(k * DT) for k in range(0, 100_000, 37))
    assert r.paso(5) == "marcha" and not r.detenida(5) and not r.irregular(5)


def test_tiempo_de_maquina_frena_y_vuelve_en_rampa():
    r = TiempoMaquina(DOS)
    ritmo = lambda t: (r.de(t + 1e-6) - r.de(t - 1e-6)) / 2e-6
    for t, esperado in ((9.9, 1), (10.25, 0.5), (11, 0), (13.9, 0), (14.25, 0.5), (15, 1), (20.25, 0.5), (23.6, 1)):
        assert ritmo(t) == pytest.approx(esperado, abs=1e-5)
    valores = [r.de(k * DT) for k in range(30_000)]
    assert all(b >= a - 1e-12 for a, b in zip(valores, valores[1:]))
    assert r.de(30) == pytest.approx(30 - 4 - 3)             # se pierde de la parada a la marcha


def test_real_es_la_inversa():
    r = TiempoMaquina(DOS)
    for k in range(0, 23_000, 7):
        assert r.de(r.real(k * DT)) == pytest.approx(k * DT, abs=1e-7)
    assert r.real(10.25) == pytest.approx(10 + RAMPA)        # detenida: cuándo se detuvo


def test_detenida_el_tiempo_no_oscila():
    r = TiempoMaquina((Parada(10.1, 12, 13, 14.3), Parada(20.7, 21.7, 22.7, 24.9)))
    for p in r.paradas:
        quietos = {r.de(p.t + RAMPA + 1e-6 + k * DT) for k in range(int((p.marcha - p.t - RAMPA) / DT))}
        assert len(quietos) == 1
        assert r.real(quietos.pop()) == pytest.approx(p.t + RAMPA, abs=1e-6)


def test_paradas_que_no_pueden_ser():
    for mala in ((Parada(10, 10.2, 12, 13),), (Parada(10, 12, 11, 13),), (Parada(10, 12, 13, 12.5),),
                 (Parada(10, 12, 13, 14), Parada(14.2, 16, 17, 18))):
        with pytest.raises(ValueError):
            TiempoMaquina(mala)


def test_tiempo_de_maquina_del_reproductor_al_dia():
    """`datos/tiempo-maquina.json` es lo que compara el test de `plc.ts`."""
    datos = json.loads(DATOS_WEB.read_text(encoding="utf-8"))
    r = TiempoMaquina(tuple(Parada(*p) for p in datos["paradas"]), datos["rampa_s"])
    assert datos["rampa_s"] == RAMPA and len(datos["casos"]) > 100
    for t, tau, paso in datos["casos"]:
        assert r.de(t) == pytest.approx(tau, abs=1e-9) and r.paso(t) == paso


# --- estados de cada estación ------------------------------------------------------------------------

def test_cambios_solo_cuando_cambia_y_la_parada_tapa_todo():
    ahora = [(ESPERA, "a")]
    e = est.Estacion("delta", lambda t: ahora[0])
    e.scan(0, 0, False), e.scan(1, 1, False)
    ahora[0] = (TRABAJANDO, "b")
    e.scan(2, 2, False), e.scan(3, 3, True), e.scan(4, 3, True), e.scan(5, 3, False)
    assert e.cambios == [(0, ESPERA, "a"), (2, TRABAJANDO, "b"), (3, PARADA, "emergencia"), (5, TRABAJANDO, "b")]


def test_vigia_muestra_la_falla_un_rato():
    n = [0]
    v = est.Vigia(("algo", lambda: n[0]))
    assert v(0) is None
    n[0] = 1
    assert v(1) == "algo" and v(1 + T_FALLA - 0.01) == "algo" and v(1 + T_FALLA) is None


def _plc_entrada() -> Entrada:
    return Entrada(Geometria(0.32, 0.44, 0.005, 0.1, 0.0175), {"F1": FormatoNominal(0.06, 0.025, 0.001)}, 3.0)


def test_estados_de_la_entrada():
    plc, haz, sa = _plc_entrada(), NS(estado=False), NS(estado=False)
    puerta, permiso = NS(abierta=True, dobles=0), [True]
    acum, empuja = NS(permiso=lambda: permiso[0], reingreso_pendiente=False, en_camino=0), [False]
    m = est.entrada(plc, [haz, sa], sa, lambda t: empuja[0], puerta, acum)
    assert m(0) == (ESPERA, "sin cajas")
    haz.estado = True
    assert m(1)[0] == TRABAJANDO
    haz.estado = False
    assert m(1 + est.T_SIN_CAJAS - 0.01)[0] == TRABAJANDO and m(1 + est.T_SIN_CAJAS)[0] == ESPERA
    empuja[0] = True
    assert m(5) == (TRABAJANDO, "rechaza una caja")
    empuja[0] = False
    sa.estado, puerta.abierta, permiso[0] = True, False, False
    assert m(6)[0] == TRABAJANDO                             # recién frena: puede ser el paso normal
    assert m(6 + est.T_RETENIDA) == (BLOQUEADA, "C1 no tiene lugar")
    acum.en_camino = 1                                       # queda una caja pasando por la balanza
    assert m(6.6) == (TRABAJANDO, "pesa cajas")
    acum.en_camino = 0
    acum.reingreso_pendiente = True
    assert m(7) == (BLOQUEADA, "vuelve una caja del retorno")
    permiso[0] = True
    assert m(7.1)[0] == TRABAJANDO


@pytest.mark.parametrize("cuenta, motivo", [("sin_confirmar", "no se confirmó"), ("sin_formato", "formato"),
                                            ("ventana_invadida", "dos cajas")])
def test_fallas_de_la_entrada(cuenta, motivo):
    plc = _plc_entrada()
    m = est.entrada(plc, [], None, lambda t: False)
    plc.contadores[cuenta] += 1
    assert m(1)[0] == FALLA and motivo in m(1)[1]
    assert m(1 + T_FALLA)[0] == ESPERA


def test_falla_si_el_empujador_no_habia_vuelto_o_pasan_dos_cajas():
    n, puerta = [0], NS(abierta=True, dobles=0)
    m = est.entrada(_plc_entrada(), [], NS(estado=False), lambda t: False, puerta, None, lambda: n[0])
    n[0] = 1
    assert m(1) == (FALLA, "el empujador no había vuelto")
    puerta.dobles = 1
    assert m(5) == (FALLA, "la compuerta dejó pasar dos cajas")


def _c1():
    pos = tuple(0.17 + 0.2 * k for k in range(12))
    return Acumulacion(0.2, pos, 0.25, 2.5), NS(sin_pista=0, otro_formato=0)


def test_estados_de_c1():
    a, ras = _c1()
    ret = NS(zonas_frenadas=False, t_desvio=-math.inf, ciclo_desvio=0.7, marcha=False, vel=0.0)
    m = est.c1(a, ras, ret)
    assert m(0) == (ESPERA, "sin cajas")
    a.e.cuenta[3] = 1
    assert m(1) == (TRABAJANDO, "acerca cajas al delta")
    a.e.marcha[3] = False
    assert m(2)[0] == TRABAJANDO and m(2 + est.T_RETENIDA) == (BLOQUEADA, "espera que el delta tome")
    ret.t_desvio = 3
    assert m(3.5) == (TRABAJANDO, "manda una caja al retorno") and m(3.8)[0] == BLOQUEADA
    ret.vel = 0.1
    assert m(3.9) == (TRABAJANDO, "acomoda el retorno")
    ret.zonas_frenadas = True
    assert m(4) == (TRABAJANDO, "vuelve una caja del retorno")


@pytest.mark.parametrize("cuenta", ["cuenta_negativa", "entrada_con_zona_ocupada", "salida_por_el_final", "en_camino_corregido"])
def test_fallas_de_c1(cuenta):
    a, ras = _c1()
    m = est.c1(a, ras)
    a.contadores[cuenta] += 1
    assert m(1)[0] == FALLA and m(1 + T_FALLA)[0] == ESPERA


@pytest.mark.parametrize("cuenta", ["sin_pista", "otro_formato"])
def test_falla_de_la_camara_2(cuenta):
    a, ras = _c1()
    m = est.c1(a, ras)
    setattr(ras, cuenta, 1)
    assert m(1) == (FALLA, "la cámara 2 no reconoció una caja")


def test_estados_del_delta():
    p = NS(contadores={"tomas_fallidas": 0}, tarea=None, aviso=False, plan=False, formatos_kit=["F1", "F2", "F3"], en_kit=set())
    p.tarea_en, p.con_plan = lambda t: p.tarea, lambda t: p.plan
    m = est.delta(p)
    assert m(0) == (ESPERA, "faltan F1, F2 y F3")
    p.en_kit = {"F1", "F2"}
    assert m(0) == (ESPERA, "falta F3")
    p.plan = True
    assert m(0) == (ESPERA, "llega otra bandeja")
    p.aviso = True
    assert m(0)[0] == BLOQUEADA
    p.tarea = "lleva F3 al kit"
    assert m(0) == (TRABAJANDO, "lleva F3 al kit")
    p.contadores["tomas_fallidas"] = 1
    assert m(1) == (FALLA, "la ventosa no tomó la caja") and m(1 + T_FALLA)[0] == TRABAJANDO


def _final(c3: list[str]) -> Final:
    f = Final(5, 2, 4, 1, 2, 2.0)
    f.c3 = c3
    return f


def test_estados_de_c3_y_la_cerradora():
    perfil, scara = NS(en_movimiento=lambda t: False), NS(llena=False)
    f = _final(["abierta", "abierta", "", ""])
    c3, ce = est.c3(f, perfil, scara), est.cerradora(f)
    assert c3(0) == (ESPERA, "la caja no está llena") and ce(0) == (ESPERA, "falta una caja llena")
    scara.llena = True
    f.c3 = ["abierta", "abierta", "", "cerrada"]
    assert c3(0)[0] == BLOQUEADA
    f.c3 = ["abierta", "abierta", "abierta", ""]
    assert c3(0) == (ESPERA, "la cerradora no terminó") and not f.c3_puede(True)
    assert not f.cerrar(1.0, True) and ce(1.0)[0] == TRABAJANDO
    assert f.cerrar(3.0, True) and ce(3.0)[0] == BLOQUEADA and f.c3_puede(True)
    f.c3 = ["", "abierta", "", ""]
    assert c3(0) == (ESPERA, "falta una caja armada") and not f.c3_puede(True)
    perfil.en_movimiento = lambda t: True
    assert c3(0)[0] == TRABAJANDO


def test_estados_del_cambio_de_palet():
    tr, pa = NS(en_marcha=False), NS(estado="espera")
    m = est.palets(tr, pa)
    assert m(0) == (ESPERA, "el palet no está completo")
    pa.estado = "salida_ocupada"
    assert m(0)[0] == BLOQUEADA
    pa.estado = "sin_palets"
    assert m(0) == (ESPERA, "no quedan palets vacíos")
    tr.en_marcha = True
    assert m(0)[0] == TRABAJANDO


# --- las estaciones escritas como secuencia ------------------------------------------------------------

@pytest.fixture(scope="module")
def u():
    return cargar(RAIZ / "universos" / "linea-emergencia.json")


def _perfil() -> PerfilIndexado:
    return PerfilIndexado(Indexado(paso=0.36, periodo=1.0, velocidad=0.6, aceleracion=2.0, desfase=0.0, a_demanda=True))


def _girar(sec, desde: float, hasta: float, antes=lambda t: None) -> None:
    for k in range(round(desde / DT), round(hasta / DT)):
        antes(k * DT)
        sec.scan(k * DT)


def test_elevadores_dan_la_vuelta_y_fallan_si_la_bandeja_no_llega():
    c2, vuelta = _perfil(), _perfil()
    el = Elevadores(c2, vuelta, 0.5, 0.2)
    m = est.c2(est.IndexadoC2(c2), el)
    el.tope_baja = True
    _girar(el, 0, 0.1)
    assert el.lista and m(0.1) == (ESPERA, "el kit no está completo")
    c2.arrancar(0.1), el.c2_arranca()
    vistos = []
    _girar(el, 0.1, 5.0, lambda t: vistos.append(el.estado))
    assert list(dict.fromkeys(vistos)) == ["arriba", "cambiando_en_c2", "bajando", "cambiando_en_la_vuelta", "falla"]
    assert m(5.0) == (FALLA, "la bandeja no llegó al tope del elevador que sube") and not el.lista
    with pytest.raises(RuntimeError):
        el.c2_arranca()
    el.tope_sube = el.rearme = True                          # la acomodan y la rearman
    _girar(el, 5.0, 5.0 + 0.6)
    assert el.lista and el.vueltas == 1 and m(5.6)[0] == ESPERA


def test_elevador_que_baja_tambien_falla():
    c2 = _perfil()
    el = Elevadores(c2, _perfil(), 0.5, 0.2)
    _girar(el, 0, 0.01)
    c2.arrancar(0.01), el.c2_arranca()
    _girar(el, 0.01, 0.01 + c2.duracion + T_ARRIMO_MAX + 0.02)
    assert el.motivo_falla == "la bandeja no llegó al tope del elevador que baja" and el.movimientos == []


def test_formadora_falla_sin_vacio_y_sigue_al_rearmarla():
    fo = Formadora(1, lambda n: 0.004 * n, 0.01, 0.5, 0.2, 0.5)
    m = est.secuencia(fo, est.PASOS_FORMADORA)
    _girar(fo, 0, 0.01)
    assert m(0)[0] == BLOQUEADA
    fo.puesto_libre = True
    _girar(fo, 0.01, 1.0)
    assert m(1) == (FALLA, "el carro no tomó la plancha") and fo.planchas == 1 and fo.tomas_fallidas == 1
    fo.tomada = fo.rearme = True
    vistos = []
    _girar(fo, 1.0, 4.0, lambda t: vistos.append(m(t)[1]))
    assert fo.cajas == 1 and fo.planchas == 0
    assert m(4) == (ESPERA, "no quedan planchas")
    assert {"toma una plancha", "lleva la plancha al túnel", "arma la caja"} <= set(vistos)


class _Libre:
    """Un brazo sin límites de alcance: acá se prueba la secuencia, no la cinemática."""

    def ik(self, r, phi, z, giro):
        return r, phi, z, giro


TOMA, DESTINO = Lugar(0.45, 0.3, 0.95, 0.0), Lugar(0.45, 1.0, 0.95, 0.0)


def test_scara_espera_falla_y_encajona():
    sc = Encajonador(_Libre(), TOMA, [DESTINO] * 2, 1.2, 3)
    m = est.secuencia(sc, est.PASOS_SCARA)
    _girar(sc, 0, 0.01)
    assert m(0) == (ESPERA, "falta un kit")
    sc.e.kit = True
    _girar(sc, 0.01, 2.0)
    assert m(0) == (FALLA, "una ventosa no tomó su caja") and sc.sobre_c2
    sc.e.tomadas, sc.rearme = 3, True
    _girar(sc, 2.0, 4.0)
    assert m(0) == (BLOQUEADA, "falta una caja de envío vacía") and not sc.sobre_c2
    sc.e.caja = True

    def apoyan(t):                                           # las cajas apoyan apenas bajan los cilindros
        sc.e.apoyadas = [sc.bajar] * 3
    _girar(sc, 4.0, 15.0, apoyan)
    assert sc.kits == 2 and sc.llena and sc.tomas_fallidas == 1
    assert m(0)[0] == BLOQUEADA                              # tiene otro kit en el aire y la caja está llena
    sc.c3_indexo()
    _girar(sc, 15.0, 15.1)
    assert m(0) == (TRABAJANDO, "lleva el kit a la caja")


def test_paletizador_falla_y_espera_la_salida_y_los_palets():
    pa = Paletizado(_Libre(), TOMA, [DESTINO], 1.2, 1.0)
    m = est.secuencia(pa, est.PASOS_PALETIZADOR)
    _girar(pa, 0, 0.01)
    assert m(0) == (ESPERA, "falta una caja cerrada")
    pa.e.caja = True
    _girar(pa, 0.01, 3.0)
    assert m(0) == (FALLA, "la ventosa no tomó la caja")
    pa.e.tomada = pa.rearme = True
    pa.e.salida_libre = False
    _girar(pa, 3.0, 12.0)
    assert m(0) == (BLOQUEADA, "la salida de palets está ocupada") and not pa.avanzar
    pa.e.salida_libre, pa.e.quedan_palets = True, False
    _girar(pa, 12.0, 12.1)
    assert m(0) == (ESPERA, "no quedan palets vacíos")
    pa.e.quedan_palets, pa.e.caja = True, False
    _girar(pa, 12.1, 13.3)
    assert pa.avanzar and pa.llego and pa.palets == 1 and m(0)[0] == ESPERA


# --- C2 por señales ----------------------------------------------------------------------------------

def test_c2_no_indexa_si_falta_una_condicion():
    libre = {"kit sin tomar": True, "SCARA abajo": True, "elevadores": True}
    perfil = _perfil()
    plc = est.IndexadoC2(perfil, [(n, lambda n=n: libre[n]) for n in libre])
    m = est.c2(plc)
    assert not plc.scan(0.0, False) and m(0.0) == (ESPERA, "el kit no está completo")
    for n in libre:
        libre[n] = False
        assert not plc.scan(0.1, True) and perfil.inicios == [] and m(0.1) == (BLOQUEADA, n)
        libre[n] = True
    assert plc.scan(0.2, True) and perfil.inicios == [0.2] and m(0.3) == (TRABAJANDO, "avanza un puesto")
    assert not plc.scan(0.3, True) and plc.falta == "C2 todavía se mueve"
    assert perfil.inicios == [0.2]


# --- pendientes de la auditoría de F2 --------------------------------------------------------------------

def test_pesaje_interrumpido_se_rechaza_aunque_el_peso_este_bien():
    for cuando in (range(520, 560), range(640, 660)):        # entrando a la balanza; en la ventana
        plc = _plc_entrada()
        for k in range(2000):
            t = k * DT
            frente = 0.5 * (t - 0.5)
            plc.en_parada = k in cuando
            plc.scan(t, 0 <= frente < 0.06, 0.32 <= frente < 0.38, "F1" if k == 300 else None, 0.025, 0.5 * t)
        c = plc.contadores
        assert (c["pesadas"], c["rechazadas"], c["pesaje_interrumpido"], c["disparos"]) == (1, 1, 1, 1)
        assert c["ventana_invadida"] == 0                    # no cuenta como defecto ni como anomalía


def test_la_cuenta_en_camino_se_corrige_sola():
    a = Acumulacion(0.2, tuple(0.17 + 0.2 * k for k in range(12)), 0.25, 2.5, t_transito=5.0)
    libres = [False] * 12
    a.scan(0.0, False, libres)
    a.liberada()                                             # una caja que nunca llega
    for t in (0.1, 5.0):
        a.scan(t, False, libres)
        assert a.en_camino == 1
    a.scan(5.2, False, libres)
    assert a.en_camino == 0 and a.contadores["en_camino_corregido"] == 1


def test_una_rechazada_vuelve_del_retorno_como_rechazada_y_una_sin_ver_no_tapa():
    c1 = NS(nombre="c1", desde=(0.0, 0.0), direccion=(1.0, 0.0), largo=3.0, avance=lambda p: float(p[0]))
    r = Rastreo([c1])
    mala = r.reingreso(0.0, "F1", 0.06, (1.0, 0.0), 0.0, aceptada=False)
    assert mala.aceptada is False and mala.empuje_resuelto
    adelante = r.captura(0.0, "F1", 0.06, (0.9, 0.0), 0.0)   # la cámara no la ve
    atras = r.captura(0.0, "F2", 0.08, (0.5, 0.0), 0.0)
    assert r.recaptura("F2", (0.51, 0.0), 0.0, 0.05) is atras
    assert atras.vista_c1 and not adelante.vista_c1 and r.sin_pista == r.otro_formato == 0


# --- tabla de E/S ----------------------------------------------------------------------------------------

def test_tabla_de_es_al_dia():
    assert (RAIZ / "docs" / "tabla-es.md").read_text(encoding="utf-8") == tabla_md()
    assert {s.estacion for s in SENALES} == {"general", *ESTACIONES}


def test_registro_guarda_flancos_y_rechaza_lo_que_no_esta():
    v = [False]
    r = Registro([(["s0", "s1"], lambda: [v[0], False])])
    for t, x in enumerate((False, True, True, False, True)):
        v[0] = x
        r.scan(t)
    assert r.flancos == {"s0": [1, 3, 4], "s1": []}
    uno = lambda: [False]
    for mala in ([(["inventada"], uno)], [(["celda_carga"], uno)], [(["s0"], uno), (["s0"], uno)], [(["s0", "s1"], uno)]):
        with pytest.raises(ValueError):
            Registro(mala)


# --- la línea simulada, con tres paradas -----------------------------------------------------------------------

TRASLADO, INDEXADO, PESAJE = (Parada(t, t + 1.6, t + 1.8, t + 2.0) for t in (14.3, 18.3, 21.24))


def _universo(u):
    return dataclasses.replace(u, duracion=30.0, paradas=(TRASLADO, INDEXADO, PESAJE))


def _bytes_otra_vez() -> bytes:
    return armar_linea(correr_linea(_universo(cargar(RAIZ / "universos" / "linea-emergencia.json")))).a_bytes()


@pytest.fixture(scope="module")
def resultado(u):
    with ProcessPoolExecutor(1) as otro:
        repetida = otro.submit(_bytes_otra_vez)
        q = Quietud(_universo(u).paradas)
        r = correr_linea(_universo(u), observador=q)
        return {"r": r, "quietud": q, "bytes": armar_linea(r).a_bytes(), "repetida": repetida.result()}


def _llevando(eventos, t: float) -> bool:
    """Con (t, tipo) alternados: si en `t` la ventosa tiene algo."""
    previos = [tipo for x, tipo in eventos if x <= t]
    return bool(previos) and previos[-1] == "toma"


def test_las_paradas_caen_donde_se_quiere(resultado):
    """Si la línea cambia de tiempos, hay que elegir otros instantes: sin esto, lo demás no prueba nada."""
    r = resultado["r"]
    assert _llevando([(e["t"], e["tipo"]) for e in r.eventos_delta], TRASLADO.t)
    scara = next(x for x in r.final.robots if x.nombre == "scara")
    assert _llevando([(t, tipo) for t, tipo, _ in scara.eventos], TRASLADO.t)
    dur = PerfilIndexado(r.universo.cintas["c2"].indexado).duracion
    tm = r.reloj.de(INDEXADO.t)
    assert any(t0 + 0.05 < tm < t0 + dur - 0.3 for t0 in r.inicios_indexado["c2"])
    s1 = [e["t"] for e in r.eventos if e["tipo"] == "s1" and e["valor"] == 0]
    pesajes = [e["t"] for e in r.eventos if e["tipo"] == "pesaje"]
    assert any(a <= PESAJE.t < next(p for p in pesajes if p > a) for a in s1 if a <= PESAJE.t and pesajes[-1] > a)


def test_frenada_no_se_mueve_nada_ni_al_rearmar(resultado):
    q = resultado["quietud"]                                 # mira desde que frenó hasta que se da marcha
    assert q.maquinas_mm < QUIETA_MM, q.cual
    assert q.cajas < 1e-3


def test_la_parada_no_pierde_cajas_ni_rompe_los_kits(resultado):
    r = resultado["r"]
    c = r.contadores
    assert c["perdidas"] == c["delta_tomas_fallidas"] == c["final_tomas_fallidas"] == 0
    for p in r.universo.paradas:
        assert not any(p.t + RAMPA < e["t"] < p.marcha for e in r.eventos_delta)
    assert [k for k in r.kits if k["t"] > PESAJE.marcha]
    for k in r.kits:
        assert sorted(x["formato"] for x in k["cajas"]) == ["F1", "F2", "F3"]
        for x in k["cajas"]:
            assert math.hypot(*x["error"]) < 2e-3 and abs(math.degrees(x["giro"])) < 1


def test_el_pesaje_de_la_parada_va_a_rechazo_y_a_la_tolva(resultado):
    r = resultado["r"]
    interrumpidos = [e for e in r.eventos if e["tipo"] == "pesaje" and e.get("interrumpida")]
    assert len(interrumpidos) == r.contadores["plc_pesaje_interrumpido"] >= 1
    assert any(PESAJE.t <= e["t"] <= PESAJE.marcha + RAMPA for e in interrumpidos)
    assert not any(e["aceptada"] for e in interrumpidos)
    assert r.contadores["plc_sin_confirmar"] == 0 and r.contadores["aceptadas_en_tolva"] == 0


SUELTA = [n for n in ESTACIONES if n not in ("volteador", "agrupadora", "tunel", "revision", "puestos", "torre", "apilador")]      # las de una línea con cajas sueltas y acostadas


def test_estados_durante_las_paradas(resultado):
    r = resultado["r"]
    assert [e.nombre for e in r.estaciones] == SUELTA
    for e in r.estaciones:
        ts = [t for t, *_ in e.cambios]
        assert ts == sorted(ts) and ts[0] == 0
        assert not any(estado == FALLA for _, estado, _ in e.cambios)
        for k in range(300):
            t = 0.05 + k * 0.1
            estado = e.cambios[bisect.bisect_right(ts, t) - 1][1]
            assert (estado == PARADA) == any(p.t <= t < p.marcha for p in r.universo.paradas), (e.nombre, t)


def test_guion_con_plc_se_repite_y_vuelve_igual(resultado):
    assert resultado["bytes"] == resultado["repetida"]
    plc = Guion.de_bytes(resultado["bytes"]).encabezado["plc"]
    assert plc["paradas"] == [[p.t, p.suelta, p.rearme, p.marcha] for p in (TRASLADO, INDEXADO, PESAJE)]
    assert plc["rampa_s"] == RAMPA and [e["nombre"] for e in plc["estaciones"]] == SUELTA
    for s in plc["senales"]:
        assert POR_NOMBRE[s["nombre"]].clase in GRABADAS and s["flancos"] == sorted(s["flancos"])
    emergencia = next(s for s in plc["senales"] if s["nombre"] == "emergencia")["flancos"]
    assert emergencia == pytest.approx([x for p in (TRASLADO, INDEXADO, PESAJE) for x in (p.t, p.suelta)], abs=2 * DT)
