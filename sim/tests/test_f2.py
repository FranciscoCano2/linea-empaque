"""Tests de F2: cinemática y trayectorias del delta, compuerta, zonas de C1, planificador, C2 a
demanda, guion v5 y determinismo.

La simulación es `f2-corto` recortado a 40 s. El planificador se prueba además sobre una planta
de juguete, en una dimensión y sin física, con secuencias armadas a mano.
"""

from __future__ import annotations

import base64
import dataclasses
import json
import math
from collections import Counter

import numpy as np
import pytest

from linea.cinematica.delta import FueraDeAlcance
from linea.cinematica.trayectoria import Limites, Marco, Seguimiento, Trayectoria, trasladar
from linea.escena import disposicion as disp_mod
from linea.escena.generador import secuencia_linea
from linea.escena.linea import correr_linea
from linea.escena.universo import RAIZ, cargar
from linea.guion.formato import VERSION_LINEA, Guion, _claves_de, _ejes_de, armar_linea
from linea.plc.acumulacion import Acumulacion
from linea.plc.compuerta import Compuerta
from linea.plc.planificador import Planificador
from linea.plc.rastreo import Rastreo
from linea.plc.retorno import CajaRetorno, Retorno

DATOS_WEB = RAIZ / "web" / "src" / "reproductor" / "datos" / "delta.json"


@pytest.fixture(scope="module")
def u():
    return cargar(RAIZ / "universos" / "f2-corto.json")


@pytest.fixture(scope="module")
def disp(u):
    return disp_mod.cargar(u.disposicion)


@pytest.fixture(scope="module")
def resultado(u):
    return correr_linea(dataclasses.replace(u, duracion=40.0))


@pytest.fixture(scope="module")
def guion(resultado):
    return armar_linea(resultado)


# --- IK y FK -----------------------------------------------------------------------------------

def _puntos_de_la_zona(dl, n: int, semilla: int = 1) -> np.ndarray:
    rng = np.random.default_rng(semilla)
    r, a = dl.zona_radio * np.sqrt(rng.random(n)), rng.random(n) * 2 * np.pi
    z = dl.zona_z[0] + rng.random(n) * (dl.zona_z[1] - dl.zona_z[0])
    return np.column_stack([dl.base[0] + r * np.cos(a), dl.base[1] + r * np.sin(a), z])


def test_ik_fk_ida_y_vuelta_en_toda_la_zona(disp):
    dl = disp.delta
    borde = [[dl.base[0] + dl.zona_radio * math.cos(a), dl.base[1] + dl.zona_radio * math.sin(a), z]
             for a in np.linspace(0, 2 * np.pi, 73) for z in dl.zona_z]
    tcps = np.vstack([_puntos_de_la_zona(dl, 3000), borde])
    ths = np.array([dl.ik(p) for p in tcps])                 # `ik` verifica los límites articulares
    vuelta = np.array([dl.fk(th) for th in ths])
    assert np.abs(vuelta - tcps).max() < 1e-9
    lote = dl.fk_lote(ths) + dl.base - np.array([0, 0, dl.largo_ventosa])
    assert np.abs(lote - tcps).max() < 1e-9


def test_fk_respeta_los_largos(disp):
    """La FK contra la geometría, sin pasar por la IK: cada antebrazo mide lo que tiene que medir."""
    dl = disp.delta
    for th in np.radians([[10, 10, 10], [0, 40, 60], [55, 20, -10]]):
        p, codos = dl.fk_plataforma(th), dl.codos(th)
        rotulas = p + dl.radio_plataforma * np.column_stack([np.cos(dl.phis), np.sin(dl.phis), np.zeros(3)])
        assert np.linalg.norm(rotulas - codos, axis=1) == pytest.approx(np.full(3, dl.antebrazo), abs=1e-12)
        assert p[2] < codos[:, 2].min()                       # la solución de abajo


