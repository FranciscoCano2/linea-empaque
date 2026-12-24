"""Escena y simulación de los puestos de armado, la torre de bandejas y el apilador. La lógica está en `plc/bandejas.py`.

Rieles, empujadores y horquillas son cuerpos con una junta deslizante, movidos en forma cinemática como los demás
mecanismos. Las bandejas se mueven por contacto: ruedan por los rieles, viajan en las cintas y suben apiladas sobre las
horquillas. Los sensores miran dónde están de verdad, así que una que no llega detiene a su estación.
"""

from __future__ import annotations

import math

import mujoco
import numpy as np

from ..plc.bandejas import KIT, VACIA, Alturas, Cinta, Circuito, Recorridos, Tiempos, tramos
from ..plc.compuerta import perfil_tramos
from . import disposicion as dm
from .abastecimiento import MecanismoGrabado, _Junta

MU_RODILLOS = 0.01           # resistencia a rodar de los rieles; los de la torre son uñas comunes
# Con los rodillos frenados: el freno a resorte se aprieta solo cuando se corta la marcha. Frena la bandeja a 1,2 m/s²,
# apenas más que lo que frena el empujador (0,54 m/s en 0,5 s): más fuerte, el empujador la arrastra y las cajas se corren
MU_FRENO = 0.12
MU_UNAS = 0.6
JUEGO = 0.001                # m entre el empujador y la bandeja: si es menos, la de repuesto lo engancha desde abajo al subir
JUEGO_TOPE = 0.0001          # m entre el tope del apilador y el lugar de la bandeja: así corrida llega a los puestos
ANTICIPO = 0.0003            # m antes de su lugar donde el sensor de la estación ve la bandeja: lo que tarda en frenar
SCAN_SENSORES = 5            # pasos entre dos lecturas, como la imagen de E/S
QUIETA_DESDE = 0.05          # s desde que C2 frena hasta que la cuenta como quieta
EMPUJADOR = (0.11, 0.004, 0.0045)    # m, medias de la barra
Z_EMPUJADOR = 0.008          # m sobre la cinta
DIENTE = (0.010, 0.005)      # m, medias: ancho y alto
DIENTES = (-0.09, 0.0, 0.09) # m desde el centro
CARRO = (0.014, 0.007, 0.16) # m: de la bandeja a la placa que une los dientes, su espesor y su alto
COLUMNA = (0.040, 0.030)     # m, ancho y fondo de la columna por la que corre
LUZ = 0.001                  # m entre el carro y la columna
GUIA = (0.028, 0.006)        # m, ancho y espesor de las cuatro guías de la torre
LUZ_GUIA = 0.0035            # m entre la guía y la bandeja: la pila nueva entra por la cinta sin tocarlas
CINTAS = ("reposicion", "torre", "reparto")
_CAJA = mujoco.mjtGeom.mjGEOM_BOX


def geoms_bandeja(b, nombre: str, sop, disp, color: list[float], mu: float) -> None:
    """Una base y, arriba, una tapa que sobresale en cada punta: las alas que toman los rieles."""
    t = disp.bandejas
    lx, ly, lz = (v / 2 for v in sop.medidas)
    ha = t.alto_ala / 2
    base, tapa = [lx - t.ala, ly, lz - ha], [lx, ly, ha]
    vol = float(np.prod(base) + np.prod(tapa))
    kw = dict(type=_CAJA, friction=[mu, 0.005, 0.0001], rgba=color, contype=0, conaffinity=0)
    b.add_geom(name=nombre, pos=[0, 0, -ha], size=base, mass=sop.peso * float(np.prod(base)) / vol, **kw)
    b.add_geom(name=f"{nombre}_tapa", pos=[0, 0, lz - ha], size=tapa, mass=sop.peso * float(np.prod(tapa)) / vol, **kw)


def _estaciones(disp) -> list[tuple[str, float, int, float]]:
    """nombre, x, hacia dónde empuja (+1 a C2, −1 desde C2, 0 sin empujador) y apoyo de los rieles."""
    t, zc = disp.bandejas, disp.z_cinta
    return [*((f"puesto_{k + 1}", x, 1, zc + t.escalon) for k, x in enumerate(t.centros)),
            ("apilador", t.apilador, -1, zc - t.escalon), ("torre", t.torre, 0, t.z_torre)]


