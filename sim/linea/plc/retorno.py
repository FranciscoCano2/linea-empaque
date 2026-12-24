"""Cinta de retorno: las cajas que el kit no necesita vuelven del final de C1 a la zona de
reingreso, antes de la cámara 2.

Tiene dos empujadores y un motor:
  - **Desvío:** el planificador pide sacar la caja quieta de la última zona de C1. El retorno
    frena (la caja cae sobre la cinta quieta y no se corre) y el empujador la pasa al retorno.
    Desde ahí el PLC la sigue por el encoder del retorno, con el formato que ya conocía.
  - **Motor:** un solo tramo con rampa, que guarda las cajas lo más juntas posible. Sin un
    reingreso pedido, avanza solo lo justo para que donde cae la próxima quede libre. Con un
    reingreso pedido, anda hasta que la primera llega frente a la zona de reingreso, con su
    frente en C1 (el borde +x, el de atrás en el retorno) en `s_trasero`: cae entera entre dos
    sensores de C1. Nunca pasa de ahí ni se mueve mientras un empujador trabaja. Como todas
    las cajas frenan juntas, conservan los huecos y no se empujan.
  - **Cuándo devuelve:** lo decide el planificador del delta en cada mirada (`mirar`): si el
    retorno tiene un formato que falta y no hay ninguno en la línea ni en el pulmón, o si hace
    falta desviar y el retorno está lleno (así el circuito siempre puede girar).
  - **Reingreso:** con la primera caja esperando, la compuerta deja de liberar. Cuando las zonas de C1 hasta la siguiente
    a la de reingreso están vacías, el PLC las frena, y con las zonas quietas el empujador pasa
    la caja a C1. Las zonas vuelven a su lógica cuando la paleta está de vuelta.

No ve el simulador: el pedido del planificador, las cuentas y velocidades del PLC de las
zonas y su propio encoder.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .acumulacion import Acumulacion

HUECO_ATERRIZAJE = 0.03      # m libres que pide detrás de la última caja del retorno para desviar otra
TOLERANCIA_V = 1e-9          # m/s


@dataclass
class CajaRetorno:
    formato: str
    largo: float                 # m, a lo largo de la cinta
    ancho: float                 # m
    caja_id: int                 # caja real (solo para medir)
    s: float                     # m, avance del centro en el retorno
    aceptada: bool = True        # lo que decidió la balanza


class Retorno:
    def __init__(self, tramo, s_trasero: float, v_marcha: float, rampa: float,
                 ciclo_desvio: float, ciclo_reingreso: float, s_desvio: float, largo_max: float,
                 zona: int, acum: Acumulacion):
        """`tramo`: la cinta de retorno (desde, direccion, largo, avance)."""
        self.tramo = tramo
        largo = tramo.largo
        self.largo, self.v_marcha, self.rampa = largo, v_marcha, rampa
        self.s_trasero = s_trasero                   # adonde llega el borde de atrás de la primera
        self.frenado = v_marcha * v_marcha / (2 * rampa)
        self.ciclo_desvio, self.ciclo_reingreso = ciclo_desvio, ciclo_reingreso
        self.s_desvio = s_desvio                     # avance donde cae la caja desviada
        self.largo_max = largo_max
        self.zona = zona
        self.acum = acum
        self.cajas: list[CajaRetorno] = []           # la primera es la más adelantada
        self.vel = 0.0
        self.marcha = False
        self.pedido: CajaRetorno | None = None       # desvío pedido, esperando que el retorno frene
        self.devolver = False                        # el planificador pide un reingreso
        self.t_desvio = -math.inf                    # último disparo de cada empujador
        self.t_reingreso = -math.inf
        self.zonas_frenadas = False                  # el PLC frenó las zonas del reingreso
        self.disparado = False                       # y ya salió el empujador
        # lo que graba el guion: órdenes al motor (t, 1 arranca / 0 para) y disparos
        self.movimientos: list[tuple[float, int]] = []
        self.disparos: list[tuple[float, str]] = []
        self.contadores = {"desvios": 0, "reingresos": 0, "max_en_retorno": 0}

    def s_de(self, p) -> float:
        """Avance en el retorno de un punto del plano (la caja cae al costado, sin correrse)."""
        return self.tramo.avance(p)

    # --- pedidos -----------------------------------------------------------------------------

    def puede_desviar(self, t: float) -> bool:
        if self.pedido is not None or t < self.t_desvio + self.ciclo_desvio:
            return False
        return self.hay_lugar()

    def hay_lugar(self) -> bool:
        """Donde cae una caja desviada no hay ninguna."""
        lejos = self.s_desvio + self.largo_max / 2 + HUECO_ATERRIZAJE
        return all(c.s - c.largo / 2 >= lejos for c in self.cajas)

    def lleno(self) -> bool:
        """No hay lugar para otra y la primera ya no puede avanzar más."""
        return not self.hay_lugar() and self._llego()

    def _llego(self) -> bool:
        primera = self.cajas[0] if self.cajas else None
        return primera is not None and primera.s - primera.largo / 2 + self.frenado >= self.s_trasero - 1e-6

    def mirar(self, urgentes: set[str], quiere_desviar: bool) -> None:
        """Lo que ve el planificador: `urgentes`, los formatos que faltan y no hay en la línea ni en
        el pulmón; `quiere_desviar`, si el delta está parado esperando que se corra la cola."""
        self.devolver = any(c.aceptada and c.formato in urgentes for c in self.cajas) or (quiere_desviar and self.lleno())

    def pedir_desvio(self, caja: CajaRetorno) -> None:
        """El planificador manda al retorno la caja quieta de la última zona de C1."""
        self.pedido = caja

    # --- scan --------------------------------------------------------------------------------

    def scan(self, t: float) -> tuple[str, CajaRetorno] | None:
        """Devuelve ("desvio", caja) o ("reingreso", caja) si sale un empujador en este scan."""
        acum = self.acum
        disparo = None
        quieto = abs(self.vel) <= TOLERANCIA_V
        if self.pedido is not None and quieto and t >= self.t_desvio + self.ciclo_desvio:
            caja, self.pedido = self.pedido, None
            self.t_desvio = t
            acum.desviar(t, t + self.ciclo_desvio)
            self.cajas.append(caja)
            self.cajas.sort(key=lambda c: -c.s)
            self.contadores["desvios"] += 1
            self.contadores["max_en_retorno"] = max(self.contadores["max_en_retorno"], len(self.cajas))
            self.disparos.append((t, "desvio"))
            disparo = ("desvio", caja)

        if self.disparado and t >= self.t_reingreso + self.ciclo_reingreso:
            # la paleta volvió: las zonas siguen con su lógica
            acum.forzar(range(self.zona + 2), False)
            self.zonas_frenadas = self.disparado = False
        primera = self.cajas[0] if self.cajas else None
        # con las zonas ya frenadas el reingreso se completa aunque el planificador deje de pedirlo:
        # a medias quedarían frenadas y la compuerta cerrada
        esperando = ((self.devolver or self.zonas_frenadas) and primera is not None and quieto and not self.disparado
                     and primera.s - primera.largo / 2 >= self.s_trasero - self.frenado - 1e-6)
        if esperando:
            if not self.zonas_frenadas and acum.libre_para_reingreso(self.zona):
                acum.forzar(range(self.zona + 2), True)
                self.zonas_frenadas = True
            elif self.zonas_frenadas and acum.quietas(range(self.zona + 2)):
                self.cajas.pop(0)
                self.t_reingreso = t
                self.disparado = True
                acum.reingresar(self.zona)
                self.contadores["reingresos"] += 1
                self.disparos.append((t, "reingreso"))
                disparo = ("reingreso", primera)
        # la compuerta espera mientras haya una caja esperando o un reingreso en curso
        acum.reingreso_pendiente = esperando or self.zonas_frenadas

        # motor
        trabajando = (self.pedido is not None or t < self.t_desvio + self.ciclo_desvio
                      or self.zonas_frenadas)
        anda = not trabajando and not self._llego() and bool(self.cajas) and (self.devolver or not self.hay_lugar())
        if anda != self.marcha:
            self.marcha = anda
            self.movimientos.append((t, int(anda)))
        return disparo

    def avanzar(self, dt: float) -> float:
        """Mueve el motor un paso con su rampa; las cajas avanzan con el encoder. Devuelve la
        velocidad media del paso."""
        v0 = self.vel
        meta = self.v_marcha if self.marcha else 0.0
        dv = self.rampa * dt
        v1 = min(v0 + dv, meta) if v0 < meta else max(v0 - dv, meta)
        self.vel = v1
        media = 0.5 * (v0 + v1)
        for c in self.cajas:
            c.s += media * dt
        return media