def test_ik_fuera_de_alcance_y_limites(disp):
    dl = disp.delta
    x, y = dl.base[0], dl.base[1]
    with pytest.raises(FueraDeAlcance, match="no llega"):
        dl.ik([x + 2.0, y, 0.9])
    with pytest.raises(FueraDeAlcance, match="no llega"):
        dl.ik([x, y, dl.base[2] - 2.0])
    # llega, pero pasando un límite articular: muy cerca de la base, los brazos tienen que subir de más
    alto = [x, y, dl.base[2] - 0.60]
    assert dl.fk(dl.ik(alto, verificar=False)) == pytest.approx(alto, abs=1e-9)
    with pytest.raises(FueraDeAlcance, match="fuera de"):
        dl.ik(alto)


# --- trayectorias --------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def ciclo(disp):
    """Toma de una caja que avanza con C1 y dejada en la bandeja."""
    lim = Limites()
    x, y = disp.delta.base[0], disp.delta.base[1]
    caja = Marco(np.array([x - 0.25, 0.0]), np.array([0.25, 0.0]), 0.0)
    reposo = (x, y + 0.25, 0.90, 0.0)
    toma = trasladar(0.0, Marco.quieto(*reposo[:2]), reposo[2], 0.0, caja, 0.84, 0.03, lim, despegue=(0.0, lim.despegue))
    seguir = Seguimiento(toma.t1, toma.t1 + 0.06, caja, 0.84, 0.03)
    llevar = trasladar(seguir.t1, caja, 0.84, 0.03, Marco.quieto(x + 0.1, y + 0.25), 0.855, math.pi / 2, lim)
    tray = Trayectoria(reposo)
    for tr in (toma, seguir, llevar):
        tray.agregar(tr)
    return lim, caja, toma, seguir, llevar, tray


def test_trayectoria_continua_hasta_la_aceleracion(ciclo):
    _, _, toma, seguir, llevar, _ = ciclo
    e = 1e-7
    for tr in (toma, llevar):
        # en las uniones de adentro, lo de un lado y lo del otro; en las puntas, contra el tramo vecino
        for t in (tr.t_h0, tr.t_h1, tr.t0 + tr.t_sube, tr.t_baja0):
            p, v, a, psi = tr.muestras([t - e, t + e])
            assert np.abs(p[1] - p[0]).max() < 1e-5
            assert np.abs(v[1] - v[0]).max() < 1e-4
            assert np.abs(a[1] - a[0]).max() < 0.05
    for t, antes, despues in ((toma.t1, toma, seguir), (seguir.t1, seguir, llevar)):
        for x, y, tol in zip(antes.muestras(t), despues.muestras(t), (1e-9, 1e-9, 1e-6, 1e-12)):
            assert np.abs(np.asarray(x) - np.asarray(y)).max() < tol
    p, v, a, _ = toma.muestras(toma.t0)                      # sale quieta y sin saltar
    assert np.abs(v).max() < 1e-12 and np.abs(a).max() < 1e-9


def test_velocidad_y_aceleracion_son_las_derivadas(ciclo):
    _, _, toma, _, llevar, _ = ciclo
    h = 1e-5
    for tr in (toma, llevar):
        t = np.linspace(tr.t0 + 2 * h, tr.t1 - 2 * h, 400)
        p, v, a, _ = tr.muestras(t)
        pm, vm = tr.muestras(t - h)[:2]
        pp, vp = tr.muestras(t + h)[:2]
        assert np.abs((pp - pm) / (2 * h) - v).max() < 1e-4
        assert np.abs((vp - vm) / (2 * h) - a).max() < 1e-1


def test_trayectoria_respeta_los_limites_del_tcp(ciclo):
    lim, _, toma, _, llevar, _ = ciclo
    for tr in (toma, llevar):
        _, v, a, _ = tr.muestras(np.arange(tr.t0, tr.t1, 1e-4))
        assert np.linalg.norm(v, axis=1).max() <= lim.v_max * 1.001
        assert np.linalg.norm(a, axis=1).max() <= lim.a_max * 1.001