def agregar(spec: mujoco.MjSpec, u, disp) -> None:
    w, t = spec.worldbody, disp.bandejas
    largo, ancho, alto = u.soportes["bandeja"].medidas
    c2 = disp.cintas["c2"]
    y_c2 = float(c2.desde[1])
    mec = dict(contype=dm.PALETA, conaffinity=dm.PALETA)

    def deslizante(nombre, pos, eje):
        b = w.add_body(name=nombre, pos=list(map(float, pos)), gravcomp=1.0)
        b.add_joint(name=nombre, type=mujoco.mjtJoint.mjJNT_SLIDE, axis=eje)
        return b

    grosor, alto_riel = t.riel
    z_columna = disp.z_cinta - disp.espesor - 0.045              # debajo del bastidor de C2
    for n, x, lado, apoyo in _estaciones(disp):
        y0, y1 = t.y - ancho / 2, (y_c2 - c2.ancho / 2 - 0.003) if lado else t.y + ancho / 2
        for q, sx in enumerate((-1, 1)):
            b = deslizante(f"{n}_riel_{q}", (x + sx * (largo / 2 - t.ala + t.luz_riel + grosor / 2), (y0 + y1) / 2,
                                             apoyo + alto - t.alto_ala - alto_riel / 2), [sx, 0, 0])
            b.add_geom(name=f"{n}_riel_{q}", type=_CAJA, size=[grosor / 2, (y1 - y0) / 2, alto_riel / 2], mass=25.0, rgba=dm.ACERO,
                       friction=[MU_RODILLOS if lado else MU_UNAS, 0.005, 0.0001], priority=1, **mec)
        if lado:                                     # del lado de C1 en los puestos; del lado de afuera de C2 en el apilador
            cara = (t.y if lado > 0 else y_c2) - lado * (ancho / 2 + JUEGO)
            b = deslizante(f"{n}_empujador", (x, cara - lado * EMPUJADOR[1], disp.z_cinta + Z_EMPUJADOR), [0, lado, 0])
            b.add_geom(name=f"{n}_empujador", type=_CAJA, size=list(EMPUJADOR), mass=50.0, rgba=dm.VERDE_ESTACION,
                       friction=[dm.MU_PALETA, 0.005, 0.0001], priority=1, **mec)
        # la horquilla sale de un carro que corre por una columna, en la franja que queda entre la cinta de abajo y C2
        b = deslizante(f"{n}_horquilla", (x, t.y, 0.0), [0, 0, 1])
        fuera, espesor, alto_carro = CARRO
        y_carro = ancho / 2 + fuera
        for k, dx in enumerate(DIENTES):
            b.add_geom(name=f"{n}_diente_{k}", type=_CAJA, size=[DIENTE[0], (ancho / 2 + y_carro) / 2, DIENTE[1]], pos=[dx, fuera / 2, -DIENTE[1]],
                       mass=20.0, rgba=dm.GRIS_BRAZO, friction=[MU_UNAS, 0.005, 0.0001], **mec)
        b.add_geom(name=f"{n}_carro", type=_CAJA, size=[DIENTES[-1] + DIENTE[0], espesor / 2, alto_carro / 2], pos=[0, y_carro + espesor / 2, -alto_carro / 2],
                   mass=20.0, rgba=dm.GRIS_BRAZO, **mec)
        w.add_geom(name=f"{n}_columna", type=_CAJA, size=[COLUMNA[0] / 2, COLUMNA[1] / 2, z_columna / 2],
                   pos=[x, t.y + y_carro + espesor + LUZ + COLUMNA[1] / 2, z_columna / 2], contype=dm.FIJO, conaffinity=dm.FIJO, rgba=dm.ACERO)
    # las guías de la torre, paradas en el bastidor de su cinta, llegan hasta la última bandeja de una torre llena
    abajo, arriba = disp.cintas["torre"].z - disp.espesor, t.z_torre + (t.aviso + t.tope) * alto
    for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        w.add_geom(name=f"torre_guia_{k}", type=_CAJA, size=[GUIA[0] / 2, GUIA[1] / 2, (arriba - abajo) / 2],
                   pos=[t.torre + sx * (DIENTES[-1] + DIENTE[0] + 0.004 + GUIA[0] / 2), t.y + sy * (ancho / 2 + LUZ_GUIA + GUIA[1] / 2), (abajo + arriba) / 2],
                   contype=dm.FIJO, conaffinity=dm.FIJO, friction=[MU_RODILLOS, 0.005, 0.0001], rgba=dm.ACERO)
    # la vacía entra al apilador rodando: la para un tope fijo, no el empujador
    w.add_geom(name="apilador_tope", type=_CAJA, size=list(EMPUJADOR), pos=[t.apilador, t.y - ancho / 2 - JUEGO_TOPE - EMPUJADOR[1], disp.z_cinta + Z_EMPUJADOR],
               contype=dm.FIJO, conaffinity=dm.FIJO, friction=[dm.MU_PALETA, 0.005, 0.0001], priority=1, rgba=dm.VERDE_ESTACION)


