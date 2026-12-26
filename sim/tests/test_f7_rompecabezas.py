"""F7: bandejas rompecabezas. El algoritmo, la entrada por rachas, el planificador y la placa del SCARA."""

from __future__ import annotations

import dataclasses
import itertools
import json
import math
import random
import sys
from collections import Counter, deque
from pathlib import Path
from types import SimpleNamespace as N

import mujoco
import numpy as np
import pytest

from linea.escena import disposicion, final
from linea.escena.generador import Tandas, _base
from linea.escena.universo import cargar, desde_config
from linea.escena.ventosa import PlacaVentosas, agregar_soldaduras
from linea.optimizador import acomodo as aco
from linea.optimizador.rompecabezas import VACIA, Estado, Planificado, PrimerLugar, Tablero, armados, piezas, receta, valores

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "scripts"))
from criterio_f3 import Movimiento  # noqa: E402

UNIVERSOS = ("linea-rompecabezas", "linea-rachas", "linea-sin-planificar")


@pytest.fixture(scope="module")
def u():
    return cargar(RAIZ / "universos/linea-rompecabezas.json")


@pytest.fixture(scope="module")
def tb(u):
    return u.rompecabezas.tablero


def poner(e: Estado, p) -> Estado:
    assert not e.ocupados & p.mascara, "dos cajas en el mismo módulo"
    return Estado(e.ocupados | p.mascara, e.cajas + 1)


def armar(regla, cajas, ventana: int = 6, puestos: int = 4):
    """La línea sin física: `ventana` cajas al alcance y `puestos` bandejas abiertas."""
    estados, puestas, cola, vent = [VACIA] * puestos, [()] * puestos, deque(cajas), []
    salen, vueltas = [], 0
    while cola or vent:
        while len(vent) < ventana and cola:
            vent.append(cola.popleft())
        hay = Counter(vent)
        opciones = [(u[0], -k, f, u[1]) for f in hay for k, e in enumerate(estados) if (u := regla.ubicar(f, e, hay)) is not None]
        if opciones:
            _, k, f, p = max(opciones, key=lambda o: o[:3])
            k = -k
            vent.remove(f)
            estados[k], puestas[k] = poner(estados[k], p), puestas[k] + (p,)
            if not regla.terminada(estados[k]):
                continue
        elif len(vent) < ventana:
            break
        elif (k := regla.soltar(estados)) is None:
            cola.append(vent.pop(0))                     # al retorno
            vueltas += 1
            if vueltas > len(cajas):
                break
            continue
        salen.append(puestas[k])
        estados[k], puestas[k] = VACIA, ()
    return salen, vueltas


def al_azar(tb, n: int, semilla: int) -> list[str]:
    r, mezcla = random.Random(semilla), dict(tb.mezcla)
    return r.choices(list(mezcla), list(mezcla.values()), k=n)


# --- el algoritmo ---------------------------------------------------------------------------


def test_los_armados_llenan_la_bandeja(tb):
    lista = armados(tb)
    assert len(lista) == 1683 and len({receta(a) for a in lista}) == 50
    assert len({frozenset(a) for a in lista}) == len(lista), "ninguno se repite"
    for a in lista:
        assert 5 <= len(a) <= 7
        assert sum(p.mascara for p in a) == tb.llena and sum(p.mascara.bit_count() for p in a) == 48


def test_los_armados_son_todos():
    """En una bandeja chica se puede contar probando todas las combinaciones."""
    chico = Tablero.de((4, 2), {"A": (2, 1), "B": (2, 2)}, {"A": 0.5, "B": 0.5}, (2, 4))
    lugares = [p for lista in piezas(chico).values() for p in lista]
    a_mano = {frozenset(c) for n in (2, 3, 4) for c in itertools.combinations(lugares, n)
              if sum(p.mascara for p in c) == chico.llena and sum(p.mascara.bit_count() for p in c) == 8}
    assert {frozenset(a) for a in armados(chico)} == a_mano


def test_sin_armados_avisa():
    with pytest.raises(ValueError, match="no hay forma"):
        armados(Tablero.de((3, 3), {"A": (2, 2)}, {"A": 1.0}, (1, 4)))


