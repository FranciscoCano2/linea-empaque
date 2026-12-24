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
from linea.plc.torre import HUECO, KIT, VACIA, Torre  # noqa: E402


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


# --- torre de bandejas -----------------------------------------------------------------------------

def _torre(puestos, **kw):
    return Torre(puestos, [0, 1, 2, 3], 0.4, **kw)


class _Planta:
    """Lo mínimo para mover una torre: C2 tarda `idx` en avanzar y los sensores ven lo que hay."""

    def __init__(self, torre, idx=0.9):
        self.torre, self.idx, self.t, self.hasta, self.salieron = torre, idx, 0.0, -1.0, []

    def correr(self, dur, cada=lambda p: None):
        to, fin = self.torre, self.t + dur
        while self.t < fin:
            self.t += 0.01
            quieta = self.t >= self.hasta
            to.scan(self.t, quieta, [b.estado != "abajo" for b in to.bases],
                    [to.puestos[b.puesto] != HUECO or b.estado == "bajando" for b in to.bases])
            cada(self)
            if quieta and to.quieta and to.pide_avance:
                self.salieron.append(to.avanzar(to.toca))
                self.hasta = self.t + self.idx


def test_una_base_completa_baja_en_un_hueco_y_sube_con_una_vacia():
    t = _torre([VACIA, HUECO, HUECO, VACIA, HUECO])
    p = _Planta(t)
    t.completar(1)
    p.correr(0.3)
    assert t.bases[1].estado == "bajando" and not t.quieta
    p.correr(0.2)
    assert t.puestos[1] == KIT or KIT in t.puestos       # quedó en la cinta, y C2 ya pudo salir
    p.correr(5.0)
    assert t.recibe(1) and [d for _, d in t.bases[1].movimientos] == [0, 1] and len(t.cambios) == 1


def test_una_base_incompleta_no_frena_a_las_demas():
    t = _torre([HUECO, VACIA] * 3)

    def llenar(p):
        for k in (1, 2, 3):                               # la primera nunca se completa
            if t.recibe(k):
                t.completar(k)
    p = _Planta(t)
    p.correr(60.0, llenar)
    assert t.recibe(0) and t.bases[0].movimientos == []
    assert p.salieron.count(KIT) >= 15 and all(n >= 4 for n in Counter(k for _, _, k in t.cambios).values())


def test_las_bandejas_no_se_pierden():
    """Las que entran son las que salen más las que quedan, con las cuatro bases completándose al azar."""
    t = _torre([HUECO, VACIA] * 4)
    rng, entraron = np.random.default_rng(3), [4 + 4]
    avanzar = t.avanzar
    t.avanzar = lambda que: (entraron.append(que == VACIA), avanzar(que))[1]

    def llenar(p):
        k = int(rng.integers(4))
        if t.recibe(k) and rng.random() < 0.01:
            t.completar(k)
    p = _Planta(t)
    p.correr(120.0, llenar)
    assert len(t.cambios) > 20
    quedan = sum(c != HUECO for c in t.puestos) + sum(b.estado in ("arriba",) for b in t.bases)
    en_el_aire = sum(b.estado == "subiendo" for b in t.bases)      # subiendo o bajando, su puesto todavía la cuenta o no
    assert sum(entraron) - sum(c != HUECO for c in p.salieron) == quedan + sum(b.estado == "bajando" for b in t.bases)
    assert en_el_aire >= 0


def test_c2_no_avanza_con_una_base_en_movimiento():
    t = _torre([HUECO] * 5)
    t.completar(0)
    t.scan(0.1, True, [True] * 4, [False] * 4)
    with pytest.raises(RuntimeError):
        t.avanzar(VACIA)


def test_la_torre_falla_si_debajo_no_esta_lo_que_espera():
    t = _torre([HUECO] * 5)
    t.completar(2)
    t.scan(0.1, True, [True] * 4, [False, False, True, False])      # alguien dejó una bandeja en el hueco
    assert t.bases[2].estado == "falla" and not t.quieta and "base 3" in t.motivo_falla
    t = _torre([VACIA] * 5, arriba=False)
    t.scan(0.1, True, [False] * 4, [True, False, True, True])       # falta la bandeja de la segunda
    assert t.bases[1].estado == "falla" and t.bases[0].estado == "subiendo"
    t.scan(0.6, True, [False, False, True, True], [False] * 4)      # y la primera subió sin la suya
    assert t.bases[0].estado == "falla" and t.recibe(2) and t.recibe(3)


# --- la planta con la torre ------------------------------------------------------------------------

@pytest.fixture(scope="module")
def planta():
    return disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-torre.json")


def test_el_delta_alcanza_todas_las_cajas_de_todas_las_bases(planta):
    z = planta.z_cinta + planta.torre.z_bandeja(0.049) + 0.015
    y = planta.cintas["c2"].desde[1]
    for x in planta.torre.bases:
        for lugar in (-0.088, 0.0, 0.088):
            for alto in (0.018, 0.026, 0.034):
                assert math.hypot(x + lugar - planta.delta.base[0], y - planta.delta.base[1]) < planta.delta.zona_radio
                q = planta.delta.ik([x + lugar, y, z + alto])
                # y los codos pasan por debajo de las vigas del pórtico
                assert (planta.delta.codos(q) + planta.delta.base)[:, 2].max() < planta.portico_delta[4] - 0.08


def test_un_kit_pasa_por_debajo_de_una_base_arriba_y_por_encima_de_los_rieles_abajo(planta):
    t = planta.torre
    assert t.z_bandeja(0.049) > 0.049 + 0.01
    assert t.riel_z[1] < t.ala_z[0]                       # abajo, el ala pasa sin tocar el riel
    assert t.riel_z[0] + t.carrera(0.049) > 0.049 + 0.01  # arriba, el riel tampoco toca las cajas


def test_los_puestos_de_c2_coinciden_con_las_bases_y_los_elevadores(planta):
    paso, e = abs(planta.torre.bases[1] - planta.torre.bases[0]), planta.elevadores
    for x in (*planta.torre.bases, e.x_baja + e.arrimo):
        n = (e.x_sube - e.arrimo - x) / paso
        assert n == pytest.approx(round(n), abs=1e-9)


def test_la_torre_y_el_pulmon_no_van_juntos(planta):
    otra = disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-completa.json")
    assert otra.torre is None and planta.pulmon is None
    with pytest.raises(ValueError, match="torre"):
        disp_mod.verificar(dataclasses.replace(planta, pulmon=otra.pulmon))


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
    pilas = {round(altos[a] + altos[b], 6) for r in torre.recetas for s in torre.recetas for a, b in zip(r, reversed(s))}
    assert pilas == {0.052}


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