def test_enganche_a_una_caja_en_movimiento(ciclo):
    lim, caja, toma, seguir, llevar, tray = ciclo
    p, v, psi = tray.estado(toma.t1)
    assert p[:2] == pytest.approx(caja.punto(toma.t1), abs=1e-9)
    assert v == pytest.approx([0.25, 0.0, 0.0], abs=1e-9) and psi == pytest.approx(0.03)
    # baja derecho sobre la caja y, ya tomada, sube derecho siguiéndola
    for t in np.linspace(toma.t_h1, llevar.t_h0, 50):
        assert tray.estado(t)[0][:2] == pytest.approx(caja.punto(t), abs=1e-9)
    assert llevar.muestras(llevar.t_h0)[0][0, 2] >= 0.84 + lim.despegue - 1e-6
    # la versión de un instante da lo mismo que la de arreglos
    for tr in (toma, seguir, llevar):
        for t in np.linspace(tr.t0, tr.t1, 37):
            pa, va, _, psa = tr.muestras(t)
            pu, vu, psu = tr.uno(t)
            assert np.array(pu) == pytest.approx(pa[0], abs=1e-12) and np.array(vu) == pytest.approx(va[0], abs=1e-11)
            assert psu == pytest.approx(psa[0], abs=1e-12)


def test_trayectoria_no_admite_saltos(ciclo):
    _, caja, toma, _, _, _ = ciclo
    tray = Trayectoria((*toma.desde.p0, toma.z0, 0.0))
    tray.agregar(toma)
    with pytest.raises(ValueError, match="no empieza donde"):
        tray.agregar(Seguimiento(toma.t1, toma.t1 + 0.1, caja, 0.80, 0.03))
    with pytest.raises(ValueError, match="se solapan"):
        tray.agregar(Seguimiento(toma.t1 - 0.1, toma.t1, caja, 0.84, 0.03))


# --- compuerta -----------------------------------------------------------------------------------

def _pasar(c: Compuerta, eventos: list[tuple[float, bool, bool]], hasta: float, permiso=lambda t: True) -> None:
    """Corre la compuerta a 1 ms con los haces (sa, s0) que valen desde cada instante."""
    for k in range(int(round(hasta * 1000))):
        t = k / 1000
        sa, s0 = next(((a, b) for te, a, b in reversed(eventos) if te <= t), (False, False))
        c.scan(t, sa, s0, permiso(t))


def test_compuerta_con_periodo_cero_queda_abierta():
    c = Compuerta(0.0, 0.05)
    _pasar(c, [(0.1, True, False), (0.2, True, True), (0.4, False, False), (0.5, True, True), (0.7, False, False)], 1.0)
    assert c.movimientos == [] and c.liberaciones == 2 and c.dobles == 0


def test_compuerta_retiene_hasta_el_periodo():
    c = Compuerta(0.9, 0.05, adelanto=0.145)
    # una caja libera s0 a los 0,4 s; la siguiente llega a sa a los 0,6 s y corta s0 cuando la dejan
    _pasar(c, [(0.1, True, False), (0.2, True, True), (0.35, False, True), (0.4, False, False), (0.6, True, False),
               (1.1, True, True), (1.3, False, True), (1.35, False, False)], 1.6)
    assert [k for _, k in c.movimientos[:3]] == [0, 1, 0]
    assert c.movimientos[0][0] == pytest.approx(0.4, abs=2e-3)          # recién con los dos haces libres
    assert c.movimientos[1][0] == pytest.approx(0.2 + 0.9 - 0.145, abs=2e-3)
    assert c.liberaciones == 2 and c.dobles == 0


def test_compuerta_no_baja_sobre_una_caja():
    c = Compuerta(0.9, 0.05)
    _pasar(c, [(0.1, True, True)], 0.8)                      # algo debajo todo el tiempo
    assert c.movimientos == []


def test_compuerta_cierra_en_el_hueco_y_cuenta_la_doble():
    c = Compuerta(0.9, 0.05)
    _pasar(c, [(0.1, True, True), (0.3, True, False)], 0.5)  # la cola pegada nunca libera sa
    assert c.movimientos == [(pytest.approx(0.3, abs=2e-3), 0)]
    c = Compuerta(0.9, 0.05)
    _pasar(c, [(0.1, True, True), (0.3, True, False), (0.31, True, True)], 0.5)
    assert c.liberaciones == 2 and c.dobles == 1


def test_compuerta_espera_el_permiso_de_c1():
    c = Compuerta(0.9, 0.05)
    _pasar(c, [], 3.0, permiso=lambda t: not 0.5 <= t < 2.0)
    assert [(round(t, 2), k) for t, k in c.movimientos] == [(0.5, 0), (2.0, 1)]


