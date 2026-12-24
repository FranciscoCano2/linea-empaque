"""Tests de F6: entrada por lotes, agrupadora y túnel."""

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
from linea.plc.emergencia import Parada  # noqa: E402
from linea.plc.agrupadora import Agrupadora, Camino, GeometriaGrupo, GeometriaTunel, SenalesAgrupadora, Tunel, ciclo_fila  # noqa: E402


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


# --- agrupadora y túnel: el PLC contra una planta de juguete, en una dimensión ------------------------------

LARGO, TOPE, LLEGA, SALE = 0.05, 0.30, 0.168, 0.072       # m


class PlantaDeJuguete:
    """Cajas que avanzan por el carril hasta el tope y grupos que van al túnel, sin física."""

    def __init__(self, fila=2, filas=3, periodo=1.0, permiso=lambda t: True, formato=None, se_pierde=()):
        self.t, self.periodo, self.se_pierde = 0.0, periodo, se_pierde
        self.formato = formato or (lambda n: ("F1", "F2", "F3")[(n // (fila * filas)) % 3])
        self.tunel = Tunel(GeometriaTunel(LLEGA, SALE), 0.25, 2.0, 3.0, lambda: permiso(self.t), lambda: None)
        self.g = GeometriaGrupo(fila, filas, LARGO, fila * LARGO + 0.03, 0.71, 0.15)
        self.plc = Agrupadora(self.g, 0.25, 2.0, 0.5, 4.0, self.tunel,
                              Camino(0.0, TOPE - fila * LARGO + 0.012 - LARGO / 2 + 0.2, 0.5))
        self.carril, self.grupo, self.en_tunel = [], [], None
        self.entraron, self.proxima = 0, 0.0

    def correr(self, dur: float, dt=0.001):
        a, tn, L = self.plc, self.tunel, self.g.fila * LARGO
        fin = self.t + dur
        while self.t < fin:
            if self.t >= self.proxima and a.permiso():
                a.liberada()
                a.aceptada(self.formato(self.entraron))
                if self.entraron not in self.se_pierde:
                    self.carril.append((-0.2, self.formato(self.entraron)))
                self.entraron, self.proxima = self.entraron + 1, self.t + self.periodo
            v, limite = a.carril.avanzar(dt), TOPE - LARGO / 2
            for k, (x, f) in enumerate(self.carril):
                x = min(x + v * dt, limite)
                self.carril[k], limite = (x, f), x - LARGO
            a.e = SenalesAgrupadora(*(any(abs(x - s) < LARGO / 2 for x, _ in self.carril) for s in (TOPE - L + 0.012, TOPE - 0.012)))
            empujes, entregas = len(a.empujes), len(a.grupos)
            a.scan(self.t)
            if len(a.empujes) > empujes:
                self.grupo += [f for _, f in self.carril[:self.g.fila]]
                self.carril = self.carril[self.g.fila:]
            if len(a.grupos) > entregas:
                assert self.en_tunel is None
                self.en_tunel, self.grupo = -LLEGA, []
            v_g = a.avanzar(dt)
            tn.haz = self.en_tunel is not None and 0.0 <= self.en_tunel < L
            tn.scan(self.t)
            v_t = tn.avanzar(dt)
            if self.en_tunel is not None:
                self.en_tunel += (v_t if self.en_tunel > 0.02 - LLEGA else v_g) * dt
                if self.en_tunel > L + SALE:
                    self.en_tunel = None
            self.t += dt
        return self


@pytest.mark.parametrize("fila, filas, periodo", [(2, 3, 1.0), (3, 2, 1.0), (1, 6, 1.2), (6, 1, 1.0)])
def test_la_agrupadora_junta_cada_disposicion(fila, filas, periodo):
    p = PlantaDeJuguete(fila, filas, periodo).correr(40)
    assert ciclo_fila(p.g, 0.5, 4.0) <= periodo * fila
    assert [f for _, f in p.plc.grupos][:4] == ["F1", "F2", "F3", "F1"]
    assert len(p.plc.empujes) >= filas * len(p.plc.grupos) and p.plc.fallas == p.tunel.fallas == 0
    for (sella, _), (sale, _) in zip(p.tunel.sellados, p.plc.grupos):
        assert 3.0 < sella - sale < 5.5


def test_con_c1_llena_espera_el_pack_y_no_entran_mas_cajas():
    p = PlantaDeJuguete(permiso=lambda t: t > 40)
    p.correr(39)
    # un pack en el túnel, otro juntado y una fila en el carril
    assert p.tunel.estado == "espera_c1" and p.plc.estado == "espera_tunel"
    assert p.entraron == 14 and len(p.grupo) == 6 and len(p.carril) == 2 and not p.plc.permiso()
    p.correr(20)
    assert [f for _, f in p.plc.grupos][:3] == ["F1", "F2", "F3"] and p.plc.fallas == 0


def test_un_pack_con_dos_formatos_deja_la_agrupadora_en_falla():
    p = PlantaDeJuguete(formato=lambda n: "F3" if n == 4 else "F1").correr(20)
    assert p.plc.motivo_falla == "el pack mezcla formatos" and not p.plc.grupos and not p.plc.permiso()
    assert not p.plc.marcha and not p.plc.carril.marcha


def test_una_caja_aceptada_que_no_llega_deja_la_agrupadora_en_falla():
    """Se nota antes de que llegue la que sigue; quien la repone la rearma y el pack sale con las suyas."""
    p = PlantaDeJuguete(se_pierde=(3,)).correr(4.5)
    assert p.plc.motivo_falla == "una caja aceptada no llegó al carril" and p.plc.en_fila == 1
    p.carril.insert(1, (TOPE - 2 * LARGO - 0.03, "F1"))
    p.plc.rearme = True
    p.correr(20)
    assert p.plc.fallas == 1 and [f for _, f in p.plc.grupos][:2] == ["F1", "F2"]


def test_una_caja_de_mas_deja_la_agrupadora_en_falla():
    p = PlantaDeJuguete().correr(1.5)
    p.carril.append((-0.2, "F2"))                 # media fila detrás de la segunda, sin que la balanza la aceptara
    p.correr(3)
    assert p.plc.motivo_falla == "llegó una caja que no se esperaba"


# --- la línea simulada en modo pack ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pack():
    """24 s con una parada de emergencia en medio del último empuje del primer pack."""
    v = uni.cargar(RAIZ / "universos/linea-pack.json")
    return correr_linea(dataclasses.replace(v, duracion=24.0, paradas=(Parada(9.05, 10.0, 10.5, 11.0),)))


def test_el_pack_tiene_seis_cajas_del_mismo_formato_en_su_lugar(pack):
    assert any(t < 9.05 < t + 0.7 for t in pack.agrupadora.empujes) and pack.packs
    for p in pack.packs:
        assert {c["lugar"] for c in p["cajas"]} == set(range(6)) and {c["formato"] for c in p["cajas"]} == {p["formato"]}
        assert max(np.hypot(*c["error"]) for c in p["cajas"]) < 5e-4
    assert pack.contadores["perdidas"] == pack.contadores["agrupadora_fallas"] == pack.contadores["tunel_fallas"] == 0


def test_el_pack_reemplaza_a_sus_cajas(pack):
    por_id = {p.caja.id: p for p in pack.piezas}
    for reg in pack.packs:
        p, cajas = por_id[reg["id"]], [por_id[c["id"]] for c in reg["cajas"]]
        assert p.forma == reg["formato"] and p.caja.peso == pytest.approx(sum(c.caja.peso for c in cajas))
        assert all(c.destino == "pack" and c.desaparece == p.aparece for c in cajas)
        assert np.linalg.norm(p.pos[0] - np.mean([c.pos[-1] for c in cajas], axis=0)) < 5e-4


def test_la_planta_tiene_que_corresponder_al_pack():
    v = uni.cargar(RAIZ / "universos/linea-pack.json")
    otro = dataclasses.replace(v, duracion=0.1, pack=dataclasses.replace(v.pack, fila=3, filas=2))
    with pytest.raises(ValueError, match="empujador de la agrupadora"):
        correr_linea(otro)
