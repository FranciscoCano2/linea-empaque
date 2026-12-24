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
from linea.plc.pilas import HUECO, KIT, VACIA, Alturas, CintaDePilas, Pilas  # noqa: E402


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


# --- pilas de bandejas -----------------------------------------------------------------------------

class _Planta:
    """Lo mínimo para mover las pilas: C2 tarda `idx` en avanzar, el SCARA `scara` por kit, y los sensores ven
    lo que tendría que haber (salvo los de `rotos`)."""

    def __init__(self, bandejas=(11, 9, 7, 5), apiladas=0, scara=3.8, idx=0.9, rotos=()):
        self.cinta = CintaDePilas(0.5, 1.0, 0.03)
        z = Alturas(0.8005, 0.015, 0.435)
        self.pl = Pilas(11, list(bandejas), apiladas, 10, 3, z, dataclasses.replace(z, rieles=0.7995), self.cinta, 1.8, [3.0, 2.7, 2.4, 2.1])
        self.t, self.k, self.hasta, self.scara, self.idx, self.rotos = 0.0, 0, -1.0, scara, idx, rotos
        self.kits, self.ult, self.cruces = 0, -9.0, []

    def _sensores(self):
        pl, t = self.pl, self.t
        for p in pl.pilas:
            t0, afuera = p.empujador[-1] if p.empujador else (0.0, 0)
            paso = afuera == 1 and t >= t0 + 0.7
            p.en_cinta = pl.puestos[p.puesto] != HUECO or paso
            p.en_rieles = p.estado in ("llenando", "espera_hueco", "cambiando") or (p.estado == "pasando" and not paso)
        a = pl.apilador
        t0, afuera = a.empujador[-1] if a.empujador else (0.0, 0)
        a.en_rieles = afuera == 1 and t >= t0 + 0.7
        a.en_cinta = pl.puestos[-1] != HUECO and not a.en_rieles
        ar = self.cinta.arrimos[-1] if self.cinta.arrimos else (0.0, 0.0)
        pl.transporte.en_estacion = ar[1] == math.inf and t > ar[0] + 0.1
        for e, sensor, valor in self.rotos:
            setattr(pl.estaciones[e], sensor, valor)

    def correr(self, dur, cada=lambda pl: None):
        pl, fin = self.pl, self.t + dur
        while self.t < fin - 1e-9:
            self.k += 1
            self.t = self.k * 0.02
            quieta = self.t >= self.hasta
            self._sensores()
            pl.scan(self.t, quieta)
            if quieta and pl.puestos[-2] == KIT and self.t >= self.ult + self.scara:
                pl.vaciar()
                self.kits, self.ult = self.kits + 1, self.t
            cada(pl)
            if pl.pide_avance:
                pl.avanzar()
                self.hasta = self.t + self.idx
            # con C2 en marcha no hay ningún empujador cruzado: el de las pilas ya se apartó y el del apilador volvió
            if self.t < self.hasta:
                for e, espera in (*((p, 0.12) for p in pl.pilas), (pl.apilador, 0.4)):
                    if e.empujador and (e.empujador[-1][1] == 1 or self.t < e.empujador[-1][0] + espera - 1e-9):
                        self.cruces.append((self.t, e.puesto))


def _al_azar(semilla, cada=3.3, cuales=(0, 1, 2, 3)):
    """Un delta que completa una bandeja cada `cada` segundos, en cualquiera de las que reciben."""
    rng, prox = np.random.default_rng(semilla), [0.0]

    def paso(pl):
        op = [k for k in cuales if pl.pilas[k].recibe]
        if op and pl.t >= prox[0]:
            pl.pilas[op[rng.integers(len(op))]].completar()
            prox[0] = pl.t + cada
    return paso