# --- zonas de C1 ---------------------------------------------------------------------------------

def _zonas(zona_reingreso=None) -> Acumulacion:
    return Acumulacion(0.125, tuple(0.125 * (k + 1) - 0.03 for k in range(12)), 0.25, 2.5, zona_reingreso)


def test_zona_frenada_por_el_reingreso_no_cuenta_pases():
    """El pase falso de la decisión 25: el haz se libera un instante mientras la caja se acomoda."""
    a = _zonas(2)
    a.forzar(range(4), True)
    a.reingresar(2)
    con, sin = [k == 2 for k in range(12)], [False] * 12
    for t, s in ((0.0, con), (0.1, sin), (0.2, con)):
        a.scan(t, False, s)
    assert a.e.cuenta[2] == 1 and a.e.cuenta[3] == 0 and a.contadores["flancos_en_reingreso"] == 1
    a.forzar(range(4), False)
    a.scan(0.3, False, sin)                                  # ya suelta, el flanco sí es un pase
    assert a.e.cuenta[2] == 0 and a.e.cuenta[3] == 1


def test_permiso_guarda_las_zonas_del_reingreso():
    a = _zonas(2)
    a.e.cuenta = [0] * 5 + [1] * 7
    assert a.reserva == 5 and not a.permiso()                # quedarían 4 vacías
    a.e.cuenta[5] = 0
    assert a.permiso()
    a.reingreso_pendiente = True
    assert not a.permiso()


# --- cinta de retorno ------------------------------------------------------------------------------

class _Recta:
    largo = 1.31


def _retorno(cajas_s: list[float]) -> tuple[Retorno, Acumulacion]:
    a = _zonas(2)
    r = Retorno(_Recta(), 1.0, 0.25, 2.5, 0.71, 0.71, 0.1, 0.1, 2, a)
    r.cajas = [CajaRetorno("F1", 0.06, 0.1, k, s) for k, s in enumerate(cajas_s)]
    return r, a


def _girar(r: Retorno, a: Acumulacion, desde: float, hasta: float, devolver) -> list[tuple[float, str]]:
    out = []
    for k in range(int(round(desde * 1000)), int(round(hasta * 1000))):
        t = k / 1000
        r.devolver = devolver(t)
        x = r.scan(t)
        if x is not None:
            out.append((t, x[0]))
        a.scan(t, False, [False] * 12)
        a.avanzar(0.001)
        r.avanzar(0.001)
    return out


def test_reingreso_frena_dispara_y_suelta():
    r, a = _retorno([1.03])                                  # ya en la posición de espera
    disparos = _girar(r, a, 0.0, 2.0, lambda t: t < 0.5)
    assert [n for _, n in disparos] == ["reingreso"] and disparos[0][0] == pytest.approx(0.25 / 2.5, abs=3e-3)
    assert not any(a.e.forzada) and all(a.e.marcha[k] for k in range(4)) and a.permiso()
    assert a.e.cuenta[2] == 1 and r.cajas == []


def test_reingreso_empezado_no_queda_a_medias():
    """El planificador deja de pedirlo entre que el PLC frena las zonas y sale el empujador."""
    r, a = _retorno([1.03])
    disparos = _girar(r, a, 0.0, 2.0, lambda t: t < 0.05)
    assert [n for _, n in disparos] == ["reingreso"] and disparos[0][0] < 0.2
    assert not any(a.e.forzada) and a.permiso()


def test_reingreso_pedido_sin_lugar_se_puede_cancelar():
    r, a = _retorno([1.03])
    a.e.cuenta[1] = 1                                        # una caja en las zonas del reingreso
    assert _girar(r, a, 0.0, 1.0, lambda t: True) == [] and not a.permiso()
    assert _girar(r, a, 1.0, 1.01, lambda t: False) == [] and a.permiso() and not any(a.e.forzada)


