"""Generador de cajas con semilla: la misma semilla da siempre la misma secuencia."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from . import danos
from .universo import Formato, Generador, GeneradorLinea


@dataclass(frozen=True)
class Caja:
    id: int
    t: float            # s, cuándo entra a la cinta
    y: float            # m, desvío lateral
    giro: float         # rad, desvío de giro alrededor de z
    peso: float         # kg
    formato: str = ""
    defecto: str = ""   # "" si está sana; si no, el nombre del defecto inyectado o la forma del daño (ver `danos.py`)


def secuencia(gen: Generador, formato: Formato, velocidad: float, duracion: float) -> list[Caja]:
    """Cajas que entran a la cinta en [0, duracion).

    El paso entre cajas se sortea de centro a centro y se pasa a tiempo con la velocidad
    de la cinta. Cada caja saca sus números en el mismo orden, así que la secuencia no
    depende de la duración: una corrida más larga agrega cajas al final.
    """
    if velocidad <= 0:
        raise ValueError("la cinta de entrada tiene que avanzar")
    if gen.separacion[0] <= 2 * formato.medias[0]:
        raise ValueError("la separación mínima no deja hueco entre cajas")
    rng = np.random.Generator(np.random.PCG64(gen.semilla))
    cajas: list[Caja] = []
    t = 0.0
    while t < duracion:
        sep, y, giro, peso = (
            rng.uniform(*gen.separacion),
            rng.uniform(-gen.desvio_lateral, gen.desvio_lateral),
            rng.uniform(-gen.desvio_giro, gen.desvio_giro),
            rng.normal(formato.peso, formato.sigma),
        )
        cajas.append(Caja(len(cajas), t, float(y), float(giro), float(peso)))
        t += float(sep) / velocidad
    return cajas


def secuencia_linea(gen: GeneradorLinea, formatos: dict[str, Formato], velocidad: float,
                    duracion: float) -> list[Caja]:
    """La secuencia entera, sin reposición (ver `flujo_linea`)."""
    return list(flujo_linea(gen, formatos, velocidad, duracion))


def _sortear(rng: np.random.Generator, gen: GeneradorLinea) -> tuple[float, ...]:
    """Los siete números de una caja, siempre en el mismo orden: formato, hueco, desvío lateral, giro,
    ¿defectuosa?, tipo de defecto y peso."""
    return (rng.random(), rng.uniform(*gen.hueco), rng.uniform(-gen.desvio_lateral, gen.desvio_lateral),
            rng.uniform(-gen.desvio_giro, gen.desvio_giro), rng.random(), rng.random(), rng.standard_normal())


def _estado(gen: GeneradorLinea, f: Formato, acum_defecto: np.ndarray, giro: float, u_defecto: float, u_tipo: float, z: float) -> tuple[float, float, str]:
    """Giro (rad), peso (kg) y defecto de la caja, si lo tiene. Una dañada pesa como una sana y puede venir dada vuelta. Los
    daños salen de los mismos números: no cambian qué cajas fallan por peso."""
    peso = f.peso + f.sigma * float(z)
    if gen.defectos and u_defecto < gen.tasa_defectos:
        d = gen.defectos[min(int(np.searchsorted(acum_defecto, u_tipo, side="right")), len(gen.defectos) - 1)]
        return giro, peso + d.peso_relativo * f.peso, d.nombre
    resto = u_defecto - gen.tasa_defectos
    if gen.danos and 0.0 <= resto < gen.tasa_danos:
        acum = np.cumsum(list(gen.danos.values()))
        dano = list(gen.danos)[min(int(np.searchsorted(acum, u_tipo, side="right")), len(acum) - 1)]
        forma, vuelta = danos.elegir(dano, resto / gen.tasa_danos)
        return giro + math.pi * vuelta, peso, forma
    return giro, peso, ""


class Lotes:
    """Entrada por lotes (modo pack): `gen.lote` cajas aceptadas de un formato, después las del siguiente.

    La máquina de aguas arriba recibe de la balanza el resultado de cada caja. Manda las que faltan
    para el lote y no empieza el que sigue hasta que están todas aceptadas: una caja repuesta nunca
    llega detrás de otro formato. Por eso la secuencia depende solo de los pesos, no de cuándo se
    decide cada rechazo.

    Un pack rechazado se repone igual, con un lote entero. Para que tampoco dependa de cuándo se decide,
    el que lo repone es siempre el que viene `revisa` lotes después, y no empieza hasta que ese pack pasó
    por la revisión (`revisado`). Con 0, nadie revisa los packs.
    """

    def __init__(self, gen: GeneradorLinea, formatos: dict[str, Formato], velocidad: float, duracion: float, revisa: int = 0):
        if velocidad <= 0:
            raise ValueError("la cinta de entrada tiene que avanzar")
        self.revisa = revisa
        self.packs: list[bool] = []      # lo que decidió la revisión de cada pack: un lote es un pack
        self.formatos_lotes: list[str] = []      # de los lotes que ya empezaron
        self._de_la_rueda = 0            # lotes que no reponen a otro
        self.gen, self.formatos, self.velocidad, self.duracion = gen, formatos, velocidad, duracion
        self.nombres = list(gen.mezcla)
        self._defectos = np.cumsum([d.proporcion for d in gen.defectos])
        self._rng = np.random.Generator(np.random.PCG64(gen.semilla))
        self.n = 0                       # cajas que entraron
        self.lotes = 0                   # lotes completos
        self.aceptadas = 0               # del lote en curso
        self.sin_decidir = 0             # entraron y la balanza todavía no las pesó
        self._t = 0.0                    # s, cuándo entró la última

    def _empezar(self) -> bool:
        """Le pone formato al lote en curso; False si todavía hay que esperar a la revisión."""
        if len(self.formatos_lotes) > self.lotes:
            return True
        n = self.lotes - self.revisa
        if self.revisa and n >= 0:
            if len(self.packs) <= n:
                return False
            if not self.packs[n]:
                self.formatos_lotes.append(self.formatos_lotes[n])
                return True
        self.formatos_lotes.append(self.nombres[self._de_la_rueda % len(self.nombres)])
        self._de_la_rueda += 1
        return True

    def revisado(self, bien: bool) -> None:
        """La revisión decidió el pack más viejo de los que faltaban."""
        self.packs.append(bien)

    def decidir(self, aceptada: bool) -> None:
        """La balanza decidió la caja más vieja de las que faltaban."""
        self.sin_decidir -= 1
        self.aceptadas += aceptada
        if self.aceptadas == self.gen.lote:
            self.lotes, self.aceptadas = self.lotes + 1, 0

    def proxima(self, t: float) -> Caja | None:
        """La caja que sigue, con la hora en que entra (t o después); None si hay que esperar a la balanza."""
        if self.aceptadas + self.sin_decidir >= self.gen.lote or not self._empezar():
            return None
        _, hueco, y, giro, u_defecto, u_tipo, z = _sortear(self._rng, self.gen)
        f = self.formatos[self.formatos_lotes[self.lotes]]
        if self.n:
            t = max(t, self._t + (2 * f.medias[0] + float(hueco)) / self.velocidad)
        if t >= self.duracion:
            return None
        giro, peso, defecto = _estado(self.gen, f, self._defectos, giro, u_defecto, u_tipo, z)
        caja = Caja(self.n, t, float(y), float(giro), float(peso), f.nombre, defecto)
        self.n, self._t, self.sin_decidir = self.n + 1, t, self.sin_decidir + 1
        return caja


@dataclass(frozen=True)
class DefectoPack:
    """Lo que le pasa a un pack que sale mal: `tipo` vacío si está bien."""
    tipo: str = ""               # "incompleto": falta la caja de `lugar`; "film_roto": el film no sujeta las cajas
    lugar: int = 0


def defectos_packs(semilla: int, tasa: float, proporciones: dict[str, float], cajas: int) -> Iterator[DefectoPack]:
    """El defecto de cada pack, en orden. Tres números por pack: lo que le toca a uno no depende de los demás."""
    rng = np.random.Generator(np.random.PCG64(semilla))
    tipos, acum = list(proporciones), np.cumsum(list(proporciones.values()))
    while True:
        u_defecto, u_tipo, u_lugar = rng.random(3)
        k = min(int(np.searchsorted(acum, u_tipo, side="right")), len(tipos) - 1)
        yield DefectoPack(tipos[k], int(u_lugar * cajas)) if u_defecto < tasa else DefectoPack()


def _base(gen: GeneradorLinea, formatos: dict[str, Formato]) -> Iterator[tuple[Formato, float, float, float, float, str]]:
    """Formato, hueco, desvío lateral, giro, peso y defecto de cada caja, sin fin y sin reposición.

    Cada caja saca sus siete números en el mismo orden, así que la k-ésima es siempre la misma.

    Con `gen.tanda`, las cajas vienen en tandas con cantidades fijas de cada formato, en orden
    al azar: cada caja se sortea entre las que le quedan a su tanda. Así el excedente de un
    formato no crece con el tiempo.

    Con `gen.rachas`, cada formato llega varias veces seguidas. Cuántas, sale de otra semilla: los números de cada
    caja son los mismos que sin rachas.
    """
    nombres = list(gen.mezcla)
    acum_formato = np.cumsum([gen.mezcla[n] for n in nombres])
    acum_defecto = np.cumsum([d.proporcion for d in gen.defectos])
    rng = np.random.Generator(np.random.PCG64(gen.semilla))
    quedan = [0] * len(nombres)                  # de la tanda en curso
    rng_rachas = np.random.Generator(np.random.PCG64([gen.semilla, 7]))
    k, racha = -1, 0                             # formato de la racha en curso y cuántas faltan
    while True:
        u_formato, hueco, y, giro, u_defecto, u_tipo, z = _sortear(rng, gen)
        if gen.tanda is not None:
            if not any(quedan):
                quedan = [gen.tanda[n] for n in nombres]
            acum_formato = np.cumsum(quedan) / sum(quedan)
        if gen.rachas is None:
            k = min(int(np.searchsorted(acum_formato, u_formato, side="right")), len(nombres) - 1)
        elif not racha:
            # otro formato, si queda alguno en la tanda
            otros = np.array([n if i != k else 0 for i, n in enumerate(quedan)])
            otros = otros if otros.any() else np.array(quedan)
            k = min(int(np.searchsorted(np.cumsum(otros) / otros.sum(), u_formato, side="right")), len(nombres) - 1)
            racha = min(int(rng_rachas.integers(gen.rachas[0], gen.rachas[1] + 1)), quedan[k])
        racha = max(racha - 1, 0)
        if gen.tanda is not None:
            quedan[k] -= 1
        f = formatos[nombres[k]]
        giro, peso, defecto = _estado(gen, f, acum_defecto, giro, u_defecto, u_tipo, z)
        yield f, float(hueco), float(y), float(giro), float(peso), defecto


def flujo_linea(gen: GeneradorLinea, formatos: dict[str, Formato], velocidad: float, duracion: float) -> Iterator[Caja]:
    """Cajas de varios formatos, con defectos inyectados, que entran en [0, duracion).

    Se sortea el hueco entre el borde trasero de una caja y el delantero de la siguiente,
    no el paso de centro a centro: con formatos de largos distintos, lo que necesita la
    balanza es hueco. Todas las cajas aparecen con el borde trasero en el mismo lugar, así
    que la siguiente entra cuando la anterior avanzó su largo más el hueco... del largo
    de la nueva: t_k = t_(k-1) + (largo_k + hueco_k) / velocidad.
    """
    _validar(gen, velocidad)
    t = 0.0
    for n, (f, hueco, y, giro, peso, defecto) in enumerate(_base(gen, formatos)):
        if n:
            # la nueva aparece cuando la anterior dejó libre su largo más el hueco
            t += (2 * f.medias[0] + hueco) / velocidad
        if t >= duracion:
            return
        yield Caja(n, t, y, giro, peso, f.nombre, defecto)


def _validar(gen: GeneradorLinea, velocidad: float) -> None:
    if velocidad <= 0:
        raise ValueError("la cinta de entrada tiene que avanzar")
    if gen.rachas is not None and (gen.tanda is None or not 1 <= gen.rachas[0] <= gen.rachas[1]):
        raise ValueError("las rachas van con una entrada por tandas")
    if gen.hueco[0] <= 0:
        raise ValueError("el hueco mínimo tiene que ser positivo")


ATRASO_REPOSICION = 8       # cajas: las últimas que entraron todavía pueden no haber llegado a la balanza


class Tandas:
    """Entrada por tandas que repone lo que rechaza la balanza.

    Las cajas de la secuencia base son siempre las mismas y en el mismo orden (ver `_base`). Las
    repuestas se agregan delante de una tanda, en el orden en que entraron las rechazadas, y no le
    cambian nada a las demás. Los números de una repuesta salen de una semilla propia, que depende
    solo de la caja que repone.

    Para que tampoco importe cuándo se decide cada rechazo, una tanda repone solo cajas que entraron
    `ATRASO_REPOSICION` lugares antes o más, y no empieza hasta que la balanza las decidió a todas.
    Así, dos configuraciones con la misma semilla reciben las mismas cajas si rechazan las mismas.
    """

    def __init__(self, gen: GeneradorLinea, formatos: dict[str, Formato], velocidad: float, duracion: float):
        _validar(gen, velocidad)
        if gen.tanda is None:
            raise ValueError("reponer los rechazos necesita una entrada por tandas")
        self.gen, self.formatos, self.velocidad, self.duracion = gen, formatos, velocidad, duracion
        self._cajas_tanda = sum(gen.tanda.values())
        self._defectos = np.cumsum([d.proporcion for d in gen.defectos])
        self._flujo = _base(gen, formatos)
        self._de_la_base = 0             # cajas de la secuencia base que ya salieron
        self._tandas = 0                 # tandas empezadas
        self._reponer: list[tuple[int, int, str]] = []      # las que faltan entrar en esta tanda
        self.origen: list[tuple[int, int, str]] = []        # de cada caja: lugar en la base, veces repuesta, formato
        self.decisiones: list[bool] = []                    # lo que decidió la balanza, en el orden de entrada
        self._repuestas = 0              # cajas cuya decisión ya se tuvo en cuenta
        self._sigue: tuple | None = None                    # la caja sorteada que todavía no entró
        self._t = 0.0                    # s, cuándo entró la última

    @property
    def n(self) -> int:
        """Cajas que entraron."""
        return len(self.origen)

    def decidir(self, aceptada: bool) -> None:
        """La balanza decidió la caja más vieja de las que faltaban."""
        self.decisiones.append(aceptada)

    def _sortear(self) -> bool:
        """Elige la caja que sigue; False si la tanda tiene que esperar a la balanza."""
        if self._de_la_base == self._tandas * self._cajas_tanda:
            hasta = max(self.n - ATRASO_REPOSICION, 0)
            if len(self.decisiones) < hasta:
                return False
            self._reponer = [(lugar, veces + 1, f) for (lugar, veces, f), bien
                             in zip(self.origen[self._repuestas:hasta], self.decisiones[self._repuestas:hasta]) if not bien]
            self._repuestas, self._tandas = max(hasta, self._repuestas), self._tandas + 1
        if self._reponer:
            origen = self._reponer.pop(0)
            rng = np.random.Generator(np.random.PCG64([self.gen.semilla, *origen[:2]]))
            _, hueco, y, giro, u_defecto, u_tipo, z = _sortear(rng, self.gen)
            f = self.formatos[origen[2]]
            giro, peso, defecto = _estado(self.gen, f, self._defectos, giro, u_defecto, u_tipo, z)
            self._sigue = (origen, f, float(hueco), float(y), float(giro), float(peso), defecto)
        else:
            f, *resto = next(self._flujo)
            self._sigue = ((self._de_la_base, 0, f.nombre), f, *resto)
            self._de_la_base += 1
        return True

    def proxima(self, t: float) -> Caja | None:
        """La caja que sigue, con la hora en que entra (t o después); None si hay que esperar o si no entran más."""
        if self._sigue is None and not self._sortear():
            return None
        origen, f, hueco, y, giro, peso, defecto = self._sigue
        if self.n:
            t = max(t, self._t + (2 * f.medias[0] + hueco) / self.velocidad)
        if t >= self.duracion:
            return None
        caja = Caja(self.n, t, y, giro, peso, f.nombre, defecto)
        self.origen.append(origen)
        self._sigue, self._t = None, t
        return caja
