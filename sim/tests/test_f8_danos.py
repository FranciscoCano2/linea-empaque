"""Tests de F8: cajas dañadas, desde que se sortean hasta que el PLC las rechaza."""

from __future__ import annotations

import dataclasses
import math
from collections import Counter

import mujoco
import numpy as np
import pytest

from linea.escena import danos
from linea.escena.generador import flujo_linea
from linea.escena.linea import armar_modelo
from linea.escena.universo import RAIZ, cargar
from linea.plc.entrada import Entrada, FormatoNominal, Geometria


@pytest.fixture(scope="module")
def u():
    return cargar(RAIZ / "universos/linea-vision.json")


def _cajas(gen, formatos, dura=3600.0):
    return list(flujo_linea(gen, formatos, 0.2, dura))


def test_los_danos_no_cambian_las_demas_cajas(u):
    con = _cajas(u.generador, u.formatos)
    sin = _cajas(dataclasses.replace(u.generador, danos={}, tasa_danos=0.0), u.formatos)
    assert len(con) == len(sin)
    for a, b in zip(con, sin):
        if a.defecto in danos.TIPO:
            # era una caja sana: pesa lo mismo y a lo sumo viene dada vuelta
            assert b.defecto == "" and a.peso == b.peso and a.t == b.t
            assert math.sin(a.giro - b.giro) == pytest.approx(0.0, abs=1e-9)
        else:
            assert a == b


def test_cuatro_de_cada_cien_y_aparecen_todas_las_formas(u):
    cajas = _cajas(u.generador, u.formatos, 20000.0)
    c = Counter((x.defecto, abs(x.giro) > 1) for x in cajas if x.defecto in danos.TIPO)
    assert sum(c.values()) / len(cajas) == pytest.approx(0.04, abs=0.005)
    assert set(c) == {(f, v) for f in danos.TIPO for v in (False, True)}
    abiertas = sum(n for (f, _), n in c.items() if f == "abierta")
    assert abiertas / sum(c.values()) == pytest.approx(0.5, abs=0.06)


def test_los_cuerpos_danados_pesan_como_los_sanos_y_no_cambian_de_largo(u):
    mod = armar_modelo(u)
    m, d = mod.m, mujoco.MjData(mod.m)
    mujoco.mj_forward(m, d)
    for f, fm in u.formatos.items():
        sano = mod.cuerpos[f][0]
        for forma, tipo in danos.TIPO.items():
            grupo = mod.cuerpos[danos.grupo(f, forma)]
            assert len(grupo) == u.generador.grupo_danadas
            c = grupo[0]
            assert (c.formato, c.dano) == (f, tipo)
            assert m.body_mass[c.body] == pytest.approx(m.body_mass[sano.body])
            assert m.body_inertia[c.body] == pytest.approx(m.body_inertia[sano.body])
            # la caja que miden los haces: lo que ocupa a lo largo de la cinta, contra la sana
            x = []
            for g in c.geoms:
                R, p = d.geom_xmat[g].reshape(3, 3), d.geom_xpos[g] - d.xpos[c.body]
                if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
                    k = m.geom_dataid[g]
                    v = m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k] + m.mesh_vertnum[k]]
                else:
                    v = np.array([[i, j, l] for i in (-1, 1) for j in (-1, 1) for l in (-1, 1)]) * m.geom_size[g]
                x.append((v @ R.T + p)[:, 0])
            assert (np.concatenate(x).min(), np.concatenate(x).max()) == pytest.approx((-fm.medias[0], fm.medias[0]), abs=1e-6)
    # los sanos no quedaron entre los dañados, y los robots pueden tomar a los dos
    assert all(not c.dano for f in u.formatos for c in mod.cuerpos[f])
    assert len(mod.tomables("R1")) == len(mod.cuerpos["R1"]) + 3 * u.generador.grupo_danadas


def _pasar(dano: str, peso: float) -> Entrada:
    """Una caja de 60 mm por la entrada, a 0,35 m/s."""
    v, dt = 0.35, 0.001
    plc = Entrada(Geometria(0.32, 0.44, 0.005, 0.1, 0.0175), {"F1": FormatoNominal(0.06, 0.025, 0.001)}, 3.0)
    for k in range(3000):
        frente = v * k * dt - 0.1                       # desde S1; la cámara está 80 mm antes
        sobre = lambda x: x <= frente < x + 0.06  # noqa: E731, B023
        foto = "F1" if frente >= -0.08 > frente - v * dt else None
        plc.scan(k * dt, sobre(0.0), sobre(0.32), foto, peso, v * k * dt, dano if foto else "")
    return plc


@pytest.mark.parametrize("dano, peso, sale", [("", 0.025, False), ("abierta", 0.025, True), ("aplastada", 0.025, True), ("", 0.032, True), ("abierta", 0.032, True)])
def test_el_plc_rechaza_por_peso_o_por_dano(dano, peso, sale):
    plc = _pasar(dano, peso)
    pesaje = next(e for e in plc.eventos if e["tipo"] == "pesaje")
    assert pesaje["aceptada"] is not sale and pesaje.get("dano", "") == dano
    assert plc.contadores["disparos"] == plc.contadores["rechazadas"] == int(sale)