def test_desvio_espera_al_retorno_quieto_y_descuenta_al_volver():
    r, a = _retorno([])
    a.e.cuenta[11] = 1
    assert r.puede_desviar(0.0)
    r.pedir_desvio(CajaRetorno("F2", 0.08, 0.12, 9, 0.1))
    assert _girar(r, a, 0.0, 0.70, lambda t: False) == [(0.0, "desvio")]
    assert a.e.cuenta[11] == 1 and not r.puede_desviar(0.69)      # la paleta todavía no volvió
    _girar(r, a, 0.70, 0.75, lambda t: False)
    assert a.e.cuenta[11] == 0


def test_retorno_lleno():
    r, _ = _retorno([1.03, 0.1])                             # la primera no avanza más y la última tapa la caída
    assert r.lleno() and not r.puede_desviar(5.0)
    r.mirar(set(), True)
    assert r.devolver
    r.mirar(set(), False)
    assert not r.devolver
    r.mirar({"F1"}, False)
    assert r.devolver


# --- planificador, con secuencias armadas a mano ---------------------------------------------------

class PlantaDeJuguete:
    """C1 en una dimensión: las cajas siguen a su zona, la ventosa siempre agarra, C2 siempre lista.
    `giradas`: con cuánto giro entra cada una (por su orden en la secuencia)."""

    DT = 0.005

    def __init__(self, disp, celda, secuencia: list[str], giradas: dict[int, float] | None = None):
        acu = disp.acumuladoras["c1"]
        self.c1 = disp.recta("c1")
        self.zonas = [disp.cintas[n] for n in acu.zonas]
        self.acum = Acumulacion(self.c1.largo / len(acu.zonas), acu.pos_sensores, celda.v_c1, acu.rampa)
        self.rastreo = Rastreo(self.zonas, tope=self.c1.largo, recta=self.c1, acumula=acu.zonas)
        self.plan = Planificador(celda, self.acum)
        self.faltan, self.cajas = list(secuencia), []        # [pista, s]
        self.enc = {z.nombre: 0.0 for z in self.zonas}
        self.celda, self.k, self.kits, self.vacio = celda, 0, [], False
        self.giros = [(giradas or {}).get(k, 0.0) for k in range(len(secuencia))]

    def _medio(self, pi) -> float:
        """Media extensión de la caja a lo largo de C1, tal como la ven los haces."""
        return (pi.largo * abs(math.cos(pi.giro)) + self.celda.anchos[pi.formato] * abs(math.sin(pi.giro))) / 2

    def correr(self, dur: float) -> "PlantaDeJuguete":
        for _ in range(int(round(dur / self.DT))):
            self._paso()
        return self

    def _paso(self) -> None:
        t, a, c1 = self.k * self.DT, self.acum, self.c1
        entra = False
        if self.faltan and a.permiso() and a.e.cuenta[0] == 0 and all(s > 0.2 for _, s in self.cajas):
            f = self.faltan.pop(0)
            s = self.celda.largos[f] / 2 + 0.001
            pi = self.rastreo.captura(t, f, self.celda.largos[f], c1.desde + c1.direccion * s, self.giros.pop(0), caja_id=self.k)
            pi.aceptada = pi.vista_c1 = True
            self.cajas.append([pi, s])
            a.liberada()
            entra = True
        if entra:
            a.scan(t, True, list(a.e.sensor))                # corta s3 y lo libera
        a.scan(t, False, [any(abs(s - p) <= self._medio(pi) for pi, s in self.cajas) for p in a.pos])
        medias = a.avanzar(self.DT)
        for caja in self.cajas:
            caja[1] += medias[min(int(caja[1] / a.largo_zona), a.n - 1)] * self.DT
        for z, v in zip(self.zonas, medias):
            self.enc[z.nombre] += v * self.DT
        self.rastreo.scan(self.enc, t)
        self.rastreo.medir_cola(t, [(pi.formato, c1.desde + c1.direccion * s, pi.giro) for pi, s in self.cajas], 0.035)
        listo = self.plan.kit_listo(t)
        self.vacio = self.plan(t, self.rastreo, self.vacio, listo).vacio
        if listo:
            self.kits.append(t)
        self.cajas = [x for x in self.cajas if x[0] in self.rastreo.pistas]
        self.k += 1


@pytest.fixture(scope="module")
def celda(resultado):
    return resultado.planificador.celda


