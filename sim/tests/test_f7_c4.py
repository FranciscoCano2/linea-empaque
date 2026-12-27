"""F7: C4, la cinta que lleva la caja de envío llena a la cerradora y al paletizador (`plc/c4.py`)."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ / "sim"), str(RAIZ / "scripts"), str(RAIZ / "sim/experimentos")]

from criterio_f3 import QUIETA, QUIETA_MM, Movimiento, Quietud  # noqa: E402
from criterio_torre import filas_c4  # noqa: E402
from f7_junta_c4 import GIROS, JUNTA, MEDIAS, armar, correr  # noqa: E402
from linea.escena import disposicion as disp_mod  # noqa: E402
from linea.escena.final import CERRADA  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.optimizador.parametros import aplicar  # noqa: E402
from linea.plc.c4 import C4  # noqa: E402
from linea.plc.emergencia import Parada  # noqa: E402
from linea.plc.estaciones import BLOQUEADA, ESPERA, FALLA, PASOS_CERRADORA, TRABAJANDO, c4 as mirar_c4, secuencia  # noqa: E402

DT, ZONA, HAZ, PASE, V, RAMPA, T_CIERRE = 0.001, 0.5, 0.4, 0.012, 0.5, 1.5, 2.0
PASO, LARGO = 0.5, 0.39
T_AVANCE = PASO / V + V / RAMPA


class _Banco:
    """C4 con las cajas en una dimensión: cada una avanza con la cinta que tiene debajo del centro."""

    def __init__(self):
        self.c4 = C4(4, ZONA, HAZ, PASE, V, RAMPA, T_AVANCE, T_CIERRE)
        self.t, self.cajas = 0.0, []                         # centro de cada caja, de adelante para atrás
        self.luz = np.inf
        self.vel_min = {}

    def haces(self) -> list[bool]:
        return [any(abs(x - (k * ZONA + HAZ)) < LARGO / 2 for x in self.cajas) for k in range(4)]

    def entra(self) -> None:
        self.c4.cierre.recibir("abierta")
        self.cajas.append(0.25 - PASO)

    def girar(self, dt: float) -> None:
        for _ in range(round(dt / DT)):
            self.c4.scan(self.t, self.haces())
            v = [z.avanzar(DT) for z in self.c4.zonas]
            # antes de entrar la mueve C3, que lleva la misma velocidad que la primera zona
            self.cajas = [x + v[min(max(int(x // ZONA), 0), 3)] * DT for x in self.cajas]
            for a, b in zip(self.cajas, self.cajas[1:]):
                self.luz = min(self.luz, a - b - LARGO)
            self.t += DT

    def tomar(self) -> None:
        assert self.c4.descarga.lista
        self.c4.descarga.llevada = True
        self.cajas.pop(0)


@pytest.fixture()
def banco():
    b = _Banco()
    b.girar(0.1)
    return b


def test_una_caja_sola_llega_al_robot_sin_parar_en_las_de_espera(banco):
    b = banco
    ce, m = secuencia(b.c4.cierre, PASOS_CERRADORA), mirar_c4(b.c4)
    assert ce(0) == (ESPERA, "falta una caja llena") and m(0) == (ESPERA, "falta una caja cerrada")
    b.entra()
    b.girar(T_AVANCE + 0.01)
    assert b.cajas[0] == pytest.approx(0.25, abs=1e-3) and ce(0) == (TRABAJANDO, "cierra una caja")
    assert b.c4.cierre.carga == "abierta"
    b.girar(T_CIERRE)
    assert b.c4.cierre.carga == "cerrada" and ce(0) == (TRABAJANDO, "sale la caja cerrada") and m(0)[0] == TRABAJANDO
    t0 = b.t
    while not b.c4.descarga.lista:
        b.girar(DT)
    assert b.t - t0 < 3.6                                    # 1,53 m a 0,5 m/s y las dos rampas: no frenó en el camino
    assert b.cajas[0] == pytest.approx(3 * ZONA + HAZ + V * V / 2 / RAMPA - LARGO / 2, abs=2e-3)
    assert all(z.motor[-1][1] == 0 and len(z.motor) == 2 for z in b.c4.zonas[1:])
    b.girar(0.2)                                             # la zona anterior termina de frenar, vacía
    assert m(0) == (BLOQUEADA, "espera al paletizador") and b.c4.cierre.libre
    b.tomar()
    b.girar(0.01)
    assert b.c4.descarga.libre and m(0) == (ESPERA, "falta una caja cerrada")


def test_con_el_robot_ocupado_las_cajas_esperan_de_a_una_por_zona(banco):
    b = banco
    for _ in range(4):
        assert b.c4.cierre.libre                             # C3 puede seguir mientras quede lugar
        b.entra()
        b.girar(8.0)
    zonas = b.c4.zonas
    assert [z.carga for z in zonas] == ["cerrada"] * 4 and not any(z.marcha for z in zonas)
    assert [int(x // ZONA) for x in b.cajas] == [3, 2, 1, 0]
    for x in b.cajas:                                        # cada una, apoyada en una sola cinta
        assert x % ZONA - LARGO / 2 > PASE / 2 and x % ZONA + LARGO / 2 < ZONA - PASE / 2
    assert secuencia(b.c4.cierre, PASOS_CERRADORA)(0) == (BLOQUEADA, "C4 no tiene lugar")
    with pytest.raises(RuntimeError, match="zona ocupada"):
        b.c4.cierre.recibir("abierta")
    b.tomar()
    b.girar(6.0)                                             # corren un lugar y C3 puede mandar otra
    assert [int(x // ZONA) for x in b.cajas] == [3, 2, 1] and b.c4.cierre.libre and b.c4.descarga.lista
    assert b.luz > 0.09


def test_si_la_caja_no_llega_la_zona_falla_y_se_rearma(banco):
    b = banco
    b.entra()
    b.girar(T_AVANCE + T_CIERRE + 0.5)
    alta = b.cajas.pop()                                     # alguien la saca entre la cerradora y la espera
    b.girar(5.0)
    z = b.c4.zonas[1]
    assert mirar_c4(b.c4)(0) == (FALLA, "una caja no llegó al final de su zona") and not z.marcha
    b.cajas.append(max(alta, ZONA + 0.25))
    z.rearme = True
    b.girar(5.0)
    assert b.c4.descarga.lista and mirar_c4(b.c4)(0)[0] == BLOQUEADA


@pytest.mark.parametrize("nombre", [c["nombre"] for c in json.loads((RAIZ / "universos" / "catalogo.json").read_text(encoding="utf-8"))])
def test_cada_planta_tiene_el_haz_donde_lo_pide_su_caja_de_envio(nombre):
    u = cargar(RAIZ / "universos" / f"{nombre}.json")
    d, largo = disp_mod.cargar(u.disposicion), u.soportes["caja_envio"].medidas[0]
    acu, c3 = d.acumuladoras["c4"], d.cintas["c3"]
    assert np.allclose(acu.recta.desde, c3.hasta) and len(acu.zonas) == 4
    # el frente corta el haz cuando la caja ya dejó la zona anterior, y con el margen justo
    assert acu.pos_sensores[0] - largo == pytest.approx(0.010, abs=0.0025)
    ix = u.cintas["c3"].indexado
    assert u.cintas[acu.zonas[0]].velocidad == ix.velocidad and acu.rampa == ix.aceleracion


def test_mover_la_velocidad_de_c3_mueve_la_de_c4():
    cfg = json.loads((RAIZ / "universos" / "linea-torre.json").read_text(encoding="utf-8"))
    nueva = aplicar(cfg, {"c3_m_s": 0.6})
    assert nueva["cintas"]["c4"]["velocidad_m_s"] == nueva["cintas"]["c3"]["indexado"]["velocidad_m_s"] == 0.6


# --- la línea, con una parada mientras la caja cruza de C3 a C4 y otra entre dos zonas ----------------

PARADAS = (Parada(16.5, 17.3, 17.8, 18.3), Parada(22.0, 22.8, 23.3, 23.8))


class _Envio:
    """Cuánto se corren las cajas adentro de la de envío desde que C3 arranca, y por dónde pasa cada una."""

    def __init__(self):
        self.adentro: dict[int, list[np.ndarray]] = {}
        self.x: dict[int, list[tuple[float, float]]] = {}

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        if round(t * 1000) % 10:
            return
        for a in soportes:
            if a.pieza.forma not in ("caja_envio", CERRADA):
                continue
            p, R = d.xpos[a.cuerpo.body], d.xmat[a.cuerpo.body].reshape(3, 3)
            self.x.setdefault(a.pieza.caja.id, []).append((t, float(p[0])))
            if a.pieza.forma == "caja_envio" and p[0] > 0.206:       # salió del puesto de carga
                for x in activas:
                    q = R.T @ (d.xpos[x.cuerpo.body] - p)
                    if x.estado == "suelta" and np.all(np.abs(q) < (0.195, 0.16, 0.06)):
                        self.adentro.setdefault(x.pieza.caja.id, []).append(q[:2])


@pytest.fixture(scope="module")
def corrida():
    u = cargar(RAIZ / "universos" / "linea-corto.json")
    u = dataclasses.replace(u, duracion=29.0, paradas=PARADAS, encajonado=dataclasses.replace(u.encajonado, kits_por_caja=2))
    envio, quietud, mov = _Envio(), Quietud(PARADAS), Movimiento(u)

    def mirar(*x):
        for ojo in (envio, quietud, mov):
            ojo(*x)
    return u, correr_linea(u, observador=mirar), envio, quietud, mov


def test_la_caja_cruza_a_c4_con_lo_suyo_en_su_lugar(corrida):
    u, r, envio, quietud, mov = corrida
    assert r.contadores["final_cajas_cerradas"] == 1 and r.contadores["final_cajas_incompletas"] == 0
    _, abierta, cerrada = r.final.cierres[0]
    parada = [x for t, x in envio.x[abierta] if PARADAS[0].t + 0.6 < t < PARADAS[0].marcha]
    corte = disp_mod.cargar(u.disposicion).cintas["c3"].hasta[0]
    assert abs(parada[0] - corte) < 0.15 and max(parada) - min(parada) < 1e-4        # quedó a caballo de las dos cintas
    otra = [x for t, x in envio.x[cerrada] if PARADAS[1].t + 0.6 < t < PARADAS[1].marcha]
    assert otra and max(otra) - min(otra) < 1e-4
    assert len(envio.adentro) >= 6
    for q in envio.adentro.values():
        assert np.abs(np.array(q) - q[0]).max() < 5e-4
    assert r.contadores["final_c4_error_mm"] < 1.5
    tomas = [t for t, tipo, i in r.final.robots[1].eventos if tipo == "toma" and i == cerrada]
    paradas = sum(p.marcha - p.t for p in PARADAS)
    assert tomas and tomas[0] - r.reloj.real(r.inicios_indexado["c3"][0]) - paradas < 9.0


def test_el_criterio_mide_c4(corrida):
    u, r, *_ = corrida
    filas = filas_c4(u, r)
    assert [ok for *_, ok in filas[1:]] == [True, True] and "1 cajas" in filas[0][1]
    assert filas_c4(u, dataclasses.replace(r, final=dataclasses.replace(r.final, cierres=[])))[0][2] is None


def test_las_paradas_y_los_estados_cubren_a_c4(corrida):
    u, r, envio, quietud, mov = corrida
    assert quietud.maquinas_mm < QUIETA_MM and quietud.cajas < QUIETA
    assert mov.sin_trabajar(r) == {}
    nombres = [e.nombre for e in r.estaciones]
    assert nombres.index("c3") < nombres.index("cerradora") < nombres.index("c4") < nombres.index("paletizador")
    assert not [x for e in r.estaciones for x in e.cambios if x[1] == FALLA]


def test_el_guion_lleva_los_motores_de_c4(corrida):
    u, r, *_ = corrida
    cintas = {c["geom"]: c for c in armar_linea(r).encabezado["cintas"]}
    for n, z in zip(("c4_z01", "c4_z02", "c4_z03", "c4_z04"), r.final.zonas_c4):
        c = cintas[n]
        assert c["velocidad_m_s"] == V and c["arranques"]["rampa_m_s2"] == RAMPA and c["arranques"]["inicial"] == 0
        assert [anda for _, anda in c["arranques"]["movimientos"]] == [(k + 1) % 2 for k in range(len(z.motor))]


@pytest.mark.parametrize("nombre", ["rompecabezas", "canto", "pack", "suelto"])
def test_cada_zona_va_un_poco_mas_baja_que_la_anterior(nombre):
    d = disp_mod.cargar(cargar(RAIZ / f"universos/linea-{nombre}.json").disposicion)
    alturas = [d.z_cinta, *(d.cintas[z].z for z in d.acumuladoras["c4"].zonas)]
    assert np.allclose(-np.diff(alturas), 0.00005)


def test_la_planta_no_se_carga_con_c4_a_la_misma_altura():
    u = cargar(RAIZ / "universos/linea-corto.json")
    d = disp_mod.cargar(u.disposicion)
    planas = {n: dataclasses.replace(t, z=None) if n.startswith("c4_") else t for n, t in d.cintas.items()}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(disp_mod, "cargar", lambda ruta: dataclasses.replace(d, cintas=planas))
        with pytest.raises(ValueError, match="0,05 mm más baja"):
            correr_linea(dataclasses.replace(u, duracion=0.01))


def test_la_caja_de_envio_no_choca_con_el_canto_de_la_zona_siguiente():
    """Con las cintas a la misma altura, a veces el borde de la caja pega contra el canto y la caja gira."""
    def giros(baja: float) -> list[float]:
        sale = []
        for medias in MEDIAS.values():
            m, cintas = armar(baja, medias, 0.9, 0.0)
            for giro in GIROS:
                sale += [correr(m, cintas, medias, JUNTA - medias[0] - 0.03 + q, giro, lambda t: V, 0.12)[1]
                         for q in np.linspace(0, DT * V, 60, endpoint=False)]
        return sale

    assert max(giros(0.0)) > 1.0
    assert max(giros(0.00005)) < 0.01
