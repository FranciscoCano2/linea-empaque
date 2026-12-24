"""Parada de emergencia y tiempo de máquina.

En una parada todos los motores frenan juntos, en rampa y sobre su trayectoria; recién después
se corta la potencia. Las ventosas mantienen el vacío, y la compuerta y los empujadores quedan
donde están. El reinicio tiene tres pasos: se suelta el pulsador, se rearma y se da marcha.
Rearmar no pone nada en movimiento.

**Tiempo de máquina.** El PLC y todos los perfiles (robots, cintas, empujadores) usan un tiempo
que frena con los motores: su ritmo baja de 1 a 0 en `rampa` segundos y vuelve a 1 al arrancar.
La física sigue con el tiempo real, así que una caja que resbala al frenar, resbala. Sin
paradas los dos tiempos son el mismo número, bit a bit.

El guion graba en tiempo de máquina lo que el reproductor evalúa con un perfil (cintas y
mecanismos) y en tiempo real todo lo demás. El reproductor usa esta misma función.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

RAMPA = 0.5              # s que tarda todo en frenar, y en volver a la velocidad de trabajo


@dataclass(frozen=True)
class Parada:
    """Instantes, en s de tiempo real."""
    t: float                     # alguien aprieta el pulsador
    suelta: float                # lo suelta
    rearme: float
    marcha: float                # la línea vuelve a arrancar


class TiempoMaquina:
    def __init__(self, paradas: tuple[Parada, ...] = (), rampa: float = RAMPA):
        self.paradas, self.rampa = tuple(paradas), rampa
        libre = 0.0
        for p in self.paradas:
            if not (p.t >= libre and p.t + rampa <= p.suelta <= p.rearme <= p.marcha):
                raise ValueError(f"parada a los {p.t} s: los pasos van en orden (parar, soltar, rearmar, marcha), "
                                 "el pulsador se suelta con todo quieto y la siguiente espera a que la línea arranque")
            libre = p.marcha + rampa
        # en qué valor queda en cada parada: uno solo, sin el redondeo de restar en cada paso
        self._quieto: list[float] = []
        perdido = 0.0
        for p in self.paradas:
            self._quieto.append(p.t - perdido + rampa / 2)
            perdido += p.marcha - p.t

    def _perdido(self, p: Parada, x: float) -> float:
        """Tiempo de máquina que se perdió x segundos después de empezar la parada."""
        R, H = self.rampa, p.marcha - p.t
        if x < R:
            return x * x / (2 * R)
        if x < H:
            return x - R / 2
        if x < H + R:
            y = x - H
            return H - R / 2 + y - y * y / (2 * R)
        return H

    def de(self, t: float) -> float:
        """Tiempo de máquina en el tiempo real `t`."""
        tau = t
        for p, quieto in zip(self.paradas, self._quieto):
            if t <= p.t:
                break
            if p.t + self.rampa <= t <= p.marcha:
                return quieto
            tau -= self._perdido(p, t - p.t)
        return tau

    def real(self, tau: float) -> float:
        """La inversa: cuándo llegó el tiempo de máquina a `tau` (en una parada, cuándo se detuvo)."""
        R, t = self.rampa, tau
        for p in self.paradas:
            u = t - p.t
            if u <= 0:
                break
            if abs(u - R / 2) < 1e-9:
                return p.t + R
            if u < R / 2:
                return p.t + R - math.sqrt(R * R - 2 * R * u)
            if u < R:
                return p.marcha + math.sqrt(2 * R * (u - R / 2))
            t += p.marcha - p.t
        return t

    def paso(self, t: float) -> str:
        """marcha · frenando · parada · liberada (pulsador suelto) · rearmada · arrancando"""
        for p in self.paradas:
            if t < p.t:
                break
            if t < p.marcha + self.rampa:
                return ("frenando" if t < p.t + self.rampa else "parada" if t < p.suelta else
                        "liberada" if t < p.rearme else "rearmada" if t < p.marcha else "arrancando")
        return "marcha"

    def detenida(self, t: float) -> bool:
        """Desde que se aprieta el pulsador hasta que se da marcha."""
        return any(p.t <= t < p.marcha for p in self.paradas)

    def irregular(self, t: float) -> bool:
        """La línea no va a su velocidad de trabajo: lo que se pese ahora no vale."""
        return any(p.t <= t < p.marcha + self.rampa for p in self.paradas)