def test_planificador_arma_kits_en_orden(disp, celda):
    p = PlantaDeJuguete(disp, celda, ["F1", "F2", "F3"] * 3).correr(40)
    c = p.plan.contadores
    assert len(p.kits) == 3 and c["tomas"] == 9 and c["tomas_fallidas"] == 0
    assert c["al_pulmon"] == 0 and p.plan.pulmon == [None] * 5
    assert p.acum.contadores["cuenta_negativa"] == 0 and sum(p.acum.e.cuenta) == 0


SOBRAN_F1 = ["F1"] * 6 + ["F2", "F3"]          # una F1 va al kit; las otras cinco llenan el alcance del delta


def test_planificador_usa_el_pulmon_para_destrabar(disp, celda):
    p = PlantaDeJuguete(disp, celda, SOBRAN_F1).correr(40)
    c = p.plan.contadores
    assert len(p.kits) == 1
    assert 1 <= c["al_pulmon"] <= 2 and "F1" in p.plan.pulmon
    assert not p.faltan


def test_sin_pulmon_la_misma_secuencia_se_traba(disp, celda):
    p = PlantaDeJuguete(disp, dataclasses.replace(celda, lugares_pulmon=()), SOBRAN_F1).correr(40)
    assert p.kits == [] and p.plan.en_kit == {"F1"} and len(p.cajas) == 7


def test_planificador_retoma_del_pulmon(disp, celda):
    p = PlantaDeJuguete(disp, celda, SOBRAN_F1 + ["F2", "F3"]).correr(50)
    c = p.plan.contadores
    assert len(p.kits) == 2 and c["del_pulmon"] >= 1
    assert c["tomas"] == 6 + c["al_pulmon"] + len(p.plan.en_kit)      # el tercer kit quedó empezado


# --- la línea simulada -----------------------------------------------------------------------------

def test_tandas_balanceadas(u):
    cajas = secuencia_linea(u.generador, u.formatos, 0.2, 600)
    for k in range(0, len(cajas) - 30, 30):
        assert Counter(c.formato for c in cajas[k:k + 30]) == {"F1": 10, "F2": 10, "F3": 10}


def test_kits_completos_y_en_su_lugar(resultado):
    assert len(resultado.kits) >= 4
    for k in resultado.kits:
        assert sorted(c["formato"] for c in k["cajas"]) == ["F1", "F2", "F3"]
        for c in k["cajas"]:
            assert math.hypot(*c["error"]) < 2e-3 and abs(math.degrees(c["giro"])) < 1
    c = resultado.contadores
    assert c["perdidas"] == 0 and c["delta_tomas_fallidas"] == 0 and c["compuerta_dobles"] == 0
    assert c["zonas_cuenta_negativa"] == 0 and c["zonas_salida_por_el_final"] == 0


def test_c2_indexa_solo_con_el_kit_completo(resultado):
    inicios = resultado.inicios_indexado["c2"]
    assert len(inicios) == resultado.planificador.contadores["kits"] == len(resultado.kits)
    sueltas = [ev["t"] for ev in resultado.eventos_delta if ev["tipo"] == "suelta"]
    for t0, t in zip([0.0, *inicios], inicios):
        assert sum(t0 < s <= t for s in sueltas) >= 3


# --- guion v5 --------------------------------------------------------------------------------------

def test_guion_v5_con_delta_ida_y_vuelta(resultado, guion):
    datos = guion.a_bytes()
    h = Guion.de_bytes(datos)
    assert h.encabezado == guion.encabezado and h.encabezado["version"] == VERSION_LINEA
    assert np.array_equal(h.claves, guion.claves) and np.array_equal(h.claves_delta, guion.claves_delta)
    assert h.a_bytes() == datos and len(datos) / 1e6 / (40 / 60) < 0.5
    with pytest.raises(ValueError, match="cortado"):
        Guion.de_bytes(Guion(h.encabezado, h.claves[:-1], h.claves_delta).a_bytes())


