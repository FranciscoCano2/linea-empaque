"""Tests de F8: lo que ve la cámara de packs. El film de Python y el del reproductor tienen que ser el mismo."""

from __future__ import annotations

import re

import numpy as np
import pytest

from linea.escena import film
from linea.escena.camaras import BAJO_LA_CAMARA, RETARDO, camaras
from linea.escena.disposicion import cargar as cargar_disposicion
from linea.escena.universo import RAIZ, cargar

CAJA = np.array([0.025, 0.023, 0.015])


def test_las_medidas_del_film_son_las_del_reproductor():
    ts = (RAIZ / "web/src/reproductor/packs.ts").read_text(encoding="utf-8")
    for nombre, valor in (("FILM", film.FILM), ("JUNTA", film.JUNTA)):
        assert float(re.search(rf"const {nombre} = ([\d.]+);", ts).group(1)) == valor
    base, paso = re.search(r"mx \* \(([\d.]+) \+ ([\d.]+) \* \(n % 4\)\)", ts).groups()
    for n in range(6):
        assert film.roto(CAJA, n, 2, 3)[1][0] == pytest.approx((CAJA[0] + film.FILM) * (float(base) + float(paso) * (n % 4)))


def test_las_seis_cajas_llenan_el_pack_sin_pisarse():
    bordes = [(c - m, c + m) for c, m in (film.caja_en_pack(CAJA, n, 2, 3) for n in range(6))]
    for i, (a0, a1) in enumerate(bordes):
        for b0, b1 in bordes[i + 1:]:
            assert np.any(a1[:2] < b0[:2]) or np.any(b1[:2] < a0[:2])
    junto = np.max([b for _, b in bordes], axis=0)
    assert junto == pytest.approx(CAJA * [2, 3, 1] - [film.JUNTA, film.JUNTA, 0])
    assert np.all(film.entero(CAJA, 2, 3) > junto)


@pytest.mark.parametrize("n", range(6))
@pytest.mark.parametrize("parte", [None, 0.3, 0.9])
def test_el_film_roto_tapa_desde_el_borde_del_pack_hacia_adentro(n, parte):
    lado = np.sign(film.lugar(n, 2, 3)[0])
    centro, medias = film.roto(CAJA, n, 2, 3, parte)
    afuera, adentro = lado * centro[0] + medias[0], lado * centro[0] - medias[0]
    assert afuera == pytest.approx(CAJA[0] + film.FILM)
    assert -CAJA[0] < adentro < CAJA[0]                       # deja una parte de la caja sin tapar


def test_la_foto_del_pack_se_saca_cuando_salio_del_tunel():
    u = cargar(RAIZ / "universos/linea-pack.json")
    d = cargar_disposicion(u.disposicion)
    c = camaras(d)
    assert set(c) == {"camara1", "camara2", "camara3", "camara_pack"}
    cam, a = c["camara_pack"], d.agrupadora
    tunel = d.cintas[a.tunel].desde[0] + d.cintas[a.tunel].largo
    for f in u.formatos.values():
        cola = a.camara[0] + RETARDO["camara_pack"] - 2 * f.medias[0]
        # la línea de la lente a la cola, a la altura de la cara de arriba, pasa por afuera de la boca del túnel
        sube = (a.alto_tunel - 2 * f.medias[2]) / (BAJO_LA_CAMARA - 2 * f.medias[2])
        assert cola > tunel and cola + (a.camara[0] - cola) * sube > tunel
        px, _ = cam.proyectar(np.array([[cola + x, y, d.z_cinta + 2 * f.medias[2]] for x in (0, 2 * f.medias[0]) for y in (-f.medias[1], f.medias[1])]))
        assert np.all((px > 0) & (px < cam.pixeles))          # entra entero en la imagen


def test_sin_agrupadora_no_hay_camara_de_packs():
    assert set(camaras(cargar_disposicion(cargar(RAIZ / "universos/linea-rompecabezas.json").disposicion))) == {"camara1", "camara2", "camara3"}
