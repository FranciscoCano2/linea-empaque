"""F5: optimizador de acomodo, paletizador con límites por eje y brazo entero, y volteador."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.cinematica.brazos import Recorrido  # noqa: E402
from linea.escena import disposicion as dm  # noqa: E402
from linea.escena.final import elegir_acomodo  # noqa: E402
from linea.escena.linea import _lugares_kit  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.optimizador import acomodo as aco  # noqa: E402
from linea.plc.encajonado import EJES_PALETIZADOR, LIMITES_PALETIZADOR  # noqa: E402

MM = 1e-3
ACTUALES = {"F1": (0.060, 0.100, 0.020), "F2": (0.080, 0.120, 0.030), "F3": (0.100, 0.140, 0.040)}
FINOS = {"F1": (0.060, 0.100, 0.032), "F2": (0.080, 0.120, 0.032), "F3": (0.090, 0.140, 0.032)}
LUGARES = {"F1": 0.105, "F2": 0.0, "F3": -0.105}


@pytest.fixture(scope="module")
def u():
    return cargar(RAIZ / "universos/linea-suelto.json")


# --- optimizador ------------------------------------------------------------------------------


def test_orientar_conserva_la_caja():
    for o in aco.ORIENTACIONES:
        assert sorted(aco.orientar((1, 2, 3), o)) == [1, 2, 3]
    assert aco.orientar((90, 140, 32), "acostada") == (90, 140, 32)
    assert aco.orientar((90, 140, 32), "canto") == (32, 140, 90)
    assert aco.orientar((90, 140, 32), "parada") == (32, 90, 140)


@pytest.mark.parametrize("formatos, interior, kits, elige", [
    # resueltos a mano (docs/fase-5.md)
    (ACTUALES, (382, 312, 76), (4, 0, 0), "acostada"),       # la de hoy: de canto la F3 mide 100 y no entra
    (ACTUALES, (382, 312, 106), (6, 4, 0), "acostada"),      # con más alto, tampoco conviene
    (ACTUALES, (382, 312, 146), (8, 4, 4), "acostada"),      # parada entra: dos filas de 100 y dos intercalados
    (FINOS, (382, 312, 146), (8, 6, 9), "acostada"),         # parada mete más, pero el volteador no la hace
    (FINOS, (382, 312, 93), (4, 6, 0), "canto"),             # el universo de canto
    (FINOS, (382, 312, 64), (4, 0, 0), "acostada"),
])
def test_casos_resueltos_a_mano(formatos, interior, kits, elige):
    e = aco.elegir(formatos, LUGARES, 0.105, tuple(v * MM for v in interior))
    assert tuple(c.kits for c in e.candidatos) == kits
    assert e.elegido.orientacion == elige
    assert e.descartada == ("parada" if kits[2] > max(kits[:2]) else None)


def test_si_empatan_gana_la_mas_baja():
    cubos = {"A": (0.04, 0.10, 0.05), "B": (0.04, 0.10, 0.05)}
    e = aco.elegir(cubos, {"A": 0.03, "B": -0.03}, 0.06, (0.30, 0.10, 0.05))
    assert e.candidatos[0].kits == e.candidatos[1].kits > 0
    assert e.elegido.orientacion == "canto" and e.elegido.alto_max == pytest.approx(0.04)


def test_nada_entra():
    with pytest.raises(ValueError, match="ningún kit"):
        aco.elegir(ACTUALES, LUGARES, 0.105, (0.382, 0.312, 0.030))


def _cajas(formatos, a: aco.Acomodo) -> list[np.ndarray]:
    """[mín, máx] de cada caja del acomodo lleno, desde el centro del fondo de la de envío."""
    cajas = []
    pisos = {}                                               # de cada capa, las cajas de abajo
    for l in a.lugares:
        for f, x in LUGARES.items():
            m = np.array(aco.orientar(formatos[f], a.orientacion))
            c = np.array([l.largo + (-x if l.girado else x), l.ancho])
            lo, hi = c - m[:2] / 2, c + m[:2] / 2
            debajo = [z for (p, q, z) in pisos.get(l.capa - 1, []) if (np.minimum(hi, q) - np.maximum(lo, p) > 1e-6).all()]
            z = max(debajo, default=0.0)
            pisos.setdefault(l.capa, []).append((lo, hi, z + m[2]))
            cajas.append(np.array([[*lo, z], [*hi, z + m[2]]]))
    return cajas


@pytest.mark.parametrize("formatos, alto", [(ACTUALES, 76), (ACTUALES, 106), (ACTUALES, 146), (FINOS, 93), (FINOS, 160), (FINOS, 200)])
def test_el_acomodo_entra_y_no_se_pisa(formatos, alto):
    """Se apilan las cajas de verdad, una por una: ninguna se mete en otra ni sale de la de envío."""
    interior = np.array([382, 312, alto]) * MM
    for o in aco.VOLTEABLES:
        a = aco.acomodar(formatos, LUGARES, 0.105, tuple(interior), o)
        cajas = _cajas(formatos, a)
        assert len(cajas) == 3 * a.kits
        for c in cajas:
            assert (c[0, :2] >= -interior[:2] / 2 - 1e-9).all() and (c[1, :2] <= interior[:2] / 2 + 1e-9).all()
            assert c[1, 2] <= interior[2] + 1e-9
        for i, c in enumerate(cajas):
            for b in cajas[:i]:
                assert (np.minimum(c[1], b[1]) - np.maximum(c[0], b[0])).min() <= 1e-9


def test_los_universos_de_hoy_siguen_acostados(u):
    e = elegir_acomodo(u, _lugares_kit(u, u.soportes["bandeja"]))
    assert e.elegido.orientacion == "acostada" and e.elegido.kits == u.encajonado.kits_por_caja == 4
    assert [(l.capa, l.girado) for l in e.elegido.lugares] == [(0, False), (0, False), (1, True), (1, True)]


def test_separacion_pareja():
    assert aco.paso_entre_lugares(LUGARES) == pytest.approx(0.105)
    with pytest.raises(ValueError):
        aco.paso_entre_lugares({"A": 0.1, "B": 0.0, "C": -0.2})


# --- paletizador ------------------------------------------------------------------------------


def test_los_limites_del_paletizador_se_respetan_y_no_lo_frenan(u):
    """Movimientos de esquina a esquina de su zona: ninguno pasa, y el ciclo de hoy no se alarga."""
    p = dm.cargar(u.disposicion).paletizador
    puntos = [(r, phi, z, 0.0) for r in (0.75, 1.55) for phi in (math.pi / 2, math.pi) for z in (0.45, 0.98)]
    for a in puntos:
        for b in puntos:
            if a == b:
                continue
            libre, rec = Recorrido(p, LIMITES_PALETIZADOR, a), Recorrido(p, LIMITES_PALETIZADOR, a, EJES_PALETIZADOR)
            T0, T = libre.ir(0, b), rec.ir(0, b)
            t = np.arange(0, T, 1e-3)
            q = np.array([p.ik(*rec.estado(x)[0]) for x in t])
            v, ac = np.abs(np.diff(q, axis=0)) / 1e-3, np.abs(np.diff(q, 2, axis=0)) / 1e-6
            assert (v.max(axis=0) <= np.array(EJES_PALETIZADOR.v) * 1.002).all()
            assert ((ac + v[1:] / EJES_PALETIZADOR.rampa).max(axis=0) <= np.array(EJES_PALETIZADOR.a) * 1.01).all()
            assert T >= T0 - 1e-12
            if a[2] == b[2] == 0.98:                         # los traslados de verdad van por arriba
                assert T == T0
            assert EJES_PALETIZADOR.fuera_de_recorrido(q) is None
