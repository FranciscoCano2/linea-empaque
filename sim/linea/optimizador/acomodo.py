"""Optimizador de acomodo: cómo conviene poner las cajas para que entren más kits en la de envío.

Prueba las tres orientaciones de la caja y, en cada una, el acomodo en grilla que puede hacer el
SCARA. Elige la que mete más kits; si empatan, la más baja. "Parada" se calcula y se informa, pero el
volteador es de 90° y solo pone de canto: si gana, se usa la mejor de las otras dos.

Cómo se llena la caja. Un kit es una fila de cajas, una por ventosa, separadas `paso` a lo largo de la
caja de envío. El SCARA no puede cambiar esa separación, así que hay tres formas de sumar kits:
  - **filas** a lo ancho, una al lado de la otra;
  - **intercalados** a lo largo: si las cajas son angostas, otro kit corrido entra en los huecos. Se
    reparten parejos entre una ventosa y la siguiente, para que quede la mayor luz posible;
  - **capas**: una de cada dos va girada 180°, para que las cajas altas queden sobre las bajas.

Es el máximo de esta grilla, que le da a cada caja el lugar de la más grande. Con grosores muy
desparejos puede entrar algún kit más con corrimientos hechos a medida.

Todas las medidas en metros.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

LUZ_KITS = 0.012         # entre dos filas de kits
# entre dos cajas intercaladas, como mínimo: el delta deja cada una con hasta 2 mm de error, así que
# dos vecinas pueden acercarse 4
LUZ_INTERCALADO = 0.005
EPS = 1e-9

Medidas = tuple[float, float, float]        # avance, ancho, alto
ORIENTACIONES = ("acostada", "canto", "parada")
VOLTEABLES = ("acostada", "canto")          # las que la línea puede hacer: el volteador gira 90°


def orientar(medidas: Medidas, orientacion: str) -> Medidas:
    """Las medidas de la caja vista desde la cinta. De canto gira 90° alrededor del eje transversal: el
    avance pasa a ser el alto. Parada queda sobre su lado más chico, con el ancho para arriba."""
    a, b, c = medidas
    return {"acostada": (a, b, c), "canto": (c, b, a), "parada": (c, a, b)}[orientacion]


@dataclass(frozen=True)
class LugarKit:
    """Dónde va el centro de un kit, desde el centro de la caja de envío, y sobre qué se apoya."""
    capa: int
    largo: float             # m a lo largo de la fila de ventosas
    ancho: float             # m
    girado: bool             # media vuelta
    cruzado: bool = False    # un cuarto de vuelta: el largo de la bandeja va a lo ancho de la caja de envío


@dataclass(frozen=True)
class Acomodo:
    orientacion: str
    filas: int
    intercalados: int
    capas: int
    alto_max: float          # m, de la caja más alta así puesta
    alto_par: float          # m, de dos capas seguidas
    ancho_kit: float
    corrimiento: float       # m a lo largo, entre un kit intercalado y el siguiente

    @property
    def por_capa(self) -> int:
        return self.filas * self.intercalados

    @property
    def kits(self) -> int:
        return self.por_capa * self.capas

    @property
    def lugares(self) -> list[LugarKit]:
        """Los de una caja llena, en el orden en que se llenan: por capas y, en cada una, de un extremo
        al otro, primero del lado de ancho positivo."""
        out = []
        for n in range(self.kits):
            capa, k = divmod(n, self.por_capa)
            i, j = divmod(k, self.filas)
            out.append(LugarKit(capa, (i - (self.intercalados - 1) / 2) * self.corrimiento,
                                (self.ancho_kit + LUZ_KITS) / 2 * (self.filas - 1 - 2 * j), bool(capa % 2)))
        return out


@dataclass(frozen=True)
class AcomodoBandejas(Acomodo):
    """Capas enteras de cajas del mismo alto, lado a lado y cruzadas (`acomodar_bandejas`)."""

    @property
    def lugares(self) -> list[LugarKit]:
        return [LugarKit(capa, (j - (self.filas - 1) / 2) * (self.ancho_kit + LUZ_KITS), 0.0, False, True)
                for capa in range(self.capas) for j in range(self.filas)]


def acomodar_bandejas(capa: Medidas, interior: Medidas) -> AcomodoBandejas:
    """Cuántas bandejas llenas entran en la caja de envío. `capa`: largo, ancho y alto de lo que lleva cada una.
    Van cruzadas, una al lado de la otra a lo largo de la caja, y una capa sobre otra: son todas planas."""
    (a, b, c), (largo, ancho, alto) = capa, interior
    filas = int((largo + LUZ_KITS + EPS) // (b + LUZ_KITS)) if a <= ancho + EPS else 0
    capas = int((alto + EPS) // c)
    if not filas or not capas:
        raise ValueError("ninguna bandeja entra en la caja de envío")
    return AcomodoBandejas("acostada", filas, 1, capas, c, 2 * c, b, 0.0)


def acomodar(formatos: dict[str, Medidas], lugares: dict[str, float], paso: float, interior: Medidas, orientacion: str) -> Acomodo:
    """El mejor acomodo en grilla con las cajas en esa orientación (puede dar 0 kits).

    `lugares`: dónde va cada formato en la fila, desde el centro. `interior`: largo, ancho y alto útiles."""
    m = {f: orientar(formatos[f], orientacion) for f in lugares}
    largo, ancho, alto = interior
    grosor, ancho_kit, alto_max = (max(x[k] for x in m.values()) for k in range(3))
    # la capa de arriba va girada media vuelta: qué formato puede caer sobre cuál
    par = max(m[f][2] + m[g][2] for f in lugares for g in lugares if abs(lugares[f] + lugares[g]) < (m[f][0] + m[g][0]) / 2)
    filas = int((ancho + LUZ_KITS + EPS) // (ancho_kit + LUZ_KITS))
    fila = max(lugares.values()) - min(lugares.values())
    intercalados = min(int((paso + EPS) // (grosor + LUZ_INTERCALADO)),
                       int((largo - fila + LUZ_INTERCALADO + EPS) // (grosor + LUZ_INTERCALADO)))
    if paso >= grosor and fila + grosor <= largo + EPS:
        intercalados = max(intercalados, 1)                  # uno solo no le pide luz a nadie
    pares = int((alto + EPS) // par)
    capas = 2 * pares + (1 if alto - pares * par >= alto_max - EPS else 0)
    if intercalados < 1 or filas < 1:
        filas = intercalados = capas = 0
    corrimiento = min(paso / intercalados, (largo - fila - grosor) / (intercalados - 1)) if intercalados > 1 else 0.0
    return Acomodo(orientacion, filas, intercalados, capas, alto_max, par, ancho_kit, corrimiento)


@dataclass(frozen=True)
class Eleccion:
    elegido: Acomodo
    candidatos: tuple[Acomodo, ...]          # los tres, en el orden de ORIENTACIONES

    @property
    def descartada(self) -> str | None:
        """La orientación que metía más kits pero la línea no puede hacer."""
        mejor = max(self.candidatos, key=lambda a: a.kits)
        return mejor.orientacion if mejor.kits > self.elegido.kits else None


def elegir(formatos: dict[str, Medidas], lugares: dict[str, dict[str, float]], interior: Medidas) -> Eleccion:
    """`lugares`: los de la pinza que haría falta para cada orientación (ver `lugares_por_orientacion`)."""
    candidatos = tuple(acomodar(formatos, l, paso_entre_lugares(l), interior, o) if (l := lugares[o]) is not None
                       else Acomodo(o, 0, 0, 0, *([max(orientar(m, o)[2] for m in formatos.values())] * 2), 0.0, 0.0)
                       for o in ORIENTACIONES)
    # a igualdad de kits, la más baja; si también empatan, la que no necesita volteador
    elegido = min((a for a in candidatos if a.orientacion in VOLTEABLES),
                  key=lambda a: (-a.kits, round(a.alto_max, 6), ORIENTACIONES.index(a.orientacion)))
    if elegido.kits == 0:
        raise ValueError("ningún kit entra en la caja de envío, ni acostado ni de canto")
    return Eleccion(elegido, candidatos)


def lugares_kit(largos: dict[str, float], bandeja: float, paso: float | None = None) -> dict[str, float]:
    """Centro de cada caja del kit a lo largo de la bandeja, desde su centro y en el orden de `largos` (la
    primera, adelante). Lugares iguales y centrados: un kit girado 180° cae sobre el de abajo caja con
    caja, la más alta sobre la más baja. Sin `paso`, se reparten a lo largo de la bandeja."""
    n, mayor = len(largos), max(largos.values())
    if paso is None:
        luz = (bandeja - n * mayor) / (n + 1)
        paso = mayor + luz
    if paso <= mayor or (n - 1) * paso + mayor > bandeja:
        raise ValueError("el kit no entra en la bandeja con lugares iguales")
    return {f: ((n - 1) / 2 - k) * paso for k, f in enumerate(largos)}


def lugares_por_orientacion(formatos: dict[str, Medidas], bandeja: float,
                            paso: float | None = None) -> dict[str, dict[str, float] | None]:
    """Dónde iría cada caja del kit según cómo esté puesta: la pinza se arma para una sola orientación, así
    que cada una se compara con la suya. Donde la separación de la receta no entra en la bandeja, repartidas;
    si tampoco entran así, None: con esa orientación no hay kit."""
    out = {}
    for o in ORIENTACIONES:
        largos = {f: orientar(m, o)[0] for f, m in formatos.items()}
        out[o] = None
        for p in dict.fromkeys((paso, None)):
            try:
                out[o] = lugares_kit(largos, bandeja, p)
                break
            except ValueError:
                continue
    return out


def desnivel(formatos: dict[str, Medidas], lugares: dict[str, float]) -> float:
    """m entre la base más alta y la más baja de un kit apoyado sobre otro girado media vuelta: lo que tienen
    que compensar los cilindros de las ventosas. `formatos`, ya orientados."""
    bases = [formatos[min(lugares, key=lambda g: abs(lugares[g] + x))][2] for x in lugares.values()]
    return max(bases) - min(bases)


def paso_entre_lugares(lugares: dict[str, float]) -> float:
    """m entre dos ventosas seguidas. Tienen que estar todas a la misma distancia."""
    x = sorted(lugares.values())
    pasos = [b - a for a, b in zip(x, x[1:])]
    if not pasos:
        return math.inf
    if max(pasos) - min(pasos) > 1e-6:
        raise ValueError("los lugares del kit no están a la misma distancia: no se pueden intercalar")
    return pasos[0]
