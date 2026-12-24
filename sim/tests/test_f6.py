"""Tests de F6: entrada por lotes, agrupadora, túnel y revisión de packs."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena import disposicion as disp_mod  # noqa: E402
from linea.escena import universo as uni  # noqa: E402
from linea.escena.generador import Lotes, defectos_packs  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.plc import estaciones as est  # noqa: E402
from linea.plc.emergencia import Parada  # noqa: E402
from linea.plc.agrupadora import Agrupadora, Camino, GeometriaGrupo, GeometriaTunel, SenalesAgrupadora, Tunel, ciclo_fila  # noqa: E402
from linea.plc.revision import FILM_ROTO, INCOMPLETO, OTRO_FORMATO, GeometriaRevision, Revision, VistaPack  # noqa: E402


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


@pytest.mark.parametrize("demora", [0, 2])
def test_un_pack_rechazado_se_repone_tres_lotes_despues(u, demora):
    """`demora`: lotes que pasan hasta que la revisión decide. No cambia la secuencia."""
    lotes, malos, t = Lotes(u.generador, u.formatos, 0.2, 9e9, revisa=3), {1, 2, 5}, 0.0
    while lotes.lotes < 12:
        c = lotes.proxima(t)
        if c is None:
            assert demora == 0 or len(lotes.packs) < lotes.lotes      # solo espera a la revisión
            lotes.revisado(len(lotes.packs) not in malos)
            continue
        t = c.t
        lotes.decidir(True)
        if len(lotes.packs) < lotes.lotes - demora:
            lotes.revisado(len(lotes.packs) not in malos)
    # los lotes 4, 5 y 8 reponen a los rechazados 1, 2 y 5
    assert lotes.formatos_lotes[:12] == ["F1", "F2", "F3", "F1", "F2", "F3", "F2", "F3", "F3", "F1", "F2", "F3"]


def test_los_defectos_de_los_packs_salen_de_su_semilla():
    def primeros(n, semilla=7, tasa=0.3):
        it = defectos_packs(semilla, tasa, {"incompleto": 0.5, "film_roto": 0.5}, 6)
        return [next(it) for _ in range(n)]
    a = primeros(2000)
    assert a[:50] == primeros(50) != primeros(50, semilla=8)
    malos = [x for x in a if x.tipo]
    assert 0.25 < len(malos) / len(a) < 0.35 and 0.4 < sum(x.tipo == "film_roto" for x in malos) / len(malos) < 0.6
    assert {x.lugar for x in malos} == set(range(6)) and not any(x.tipo for x in primeros(50, tasa=0.0))


# --- agrupadora y túnel: el PLC contra una planta de juguete, en una dimensión ------------------------------

LARGO, TOPE, LLEGA, SALE = 0.05, 0.30, 0.168, 0.072       # m


class PlantaDeJuguete:
    """Cajas que avanzan por el carril hasta el tope y grupos que van al túnel, sin física."""

    def __init__(self, fila=2, filas=3, periodo=1.0, permiso=lambda t: True, formato=None, se_pierde=()):
        self.t, self.periodo, self.se_pierde = 0.0, periodo, se_pierde
        self.formato = formato or (lambda n: ("F1", "F2", "F3")[(n // (fila * filas)) % 3])
        self.tunel = Tunel(GeometriaTunel(LLEGA, SALE), 0.25, 2.0, 3.0, lambda: permiso(self.t), lambda formato: None)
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


# --- revisión de packs: el PLC contra un pack que avanza en una dimensión ----------------------------------------

G_REV = GeometriaRevision(a_camara=0.14, a_haz=0.16, centrar=0.06, largo=0.10, sale=0.20, t_empuje=0.5)


def _revisar(vista, dur=6.0, llega=True, sale=True, formato="F1", queda_una=False):
    """El túnel entrega un pack en t = 0 y la cámara informa `vista` cuando lo ve."""
    avisos, dt = [], 0.001
    r = Revision(G_REV, 0.25, 2.0, 6, lambda: avisos.append(r.t))
    r.scan(0.0)
    r.viene(formato)
    x, en_cinta = 0.0, True                  # del frente, desde el haz del túnel
    for k in range(1, int(dur / dt)):
        antes, x = x, x + (r.avanzar(dt) * dt if llega else 0.0)
        if antes < G_REV.a_camara <= x and r.mirando:
            r.ver(vista)
        if r.empujes and k * dt > r.empujes[0] + 0.25 and sale:
            en_cinta = False
        frente = x - G_REV.a_camara - G_REV.a_haz
        r.haz = en_cinta and 0.0 <= frente < G_REV.largo
        r.delante = (en_cinta or queda_una) and 0.035 <= frente < 0.035 + G_REV.largo
        r.scan(k * dt)
    return r, avisos, x


def test_un_pack_bueno_pasa_sin_detenerse():
    r, avisos, _ = _revisar(VistaPack("F1", 6, True))
    assert [m for _, m in r.decisiones] == [""] and not r.empujes and not avisos and r.lista and not r.motor and r.fallas == 0


@pytest.mark.parametrize("vista, motivo", [(VistaPack("F1", 5, True), INCOMPLETO), (VistaPack("F1", 6, False), FILM_ROTO),
                                           (VistaPack("F2", 6, True), OTRO_FORMATO)])
def test_un_pack_defectuoso_se_centra_y_se_empuja(vista, motivo):
    r, avisos, _ = _revisar(vista)
    assert [m for _, m in r.decisiones] == [motivo] and r.rechazados == len(r.empujes) == len(avisos) == 1
    assert [anda for _, anda in r.motor] == [0, 1] and r.lista and r.fallas == 0


def test_la_revision_no_espera_mientras_el_pack_sigue_en_su_cinta():
    """Ya puede recibir otro, pero la cinta lo está llevando: figura trabajando hasta que la deja."""
    libra = (G_REV.a_camara + G_REV.a_haz + G_REV.largo) / 0.25
    r, _, _ = _revisar(VistaPack("F1", 6, True), dur=libra + 0.1)
    assert r.lista and est.revision(r)(0.0) == (est.TRABAJANDO, "lleva el pack a C1")
    r, _, _ = _revisar(VistaPack("F1", 6, True), dur=libra + G_REV.sale / 0.25 + 0.1)
    assert r.lista and est.revision(r)(0.0)[0] == est.ESPERA


def test_la_cinta_se_detiene_con_el_pack_frente_al_empujador():
    r, _, x = _revisar(VistaPack("F1", 5, True), dur=2.2, sale=False)
    assert r.empujes and x == pytest.approx(G_REV.a_camara + G_REV.a_haz + G_REV.centrar, abs=1e-3)


def test_la_revision_falla_si_el_pack_no_llega_o_no_sale():
    r, _, _ = _revisar(VistaPack("F1", 6, True), llega=False)
    assert r.motivo_falla == "el pack no llegó a la cámara" and not r.marcha and not r.lista
    r, avisos, _ = _revisar(VistaPack("F1", 5, True), sale=False)
    assert r.motivo_falla == "el pack rechazado no salió de la cinta" and not avisos and not r.marcha
    r.rearme, r.haz, r.delante = True, False, False      # alguien lo sacó a mano
    r.scan(6.1)
    r.scan(6.2)
    assert r.rechazados == len(avisos) == 1 and r.marcha and r.lista


def test_si_queda_una_caja_en_la_primera_fila_la_revision_falla():
    """El haz que está frente al empujador no la ve: con el film roto, solo cayó la última fila."""
    r, avisos, _ = _revisar(VistaPack("F1", 6, False), queda_una=True)
    assert r.empujes and not r.haz and r.motivo_falla == "el pack rechazado no salió de la cinta"
    assert not avisos and not r.marcha and not r.lista


def test_una_caja_rechazada_en_el_lote_libera_su_lugar():
    """Las que sacó la balanza no cuentan para el permiso: si no, la entrada se cerraría para siempre."""
    p = PlantaDeJuguete()
    for _ in range(8):
        assert p.plc.permiso()
        p.plc.liberada()
    assert not p.plc.permiso()
    p.plc.empujada()
    assert p.plc.permiso()


# --- la línea simulada en modo pack ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pack():
    """19 s con una parada de emergencia en medio del último empuje del primer pack."""
    v = uni.cargar(RAIZ / "universos/linea-pack.json")
    return correr_linea(dataclasses.replace(v, duracion=19.0, paradas=(Parada(9.05, 10.0, 10.5, 11.0),)))


@pytest.fixture(scope="module")
def defectuosos():
    """27 s en que todos los packs salen mal: primero uno incompleto y después uno con el film roto. Con una
    parada de emergencia justo antes de que la cámara vea el primero."""
    v = uni.cargar(RAIZ / "universos/linea-pack.json")
    return correr_linea(dataclasses.replace(v, duracion=27.0, paradas=(Parada(14.1, 14.9, 15.1, 15.3),), pack=dataclasses.replace(v.pack, semilla_defectos=2, tasa_defectos=1.0)))


def test_al_pack_incompleto_le_falta_una_caja_y_va_a_su_tolva(defectuosos):
    r = defectuosos
    p, por_id = r.packs[0], {x.caja.id: x for x in r.piezas}
    assert p["defecto"] == "incompleto" and p["motivo"] == INCOMPLETO and len(p["cajas"]) == 5
    sacada = [x for x in r.piezas if x.destino == "sacada" and x.desaparece < p["t"]]
    assert len(sacada) == 1 and sacada[0].caja.id not in {c["id"] for c in p["cajas"]}
    pack = por_id[p["id"]]
    assert pack.caja.peso == pytest.approx(sum(por_id[c["id"]].caja.peso for c in p["cajas"]))
    assert pack.destino == "rechazo_pack" and _en_su_tolva(r, pack)


def test_las_cajas_del_film_roto_siguen_sueltas_y_van_todas_a_la_tolva(defectuosos):
    r = defectuosos
    p, por_id = r.packs[1], {x.caja.id: x for x in r.piezas}
    assert p["defecto"] == "film_roto" and p["motivo"] == FILM_ROTO and p["id"] not in por_id
    cajas = [por_id[c["id"]] for c in p["cajas"]]
    assert len(cajas) == 6 and all(c.destino == "rechazo_pack" and _en_su_tolva(r, c) for c in cajas)
    # se desparraman: cada una cayó por su lado
    assert np.ptp([c.pos[-1] for c in cajas], axis=0).max() > 0.05


def _en_su_tolva(r, pieza) -> bool:
    x0, x1, y0, y1, z, _ = disp_mod.cargar(r.universo.disposicion).tolva_packs
    x, y, h = pieza.pos[-1]
    return x0 < x < x1 and y0 < y < y1 and z < h < z + 0.2


def test_ningun_pack_malo_llega_a_c1(defectuosos):
    c = defectuosos.contadores
    assert c["packs_rechazados"] == c["packs_en_tolva"] == 2 and c["perdidas"] == c["zonas_entradas"] == 0
    assert c["packs_malos_aceptados"] == c["packs_buenos_rechazados"] == c["revision_fallas"] == c["zonas_en_camino_corregido"] == 0
    assert not defectuosos.rastreo.todas and defectuosos.revision.lista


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
    with pytest.raises(ValueError, match="empujador"):
        correr_linea(otro)


def test_el_criterio_ve_los_packs_mal_tratados():
    """scripts/criterio_f6.py juzga por lo que lleva cada pack y dónde cayó, no por el motivo que da el PLC."""
    import sys
    from pathlib import Path
    from types import SimpleNamespace as N
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from criterio_f6 import revisar_packs

    def pack(n, cajas=6, film=True, defecto="", motivo=""):
        return {"id": 500_000 + n, "t": 5.0 * n, "formato": "F1", "film": film, "defecto": defecto, "motivo": motivo,
                "cajas": [{"id": 10 * n + k, "lugar": k, "error": (1e-4, 0.0), "giro": 0.0} for k in range(cajas)]}

    roto = {"film": False, "defecto": "film_roto", "motivo": "con el film roto"}
    packs = [pack(0), pack(1, cajas=5, defecto="incompleto", motivo="incompleto"), pack(2, **roto),
             pack(3, motivo="incompleto"), pack(4, cajas=5), pack(5, **roto), pack(6, cajas=5, defecto="incompleto", motivo=None), pack(7, motivo=None)]
    r = N(packs=packs, universo=N(pack=N(cajas=6), duracion=40.0), kits=[{"cajas": [{"id": 23}]}],
          piezas=[N(caja=N(id=c["id"], formato="F1")) for p in packs for c in p["cajas"]])
    # del 2, con el film roto, cayeron cinco cajas y la otra terminó en un kit; el 6 nunca se decidió
    v = revisar_packs(r, {1: {500_001}, 2: {20, 21, 22, 24, 25}, 3: {500_003}, 5: set(range(50, 56))})
    assert v["malos_sin_rechazar"] == [500_002, 500_004, 500_006]
    assert v["malos_en_kits"] == [500_002]
    assert v["sanos_rechazados"] == [500_003]
    assert v["mal_armados"] == [500_004]          # le falta una caja y nadie la sacó a propósito
    assert (v["sanos"], v["malos"], v["en_revision"]) == (2, 5, 1)
