"""PLC del volteador: pone de canto cada caja aceptada, entre la salida de la balanza y C1.

Es una L de dedos que gira 90° alrededor de su esquina. En reposo, un lado está acostado al
costado de una cinta angosta y el otro parado, cerrando el paso:
  1. la cinta trae la caja hasta que apoya el frente contra los dedos parados (haz `volteador_tope`)
     y la sigue empujando un momento, lo que la endereza;
  2. la cinta frena y la L gira hacia adelante: levanta la caja y la deja de canto sobre la cinta,
     apoyada en lo que era su frente. Espera a que se quede quieta. Un haz alto (`volteador_de_canto`)
     confirma que quedó parada: acostada no llega a esa altura;
  3. la cinta arranca con rampa y se la lleva. Va a la velocidad de C1, así la caja no nota el paso
     de una a otra: con un salto de velocidad, de canto volcaría. En los primeros milímetros el haz
     alto tiene que seguir cortado: si se libera, la caja se estaba cayendo;
  4. cuando la caja libró los dedos, por el encoder, la L vuelve.

Mientras la L no volvió, la que sigue no puede entrar: la L le bajaría encima. Lo asegura el período
de la compuerta (`ciclo_minimo`); si igual hay una en la entrada (haz `volteador_entrada`), la L no
baja y la estación queda en falla.

Con la estación en falla la compuerta no libera más cajas. Para rearmarla hay que parar la caja, no
sacarla: el rastreo la sigue esperando.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .abastecimiento import Secuencia
from .compuerta import perfil_tramos

T_ASIENTO = 0.10         # s contra los dedos antes de girar: la caja se endereza
T_QUIETA = 0.10          # s después de girar: que se apague el vaivén antes de mover la caja
HOLGURA_DEDOS = 0.008    # m que tiene que haber entre la caja y los dedos para que la L vuelva
CONFIRMA = 0.010         # m de la entrega en que el haz alto tiene que seguir cortado
GIRO = math.pi / 2


@dataclass
class SenalesVolteador:
    entrada: bool = False        # hay una caja al comienzo de la cinta
    tope: bool = False           # hay una caja contra los dedos
    de_canto: bool = False       # la caja está parada


class Volteador(Secuencia):
    def __init__(self, v_marcha: float, rampa: float, t_giro: float, t_vuelta: float, dedos: float):
        """`dedos`: m de los dedos que quedan debajo de la caja al terminar de girar."""
        super().__init__()
        self.v_marcha, self.rampa = v_marcha, rampa
        self.t_giro, self.t_vuelta = t_giro, t_vuelta
        self.libra = dedos + HOLGURA_DEDOS
        self.e = SenalesVolteador()
        self.marcha, self.vel, self.avance = True, v_marcha, 0.0
        self.volteadas = 0                                   # cuando sube, el rastreo se entera
        self.fallas = 0
        # lo que graba el guion: órdenes al motor de la cinta y a la L (t, 1 gira o 0 vuelve)
        self.motor: list[tuple[float, int]] = []
        self.movimientos: list[tuple[float, int]] = []

    @property
    def lista(self) -> bool:
        """La compuerta puede seguir liberando."""
        return not self.motivo_falla

    def angulo(self, t: float) -> tuple[float, float]:
        """De la L (rad) y su velocidad."""
        t_mov = self.t_giro if self.movimientos and self.movimientos[-1][1] else self.t_vuelta
        return perfil_tramos(t, self.movimientos, GIRO, t_mov, inicial=0)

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

    def _girar(self, destino: int):
        self.movimientos.append((self.t, destino))
        yield from self._esperar(self.t_giro if destino else self.t_vuelta)

    def _revisar(self, bien, motivo: str):
        """Se queda en falla, con la cinta parada, hasta que la rearman y `bien` se cumple."""
        if bien():
            return
        anda = self.marcha
        self._cinta(False)
        while not bien():
            self.fallas += 1
            yield from self._fallar(motivo)
        self._cinta(anda)

    def ciclo(self):
        while True:
            self._pasar("espera")
            while not self.e.tope:
                yield
            self._pasar("girando")
            yield from self._esperar(T_ASIENTO)
            self._cinta(False)
            yield from self._girar(1)
            yield from self._esperar(T_QUIETA)
            yield from self._revisar(lambda: self.e.de_canto, "la caja no quedó de canto")
            self.volteadas += 1
            self._pasar("entregando")
            self._cinta(True)
            desde = self.avance
            while self.avance - desde < self.libra:
                if self.avance - desde < CONFIRMA:
                    yield from self._revisar(lambda: self.e.de_canto, "la caja no quedó de canto")
                yield
            yield from self._revisar(lambda: not self.e.de_canto, "la caja no salió del volteador")
            yield from self._revisar(lambda: not self.e.entrada, "llegó otra caja antes de que volviera")
            self._pasar("volviendo")
            yield from self._girar(0)


def ciclo_minimo(v: float, rampa: float, t_giro: float, t_vuelta: float, dedos: float, hasta_el_tope: float) -> float:
    """s que tienen que pasar entre dos cajas: desde que una entra a la cinta hasta que la L volvió.
    `hasta_el_tope`: m desde el haz de la entrada hasta los dedos."""
    d, arranque = dedos + HOLGURA_DEDOS, v * v / (2 * rampa)
    sale = math.sqrt(2 * d / rampa) if d < arranque else v / rampa + (d - arranque) / v
    return hasta_el_tope / v + T_ASIENTO + t_giro + T_QUIETA + sale + t_vuelta
