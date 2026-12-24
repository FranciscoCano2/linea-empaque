"""Tests de F7: la secuencia de cajas no depende de cuándo se decide cada rechazo."""

from __future__ import annotations

import dataclasses
import sys
from collections import Counter
from itertools import islice
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena import universo as uni  # noqa: E402
from linea.escena.generador import ATRASO_REPOSICION, Tandas, _base, flujo_linea  # noqa: E402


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