def test_cuanto_falta():
    """Una bandeja de dos lugares donde entra una A o una B: a mano, V = 1 + p(A)·V'. """
    tb = Tablero.de((2, 1), {"A": (1, 1), "B": (2, 1)}, {"A": 0.25, "B": 0.75}, (1, 2))
    falta = valores(tb).falta
    assert falta[Estado(0b01, 1)] == pytest.approx(4.0)              # solo sirve otra A
    # vacía: esperar una B cuesta 1/0,75; una A dejaría 4, así que no conviene usarla
    assert falta[VACIA] == pytest.approx(1 / 0.75)


def test_nunca_queda_sin_salida(tb):
    """Desde cualquier bandeja de la tabla se llega a una llena con alguna pieza."""
    tabla = valores(tb)
    for e, sig in tabla.siguientes.items():
        assert sig and all((q := poner(e, p)).ocupados == tb.llena or q in tabla.falta for p in sig)


@pytest.mark.parametrize("nombre", UNIVERSOS[:2])
def test_planificado_llena_todas(nombre):
    tb = cargar(RAIZ / f"universos/{nombre}.json").rompecabezas.tablero
    salen, vueltas = armar(Planificado(tb), al_azar(tb, 490, 3))
    assert len(salen) > 60 and all(sum(p.mascara for p in a) == tb.llena and 5 <= len(a) <= 7 for a in salen)
    assert len({frozenset(a) for a in salen}) > 20
    assert vueltas < 0.05 * 490


def test_primer_lugar_deja_huecos(tb):
    regla = PrimerLugar(tb)
    salen, _ = armar(regla, al_azar(tb, 490, 3))
    llenas = sum(sum(p.mascara.bit_count() for p in a) == 48 for a in salen)
    assert len(salen) > 60 and llenas < 0.2 * len(salen) and all(len(a) <= 7 for a in salen)
    assert regla.soltar([VACIA] * 4) is None


def test_el_centro_de_cada_pieza(tb):
    p = next(p for p in piezas(tb)["R2"] if p.x == 0 and p.y == 0 and p.girada)
    assert (p.largo, p.ancho) == (3, 2)
    assert tb.centro(p, 0.030) == pytest.approx((-0.075, -0.060))


# --- universos ------------------------------------------------------------------------------


@pytest.mark.parametrize("nombre", UNIVERSOS)
def test_los_universos_cargan(nombre):
    u = cargar(RAIZ / f"universos/{nombre}.json")
    assert u.rompecabezas is not None and u.lugares_kit() == {} and u.encajonado.kits_por_caja == 4
    for f, a, b in u.rompecabezas.tablero.formatos:
        assert [2 * v + 0.006 for v in u.formatos[f].medias[:2]] == pytest.approx([a * 0.030, b * 0.030])


def test_sin_planificar_recibe_las_mismas_cajas(u):
    s = cargar(RAIZ / "universos/linea-sin-planificar.json")
    assert (s.generador, s.formatos) == (u.generador, u.formatos)
    assert (s.rompecabezas.regla, u.rompecabezas.regla) == ("primer_lugar", "planificado")


@pytest.mark.parametrize("cambio, mensaje", [
    (lambda c: c["formatos"]["R1"]["medidas_mm"].update(avance=50), "módulos enteros"),
    (lambda c: c["formatos"]["R1"]["medidas_mm"].update(alto=30), "mismo alto"),
    (lambda c: c["rompecabezas"].update(regla="otra"), "no hay una regla"),
    (lambda c: c["rompecabezas"].update(modulos=[10, 6]), "no entran en la bandeja"),
    (lambda c: c["encajonado"].update(kits_por_caja=3), "entran 4 bandejas"),
])
def test_configuraciones_que_no_van(cambio, mensaje):
    cfg = json.loads((RAIZ / "universos/linea-rompecabezas.json").read_text(encoding="utf-8"))
    cambio(cfg)
    with pytest.raises(ValueError, match=mensaje):
        desde_config(cfg)


