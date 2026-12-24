"""Lógica de la compuerta, 30 mm después del final de c1_entrada.

La compuerta deja pasar las cajas con un período mínimo entre una y la siguiente, medido
frente a frente en el sensor s0 (después de la paleta). Así limita el caudal a lo que puede
tomar el robot de más adelante.

- Una caja queda **liberada** cuando su frente corta s0.
- **Abierta y quieta:** cierra si todavía no pasó el período desde la última liberación y no
  hay ninguna caja debajo de la paleta ni a punto de llegar. Eso se sabe con los dos haces:
  sa (20 mm antes de la cara) y s0 (5 mm después de la paleta) libres. Una caja de 60 mm o
  más que estuviera debajo de la paleta cortaría alguno de los dos.
- **Cierre en el hueco:** si la cola quedó pegada contra la paleta (después de retener un
  rato), sa nunca se libera. Pero la espaciadora corre más rápido que c1_entrada y abre un
  hueco entre la caja liberada y la de atrás. La cara está 30 mm (media F1) después del final
  de c1_entrada para que la liberada salga enseguida a la velocidad de la espaciadora mientras
  la de atrás sigue a la de la entrada: cuando la liberada deja libre s0, la de atrás está por
  lo menos ~17 mm antes de la cara (medido) y en `t_mov` avanza 10 mm. Con la cara justo al
  final de c1_entrada quedaba a ~1 mm y la paleta le bajaba encima. Por eso, durante `VENTANA_HUECO` desde que s0 se libera, la compuerta
  cierra aunque sa esté tapado.
- **Cerrada y quieta:** abre `adelanto` segundos antes de que se cumpla el período. Es lo
  que tarda una caja retenida contra la cara en cortar s0 desde que la compuerta empieza a
  abrir (media subida de la paleta y el tramo hasta s0 a la velocidad de la cinta), así la
  caja retenida corta s0 justo al cumplirse el período y el ritmo de la compuerta es el
  período, no el período más ese tiempo.
- Cada movimiento dura `t_mov`; mientras se mueve no se decide nada.
- Si una caja corta s0 antes de `periodo − TOLERANCIA` desde la anterior, es una
  **liberación doble**: la compuerta no pudo bajar entre dos cajas que venían muy juntas.
  Se cuenta y el criterio pide cero.

- **Permiso de C1:** con C1 acumulando, la compuerta abre solo si C1 tiene lugar para una
  caja más (ver `acumulacion.py`); si lo pierde estando abierta y sin caja debajo, cierra.

Con período 0 y sin pedir permiso la compuerta queda abierta todo el tiempo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


TOLERANCIA = 0.05               # s: una caja que pasa sin retener corta s0 hasta esto antes
VENTANA_HUECO = 0.02            # s desde que s0 se libera en que se puede cerrar con sa tapado


@dataclass
class Compuerta:
    periodo: float                 # s, mínimo entre liberaciones
    t_mov: float                   # s que tarda en abrir o en cerrar
    adelanto: float = 0.0          # s antes del período en que empieza a abrir
    abierta: bool = True           # estado final del último movimiento
    desde: float = -math.inf       # cuándo empezó el último movimiento
    ultima: float = -math.inf      # última liberación (frente en s0)
    s0_previo: bool = False
    s0_libre_desde: float = -math.inf   # cuándo se liberó s0 por última vez
    # (t, 1 si abre o 0 si cierra) de cada movimiento: lo que graba el guion
    movimientos: list[tuple[float, int]] = field(default_factory=list)
    liberaciones: int = 0
    dobles: int = 0
    cierres: int = 0

    def scan(self, t: float, sa: bool, s0: bool, permiso: bool = True) -> bool:
        """Devuelve si en este scan se liberó una caja."""
        liberada = False
        if s0 and not self.s0_previo:
            if t - self.ultima < self.periodo - TOLERANCIA:
                self.dobles += 1
            self.ultima = t
            self.liberaciones += 1
            liberada = True
        if self.s0_previo and not s0:
            self.s0_libre_desde = t
        self.s0_previo = s0
        if t - self.desde < self.t_mov:
            return liberada                 # todavía se está moviendo
        cumplido = t - self.ultima >= self.periodo - self.adelanto and permiso
        hueco = t - self.s0_libre_desde <= VENTANA_HUECO
        if self.abierta and not cumplido and not s0 and (not sa or hueco):
            self._mover(t, False)
            self.cierres += 1
        elif not self.abierta and cumplido:
            self._mover(t, True)
        return liberada

    def _mover(self, t: float, abrir: bool) -> None:
        self.abierta, self.desde = abrir, t
        self.movimientos.append((t, int(abrir)))

    def carrera(self, t: float, carrera: float) -> tuple[float, float]:
        """(posición, velocidad) de la paleta: 0 cerrada, `carrera` abierta, smoothstep entre medio."""
        return perfil_tramos(t, self.movimientos, carrera, self.t_mov, inicial=1)


def perfil_tramos(t: float, movimientos: list[tuple[float, int]], carrera: float, t_mov: float,
                  inicial: int) -> tuple[float, float]:
    """Mecanismo de dos posiciones: cada movimiento (t, destino) va del estado anterior al
    destino con smoothstep en `t_mov`. El reproductor usa el mismo perfil."""
    k = len(movimientos) - 1
    while k >= 0 and movimientos[k][0] > t:
        k -= 1
    if k < 0:
        return carrera * inicial, 0.0
    t0, destino = movimientos[k]
    origen = movimientos[k - 1][1] if k > 0 else inicial
    s = (t - t0) / t_mov
    if s >= 1.0 or destino == origen:
        return carrera * destino, 0.0
    signo = 1.0 if destino > origen else -1.0
    a, b = carrera * origen, carrera * destino
    return a + (b - a) * s * s * (3 - 2 * s), signo * carrera * 6 * s * (1 - s) / t_mov