def test_guion_reproduce_el_delta(resultado, guion, disp):
    """Interpolando entre claves, la plataforma queda a menos de media tolerancia (más el redondeo)."""
    k, q = resultado.delta_pasos, resultado.delta_q
    c = guion.claves_delta
    i = np.column_stack([np.interp(k, c["paso"], c["q"][:, j].astype(float)) for j in range(4)])
    e = np.linalg.norm(disp.delta.fk_lote(i[:, :3]) - disp.delta.fk_lote(q[:, :3]), axis=1)
    assert e.max() < 0.25e-3 + 0.02e-3


def test_misma_corrida_mismo_guion(u):
    corta = dataclasses.replace(u, duracion=12.0)
    assert armar_linea(correr_linea(corta)).a_bytes() == armar_linea(correr_linea(corta)).a_bytes()


# --- lo que comparte con el reproductor --------------------------------------------------------------

def datos_para_la_web(disp) -> dict:
    """Poses del delta y un guion v5 chico, para que los tests de la web comparen con Python."""
    dl = disp.delta
    casos = []
    for i, tcp in enumerate(_puntos_de_la_zona(dl, 12, semilla=7)):
        th, giro = dl.ik(tcp), -1.2 + 0.2 * i
        poses = dl.poses(th, giro)
        casos.append({"q": [*th.tolist(), giro], "poses": [[*p.tolist(), *np.roll(q, -1).tolist()] for n in disp_mod.PIEZAS_DELTA
                                                           for p, q in [poses[n]]]})
    res = {"t_s": 0.001, "pos_m": 1e-5, "eje": 1e-5}
    claves = _claves_de([np.array(x) for x in ([0, 250, 90000, 10, 70010], [0, -300, 7, 440000, -5], [1, 2, 3, 4, 70000],
                                               [83000, 82000, 0, -10000, 1], [32767, 32767, 23170, 0, -32767], [0] * 5, [0] * 5,
                                               [0, 0, 23170, 32767, 1])], res)
    ejes = _ejes_de([np.array(x) for x in ([0, 7, 599999], [1, -2, 117591], [0, 0, 300], [5, 6, -7], [-314159, 0, 314159])], res)
    enc = {"version": VERSION_LINEA, "resolucion": res, "duracion_s": 90, "delta": {"claves": 3, "paso_s": 0.001},
           "piezas": [{"id": 0, "aparece_s": 0, "desaparece_s": 90, "claves": 3}, {"id": 1, "aparece_s": 0.01, "desaparece_s": 70.01, "claves": 2}]}
    g = Guion(enc, claves, ejes)
    return {
        "medidas": {"base": list(map(float, dl.base)), "giro_base": dl.giro_base, "radio_base": dl.radio_base,
                    "radio_plataforma": dl.radio_plataforma, "brazo": dl.brazo, "antebrazo": dl.antebrazo, "separacion": dl.separacion},
        "casos": casos,
        "guion_b64": base64.b64encode(g.a_bytes()).decode(),
        "claves": [[float(c["t"]), *map(float, c["p"]), *map(int, c["q"])] for c in claves],
        "ejes": [[int(c["paso"]), *map(float, c["q"])] for c in ejes],
    }


def test_datos_de_la_web_al_dia(disp):
    """Si cambia la FK o el formato, este test falla y hay que regenerar el archivo:
    `python -c "import sys; sys.path[:0]=['sim','sim/tests']; import test_f2; test_f2.escribir_datos_web()"`"""
    guardado, ahora = json.loads(DATOS_WEB.read_text(encoding="utf-8")), datos_para_la_web(disp)
    assert guardado["medidas"] == ahora["medidas"]
    for a, b in zip(guardado["casos"], ahora["casos"], strict=True):
        assert np.array(a["poses"]) == pytest.approx(np.array(b["poses"]), abs=1e-12)
    g = Guion.de_bytes(base64.b64decode(guardado["guion_b64"]))
    h = Guion.de_bytes(base64.b64decode(ahora["guion_b64"]))
    assert np.array_equal(g.claves, h.claves) and np.array_equal(g.claves_delta, h.claves_delta)


def escribir_datos_web() -> None:
    disp = disp_mod.cargar(cargar(RAIZ / "universos" / "f2-corto.json").disposicion)
    DATOS_WEB.parent.mkdir(parents=True, exist_ok=True)
    DATOS_WEB.write_text(json.dumps(datos_para_la_web(disp)) + "\n", encoding="utf-8")
