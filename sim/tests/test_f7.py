"""Tests de F7: la secuencia de cajas no depende de cuándo se decide cada rechazo."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from collections import Counter
from itertools import combinations_with_replacement, islice
from pathlib import Path
from types import SimpleNamespace

import mujoco
import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ / "sim"), str(RAIZ / "scripts")]

from criterio_f3 import QUIETA, QUIETA_MM, Movimiento, Quietud  # noqa: E402
from criterio_torre import LUZ_SUBIDA, MiradaSubida  # noqa: E402
from linea.escena import disposicion as disp_mod  # noqa: E402
from linea.escena import universo as uni  # noqa: E402
from linea.optimizador import parametros as par  # noqa: E402
from linea.escena.generador import ATRASO_REPOSICION, Tandas, _base, flujo_linea  # noqa: E402
from linea.escena import final as final_mod  # noqa: E402
from linea.escena.linea import armar_modelo, correr_linea  # noqa: E402
from linea.escena.puestos import JUEGO  # noqa: E402
from linea.plc.emergencia import Parada  # noqa: E402
from linea.plc.estaciones import BLOQUEADA, ESPERA, FALLA, PARADA, delta_puestos  # noqa: E402
from linea.plc.planificador_puestos import PlanificadorPuestos  # noqa: E402
from linea.plc.senales import PUESTOS  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.plc.bandejas import HUECO, KIT, Alturas, Cinta, CintaTorre, Circuito, Recorridos, tramos  # noqa: E402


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


def test_los_tramos_del_guion_repiten_la_marcha_de_las_cintas():
    p, vistas = _Planta(), []

    def mirar(ci, delta=_al_azar(5)):
        delta(ci)
        vistas.append((ci.t, [c.velocidad(ci.t) for c in (ci.cinta_reposicion, ci.cinta_torre, ci.cinta_reparto)]))
    p.correr(300.0, mirar)
    ci = p.ci
    for k, c in enumerate((ci.cinta_reposicion, ci.cinta_torre, ci.cinta_reparto)):
        tr = tramos(c, p.t)
        inicios = [t for t, _, _ in tr]
        assert len(tr) > 10 and inicios == sorted(inicios)
        for t, v in vistas:
            j = int(np.searchsorted(inicios, t + 1e-9)) - 1
            t0, v0, a = tr[j] if j >= 0 else (0.0, 0.0, 0.0)
            assert v0 + a * (t - t0) == pytest.approx(v[k], abs=1e-6), (k, t)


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


def _tirones(alturas, v):
    """Cuánto sacude cada junta a una bandeja que la cruza, con el borde cayendo en distintos lugares dentro de un paso."""
    esc = mujoco.MjSpec()
    esc.option.timestep = 0.001
    for k, z in enumerate(alturas):
        esc.worldbody.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.3, 0.1, 0.01], pos=[0.6 * k, 0, z - 0.01], condim=1, priority=2)
    b = esc.worldbody.add_body(name="bandeja", pos=[0.17, 0, alturas[0] + 0.0075])
    b.add_freejoint()
    b.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.125, 0.1, 0.005], pos=[0, 0, -0.0025], mass=0.17)
    m, peores = esc.compile(), []
    for c in np.linspace(0, 0.001 * v, 60, endpoint=False):
        d, peor = mujoco.MjData(m), 0.0
        for _ in range(60):
            mujoco.mj_step(m, d)
        d.qpos[0] += c
        d.qvel[0] = v
        while d.qpos[0] < 0.2:
            antes = d.qvel[0]
            mujoco.mj_step(m, d)
            peor = max(peor, abs(d.qvel[0] - antes))
        peores.append(peor)
    return max(peores)


def test_la_bandeja_pasa_de_una_cinta_de_abajo_a_la_otra_sin_tirones(planta):
    z = [planta.cintas[n].z for n in ("reposicion", "torre", "reparto")]
    for a, b in zip(z, z[1:]):
        assert max(_tirones((a, b), v) for v in (0.35, 0.5)) < 0.001
        assert max(_tirones((b, b), v) for v in (0.35, 0.5)) > 0.02           # a la misma altura choca con el canto


def test_las_cintas_de_abajo_a_la_misma_altura_no_se_cargan(tmp_path):
    base = str(RAIZ / "modelos/disposiciones/en-u-torre.json")
    reparto = {**json.loads(Path(base).read_text(encoding="utf-8"))["cintas"]["reparto"], "z_mm": 440}
    ruta = tmp_path / "p.json"
    ruta.write_text(json.dumps({"base": base, "nombre": "pareja", "cintas": {"reparto": reparto}}), encoding="utf-8")
    with pytest.raises(ValueError, match="más baja que la anterior"):
        disp_mod.cargar(ruta)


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


# --- la escena -----------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def modelo(torre):
    return armar_modelo(torre)


def test_la_bandeja_pesa_lo_mismo_y_tiene_alas(torre, modelo):
    c = modelo.cuerpos["bandeja"][0]
    sop, t = torre.soportes["bandeja"], modelo.disposicion.bandejas
    assert modelo.m.body_mass[c.body] == pytest.approx(sop.peso)
    base, tapa = (modelo.m.geom_size[g] for g in c.geoms)
    assert tapa[0] - base[0] == pytest.approx(t.ala) and 2 * (base[2] + tapa[2]) == pytest.approx(sop.medidas[2])


def test_los_mecanismos_no_chocan_con_nada_fijo(modelo):
    """Rieles, empujadores y horquillas en todo su recorrido, contra cintas, patas, postes y cilindros."""
    m, t, z = modelo.m, modelo.disposicion.bandejas, modelo.disposicion.z_cinta
    d = mujoco.MjData(m)
    cuerpo = lambda g: m.body(m.geom_bodyid[g]).name       # noqa: E731
    suyos = [g for g in range(m.ngeom) if cuerpo(g).split("_")[0] in ("puesto", "torre", "apilador")]
    # los dientes de las horquillas pasan entre los rodillos de las cintas de abajo
    fijos = [g for g in range(m.ngeom) if m.geom_bodyid[g] == 0 and m.geom(g).name not in ("piso", "reposicion", "torre", "reparto")]
    assert len(suyos) == 6 * 2 + 5 + 6 * 4
    for f in np.linspace(0, 1, 9):
        for b in {int(m.geom_bodyid[g]) for g in suyos}:
            n = m.body(b).name
            abajo, arriba = modelo.disposicion.cintas["torre"].z - t.hundida, t.z_torre if n.startswith("torre") else z
            d.qpos[m.jnt_qposadr[m.body_jntadr[b]]] = f * t.apertura if "riel" in n else f * 0.2855 if "empujador" in n else abajo + f * (arriba - abajo)
        mujoco.mj_kinematics(m, d)
        for g in suyos:
            for h in fijos:
                assert mujoco.mj_geomDistance(m, d, g, h, 0.001, None) > 0, (cuerpo(g), m.geom(h).name, f)


def test_cada_ventosa_del_scara_sirve_para_los_formatos_de_su_lugar(torre, u):
    assert final_mod.por_lugar(torre, torre.lugares_kit()) == {"F1": ("F1", "F2"), "F3": ("F3",), "F4": ("F4", "F5")}
    assert final_mod.por_lugar(u, u.lugares_kit()) == {f: (f,) for f in u.lugares_kit()}
    f = torre.formatos["F5"]
    alto = dataclasses.replace(f, medias=(*f.medias[:2], f.medias[2] + 0.001))
    with pytest.raises(ValueError, match="mismo alto"):
        final_mod.por_lugar(dataclasses.replace(torre, formatos={**torre.formatos, "F5": alto}), torre.lugares_kit())


# --- el delta con cuatro puestos -----------------------------------------------------------------

class _Tray:
    z = 0.0

    def estado(self, t):
        return np.array([0.0, 0.0, self.z]), None, 0.0


def _plan(k=4):
    """El planificador sin celda: solo la cuenta de los kits."""
    p = PlanificadorPuestos.__new__(PlanificadorPuestos)
    p.grupos = (("F1", "F2"), ("F3",), ("F4", "F5"))
    p.lugar_de = {f: n for n, g in enumerate(p.grupos) for f in g}
    p.puestos, p.avisos, p.completados, p.contadores = [{} for _ in range(k)], [], [], {"kits": 0}
    p.tray, p.z_libre = _Tray(), 0.5

    class _P:
        recibe, avisado = True, False

        def completar(self, carga):
            self.recibe, self.avisado = False, True
    p.circuito = type("C", (), {"recibidores": [_P() for _ in range(k)]})()
    p.celda = SimpleNamespace(altos=dict.fromkeys(("F1", "F2", "F3", "F4", "F5"), 0.03))
    return p


def _deja(p, formato: str, puesto: int) -> None:
    p._dejada(SimpleNamespace(origen=SimpleNamespace(formato=formato), lugar=puesto))


def test_un_kit_lleva_una_caja_por_lugar_con_cualquiera_de_sus_formatos():
    p = _plan()
    _deja(p, "F2", 1)
    assert p.faltan(1) == ["F3", "F4", "F5"] and p.faltan(0) == ["F1", "F2", "F3", "F4", "F5"]
    _deja(p, "F4", 1)
    _deja(p, "F3", 3)
    assert p.faltan(1) == ["F3"] and p.avisos == [] and p.esperados() == ["F1", "F2", "F3", "F4", "F5"]


def test_avisa_del_kit_completo_recien_con_la_ventosa_arriba():
    p = _plan()
    for f in ("F1", "F3", "F5"):
        _deja(p, f, 2)
    p._avisar(0.0)
    assert p.completados == [] and not p.circuito.recibidores[2].avisado and p.abiertos() == [0, 1, 3]
    p.tray.z = 0.6
    p._avisar(0.1)
    assert p.completados == [2] and p.circuito.recibidores[2].avisado and p.contadores["kits"] == 1
    assert p.puestos[2] == {} and p.abiertos() == [0, 1, 3]
    p._avisar(0.2)
    assert p.completados == []


def test_el_delta_dice_que_caja_le_falta():
    p = _plan()
    p.contadores["tomas_fallidas"], p.tarea_en = 0, lambda t: None
    m = delta_puestos(p)
    assert m(0) == (ESPERA, "faltan cajas")                           # cualquiera sirve
    p.puestos = [{0: "F1", 1: "F3"} for _ in p.puestos]
    assert m(0) == (ESPERA, "falta F4 o F5")
    for e in p.circuito.recibidores:
        e.recibe = False
    assert m(0)[0] == BLOQUEADA


# --- la línea entera -----------------------------------------------------------------------------

PARADAS = (Parada(12.4, 13.9, 14.4, 14.9), Parada(20.2, 21.7, 22.2, 22.7))      # la primera, con una bandeja recién empujada; la otra, con un cambio en curso


@pytest.fixture(scope="module")
def corta(torre, tmp_path_factory):
    """32 s con dos paradas. Arranca con la torre por terminarse, para que la pila entre enseguida."""
    ruta = tmp_path_factory.mktemp("torre") / "planta.json"
    ruta.write_text(json.dumps({"base": str(RAIZ / "modelos/disposiciones/en-u-torre.json"), "nombre": "corta",
                                "bandejas": {"en_torre": 4, "apiladas": 8}}), encoding="utf-8")
    sop = {**torre.soportes, "bandeja": dataclasses.replace(torre.soportes["bandeja"], grupo=20)}
    vistas = []
    corta_ = dataclasses.replace(torre, disposicion=ruta, soportes=sop, duracion=32.0, paradas=PARADAS)
    mov, quietud = Movimiento(corta_), Quietud(PARADAS)
    planta_, pasadas = disp_mod.cargar(ruta), {}
    subida, tb = MiradaSubida(corta_, planta_), planta_.bandejas

    def mirar(t, m, d, *piezas):
        mov(t, m, d, *piezas)
        quietud(t, m, d, *piezas)
        subida(t, m, d, *piezas)
        if round(t * 1000) % 50 == 0:
            for a in piezas[1]:                 # las que llegaron rodando al apilador, contra su tope
                x, y, z = d.xpos[a.cuerpo.body]
                if a.pieza.forma == "bandeja" and abs(x - tb.apilador) < 0.02 and abs(z - planta_.z_cinta) < 0.05 and abs(y - tb.y) < 0.02:
                    pasadas[a.cuerpo.body] = y - tb.y
        if round(t * 1000) % 50 == 0:
            vistas.append((t, d.qpos.copy()))
    r = correr_linea(corta_, mirar)
    r.vistas, r.movimiento, r.quietud, r.subida, r.pasadas = vistas, mov, quietud, subida, pasadas
    return r


def test_los_kits_salen_completos_y_en_su_lugar(torre, corta):
    assert len(corta.kits) >= 4 and len({k["puesto"] for k in corta.kits}) >= 2
    lugares = [set(l) for l in torre.lugares]
    for k in corta.kits:
        f = [c["formato"] for c in k["cajas"]]
        assert len(f) == 3 and all(sum(x in l for x in f) == 1 for l in lugares), f
        assert all(math.hypot(*c["error"]) < 0.002 and abs(c["giro"]) < math.radians(1) for c in k["cajas"])


def test_la_linea_con_puestos_no_tiene_fallas(corta):
    c = corta.contadores
    assert [e.nombre for e in corta.estaciones if any(x == FALLA for _, x, _ in e.cambios)] == []
    assert c["perdidas"] == c["delta_tomas_fallidas"] == c["final_tomas_fallidas"] == c["final_bandejas_con_resto"] == 0
    assert c["final_kits"] >= 1 and c["final_repartos"] >= 3
    assert max(abs(e) for _, e in corta.errores_indexado) < 0.0015


def test_la_pila_repone_la_torre_y_no_se_pierde_ninguna_bandeja(corta):
    assert corta.contadores["final_alertas_bandejas"] == 1 and corta.contadores["final_reposiciones"] == 1
    bandejas = [p for p in corta.soportes if p.forma == "bandeja"]
    assert len(bandejas) == 20 and all(p.desaparece == corta.universo.duracion for p in bandejas)
    assert all(min(q[2] for q in p.pos) > 0.44 for p in bandejas)


def _carrera(mec: dict, t: float) -> float:
    """Lo que hace el reproductor con el perfil de un mecanismo, en m."""
    p, k = mec["perfil"], sum(mv[0] <= t for mv in mec["movimientos"])
    dos = p["tipo"] == "dos_posiciones"
    esc = p["carrera_m"] if dos else 1.0
    a = esc * (p["inicial"] if k < 2 else mec["movimientos"][k - 2][1])
    if k == 0:
        return a
    t0, b, *dura = mec["movimientos"][k - 1]
    s = min((t - t0) / (dura[0] if dura else p["t_mov_s"] if b else p.get("t_vuelta_s", p["t_mov_s"])), 1.0)
    return a + (esc * b - a) * s * s * (3 - 2 * s)


def test_el_guion_mueve_los_mecanismos_como_la_simulacion(corta):
    """También durante las paradas, que frenan a los mecanismos por la mitad."""
    enc, m = armar_linea(corta).encabezado, corta.modelo
    mecs = [x for x in enc["mecanismos"] if x["nombre"].split("_")[0] in ("puesto", "torre", "apilador")]
    assert len(mecs) == 6 * 2 + 5 + 6 * 4 and {x["perfil"]["tipo"] for x in mecs} == {"dos_posiciones", "posiciones"}
    for x in mecs:
        q = m.jnt_qposadr[m.body_jntadr[m.geom_bodyid[m.geom(x["nombre"]).id]]]
        peor = max(abs(_carrera(x, corta.reloj.de(t)) - qpos[q]) for t, qpos in corta.vistas)
        assert peor < 0.0005, (x["nombre"], peor)
    assert sum(len(c.get("tramos", [])) > 0 for c in enc["cintas"]) == 3
    torre_js, bandeja = enc["torre"], enc["formas"]["bandeja"]
    assert torre_js["aviso"] == 3 and torre_js["bandejas"][0] == [0.0, 4] and max(n for _, n in torre_js["bandejas"]) >= 10
    assert bandeja["tipo"] == "compuesta" and len(bandeja["partes"]) == 2


def test_una_bandeja_recien_empujada_no_sigue_rodando_en_una_parada(corta):
    """Sin el freno de los rodillos rueda sola (21 mm acá, 80 en una corrida larga), y al volver la marcha el empujador la golpea."""
    q = corta.quietud
    assert q.maquinas_mm < QUIETA_MM and q.cajas < QUIETA and q.corrida_mm < 1.0
    empujes = [mv[0] for x in corta.final.mecanismos if x.cuerpo.startswith("puesto_") and x.cuerpo.endswith("_empujador") for mv in x.movimientos if mv[1] == 1]
    assert any(0.0 < PARADAS[0].t - t < 0.2 for t in empujes), "la parada ya no cae al comienzo de un empuje"


def test_una_parada_en_medio_del_empuje_no_corre_el_kit(torre, corta):
    """Con el freno muy fuerte, o apretado todavía al volver la marcha, el empujador arrastra la bandeja y el kit se corre
    más de 4 mm. Un empuje sin parada lo corre 1 mm."""
    m, tb = corta.modelo, disp_mod.cargar(torre.disposicion).bandejas
    libres = {m.body(m.jnt_bodyid[j]).name: m.jnt_qposadr[j] for j in range(m.njnt) if m.jnt_type[j] == 0}
    lugar = lambda q, n: q[libres[n]:libres[n] + 3]
    t = np.array([x for x, _ in corta.vistas])
    corridos = {}
    for x in corta.final.mecanismos:
        if not (x.cuerpo.startswith("puesto_") and x.cuerpo.endswith("_empujador")):
            continue
        for t0 in (corta.reloj.real(mv[0]) for mv in x.movimientos if mv[1] == 1 and mv[0] < corta.reloj.de(30.0)):
            antes, despues = (corta.vistas[int(np.searchsorted(t, h))][1] for h in (t0 - 0.05, corta.reloj.real(corta.reloj.de(t0) + 0.9)))
            xp = tb.centros[int(x.cuerpo.split("_")[1]) - 1]
            b = min((n for n in libres if n.startswith("bandeja_")), key=lambda n: np.linalg.norm(lugar(antes, n) - [xp, tb.y, 0.808]))
            cajas = [n for n in libres if n.split("_")[0] in torre.formatos and np.linalg.norm((lugar(antes, n) - lugar(antes, b))[:2]) < 0.12
                     and 0 < lugar(antes, n)[2] - lugar(antes, b)[2] < 0.05]
            assert len(cajas) == 3, (x.cuerpo, t0, b, cajas)
            corridos[round(t0, 2)] = max(1000 * float(np.linalg.norm(((lugar(despues, n) - lugar(despues, b)) - (lugar(antes, n) - lugar(antes, b)))[:2])) for n in cajas)
    assert len(corridos) >= 4 and any(0.0 < PARADAS[0].t - h < 0.2 for h in corridos)
    assert max(corridos.values()) < 2.0, corridos


def test_la_bandeja_de_repuesto_sube_sin_rozar_el_empujador(corta):
    """Si lo engancha desde abajo sale despedida: pasaba una vez cada varios minutos, con una bandeja que llegaba torcida."""
    luces = corta.subida.luces
    assert len(luces) >= 3 * 4 and min(x[0] for x in luces) >= LUZ_SUBIDA
    # las de esta corrida salen centradas de la torre: las que ya dieron la vuelta quedan como las dejó el tope del apilador
    assert corta.pasadas
    assert all(JUEGO + dy >= LUZ_SUBIDA for dy in corta.pasadas.values()), corta.pasadas


def test_nada_se_mueve_sin_que_su_estacion_figure_trabajando(corta):
    """También las horquillas, que buscan bandejas mientras se llenan los kits, y la pila que va a la torre."""
    mov = corta.movimiento
    assert {"puestos", "torre", "apilador", "c2"} <= {x for n in mov.tramos for x in (n if isinstance(n, tuple) else (n,))}
    assert mov.sin_trabajar(corta) == {}


def test_estaciones_y_senales_de_los_puestos(corta):
    nombres = [e.nombre for e in corta.estaciones]
    assert {"puestos", "torre", "apilador"} <= set(nombres) and nombres.index("puestos") < nombres.index("c2")
    assert next(e.titulo for e in corta.estaciones if e.nombre == "c2") == "C2"
    f = corta.senales.flancos
    assert "elevadores_listos" not in f and all(f"puesto_{k + 1}_bandeja" in f for k in range(PUESTOS))
    assert len(f["torre_pocas"]) >= 1 and sum(len(f[f"puesto_{k + 1}_empujar"]) // 2 for k in range(PUESTOS)) >= 4
    for e in corta.estaciones:
        assert any(x == PARADA for _, x, _ in e.cambios)


# --- búsqueda de parámetros ---


@pytest.fixture(scope="module")
def cfg_torre():
    return json.loads((RAIZ / "universos/linea-torre.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("nombre", list(par.PARAMETROS))
def test_un_parametro_se_lee_como_se_pone_y_no_toca_la_base(cfg_torre, nombre):
    antes = json.dumps(cfg_torre)
    p = par.PARAMETROS[nombre]
    for v in (p.desde, p.hasta):
        nueva = par.aplicar(cfg_torre, {nombre: v})
        assert par.actuales(nueva) == pytest.approx(par.actuales(cfg_torre) | {nombre: v})
    assert json.dumps(cfg_torre) == antes


def test_aplicar_los_valores_actuales_no_cambia_nada(cfg_torre):
    assert par.aplicar(cfg_torre, par.actuales(cfg_torre)) == cfg_torre


def test_un_candidato_lleva_las_mismas_cajas(cfg_torre, torre):
    otro = uni.desde_config(par.aplicar(cfg_torre, {"entrada_m_s": 0.26, "hueco_mm": 130}))
    cajas = [[(f.nombre, y, giro, peso, d) for f, _, y, giro, peso, d in islice(_base(x.generador, x.formatos), 200)] for x in (torre, otro)]
    assert cajas[0] == cajas[1]


def test_el_ritmo_no_depende_de_donde_cae_el_corte():
    parejo = [4.0 * k for k in range(1, 100)]
    for desde in (60.0, 61.3, 63.9):
        for hasta in (180.0, 182.7):
            assert par.por_minuto(parejo, desde, hasta) == pytest.approx(15.0)


def test_una_linea_que_se_clava_pierde_ritmo():
    clavada = [4.0 * k for k in range(1, 31)]                       # el último, a los 120 s
    assert par.por_minuto(clavada, 60.0, 180.0) == pytest.approx(7.5)
    assert par.por_minuto([10.0, 20.0], 60.0, 180.0) == 0.0


@pytest.mark.parametrize("nombre, unidad, ritmo", [("linea-torre", "kits", 10.0), ("linea-rompecabezas", "cajas", 30.0), ("linea-pack", "cajas", 30.0)])
def test_la_busqueda_mide_cualquier_universo_del_catalogo(nombre, unidad, ritmo, monkeypatch):
    """Con cantidades fijas cuenta kits; con bandejas distintas entre sí, cajas. Acá salen 30 cajas por minuto, de a tres."""
    from types import SimpleNamespace as N
    from linea.escena import linea
    cfg = json.loads((RAIZ / f"universos/{nombre}.json").read_text(encoding="utf-8"))
    kits = [{"t": 6.0 * k, "cajas": [{"error": (0.0, 0.0)}] * 3} for k in range(1, 31)]
    r = N(eventos_delta=[{"tipo": "suelta", "t": 2.0 * k} for k in range(1, 91)], kits=kits, estaciones=[], final=N(encajonados=[(k["t"], 1) for k in kits]),
          contadores={"entradas": 0, "demora_alta_s": 0.0, "delta_al_retorno": 0})
    monkeypatch.setattr(linea, "correr_linea", lambda u, observador: r)
    monkeypatch.setattr(par, "fallas", lambda *_: [])
    x = par.evaluar(cfg, {}, 0, 180.0)
    assert x["unidad"] == unidad and x["ritmo"] == x["delta"] == x["scara"] == pytest.approx(ritmo)


def test_la_busqueda_ve_las_bandejas_mal_armadas():
    lleva = lambda *fs: {"cajas": [{"formato": f} for f in fs]}      # noqa: E731
    pack, torre, planificado, suelto = (uni.cargar(RAIZ / f"universos/linea-{n}.json") for n in ("pack", "torre", "rompecabezas", "sin-planificar"))
    assert par.mal_armadas(pack, [lleva("F2", "F1", "F3"), lleva("F1", "F1", "F3"), lleva("F1", "F2")]) == 2
    assert par.mal_armadas(torre, [lleva("F1", "F3", "F4"), lleva("F1", "F2", "F4"), lleva("F3", "F4")]) == 2
    modulos = {n: a * b for n, a, b in planificado.rompecabezas.tablero.formatos}
    llena = next(m for m in combinations_with_replacement(modulos, 6) if sum(modulos[f] for f in m) == 48)
    assert par.mal_armadas(planificado, [lleva(*llena), lleva(*llena[1:])]) == 1
    assert par.mal_armadas(suelto, [lleva(*llena), lleva(*llena[1:]), lleva(*llena, *llena)]) == 1


def test_un_universo_imposible_es_una_falla_y_no_corta_la_busqueda(cfg_torre):
    r = par.evaluar(cfg_torre, {"balanza_m_s": 3.0}, 0, 90.0)
    assert r["ritmo"] == 0.0 and r["fallas"][0].startswith("no corre")


def test_la_busqueda_descarta_la_caja_que_se_inclina_pero_no_la_rechazada():
    from types import SimpleNamespace as N
    mira = par.Inclinacion((1.0, 1.2, -0.5, -0.2))
    d = N(xpos=np.array([[0.51, 0.0, 0.8], [1.11, -0.38, 0.7]]), xmat=np.zeros((2, 9)))
    d.xmat[:, 8] = math.cos(math.radians(18.5)), math.cos(math.radians(50))
    activas = [N(estado="linea", cuerpo=N(body=b)) for b in (0, 1)]
    for k in range(par.Inclinacion.CADA):
        mira(0.001 * k, None, d, activas)
    assert mira.peor[0] == pytest.approx(18.5) and mira.peor[2] == pytest.approx(0.51)
    assert mira.peor[0] > par.INCLINA_MAX