class _Mecanismo:
    """Los rieles, el empujador y la horquilla de una estación."""

    def __init__(self, m, nombre: str, estacion, tm: Tiempos, apertura: float, carrera: float):
        self.e, self.tm, self.apertura, self.carrera = estacion, tm, apertura, carrera
        self.rieles = [_Junta(m, f"{nombre}_riel_{q}") for q in (0, 1)]
        self.rodillos = [m.geom(f"{nombre}_riel_{q}").id for q in (0, 1)] if carrera else []
        self.horquilla = _Junta(m, f"{nombre}_horquilla")
        self.empujador = _Junta(m, f"{nombre}_empujador") if carrera else None

    def mover(self, tm: float, ritmo: float, d: mujoco.MjData) -> None:
        e, dur = self.e, self.tm
        x, v = perfil_tramos(tm, e.rieles, self.apertura, dur.rieles, 0)
        for j in self.rieles:
            j.poner(d, x, v * ritmo)
        if self.empujador is not None:
            afuera = bool(e.empujador) and e.empujador[-1][1] == 1
            x, v = perfil_tramos(tm, e.empujador, self.carrera, dur.empuje if afuera else dur.vuelta, 0)
            self.empujador.poner(d, x, v * ritmo)
        z, v = e.horquilla.en(tm)
        self.horquilla.poner(d, z, v * ritmo)