def test_acomodo_de_bandejas():
    a = aco.acomodar_bandejas((0.234, 0.174, 0.026), (0.380, 0.252, 0.058))
    assert a.kits == 4 and [l.capa for l in a.lugares] == [0, 0, 1, 1]
    x = [l.largo for l in a.lugares[:2]]
    assert abs(x[1] - x[0]) == pytest.approx(0.174 + aco.LUZ_KITS) and max(x) + 0.087 <= 0.190
    assert all(l.cruzado and not l.ancho for l in a.lugares)
    with pytest.raises(ValueError):
        aco.acomodar_bandejas((0.234, 0.174, 0.026), (0.380, 0.230, 0.058))


# --- entrada por rachas ---------------------------------------------------------------------


def test_las_rachas_mantienen_la_mezcla():
    u = cargar(RAIZ / "universos/linea-rachas.json")
    g = u.generador
    n = sum(g.tanda.values())
    cajas = [f.nombre for f, *_ in itertools.islice(_base(g, u.formatos), 10 * n)]
    for k in range(10):
        assert Counter(cajas[k * n:(k + 1) * n]) == g.tanda
    largos = [len(list(v)) for _, v in itertools.groupby(cajas)]
    assert sum(largos) / len(largos) > 2 and sum(2 <= v <= 4 for v in largos) > 0.7 * len(largos)


def test_las_rachas_no_cambian_lo_demas_de_cada_caja():
    u = cargar(RAIZ / "universos/linea-rachas.json")
    con, sin = (list(itertools.islice(_base(g, u.formatos), 200)) for g in (u.generador, dataclasses.replace(u.generador, rachas=None)))
    assert [c[1:4] for c in con] == [c[1:4] for c in sin]        # hueco, desvío lateral y giro


def test_las_rachas_van_con_tandas():
    u = cargar(RAIZ / "universos/linea-rachas.json")
    with pytest.raises(ValueError, match="rachas"):
        Tandas(dataclasses.replace(u.generador, tanda=None), u.formatos, 0.2, 60.0)


# --- placa del SCARA ------------------------------------------------------------------------


def test_cada_caja_tiene_sus_ventosas(tb, u):
    """En cualquier lugar, una caja queda debajo de una ventosa por módulo, y ninguna ventosa pisa una junta."""
    puntas, m = final.puntas_placa(u.rompecabezas), u.rompecabezas.modulo
    for f, lista in piezas(tb).items():
        hx, hy, _ = u.formatos[f].medias
        for p in lista:
            c = np.array(tb.centro(p, m))
            medias = np.array((hy, hx) if p.girada else (hx, hy))
            d = np.abs(puntas - c)
            adentro = (d <= medias - final.R_CHICA).all(axis=1)
            assert adentro.sum() == p.mascara.bit_count()
            assert ((d >= medias + final.R_CHICA).any(axis=1) | adentro).all()


def escena_placa(corridas):
    """Una placa que sube y baja sobre cajas de 54 × 54 × 26 mm; cada una se aparta de su lugar lo que dice `corridas`."""
    spec = mujoco.MjSpec()
    spec.worldbody.add_geom(name="piso", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[1, 1, 0.1])
    nombres = []
    for k, dx in enumerate(corridas):
        b = spec.worldbody.add_body(name=f"caja_{k}", pos=[-0.03 + 0.06 * k + dx, 0, 0.013])
        b.add_freejoint()
        b.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.027, 0.027, 0.013], mass=0.014)
        nombres.append(f"caja_{k}")
    p = spec.worldbody.add_body(name="placa", mocap=True, pos=[0, 0, 0.026])
    p.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.06, 0.03, 0.005], pos=[0, 0, 0.017], contype=0, conaffinity=0)
    agregar_soldaduras(spec, "placa", nombres, "scara")
    m = spec.compile()
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    puntas = np.array([(x, y) for x in (-0.045, -0.015, 0.015, 0.045) for y in (-0.015, 0.015)])
    cuerpos = {m.body(n).id: np.array([0.027, 0.027, 0.013]) for n in nombres}
    return m, d, PlacaVentosas(m, m.body("placa").id, puntas, final.R_CHICA, cuerpos, "scara"), list(cuerpos)