def test_la_completa_sale_a_c2_y_sube_la_siguiente():
    p = _Planta()
    p.correr(0.1)
    pila = p.pl.pilas[1]
    pila.completar()
    p.correr(1.0)
    assert KIT in p.pl.puestos and not pila.recibe
    p.correr(1.5)
    assert pila.recibe and pila.quedan == 8 and len(pila.cambios) == 1
    assert pila.horquilla.x == pytest.approx(pila.z.con(7))
    assert [d for _, d in pila.rieles] == [1, 0] and [d for _, d in pila.empujador] == [1, 0]


def test_una_bandeja_incompleta_no_frena_a_las_demas():
    p = _Planta()
    p.correr(300.0, _al_azar(1, cuales=(1, 2, 3)))                    # la primera nunca se completa
    assert p.pl.pilas[0].recibe and p.pl.pilas[0].empujador == []
    assert p.kits > 60 and all(len(q.cambios) >= 10 for q in p.pl.pilas[1:])


@pytest.mark.parametrize("semilla, scara", [(1, 3.8), (2, 1.5), (3, 8.0)])
def test_media_hora_sin_trabarse_ni_perder_bandejas(semilla, scara):
    p = _Planta(scara=scara)
    p.correr(1800.0, _al_azar(semilla))
    antes = p.kits
    p.correr(200.0)                                                   # sin cajas nuevas, todo se acomoda
    pl = p.pl
    assert not pl.motivo_falla and not p.cruces and antes > 0.8 * 1800 / max(scara + 0.3, 3.4)
    viaja = 10 if pl.transporte.estado == "espera_pila" else 0
    assert sum(e.n + (e.estado == "llenando") for e in pl.pilas) + pl.apilador.n + viaja == 32
    assert min(len(q.cambios) for q in pl.pilas) > 0.5 * max(len(q.cambios) for q in pl.pilas)        # ninguna se queda sin huecos


def test_cada_pila_nueva_trae_diez_y_va_a_la_que_se_vacio():
    p = _Planta()
    vistas = []

    def mirar(pl, delta=_al_azar(4)):
        delta(pl)
        vistas.extend((k, q.llego) for k, q in enumerate(pl.pilas) if q.llego)
    p.correr(900.0, mirar)
    assert len(p.pl.transporte.viajes) >= 10 and {n for _, n in vistas} == {10}
    assert len(p.pl.alertas) >= len(p.pl.transporte.viajes) - 1


def test_no_se_arranca_con_bandejas_de_mas():
    """Con más de 32 podría llenarse el apilador mientras la pila nueva espera y ninguna se vacía."""
    with pytest.raises(ValueError, match="trabar"):
        _Planta((11, 9, 7, 6))


@pytest.mark.parametrize("estacion, sensor, valor, motivo", [
    (0, "en_cinta", False, "la bandeja de la pila 1 no llegó a C2"),
    (4, "en_rieles", False, "la bandeja vacía no llegó al apilador"),
    (5, "en_estacion", False, "la pila de vacías no llegó a la pila"),
])
def test_un_sensor_que_no_ve_lo_esperado_detiene_la_estacion(estacion, sensor, valor, motivo):
    p = _Planta(rotos=[(estacion, sensor, valor)])
    p.correr(200.0, _al_azar(5))
    assert motivo in p.pl.motivo_falla
    p.rotos = ()                                                      # lo revisan y rearman
    p.pl.estaciones[estacion].rearme = True
    kits = p.kits
    p.correr(100.0, _al_azar(6))
    assert not p.pl.motivo_falla and p.kits > kits + 15


def test_c2_no_avanza_con_un_empujador_cruzado():
    p = _Planta()
    p.correr(0.1)
    p.pl.pilas[0].completar()
    p.correr(0.4)
    assert p.pl.ocupan == {0} and not p.pl.pide_avance
    with pytest.raises(RuntimeError):
        p.pl.avanzar()


# --- la planta con las pilas -----------------------------------------------------------------------

@pytest.fixture(scope="module")
def planta():
    return disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-pilas.json")