class CircuitoPuestos:
    """El circuito de bandejas de la línea. `alta(forma, pos, giro, t)` pone una bandeja en la escena."""

    def __init__(self, u, disp, m, ind_c2: dict, perfil_c2, alta, tiempos: Tiempos = Tiempos()):
        t, self.sop = disp.bandejas, ind_c2["sop"]
        self.disp, self.t, self.ind, self.perfil, self.alta = disp, t, ind_c2, perfil_c2, alta
        largo, ancho, alto = self.sop.medidas
        self.medio, self.y_c2, self.z_abajo = alto / 2, float(ind_c2["tramo"].desde[1]), disp.cintas["torre"].z
        zc = disp.z_cinta
        z = [Alturas(v, alto, self.z_abajo - t.hundida) for v in (zc + t.escalon, zc - t.escalon, t.z_torre)]
        # la bandeja deja la cinta de la torre cuando su base termina de pasar a la de reparto
        sale = disp.cintas["torre"].largo / 2 + largo / 2 - t.ala + 0.003
        self.plc = Circuito(ind_c2["puestos"], t.en_torre, t.apiladas, t.tope, t.minimo, t.aviso, *z,
                            (Cinta(*t.reposicion), Cinta(*t.reparto)),
                            Recorridos(t.espera - t.apilador, t.torre - t.apilador, tuple(c - t.torre for c in t.centros), sale), tiempos)
        if self.sop.grupo != self.plc.total:
            raise ValueError(f"el circuito lleva {self.plc.total} bandejas y el universo tiene {self.sop.grupo}")
        p = self.plc
        self.x = {e: x for (_, x, _, _), e in zip(_estaciones(disp), (*p.recibidores, p.apilador, p.torre))}
        carrera = self.y_c2 - t.y + JUEGO
        self.mecanismos = [_Mecanismo(m, n, e, tiempos, t.apertura, carrera if lado else 0.0)
                           for (n, _, lado, _), e in zip(_estaciones(disp), self.x)]
        self.bandejas: list = []
        self.cuerpos = np.empty(0, dtype=int)
        self.friccion, self.rodillos = m.geom_friction, [g for x in self.mecanismos for g in x.rodillos]
        self.frenados, self.ritmo = False, 1.0
        self.con_resto = 0
        self.quieta = True

    def x_c2(self, lugar: int) -> float:
        i = self.ind
        return float((i["tramo"].desde + i["tramo"].direccion * (i["s0"] + lugar * i["paso"]))[0])

    def cargar(self, t: float) -> None:
        """Al arrancar: dos bandejas en cada puesto, y las demás en la torre y en el apilador."""
        p, h = self.plc, self.medio + 1e-5

        def poner(x: float, z: float) -> None:
            self.bandejas.append(self.alta("bandeja", (x, self.t.y, z + h), self.ind["tramo"].angulo, t))
        for e in (*p.recibidores, p.apilador):
            for k in range(e.n):
                poner(self.x[e], e.horquilla.x + k * e.z.paso)
            if e is not p.apilador:
                poner(self.x[e], e.z.rieles)
        for k in range(p.torre.n):
            poner(self.x[p.torre], p.torre.z.rieles + k * p.torre.z.paso)
        self.cuerpos = np.array([a.cuerpo.body for a in self.bandejas])

    def en(self, d: mujoco.MjData, x: float, y: float, z: float):
        """La bandeja apoyada en ese lugar, o None: lo que ve un sensor."""
        q = d.xpos[self.cuerpos]
        k = np.flatnonzero((np.abs(q[:, 0] - x) < 0.02) & (np.abs(q[:, 1] - y) < 0.012) & (np.abs(q[:, 2] - z - self.medio) < 0.002))
        return self.bandejas[k[0]] if k.size else None

    def en_puesto(self, d: mujoco.MjData, k: int):
        """La que se está llenando."""
        e = self.plc.recibidores[k]
        a = self.en(d, self.x[e], self.t.y, e.z.rieles)
        if a is None:
            raise RuntimeError(f"no hay una bandeja en los rieles del {e.nombre}")
        return a

    def en_c2(self, d: mujoco.MjData, lugar: int):
        return self.en(d, self.x_c2(lugar), self.y_c2, self.disp.z_cinta)

    def _sensores(self, d: mujoco.MjData) -> None:
        p, y = self.plc, self.t.y
        for e in (*p.recibidores, p.apilador):
            e.en_rieles = self.en(d, self.x[e], y, e.z.rieles) is not None
            e.en_cinta = self.quieta and self.en_c2(d, e.puesto) is not None
        q = d.xpos[self.cuerpos]
        abajo = q[q[:, 2] < self.z_abajo + 2 * self.medio, 0]
        for e in (*p.recibidores, p.torre):
            e.en_estacion = bool(np.any((abajo >= self.x[e] - ANTICIPO) & (abajo < self.x[e] + 0.02)))
        e = p.torre
        e.en_rieles, e.en_cinta = self.en(d, self.x[e], y, e.z.rieles) is not None, self.en(d, self.x[e], y, self.z_abajo) is not None

    def scan(self, k: int, tm: float, d: mujoco.MjData, libre: bool) -> bool:
        """`libre`: nada de afuera frena a C2. Devuelve si C2 arranca en este scan."""
        p, c2 = self.plc, self.perfil
        self.quieta = not (c2.en_movimiento(tm) or c2.en_movimiento(tm - QUIETA_DESDE))
        if k % SCAN_SENSORES == 0:
            self._sensores(d)
        p.scan(tm, self.quieta)
        if not (libre and p.pide_avance and c2.arrancar(tm)):
            return False
        p.avanzar()
        return True

    def errores_c2(self, d: mujoco.MjData) -> list[float]:
        """m que se aparta de su lugar, a lo largo de C2, cada bandeja que está encima."""
        tr, out = self.ind["tramo"], []
        for a in self.bandejas:
            q = d.xpos[a.cuerpo.body]
            if abs(q[1] - self.y_c2) < 0.02 and abs(q[2] - self.disp.z_cinta - self.medio) < 0.002:
                s = tr.avance(q) - self.ind["s0"]
                out.append(s - round(s / self.ind["paso"]) * self.ind["paso"])
        return out

    def mover(self, tm: float, ritmo: float, d: mujoco.MjData) -> None:
        # en una parada, una bandeja recién empujada seguiría rodando sola y el empujador la golpearía al volver
        # se suelta apenas vuelve la marcha, no cuando llega a su velocidad
        frenar = ritmo < 1.0 and ritmo <= self.ritmo
        self.ritmo = ritmo
        if self.frenados != frenar:
            self.frenados = frenar
            self.friccion[self.rodillos, 0] = MU_FRENO if self.frenados else MU_RODILLOS
        for x in self.mecanismos:
            x.mover(tm, ritmo, d)

    def velocidades(self, tm: float) -> dict[str, float]:
        p = self.plc
        return {n: c.velocidad(tm) for n, c in zip(CINTAS, (p.cinta_reposicion, p.cinta_torre, p.cinta_reparto))}

    def grabados(self) -> list[MecanismoGrabado]:
        """Los movimientos de rieles, empujadores y horquillas, para el guion."""
        out, dur = [], self.plc.torre.tm
        for (n, _, lado, _), x in zip(_estaciones(self.disp), self.mecanismos):
            out += [MecanismoGrabado.dos_posiciones(f"{n}_riel_{q}", (sx, 0.0, 0.0), x.apertura, dur.rieles, x.e.rieles)
                    for q, sx in enumerate((-1.0, 1.0))]
            if x.empujador is not None:
                out.append(MecanismoGrabado.dos_posiciones(f"{n}_empujador", (0.0, float(lado), 0.0), x.carrera, dur.empuje, x.e.empujador,
                                                           t_vuelta_s=dur.vuelta))
            h = x.e.horquilla
            out.append(MecanismoGrabado(f"{n}_horquilla", (0.0, 0.0, 1.0), {"tipo": "posiciones", "inicial": h.x0},
                                        [(t, b, s) for t, _, b, s in h.movimientos]))
        return out

    def tramos_cintas(self, fin: float) -> dict[str, list[tuple[float, float, float]]]:
        """La marcha de las cintas de abajo, hasta `fin` en tiempo de máquina."""
        p = self.plc
        return {n: tramos(c, fin) for n, c in zip(CINTAS, (p.cinta_reposicion, p.cinta_torre, p.cinta_reparto))}

    # --- lo que muestra la HMI ----------------------------------------------------------------

    def senales(self) -> tuple[list[str], object]:
        p, vel = self.plc, self.velocidades
        nombres = [f"puesto_{k + 1}_{s}" for k in range(len(p.recibidores)) for s in ("bandeja", "en_c2", "llega", "completa", "empujar", "abrir")]
        nombres += ["torre_bandeja", "torre_solto", "torre_pila", "torre_abrir", "torre_lista", "torre_pocas",
                    "reparto_cinta", "torre_cinta", "reposicion_cinta",
                    "apilador_llega", "apilador_bandeja", "apilador_empujar", "apilador_abrir", "apilador_completa"]

        def afuera(lista: list) -> bool:
            return bool(lista) and lista[-1][1] == 1

        def leer() -> list[bool]:
            out = []
            for e in p.recibidores:
                out += [e.en_rieles, e.en_cinta, e.en_estacion, e.completa, afuera(e.empujador), afuera(e.rieles)]
            t, a, v = p.torre, p.apilador, vel(p.t)
            return out + [t.en_rieles, t.en_cinta, t.en_estacion, afuera(t.rieles), t.suelta, t.alerta,
                          v["reparto"] > 0, v["torre"] > 0, v["reposicion"] > 0,
                          a.en_cinta, a.en_rieles, afuera(a.empujador), afuera(a.rieles), a.n >= a.tope]
        return nombres, leer

    def contadores(self) -> dict[str, float]:
        p = self.plc
        return {"bandejas_con_resto": self.con_resto, "repartos": len(p.reparto.viajes), "reposiciones": len(p.reposicion.viajes),
                "alertas_bandejas": len(p.alertas), "cambios_bandeja": sum(len(e.cambios) for e in p.recibidores)}