def test_la_placa_levanta_y_suelta_todas_juntas():
    m, d, placa, cuerpos = escena_placa((0.0, 0.001))
    assert [e for e, _ in placa.scan(0.0, d, True, cuerpos)] == ["toma", "toma"] and placa.cerradas == 8
    for k in range(300):
        d.mocap_pos[0][2] = 0.026 + 0.0002 * k
        mujoco.mj_step(m, d)
    assert all(d.xpos[b][2] > 0.06 for b in cuerpos)
    assert abs(d.xpos[cuerpos[1]][0] - 0.031) < 5e-4, "cada una sigue donde estaba, con su error"
    assert sorted(e for e, _ in placa.scan(1.0, d, False)) == ["suelta", "suelta"] and not placa.vacio
    for _ in range(500):
        mujoco.mj_step(m, d)
    assert all(d.xpos[b][2] < 0.02 for b in cuerpos)


def test_una_caja_corrida_no_cierra_todas_las_ventosas():
    """Con 5 mm de error, dos ventosas quedan sobre el borde: la caja no se toma y el vacuostato lo dice."""
    _, d, placa, cuerpos = escena_placa((0.0, 0.005))
    assert len(placa.scan(0.0, d, True, cuerpos)) == 1 and placa.cerradas == 4


def test_la_disposicion_centra_la_formadora():
    u = cargar(RAIZ / "universos/linea-rompecabezas.json")
    d = disposicion.cargar(u.disposicion)
    largo = u.soportes["caja_envio"].medidas[0]
    assert d.formadora.cargador[0] == pytest.approx(d.cintas["c3"].desde[0] + largo / 2 + 0.01)
    assert math.isclose(d.bandejas.centros[0], disposicion.cargar(RAIZ / "modelos/disposiciones/en-u-torre.json").bandejas.centros[0])


def test_una_caja_girada_es_de_c1_recien_cuando_suelta_s3(u):
    """El criterio no puede darla por pasada antes que el sensor, que ve hasta la esquina de atrás."""
    mov = Movimiento(u)
    x, y, _ = u.formatos["R4"].medias
    caja = N(estado="linea", cuerpo=N(formato="R4"), pieza=N(caja=N(id=0)))
    for grados in (0.0, 2.0, -2.0):
        g = math.radians(grados)
        R = (math.cos(g), -math.sin(g), 0.0, math.sin(g), math.cos(g), 0.0, 0.0, 0.0, 1.0)
        atras = x * math.cos(g) + y * abs(math.sin(g))
        de = lambda paso: mov._de_caja(caja, (mov.s3 + atras + paso, 0.0, mov.disp.z_cinta), R)
        assert de(-0.0002) == "entrada" and de(0.0002) == "c1"


def test_los_carteles_no_hablan_de_kits():
    """En un rompecabezas cada bandeja lleva lo que le tocó: ningún cartel del PLC puede decir «kit»."""
    import ast
    import re

    from linea.guion.formato import en_bandejas
    from linea.plc import estaciones
    from linea.plc.senales import POR_NOMBRE

    arbol = ast.parse(Path(estaciones.__file__).read_text(encoding="utf-8"))
    docs = {ast.get_docstring(n, clean=False) for n in ast.walk(arbol)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))}
    motivos = {n.value for n in ast.walk(arbol) if isinstance(n, ast.Constant) and isinstance(n.value, str)} - docs - {"kit"}
    textos = motivos | {s.descripcion for s in POR_NOMBRE.values()} | {"lleva R1 al kit", "lleva R1 del pulmón al kit"}
    con_kit = {t for t in textos if re.search(r"\bkits?\b", t)}
    assert len(con_kit) > 12
    assert not {t for t in con_kit if re.search(r"\bkits?\b", en_bandejas(t))}
    assert en_bandejas("lleva R1 al kit") == "lleva R1 a la bandeja"
    assert en_bandejas("El kit del puesto 3 está completo y espera pasar a C2") == "La bandeja del puesto 3 está completa y espera pasar a C2"
