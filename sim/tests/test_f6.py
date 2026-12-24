"""Tests de F6: entrada por lotes."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena import universo as uni  # noqa: E402
from linea.escena.generador import Lotes  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402


@pytest.fixture(scope="module")
def u():
    v = uni.cargar(RAIZ / "universos/linea-suelto.json")
    return dataclasses.replace(v, generador=dataclasses.replace(v.generador, tanda=None, repone=False, lote=6))


def _cajas(u, demora, duracion=400.0):
    """Las cajas que entran si la balanza decide `demora()` segundos después de cada una, y a la hora de
    cada una, cuántas aceptadas de su lote había."""
    lotes, cajas, decide = Lotes(u.generador, u.formatos, 0.2, duracion), [], []
    t, ultima, espera = 0.0, 0.0, None
    while t < duracion:
        while decide and decide[0][0] <= t:
            _, c = decide.pop(0)
            f = u.formatos[c.formato]
            lotes.decidir(abs(c.peso - f.peso) <= 3 * f.sigma)
        espera = espera or lotes.proxima(t)
        if espera is not None and espera.t <= t:
            cajas.append((espera, lotes.lotes))
            ultima = max(ultima, t + demora())           # la balanza decide en orden
            decide.append((ultima, espera))
            espera = None
        t += 0.01
    return cajas


def _buena(u, c) -> bool:
    return abs(c.peso - u.formatos[c.formato].peso) <= 3 * u.formatos[c.formato].sigma


def test_cada_lote_junta_seis_aceptadas_de_un_formato(u):
    cajas = _cajas(u, lambda: 3.0)
    assert len(cajas) > 100 and any(not _buena(u, c) for c, _ in cajas)
    for n in range(max(l for _, l in cajas)):
        lote = [c for c, l in cajas if l == n]
        assert {c.formato for c in lote} == {["F1", "F2", "F3"][n % 3]}
        assert sum(_buena(u, c) for c in lote) == 6 and _buena(u, lote[-1])


def test_la_secuencia_no_depende_de_cuando_se_decide(u):
    rng = np.random.default_rng(4)
    a, b = _cajas(u, lambda: 1.0), _cajas(u, lambda: rng.uniform(0.5, 5.0))
    n = min(len(a), len(b))
    assert n > 80
    for (x, lx), (y, ly) in zip(a[:n], b[:n]):
        assert (x.id, x.formato, x.peso, x.giro, x.defecto, lx) == (y.id, y.formato, y.peso, y.giro, y.defecto, ly)
    assert [x.t for x, _ in a[:n]] != [y.t for y, _ in b[:n]]


def test_las_cajas_no_se_pisan_en_la_entrada(u):
    cajas = [c for c, _ in _cajas(u, lambda: 1.0)]
    for x, y in zip(cajas, cajas[1:]):
        assert y.t - x.t >= (2 * u.formatos[y.formato].medias[0] + u.generador.hueco[0]) / 0.2 - 1e-9


def test_la_linea_espera_a_la_balanza_antes_de_cambiar_de_formato(u):
    """En la línea simulada: ninguna caja del segundo lote entra antes de que se acepte la sexta del primero."""
    r = correr_linea(dataclasses.replace(u, duracion=16.0))
    pesajes = [ev for ev in r.eventos if ev["tipo"] == "pesaje"]
    sexta = [ev["t"] for ev in pesajes if ev["aceptada"]][5]
    segundo = [p.caja for p in r.piezas if p.caja.formato == "F2"]
    assert pesajes[0]["formato"] == "F1" and segundo and segundo[0].t >= sexta - 1e-9


def test_lote_y_tanda_no_se_combinan():
    cfg = json.loads((RAIZ / "universos/linea-suelto.json").read_text(encoding="utf-8"))
    cfg["generador"]["lote"] = 6
    with pytest.raises(ValueError, match="lote"):
        uni._cargar_linea(cfg)
