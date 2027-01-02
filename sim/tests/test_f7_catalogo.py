"""Tests de F7: los universos que ofrece el reproductor (`universos/catalogo.json`)."""

from __future__ import annotations

import json

import pytest

from linea.escena import disposicion as disp_mod
from linea.escena import universo as uni
from linea.escena.universo import RAIZ

CATALOGO = json.loads((RAIZ / "universos/catalogo.json").read_text(encoding="utf-8"))
NOMBRES = [c["nombre"] for c in CATALOGO]
SIN_TORRE = {"linea-pack"}                                   # los packs van en su propia celda


def _cargar(nombre):
    return uni.cargar(RAIZ / f"universos/{nombre}.json")


def test_no_se_repite_ninguno_y_todos_tienen_titulo_y_descripcion():
    assert len(set(NOMBRES)) == len(NOMBRES) == len({c["titulo"] for c in CATALOGO})
    assert all(c["titulo"] and c["descripcion"] for c in CATALOGO)
    # la página abre en inglés
    assert all(c["en"]["titulo"] and c["en"]["descripcion"] for c in CATALOGO)


@pytest.mark.parametrize("nombre", NOMBRES)
def test_cada_universo_es_la_linea_entera_y_usa_la_torre(nombre):
    u = _cargar(nombre)
    assert u.nombre == nombre and u.encajonado is not None and u.acomodo is not None
    assert (disp_mod.cargar(u.disposicion).bandejas is None) == (nombre in SIN_TORRE)


def test_la_emergencia_es_la_linea_completa_con_una_parada():
    """Las mismas cajas y la misma planta: lo único que cambia es la parada y lo que dura."""
    linea, emergencia = (dict(_cargar(n).config) for n in ("linea-rompecabezas", "linea-emergencia"))
    assert len(emergencia.pop("paradas")) == 1
    for c in (linea, emergencia):
        for k in ("nombre", "descripcion", "duracion_s"):
            del c[k]
    assert linea == emergencia


def test_de_canto_entran_mas_kits_y_en_los_cuatro_puestos():
    u = _cargar("linea-canto")
    d = disp_mod.cargar(u.disposicion)
    kits = {a.orientacion: a.kits for a in u.acomodo.candidatos}
    assert d.volteador is not None and len(d.bandejas.centros) == 4
    assert u.acomodo.elegido.orientacion == "canto" and kits["canto"] == 6 > kits["acostada"] == 4
    # las cajas de las puntas no sobresalen de la bandeja
    borde = max(abs(x) + u.formatos[f].medias[0] for f, x in u.lugares_kit().items())
    assert borde <= u.soportes["bandeja"].medidas[0] / 2
