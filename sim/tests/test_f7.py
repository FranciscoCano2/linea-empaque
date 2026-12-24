"""Tests de F7: la secuencia de cajas no depende de cuándo se decide cada rechazo."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from collections import Counter
from itertools import islice
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena import disposicion as disp_mod  # noqa: E402
from linea.escena import universo as uni  # noqa: E402
from linea.escena.generador import ATRASO_REPOSICION, Tandas, _base, flujo_linea  # noqa: E402
from linea.plc.bandejas import HUECO, KIT, Alturas, Cinta, CintaTorre, Circuito, Recorridos  # noqa: E402


@pytest.fixture(scope="module")
def u():
    return uni.cargar(RAIZ / "universos/linea-suelto.json")


def _buena(u, c) -> bool:
    return abs(c.peso - u.formatos[c.formato].peso) <= 3 * u.formatos[c.formato].sigma


def _entrar(u, demora, velocidad=0.2, duracion=600.0, al_reves=()):
    """Las cajas que entran si la balanza decide `demora()` segundos después de cada una. A las de
    `al_reves` (por su lugar en la entrada) las decide al revés."""
    tandas, cajas, decide = Tandas(u.generador, u.formatos, velocidad, duracion), [], []
    t, ultima, espera = 0.0, 0.0, None
    while t < duracion:
        while decide and decide[0][0] <= t:
            tandas.decidir(decide.pop(0)[1])
        espera = espera or tandas.proxima(t)
        if espera is not None and espera.t <= t:
            cajas.append(espera)
            ultima = max(ultima, t + demora())           # la balanza decide en orden
            decide.append((ultima, _buena(u, espera) != (espera.id in al_reves)))
            espera = None
        t += 0.01
    return tandas, cajas


def _iguales(a, b) -> bool:
    n = min(len(a), len(b))
    return n > 60 and all(dataclasses.replace(x, t=0) == dataclasses.replace(y, t=0) for x, y in zip(a[:n], b[:n]))


def test_las_mismas_cajas_decida_cuando_decida_la_balanza(u):
    _, rapida = _entrar(u, lambda: 1.0)
    rng = np.random.default_rng(1)
    assert _iguales(rapida, _entrar(u, lambda: 12.0)[1])
    assert _iguales(rapida, _entrar(u, lambda: rng.uniform(0.5, 12.0))[1])
    # tan tarde que la tanda tiene que esperar: entran menos, pero son las mismas
    lenta = _entrar(u, lambda: 60.0)[1]
    assert len(lenta) < len(rapida) and _iguales(rapida, lenta)


def test_las_mismas_cajas_a_otra_velocidad_y_con_otra_duracion(u):
    _, cajas = _entrar(u, lambda: 3.0)
    assert _iguales(cajas, _entrar(u, lambda: 3.0, velocidad=0.3)[1])
    assert _iguales(cajas, _entrar(u, lambda: 3.0, duracion=300.0)[1])


def test_repone_cada_rechazada_con_una_de_su_formato(u):
    tandas, cajas = _entrar(u, lambda: 3.0)
    malas = [tandas.origen[c.id] for c in cajas if not _buena(u, c)]
    repuestas = [(n, o) for n, o in enumerate(tandas.origen) if o[1]]
    assert len(repuestas) >= 5
    # en el orden en que entraron las rechazadas, una por cada una; faltan solo las últimas
    assert [(l, v - 1, f) for _, (l, v, f) in repuestas] == malas[:len(repuestas)]
    assert all(n - tandas.origen.index((l, v - 1, f)) >= ATRASO_REPOSICION for n, (l, v, f) in repuestas)
    assert all(cajas[n].formato == f for n, (_, _, f) in repuestas)


def test_la_secuencia_base_no_cambia(u):
    """Decidir distinto una caja agrega o saca su reposición, y nada más."""
    def base(al_reves=()):
        tandas, cajas = _entrar(u, lambda: 3.0, al_reves=al_reves)
        de = {o: (c.formato, c.peso, c.y, c.giro) for o, c in zip(tandas.origen, cajas)}
        return {o: v for o, v in de.items() if not o[1]}, {o: v for o, v in de.items() if o[1]}
    b0, r0 = base()
    b1, r1 = base(al_reves=(10,))
    comunes = b0.keys() & b1.keys()
    assert len(comunes) > 100 and all(b0[o] == b1[o] for o in comunes)
    assert len(r1.keys() - r0.keys()) == 1 and all(r0[o] == r1[o] for o in r0.keys() & r1.keys())
    # y es la misma que sin reposición
    sola = list(islice(_base(u.generador, u.formatos), len(b0)))
    assert [(f.nombre, p, y, g) for f, _, y, g, p, _ in sola] == [b0[o] for o in sorted(b0)]


def test_cada_tanda_de_la_base_sigue_balanceada(u):
    tandas, _ = _entrar(u, lambda: 3.0)
    base = [f for _, veces, f in tandas.origen if not veces]
    for k in range(0, len(base) - 30, 30):
        assert Counter(base[k:k + 30]) == {"F1": 10, "F2": 10, "F3": 10}


def test_sin_rechazos_es_el_flujo_de_siempre(u):
    gen = dataclasses.replace(u.generador, defectos=())
    formatos = {n: dataclasses.replace(f, sigma=f.sigma * 1e-6) for n, f in u.formatos.items()}
    v = dataclasses.replace(u, generador=gen, formatos=formatos)
    tandas = Tandas(gen, formatos, 0.2, 200.0)
    cajas = []
    while (c := tandas.proxima(0.0)) is not None:
        cajas.append(c)
        tandas.decidir(True)
    assert cajas == list(flujo_linea(v.generador, formatos, 0.2, 200.0))


def test_reponer_necesita_tandas(u):
    with pytest.raises(ValueError):
        Tandas(dataclasses.replace(u.generador, tanda=None), u.formatos, 0.2, 60.0)


# --- la torre de bandejas y los puestos ------------------------------------------------------------

class _Planta:
    """Lo mínimo para mover el circuito: C2 tarda `idx` en avanzar, el SCARA `scara` por kit, y los sensores ven
    lo que tendría que haber (salvo los de `rotos`)."""

    def __init__(self, en_torre=12, apiladas=8, scara=3.8, idx=0.9, minimo=8, rotos=()):
        z = Alturas(0.8005, 0.015, 0.435)
        self.ci = Circuito(11, en_torre, apiladas, 10, minimo, 3, z, dataclasses.replace(z, rieles=0.7995), dataclasses.replace(z, rieles=0.610),
                           (Cinta(0.5, 1.0, 0.03), Cinta(0.8, 2.0, 0.03)), Recorridos(1.5, 1.8, (1.2, 0.9, 0.6, 0.3), 0.278))
        self.t, self.k, self.hasta, self.scara, self.idx, self.rotos = 0.0, 0, -1.0, scara, idx, rotos
        self.kits, self.ult, self.choques = 0, -9.0, []

    def _sensores(self):
        ci, t = self.ci, self.t
        for p in ci.recibidores:
            t0, afuera = p.empujador[-1] if p.empujador else (0.0, 0)
            paso = afuera == 1 and t >= t0 + 0.7
            p.en_cinta = ci.puestos[p.puesto] != HUECO or paso
            p.en_rieles = p.estado in ("llenando", "espera_hueco", "cambiando") or (p.estado == "pasando" and not paso)
            p.en_estacion = ci.reparto.para is p and self._arrimada(ci.cinta_reparto)
        a = ci.apilador
        t0, afuera = a.empujador[-1] if a.empujador else (0.0, 0)
        a.en_rieles = afuera == 1 and t >= t0 + 0.7
        a.en_cinta = ci.puestos[-1] != HUECO and not a.en_rieles
        ci.torre.en_rieles, ci.torre.en_cinta = ci.torre.n > 0, ci.torre.estado in ("soltando", "lista", "falla")
        ci.torre.en_estacion = ci.reposicion.estado == "entrando" and self._arrimada(ci.cinta_reposicion)
        for e, sensor, valor in self.rotos:
            setattr(ci.estaciones[e], sensor, valor)

    def _arrimada(self, cinta) -> bool:
        ar = cinta.arrimos[-1] if cinta.arrimos else (0.0, 0.0)
        return ar[1] == math.inf and self.t > ar[0] + 0.2

    def correr(self, dur, cada=lambda ci: None):
        ci, fin = self.ci, self.t + dur
        while self.t < fin - 1e-9:
            self.k += 1
            self.t = self.k * 0.02
            quieta = self.t >= self.hasta
            self._sensores()
            ci.scan(self.t, quieta)
            if quieta and ci.puestos[-2] == KIT and self.t >= self.ult + self.scara:
                ci.vaciar()
                self.kits, self.ult = self.kits + 1, self.t
            cada(ci)
            if ci.pide_avance:
                ci.avanzar()
                self.hasta = self.t + self.idx
            self._chocan()

    def _chocan(self):
        """C2 en marcha con un empujador cruzado, o una bandeja que pasa por debajo de una horquilla que baja."""
        ci, t = self.ci, self.t
        if t < self.hasta:
            for e, espera in (*((p, 0.12) for p in ci.recibidores), (ci.apilador, 0.4)):
                if e.empujador and (e.empujador[-1][1] == 1 or t < e.empujador[-1][0] + espera - 1e-9):
                    self.choques.append((t, "empujador", e.puesto))
        self.choques += [(t, "horquilla", p.nombre) for p in ci.recibidores if p.bajando and ci.reparto.pasa_por(p)]

    @property
    def bandejas(self) -> int:
        """Vale con todo quieto."""
        ci = self.ci
        return sum(p.n + 1 for p in ci.recibidores) + ci.apilador.n + ci.torre.n + ci.torre.suelta + ci.reposicion.espera


def _al_azar(semilla, cada=3.9, cuales=(0, 1, 2, 3)):
    """Un delta que completa una bandeja cada `cada` segundos, en cualquiera de las que reciben."""
    rng, prox = np.random.default_rng(semilla), [0.0]

    def paso(ci):
        op = [k for k in cuales if ci.recibidores[k].recibe]
        if op and ci.t >= prox[0]:
            ci.recibidores[op[rng.integers(len(op))]].completar()
            prox[0] = ci.t + cada
    return paso


def test_la_completa_sale_a_c2_y_la_torre_manda_otra():
    p = _Planta()
    p.correr(2.0)
    puesto, torre = p.ci.recibidores[1], p.ci.torre
    assert torre.suelta and torre.n == 11                             # ya tiene una lista sobre la cinta
    puesto.completar()
    p.correr(1.0)
    assert KIT in p.ci.puestos and not puesto.recibe
    p.correr(1.5)
    assert puesto.recibe and puesto.n == 0 and len(puesto.cambios) == 1          # el repuesto subió enseguida
    p.correr(4.5)
    assert puesto.n == 1 and puesto.horquilla.x == pytest.approx(puesto.z.con(1)) and len(p.ci.reparto.viajes) == 1
    assert [d for _, d in puesto.rieles] == [1, 0] and [d for _, d in puesto.empujador] == [1, 0]


def test_una_bandeja_incompleta_no_frena_a_las_demas():
    p = _Planta()
    p.correr(300.0, _al_azar(1, cuales=(1, 2, 3)))                    # la primera nunca se completa
    primero, *otros = p.ci.recibidores
    assert primero.recibe and primero.empujador == [] and p.kits > 60 and all(len(q.cambios) >= 10 for q in otros)


@pytest.mark.parametrize("semilla, scara", [(1, 3.8), (2, 1.5), (3, 8.0)])
def test_media_hora_sin_trabarse_ni_perder_bandejas(semilla, scara):
    p = _Planta(scara=scara)
    p.correr(1800.0, _al_azar(semilla))
    antes, ci = p.kits, p.ci
    p.correr(200.0)                                                   # sin cajas nuevas, todo se acomoda
    assert not ci.motivo_falla and not p.choques and antes > 0.8 * 1800 / max(scara + 0.3, 3.9)
    assert p.bandejas == ci.total == 28
    cambios = [len(q.cambios) for q in ci.recibidores]
    assert min(cambios) > 0.5 * max(cambios)                          # ninguno se queda sin huecos


def test_la_torre_se_repone_con_la_alerta_y_no_se_vacia():
    p, vacia = _Planta(), []

    def mirar(ci, delta=_al_azar(4)):
        delta(ci)
        vacia.append(ci.torre.estado == "sin_bandejas")
    p.correr(900.0, mirar)
    ci = p.ci
    assert len(ci.reposicion.viajes) >= 15 and not any(vacia) and all(8 <= n <= 10 for _, _, n in ci.reposicion.viajes)
    assert len(ci.alertas) - 1 <= len(ci.reposicion.viajes) <= len(ci.alertas) + 1


def test_la_cinta_de_la_torre_queda_quieta_cuando_se_va_la_bandeja():
    """Copia a la de reparto mientras comparten la bandeja y después frena, aunque la otra siga."""
    reparto, torre = Cinta(0.8, 2.0, 0.03), CintaTorre()
    reparto.avances.append((0.0, 1.2))
    torre.seguir(0.0, reparto)
    t = np.arange(0.0, 3.0, 0.001)
    paso = next(x for x in t if reparto.recorrido(x) >= 0.278)
    torre.soltar(paso)
    assert all(torre.velocidad(x) == reparto.velocidad(x) for x in t if x < paso)
    assert torre.velocidad(paso + 0.45) == 0.0 < reparto.velocidad(paso + 0.45)
    # lo recorrido es la integral de la velocidad, también en avances cortos
    for m in (0.292, 1.2):
        c = Cinta(0.8, 2.0, 0.03)
        c.avances.append((0.0, m))
        suma = np.cumsum([c.velocidad(x) for x in t]) * 0.001
        assert max(abs(s - c.recorrido(x)) for s, x in zip(suma, t)) < 0.002 and c.recorrido(3.0) == m


def test_no_se_arranca_con_bandejas_de_mas():
    """Con 34 podrían llenarse el apilador y la espera sin que la torre acepte la pila."""
    assert _Planta(13, 10).ci.total == 31                             # el máximo de cada lugar no llega a trabarse
    with pytest.raises(ValueError, match="cantidad"):
        _Planta(14, 8)
    with pytest.raises(ValueError, match="cantidad"):
        _Planta(12, 11)


@pytest.mark.parametrize("estacion, sensor, valor, motivo", [
    (0, "en_cinta", False, "la bandeja del puesto 1 no llegó a C2"),
    (2, "en_estacion", False, "la bandeja no llegó al puesto 3"),
    (4, "en_rieles", False, "la bandeja vacía no llegó al apilador"),
    (5, "en_cinta", False, "la torre no soltó bien una bandeja"),
    (5, "en_estacion", False, "la pila de vacías no llegó a la torre"),
])
def test_un_sensor_que_no_ve_lo_esperado_detiene_la_estacion(estacion, sensor, valor, motivo):
    p = _Planta(rotos=[(estacion, sensor, valor)])
    p.correr(200.0, _al_azar(5))
    assert motivo in p.ci.motivo_falla
    p.rotos = ()                                                      # lo revisan y rearman
    for e in p.ci.estaciones:
        e.rearme = bool(e.motivo_falla)
    kits = p.kits
    p.correr(100.0, _al_azar(6))
    assert not p.ci.motivo_falla and p.kits > kits + 15


def test_c2_no_avanza_con_un_empujador_cruzado():
    p = _Planta()
    p.correr(0.1)
    p.ci.recibidores[0].completar()
    p.correr(0.4)
    assert p.ci.ocupan == {0} and not p.ci.pide_avance
    with pytest.raises(RuntimeError):
        p.ci.avanzar()


# --- la planta con la torre ------------------------------------------------------------------------

@pytest.fixture(scope="module")
def planta():
    return disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-torre.json")


def test_el_delta_alcanza_todas_las_cajas_de_todos_los_puestos(planta):
    t, d = planta.bandejas, planta.delta
    otra = disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-completa.json")
    assert (d.brazo, d.antebrazo) == (otra.delta.brazo, otra.delta.antebrazo)       # con los brazos de siempre
    for x in t.centros:
        for lugar in (-0.088, 0.0, 0.088):
            for alto in (0.018, 0.026, 0.034):
                q = d.ik([x + lugar, t.y, planta.z_cinta + t.escalon + 0.015 + alto])
                assert (d.codos(q) + d.base)[:, 2].max() < planta.portico_delta[4] - 0.08


def test_un_universo_fuera_del_alcance_del_delta_no_se_carga(torre, monkeypatch):
    lejos = disp_mod.cargar(torre.disposicion)
    monkeypatch.setattr(disp_mod, "cargar", lambda ruta: dataclasses.replace(
        lejos, bandejas=dataclasses.replace(lejos.bandejas, centros=tuple(x + 0.1 for x in lejos.bandejas.centros))))
    with pytest.raises(ValueError, match="el delta no llega"):
        uni.cargar(RAIZ / "universos/linea-torre.json")


def test_una_pila_que_no_entra_debajo_de_la_torre_no_se_carga(torre, monkeypatch):
    baja = disp_mod.cargar(torre.disposicion)
    monkeypatch.setattr(disp_mod, "cargar", lambda ruta: dataclasses.replace(
        baja, bandejas=dataclasses.replace(baja.bandejas, z_torre=0.59)))
    with pytest.raises(ValueError, match="debajo de la torre"):
        uni.cargar(RAIZ / "universos/linea-torre.json")


def test_los_puestos_entran_entre_c1_y_c2(planta):
    t, c1, c2 = planta.bandejas, planta.recta("c1"), planta.cintas["c2"]
    assert c1.desde[1] + c1.ancho / 2 + 0.04 < t.y - 0.1 and t.y + 0.1 + 0.03 < c2.desde[1] - c2.ancho / 2


def test_los_puestos_reemplazan_al_pulmon_y_a_los_elevadores(planta):
    otra = disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-completa.json")
    assert otra.bandejas is None and planta.pulmon is None and planta.elevadores is None
    for cambio in ({"pulmon": otra.pulmon}, {"elevadores": otra.elevadores}):
        with pytest.raises(ValueError, match="puestos de bandejas"):
            disp_mod.verificar(dataclasses.replace(planta, **cambio))


# --- el universo con cinco formatos ----------------------------------------------------------------

@pytest.fixture(scope="module")
def torre():
    return uni.cargar(RAIZ / "universos/linea-torre.json")


def test_cinco_formatos_y_cuatro_recetas(torre):
    assert len(torre.formatos) == 5 and len(torre.recetas) == 4
    assert all(len(r) == 3 and r[1] == "F3" for r in torre.recetas)
    l = torre.lugares_kit()
    assert l["F1"] == l["F2"] == pytest.approx(0.088) and l["F3"] == pytest.approx(0) and l["F4"] == l["F5"] == pytest.approx(-0.088)


def test_dos_kits_encimados_quedan_parejos_con_cualquier_receta(torre):
    altos = {f: 2 * v.medias[2] for f, v in torre.formatos.items()}
    altura = {round(altos[a] + altos[b], 6) for r in torre.recetas for s in torre.recetas for a, b in zip(r, reversed(s))}
    assert altura == {0.052}


def test_el_optimizador_pone_cuatro_kits_acostados(torre):
    assert torre.acomodo.elegido.orientacion == "acostada" and torre.encajonado.kits_por_caja == 4 == torre.acomodo.elegido.kits


def test_los_demas_universos_siguen_con_una_receta(u):
    assert u.recetas == (("F1", "F2", "F3"),) and u.lugares == ()


def test_una_mezcla_que_no_alcanza_para_el_kit_no_se_carga(torre, tmp_path):
    cfg = json.loads(json.dumps(torre.config))
    cfg["generador"]["mezcla"] = {"F1": 0.2, "F2": 0.2, "F3": 0.2, "F4": 0.2, "F5": 0.2}
    ruta = tmp_path / "mal.json"
    ruta.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match="no alcanza"):
        uni.cargar(ruta)
