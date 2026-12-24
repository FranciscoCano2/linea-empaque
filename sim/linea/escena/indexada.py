"""Perfil de una cinta indexada: avanza un paso con perfil trapezoidal cada un período fijo,
o cuando se lo piden (a demanda: C2 con el aviso de kit completo del delta).

En F1 indexa por reloj; desde F2, C2 indexa a demanda; desde F3 lo dispara el PLC. La posición de la cinta en función del
tiempo es lo que graba el encoder y lo que usa el reproductor para mover la textura.
"""

from __future__ import annotations

import math

from .universo import Indexado


class PerfilIndexado:
    def __init__(self, ix: Indexado):
        if ix.paso <= 0 or ix.velocidad <= 0 or ix.aceleracion <= 0:
            raise ValueError("paso, velocidad y aceleración del indexado tienen que ser positivos")
        self.ix = ix
        d_acel = ix.velocidad ** 2 / (2 * ix.aceleracion)
        if ix.paso >= 2 * d_acel:      # trapecio
            self.v_pico = ix.velocidad
            self.t_acel = ix.velocidad / ix.aceleracion
            self.t_const = (ix.paso - 2 * d_acel) / ix.velocidad
        else:                          # triángulo: no llega a la velocidad máxima
            self.v_pico = math.sqrt(ix.paso * ix.aceleracion)
            self.t_acel = self.v_pico / ix.aceleracion
            self.t_const = 0.0
        self.duracion = 2 * self.t_acel + self.t_const
        self.inicios: list[float] | None = [] if ix.a_demanda else None
        if self.duracion > ix.periodo:
            raise ValueError(f"el indexado dura {self.duracion:.3f} s, más que el período de {ix.periodo} s")

    def arrancar(self, t: float) -> bool:
        """A demanda: empieza un indexado en `t`, si el anterior terminó y pasó el período mínimo."""
        if self.inicios is None:
            raise RuntimeError("esta cinta indexa por reloj")
        if self.inicios and t < self.inicios[-1] + self.ix.periodo:
            return False
        self.inicios.append(t)
        return True

    def lista(self, t: float) -> bool:
        """Quieta y lista para el próximo indexado a demanda."""
        return not self.en_movimiento(t) and (not self.inicios or t >= self.inicios[-1] + self.ix.periodo)

    def indice(self, t: float) -> tuple[int, float]:
        """(cuántos indexados empezaron, tiempo desde que empezó el último); (0, nan) antes del primero."""
        if self.inicios is not None:
            k = len(self.inicios)
            while k and self.inicios[k - 1] > t:
                k -= 1
            return (0, math.nan) if k == 0 else (k, t - self.inicios[k - 1])
        if t < self.ix.desfase:
            return 0, math.nan
        k = int(math.floor((t - self.ix.desfase) / self.ix.periodo + 1e-9))
        return k + 1, t - (self.ix.desfase + k * self.ix.periodo)

    def _tramo(self, tau: float) -> tuple[float, float]:
        """(posición, velocidad) dentro de un indexado, con tau desde su comienzo."""
        a, ta, tc = self.ix.aceleracion, self.t_acel, self.t_const
        if tau <= 0:
            return 0.0, 0.0
        if tau < ta:
            return 0.5 * a * tau ** 2, a * tau
        s1 = 0.5 * a * ta ** 2
        if tau < ta + tc:
            return s1 + self.v_pico * (tau - ta), self.v_pico
        tau3 = tau - ta - tc
        if tau3 < ta:
            return s1 + self.v_pico * tc + self.v_pico * tau3 - 0.5 * a * tau3 ** 2, self.v_pico - a * tau3
        return self.ix.paso, 0.0

    def posicion(self, t: float) -> float:
        k, tau = self.indice(t)
        if k == 0:
            return 0.0
        return (k - 1) * self.ix.paso + self._tramo(tau)[0]

    def velocidad(self, t: float) -> float:
        k, tau = self.indice(t)
        return 0.0 if k == 0 else self._tramo(tau)[1]

    def en_movimiento(self, t: float) -> bool:
        k, tau = self.indice(t)
        return k > 0 and tau < self.duracion