def test_el_delta_alcanza_todas_las_cajas_de_todas_las_pilas(planta):
    t, d = planta.pilas, planta.delta
    otra = disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-completa.json")
    assert (d.brazo, d.antebrazo) == (otra.delta.brazo, otra.delta.antebrazo)       # con los brazos de siempre
    for x in t.centros:
        for lugar in (-0.088, 0.0, 0.088):
            for alto in (0.018, 0.026, 0.034):
                q = d.ik([x + lugar, t.y, planta.z_cinta + t.escalon + 0.015 + alto])
                assert (d.codos(q) + d.base)[:, 2].max() < planta.portico_delta[4] - 0.08


def test_un_universo_fuera_del_alcance_del_delta_no_se_carga(pilas, monkeypatch):
    lejos = disp_mod.cargar(pilas.disposicion)
    monkeypatch.setattr(disp_mod, "cargar", lambda ruta: dataclasses.replace(
        lejos, pilas=dataclasses.replace(lejos.pilas, centros=tuple(x + 0.1 for x in lejos.pilas.centros))))
    with pytest.raises(ValueError, match="el delta no llega"):
        uni.cargar(RAIZ / "universos/linea-pilas.json")


def test_las_pilas_entran_entre_c1_y_c2(planta):
    t, c1, c2 = planta.pilas, planta.recta("c1"), planta.cintas["c2"]
    assert c1.desde[1] + c1.ancho / 2 + 0.04 < t.y - 0.1 and t.y + 0.1 + 0.03 < c2.desde[1] - c2.ancho / 2


def test_una_pila_viaja_por_debajo_de_las_horquillas(planta):
    t = planta.pilas
    z = Alturas(planta.z_cinta + t.escalon, 0.015, 0.0)
    assert planta.cintas["pilas"].z + t.por_pila * 0.015 + 0.03 < z.con(t.por_pila) - 0.01        # 10 mm de los dientes


def test_las_pilas_reemplazan_al_pulmon_y_a_los_elevadores(planta):
    otra = disp_mod.cargar(RAIZ / "modelos/disposiciones/en-u-completa.json")
    assert otra.pilas is None and planta.pulmon is None and planta.elevadores is None
    for cambio in ({"pulmon": otra.pulmon}, {"elevadores": otra.elevadores}):
        with pytest.raises(ValueError, match="pilas"):
            disp_mod.verificar(dataclasses.replace(planta, **cambio))


# --- el universo con cinco formatos ----------------------------------------------------------------

@pytest.fixture(scope="module")
def pilas():
    return uni.cargar(RAIZ / "universos/linea-pilas.json")


def test_cinco_formatos_y_cuatro_recetas(pilas):
    assert len(pilas.formatos) == 5 and len(pilas.recetas) == 4
    assert all(len(r) == 3 and r[1] == "F3" for r in pilas.recetas)
    l = pilas.lugares_kit()
    assert l["F1"] == l["F2"] == pytest.approx(0.088) and l["F3"] == pytest.approx(0) and l["F4"] == l["F5"] == pytest.approx(-0.088)


def test_dos_kits_encimados_quedan_parejos_con_cualquier_receta(pilas):
    altos = {f: 2 * v.medias[2] for f, v in pilas.formatos.items()}
    altura = {round(altos[a] + altos[b], 6) for r in pilas.recetas for s in pilas.recetas for a, b in zip(r, reversed(s))}
    assert altura == {0.052}


def test_el_optimizador_pone_cuatro_kits_acostados(pilas):
    assert pilas.acomodo.elegido.orientacion == "acostada" and pilas.encajonado.kits_por_caja == 4 == pilas.acomodo.elegido.kits


def test_los_demas_universos_siguen_con_una_receta(u):
    assert u.recetas == (("F1", "F2", "F3"),) and u.lugares == ()


def test_una_mezcla_que_no_alcanza_para_el_kit_no_se_carga(pilas, tmp_path):
    cfg = json.loads(json.dumps(pilas.config))
    cfg["generador"]["mezcla"] = {"F1": 0.2, "F2": 0.2, "F3": 0.2, "F4": 0.2, "F5": 0.2}
    ruta = tmp_path / "mal.json"
    ruta.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match="no alcanza"):
        uni.cargar(ruta)
