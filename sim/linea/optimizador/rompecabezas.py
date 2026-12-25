"""Bandejas como rompecabezas: dónde va cada caja para que la bandeja termine llena.

La parte útil de la bandeja se divide en módulos cuadrados y cada caja ocupa módulos enteros, derecha o girada
un cuarto de vuelta. Un **armado** es una forma de llenar la bandeja sin dejar módulos libres, con una cantidad de
cajas dentro del rango de la receta. Se calculan todos una sola vez (`armados`).

**Cuánto falta.** De cada bandeja a medio llenar que pertenece a algún armado se sabe cuántas cajas más hay que
esperar, en promedio, para completarla jugando bien (`valores`). Si las cajas llegan al azar con las proporciones de
la mezcla, y `B[f]` es lo mejor que queda después de ubicar una caja `f`, conviene usar los formatos con `B[f] < V` y
dejar pasar los demás:

    V = (1 + Σ p[f]·B[f]) / Σ p[f],  sumando sobre los que se usan.

Las cuentas van de las bandejas más llenas a la vacía. Una bandeja que no está en la tabla no se puede completar, y
por eso el planificador nunca llega a una.

**Qué conviene ahora.** `ganancia` dice cuánto acerca cada movimiento, y le suma algo a los formatos que se están
juntando en la cinta (y se lo resta a los que faltan): sin eso, los tamaños difíciles se acumulan.

Una bandeja es `Estado(ocupados, cajas)`; `ocupados` es una máscara con un bit por módulo: `x·ancho + y`.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple

PESO_JUNTADAS = 2.0      # cajas de ganancia por cada caja de más de ese formato al alcance


class Estado(NamedTuple):
    ocupados: int = 0
    cajas: int = 0


VACIA = Estado()


class Pieza(NamedTuple):
    """Una caja en su lugar. `x`, `y`: su primer módulo; `largo`, `ancho`: los que ocupa, ya girada."""
    formato: str
    x: int
    y: int
    largo: int
    ancho: int
    girada: bool
    mascara: int


@dataclass(frozen=True)
class Tablero:
    """`modulos`: a lo largo (hacia donde avanza la bandeja) y a lo ancho. `formatos`: módulos de cada caja,
    primero a lo largo de la cinta. `mezcla`: proporción con que llega cada uno. `cajas`: cuántas puede llevar."""
    modulos: tuple[int, int]
    formatos: tuple[tuple[str, int, int], ...]
    mezcla: tuple[tuple[str, float], ...]
    cajas: tuple[int, int]

    @staticmethod
    def de(modulos, formatos: dict[str, tuple[int, int]], mezcla: dict[str, float], cajas) -> "Tablero":
        usados = sorted(f for f, p in mezcla.items() if p > 0)
        return Tablero(tuple(modulos), tuple((f, *formatos[f]) for f in usados), tuple((f, mezcla[f]) for f in usados), tuple(cajas))

    @property
    def llena(self) -> int:
        return (1 << (self.modulos[0] * self.modulos[1])) - 1

    def ocupacion(self, e: Estado) -> float:
        return e.ocupados.bit_count() / (self.modulos[0] * self.modulos[1])

    def centro(self, p: Pieza, modulo: float) -> tuple[float, float]:
        """m desde el centro de la bandeja."""
        return (p.x + p.largo / 2 - self.modulos[0] / 2) * modulo, (p.y + p.ancho / 2 - self.modulos[1] / 2) * modulo


@lru_cache(maxsize=8)
def piezas(tb: Tablero) -> dict[str, tuple[Pieza, ...]]:
    """Todos los lugares de cada formato, del primer módulo al último."""
    L, A = tb.modulos
    out = {}
    for f, a, b in tb.formatos:
        lista = []
        for girada in (False, True) if a != b else (False,):
            w, h = (b, a) if girada else (a, b)
            columna = (1 << h) - 1
            for x in range(L - w + 1):
                for y in range(A - h + 1):
                    m = 0
                    for i in range(w):
                        m |= columna << ((x + i) * A + y)
                    lista.append(Pieza(f, x, y, w, h, girada, m))
        out[f] = tuple(sorted(lista, key=lambda p: (p.x, p.y, p.girada)))
    return out


@lru_cache(maxsize=8)
def armados(tb: Tablero) -> tuple[tuple[Pieza, ...], ...]:
    """Todas las formas de llenar la bandeja. Siempre tapa el primer módulo libre: cada una sale una sola vez."""
    total, (nmin, nmax), llena = tb.modulos[0] * tb.modulos[1], tb.cajas, tb.llena
    por_modulo = [[] for _ in range(total)]
    for lista in piezas(tb).values():
        for p in lista:
            por_modulo[(p.mascara & -p.mascara).bit_length() - 1].append(p)
    areas = [a * b for _, a, b in tb.formatos]
    chica, grande = min(areas), max(areas)
    out = []

    def seguir(ocupados: int, puestas: tuple[Pieza, ...]) -> None:
        if ocupados == llena:
            if len(puestas) >= nmin:
                out.append(puestas)
            return
        quedan, lugar = total - ocupados.bit_count(), nmax - len(puestas)
        if quedan > lugar * grande or len(puestas) + quedan // chica < nmin:
            return
        for p in por_modulo[(~ocupados & (ocupados + 1)).bit_length() - 1]:
            if not p.mascara & ocupados:
                seguir(ocupados | p.mascara, puestas + (p,))

    seguir(0, ())
    if not out:
        raise ValueError(f"con esos formatos no hay forma de llenar la bandeja con {nmin} a {nmax} cajas")
    return tuple(out)


@dataclass(frozen=True)
class Tabla:
    """`falta`: cajas que hay que ver, en promedio, para completar cada bandeja. `siguientes`: las piezas con las
    que cada una se sigue pudiendo completar."""
    falta: dict[Estado, float]
    siguientes: dict[Estado, tuple[Pieza, ...]]


@lru_cache(maxsize=8)
def valores(tb: Tablero) -> Tabla:
    siguientes: dict[Estado, set[Pieza]] = defaultdict(set)
    for armado in armados(tb):
        n = len(armado)
        for s in range((1 << n) - 1):
            ocupados, afuera = 0, []
            for i, p in enumerate(armado):
                if s >> i & 1:
                    ocupados |= p.mascara
                else:
                    afuera.append(p)
            siguientes[Estado(ocupados, n - len(afuera))].update(afuera)
    llena, mezcla = tb.llena, dict(tb.mezcla)
    falta: dict[Estado, float] = {}
    for e in sorted(siguientes, key=lambda e: (-e.ocupados.bit_count(), e)):
        mejor: dict[str, float] = {}
        for p in siguientes[e]:
            v = 0.0 if e.ocupados | p.mascara == llena else falta[Estado(e.ocupados | p.mascara, e.cajas + 1)]
            mejor[p.formato] = min(v, mejor.get(p.formato, math.inf))
        num, den, v = 1.0, 0.0, math.inf
        for b, f in sorted((b, f) for f, b in mejor.items()):
            if b >= v:
                break
            num, den = num + mezcla[f] * b, den + mezcla[f]
            v = num / den
        falta[e] = v
    return Tabla(falta, {e: tuple(sorted(v)) for e, v in siguientes.items()})


class Planificado:
    """Cada caja va donde la bandeja se sigue pudiendo completar. La bandeja sale llena."""
    nombre = "planificado"

    def __init__(self, tb: Tablero):
        self.tb, self.tabla = tb, valores(tb)
        self.mezcla = dict(tb.mezcla)

    def ubicar(self, formato: str, e: Estado, al_alcance: dict[str, int]) -> tuple[float, Pieza] | None:
        """El mejor lugar para esa caja en esa bandeja y cuánto conviene, o None si es mejor no ponerla.
        `al_alcance`: cuántas cajas de cada formato puede tomar ahora el delta, con ésta."""
        juntadas = al_alcance.get(formato, 0) - sum(al_alcance.values()) * self.mezcla[formato]
        falta, mejor = self.tabla.falta, None
        for p in self.tabla.siguientes[e]:
            if p.formato != formato:
                continue
            ocupados = e.ocupados | p.mascara
            g = falta[e] - (0.0 if ocupados == self.tb.llena else falta[Estado(ocupados, e.cajas + 1)]) + PESO_JUNTADAS * juntadas
            if g > 0 and (mejor is None or g > mejor[0]):
                mejor = g, p
        return mejor

    def sirve(self, formato: str, e: Estado) -> bool:
        """Con esa caja la bandeja se sigue pudiendo completar."""
        return any(p.formato == formato for p in self.tabla.siguientes[e])

    def terminada(self, e: Estado) -> bool:
        return e.ocupados == self.tb.llena

    def soltar(self, abiertas: list[Estado]) -> int | None:
        """Cuál de las bandejas abiertas sale sin completar: ninguna."""
        return None


class PrimerLugar:
    """Para comparar: cada caja va al primer lugar libre de la bandeja más llena donde entre. Si ninguna de las
    que hay a mano entra en ninguna, sale la más llena, como esté."""
    nombre = "primer_lugar"

    def __init__(self, tb: Tablero):
        self.tb, self.lugares = tb, piezas(tb)

    def _lugar(self, formato: str, e: Estado) -> Pieza | None:
        if e.cajas >= self.tb.cajas[1]:
            return None
        return next((p for p in self.lugares[formato] if not p.mascara & e.ocupados), None)

    def ubicar(self, formato: str, e: Estado, al_alcance: dict[str, int]) -> tuple[float, Pieza] | None:
        p = self._lugar(formato, e)
        return None if p is None else (1.0 + 10.0 * self.tb.ocupacion(e), p)

    def sirve(self, formato: str, e: Estado) -> bool:
        return self._lugar(formato, e) is not None

    def terminada(self, e: Estado) -> bool:
        return e.ocupados == self.tb.llena

    def soltar(self, abiertas: list[Estado]) -> int | None:
        con_cajas = [k for k, e in enumerate(abiertas) if e.cajas]
        return max(con_cajas, key=lambda k: (abiertas[k].ocupados.bit_count(), -k), default=None)


REGLAS = {r.nombre: r for r in (Planificado, PrimerLugar)}


def receta(armado) -> str:
    """Las cajas de una bandeja, sin mirar dónde van."""
    return " ".join(sorted(p.formato for p in armado))
