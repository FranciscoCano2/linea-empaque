"""PLC de la agrupadora y del túnel: juntan las cajas aceptadas de a un pack y lo entregan envuelto.

**Agrupadora.** Las cajas llegan en fila por un carril angosto y se frenan contra un tope fijo:
  1. una fotocélula que mira desde arriba (`grupo_fila`) cuenta las que llegan al último lugar de la
     fila; otra (`grupo_tope`) confirma que la primera está contra el tope;
  2. con la fila completa, el carril para y el empujador la pasa a la cinta del grupo, que está quieta.
     Cada empuje corre las filas anteriores un ancho de caja;
  3. con la última fila, la cinta del grupo da un impulso corto contra su propio tope: cierra la luz
     que queda entre las cajas de una misma fila (hasta 3,7 mm en el banco);
  4. cuando el túnel está libre, el tope sube y la cinta entrega el grupo. Por el encoder se sabe
     cuándo libró el tope, que vuelve a bajar.

La fila siguiente puede esperar en el carril mientras el grupo no salió: por eso la compuerta de la
entrada deja en camino hasta un pack más una fila (`permiso`). Cada caja que acepta la balanza se sigue
por encoder hasta la fila: si no llega cuando se la espera, si llega una que no se esperaba o si el pack
mezcla formatos, la estación queda en falla. Sin ese seguimiento, una caja perdida haría que el pack se
completara con la primera del lote siguiente, de otro formato.

**Túnel.** Recibe el grupo con la cinta en marcha y la frena cuando el frente corta su haz. Pasado el
tiempo de sellado el grupo es un solo cuerpo (`sellado`), y sale cuando C1 tiene lugar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .abastecimiento import Secuencia

T_ASIENTO = 0.10         # s contra el tope antes de empujar la fila
T_ARRIME = 0.06          # s que la cinta del grupo empuja contra el tope
LIBRE = 0.010            # m entre lo que sale y lo que se mueve detrás
MARGEN_LLEGADA = 2.0     # s de más sobre el recorrido antes de dar por trabado un grupo en el túnel
# m entre donde el encoder ubica una caja y donde la ve la fotocélula. Es lo que se puede correr al pasar de
# la salida al carril con el carril parado; las cajas vienen a 300 mm o más
TOL_LLEGADA = 0.10


class _ConCinta(Secuencia):
    """Una estación con una cinta propia, que arranca y frena con rampa."""

    def __init__(self, v_marcha: float, rampa: float, marcha: bool):
        super().__init__()
        self.v_marcha, self.rampa = v_marcha, rampa
        self.marcha, self.vel, self.avance = marcha, v_marcha if marcha else 0.0, 0.0
        self.motor: list[tuple[float, int]] = []             # órdenes (t, 1 arranca o 0 para): lo que graba el guion
        self.fallas = 0

    @property
    def frenado(self) -> float:
        """m que avanza desde que se le ordena parar."""
        return self.v_marcha**2 / (2 * self.rampa)

    def avanzar(self, dt: float) -> float:
        """Mueve el motor un paso con su rampa. Devuelve la velocidad media del paso."""
        v0, meta, dv = self.vel, self.v_marcha if self.marcha else 0.0, self.rampa * dt
        self.vel = min(v0 + dv, meta) if v0 < meta else max(v0 - dv, meta)
        media = 0.5 * (v0 + self.vel)
        self.avance += media * dt
        return media

    def _cinta(self, anda: bool) -> None:
        if anda != self.marcha:
            self.marcha = anda
            self.motor.append((self.t, int(anda)))

    def _avanzar_hasta(self, desde: float, m: float):
        while self.avance - desde < m:
            yield

    def _en_falla(self, motivo: str):
        """Detiene la cinta hasta que alguien revise la estación y la rearme."""
        andaba = self.marcha
        self._cinta(False)
        self.fallas += 1
        yield from self._fallar(motivo)
        self._cinta(andaba)

    def _hasta(self, llego, recorrido: float, motivo: str):
        """Espera la señal `llego()` lo que tarda ese recorrido, con un margen. Si no llega, falla: quien la
        rearma puso las cosas en su lugar, y se vuelve a esperar."""
        while True:
            limite = self.t + recorrido / self.v_marcha + MARGEN_LLEGADA
            while self.t <= limite:
                if llego():
                    return
                yield
            yield from self._en_falla(motivo)


@dataclass(frozen=True)
class GeometriaGrupo:
    fila: int                # cajas a lo largo de la cinta
    filas: int               # empujes: cajas a lo ancho
    largo_caja: float        # m, a lo largo de la cinta
    entrega: float           # m que avanza la cinta del grupo hasta que todas las cajas la dejaron
    t_empuje: float          # s, ciclo entero del empujador
    t_tope: float            # s que tarda el tope en subir o en bajar

    @property
    def cajas(self) -> int:
        return self.fila * self.filas


@dataclass(frozen=True)
class Camino:
    """Lo que recorre el centro de una caja desde que la balanza la acepta hasta que la ve la fotocélula."""
    salida: float            # m en la cinta de salida
    carril: float            # m en el carril
    v_salida: float          # m/s


@dataclass
class _Esperada:
    formato: str
    salida: float            # m que le faltan
    carril: float


@dataclass
class SenalesAgrupadora:
    fila: bool = False       # hay una caja en el último lugar de la fila
    tope: bool = False       # hay una caja contra el tope del carril


class Agrupadora(_ConCinta):
    def __init__(self, g: GeometriaGrupo, v_grupo: float, rampa: float, v_carril: float, rampa_carril: float,
                 tunel: Tunel, camino: Camino):
        super().__init__(v_grupo, rampa, marcha=False)
        self.g, self.tunel, self.camino = g, tunel, camino
        self.carril = _ConCinta(v_carril, rampa_carril, marcha=True)
        self.e = SenalesAgrupadora()
        self.en_camino = 0                                   # las liberó la compuerta y no llegaron ni se rechazaron
        self.en_fila = 0                                     # contadas en el carril
        self.empujadas = 0                                   # filas que ya están en la cinta del grupo
        self.empujes: list[float] = []                       # s, cuándo salió el empujador
        self.topes: list[tuple[float, int]] = []             # movimientos del tope: t, 1 sube o 0 baja
        self.grupos: list[tuple[float, str]] = []            # packs juntados: cuándo salieron y su formato
        self._esperadas: list[_Esperada] = []                # aceptadas que todavía no llegaron
        self._encoder = 0.0                                  # del carril, en el scan anterior
        self._formatos: list[str] = []                       # las que llegaron, en orden
        self._fila_previa = False
        self._t_llegada = -math.inf                          # s, cuándo llegó la última a la fotocélula
        self._falla_llegada = ""

    # --- lo que avisan las demás estaciones --------------------------------------------------

    def liberada(self) -> None:
        """La compuerta liberó una caja."""
        self.en_camino += 1

    def empujada(self) -> None:
        """La balanza rechazó una y el empujador la sacó."""
        self.en_camino -= 1

    def aceptada(self, formato: str) -> None:
        self._esperadas.append(_Esperada(formato, self.camino.salida, self.camino.carril))

    # la compuerta y la estación de la entrada miran lo mismo que en `Acumulacion`
    reingreso_pendiente = False

    def permiso(self) -> bool:
        juntas = self.en_fila + self.empujadas * self.g.fila
        return not self.motivo_falla and self.en_camino + juntas + 1 <= self.g.cajas + self.g.fila

    @property
    def acercando(self) -> bool:
        """El carril, que no para entre una fila y otra, trae una caja."""
        return self.carril.vel > 0.0 and (any(x.salida <= 0.0 for x in self._esperadas)
                                          or self.t - self._t_llegada < self.g.largo_caja / self.carril.v_marcha + T_ASIENTO)

    # --- secuencia -----------------------------------------------------------------------------

    def scan(self, t: float) -> None:
        if t > self.t or self._ciclo is None:
            self._contar(t - self.t)
        self.carril.t = t
        super().scan(t)

    def _contar(self, dt: float) -> None:
        avance, self._encoder = self.carril.avance - self._encoder, self.carril.avance
        for x in self._esperadas:
            if x.salida > 0.0:
                x.salida -= self.camino.v_salida * dt
            else:
                x.carril -= avance
        if self.e.fila and not self._fila_previa:
            self.en_camino -= 1
            self.en_fila += 1
            self._t_llegada = self.t
            if self._esperadas and self._esperadas[0].salida <= 0.0 and self._esperadas[0].carril <= TOL_LLEGADA:
                self._formatos.append(self._esperadas.pop(0).formato)
            else:
                self._formatos.append("")
                self._falla_llegada = "llegó una caja que no se esperaba"
        self._fila_previa = self.e.fila
        if self._esperadas and self._esperadas[0].carril < -TOL_LLEGADA:
            self._falla_llegada = "una caja aceptada no llegó al carril"

    def _en_falla(self, motivo: str):
        """Acá son dos cintas."""
        andaba = self.carril.marcha
        self.carril._cinta(False)
        yield from super()._en_falla(motivo)
        self.carril._cinta(andaba)

    def _revisar_llegadas(self):
        if self._falla_llegada:
            yield from self._en_falla(self._falla_llegada)
            # quien la rearma pone a mano la que faltaba, un poco antes de la fotocélula
            self._falla_llegada = ""
            if self._esperadas and self._esperadas[0].carril < 0.0:
                self._esperadas[0].carril = 0.0

    def _revisar(self, bien, motivo: str):
        while not bien():
            yield from self._en_falla(motivo)

    def _tope(self, arriba: int):
        self.topes.append((self.t, arriba))
        yield from self._esperar(self.g.t_tope)

    def ciclo(self):
        g = self.g
        while True:
            self._pasar("espera")
            while self.en_fila < g.fila:
                yield from self._revisar_llegadas()
                yield
            yield from self._revisar_llegadas()
            self._pasar("juntando")
            yield from self._esperar(g.largo_caja / self.carril.v_marcha + T_ASIENTO)
            yield from self._revisar(lambda: self.e.tope and self.e.fila, "la fila no llegó al tope")
            self.carril._cinta(False)
            self.empujes.append(self.t)
            yield from self._esperar(g.t_empuje)
            # si mientras tanto llegó la primera de la fila siguiente, lo que ven los haces es ella
            yield from self._revisar(lambda: self.en_fila > g.fila or not (self.e.tope or self.e.fila),
                                     "la fila no salió del carril")
            self.carril._cinta(True)
            self.en_fila -= g.fila
            self.empujadas += 1
            if self.empujadas < g.filas:
                continue
            del_pack, self._formatos = self._formatos[:g.cajas], self._formatos[g.cajas:]
            if len(set(del_pack)) > 1:
                yield from self._en_falla("el pack mezcla formatos")
            self._pasar("arrimando")
            self._cinta(True)
            yield from self._esperar(T_ARRIME)
            self._cinta(False)
            while self.vel > 0.0:
                yield
            self._pasar("espera_tunel")
            while not self.tunel.lista:
                yield
            self._pasar("entregando")
            self.grupos.append((self.t, del_pack[0]))
            self.tunel.recibir(del_pack[0])
            yield from self._tope(1)
            desde = self.avance
            self._cinta(True)
            yield from self._avanzar_hasta(desde, g.entrega)
            self._cinta(False)
            self.empujadas = 0
            while self.vel > 0.0:
                yield
            yield from self._tope(0)


def ciclo_fila(g: GeometriaGrupo, v_carril: float, rampa_carril: float) -> float:
    """s que ocupa una fila, desde que llega su última caja hasta que el empujador volvió y el carril marcha.
    Las cajas de la siguiente no pueden tardar menos: la paleta, al volver, las golpearía."""
    return g.largo_caja / v_carril + T_ASIENTO + g.t_empuje + v_carril / rampa_carril


@dataclass(frozen=True)
class GeometriaTunel:
    llega: float             # m desde el tope de la agrupadora hasta el haz del túnel
    sale: float              # m desde el haz hasta el final de su cinta


class Tunel(_ConCinta):
    def __init__(self, g: GeometriaTunel, v_marcha: float, rampa: float, t_sellado: float, permiso, sale_uno):
        """`permiso()`: la revisión está libre y hay lugar en C1 para un pack más; `sale_uno(formato)`: les avisa que sale."""
        super().__init__(v_marcha, rampa, marcha=True)
        self.g, self.t_sellado = g, t_sellado
        self._permiso, self._sale_uno = permiso, sale_uno
        self.haz = False                                     # señal: el frente del grupo llegó a su lugar
        self.sellados: list[tuple[float, str]] = []          # cuando crece, el grupo pasó a ser un pack
        self.sellando: list[tuple[float, int]] = []          # calor: t, 1 empieza o 0 termina
        self._formato = ""

    @property
    def lista(self) -> bool:
        """Está vacío y con la cinta en marcha: la agrupadora puede entregar."""
        return self.estado == "espera" and not self._formato

    def recibir(self, formato: str) -> None:
        if not self.lista:
            raise RuntimeError(f"t = {self.t:.3f} s: la agrupadora entrega con el túnel ocupado")
        self._formato = formato

    def ciclo(self):
        g = self.g
        while True:
            self._pasar("espera")
            while not self._formato:
                yield
            self._pasar("recibiendo")
            yield from self._hasta(lambda: self.haz, g.llega, "el grupo no llegó al túnel")
            self._cinta(False)
            while self.vel > 0.0:
                yield
            self._pasar("sellando")
            self.sellando.append((self.t, 1))
            yield from self._esperar(self.t_sellado)
            self.sellando.append((self.t, 0))
            self.sellados.append((self.t, self._formato))
            self._pasar("espera_c1")
            yield                                            # el scan en que las 6 cajas pasan a ser un cuerpo
            while not self._permiso():
                yield
            self._sale_uno(self._formato)
            self._pasar("entregando")
            self._cinta(True)
            yield from self._hasta(lambda: not self.haz, g.llega, "el pack no salió del túnel")
            yield from self._avanzar_hasta(self.avance, g.sale + LIBRE)
            self._formato = ""
