"""Rastreo de cajas: pose desde la cámara 1 más el seguimiento por encoder, tramo a tramo.

Es lo que usa el delta para saber dónde tomar. No ve el simulador:
  1. la cámara 1 informa, en el flanco de su haz, el formato y la pose de la caja en el plano
     (centro y giro), con ruido;
  1b. la cámara 2, sobre C1, vuelve a medir la pose de la primera pista que todavía no pasó
     por ella. Desde ahí hasta el delta la caja no cambia de cinta, así que el seguimiento
     no arrastra el resbalamiento del paso desde la salida;
  2. desde ahí, en cada scan, la pose estimada avanza lo que marcó el encoder del tramo que
     tiene debajo de su centro (cada tramo de la línea tiene su motor y su encoder);
  3. en la recta final (C1), la caja no pasa del tope ni de la caja estimada de adelante: así
     se estima la cola contra el tope. Con C1 acumulando sin presión (zonas con su motor y su
     encoder) no hay cola apretada: una caja está quieta cuando el encoder de su zona no avanza;
  3b. la cámara 3, cenital sobre la zona del delta, mide cada tanto las cajas que el rastreo
     estima quietas en la cola, una vez que pasó el asiento (los choques contra el tope o
     contra la de adelante las giran hasta 3,4°). Una pista medida quieta ya no avanza con el
     encoder: se queda donde la vio la cámara hasta que se saca una caja de adelante;
  3c. una caja que vuelve por la cinta de retorno entra al rastreo de nuevo al caer en C1
     (`reingreso`), con el formato que el PLC conocía y la pose que deja el empujador; la
     cámara 2 la vuelve a medir;
  3d. si hay volteador, la pista de la caja que acaba de voltear pasa a donde la dejó la L, con su
     largo de canto (`volteada`);
  4. la decisión de la balanza llega en el mismo orden en que pasaron por la cámara. Una
     rechazada se deja de rastrear cuando sale el empujador para ella; si S2 no la confirmó,
     sigue en la línea y se la sigue rastreando (marcada como rechazada).

Lo que no modela, a propósito: el resbalamiento de la caja al pasar de un tramo a otro de
distinta velocidad (15 a 21 mm en el paso de la salida a C1). Por eso está la cámara 2.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

ASIENTO_COLA = 0.2       # s desde que el rastreo la estima quieta hasta que la cámara 3 la mide


@dataclass
class Pista:
    """Una caja rastreada."""

    id: int
    formato: str
    largo: float                    # m, a lo largo de la cinta (nominal del formato)
    p: np.ndarray                   # m, centro estimado en el plano
    giro: float                     # rad, respecto del avance de la línea
    t_captura: float
    volteada: bool = False               # el volteador ya la puso de canto
    aceptada: bool | None = None         # None: la balanza todavía no decidió
    empuje_resuelto: bool = False        # rechazada: ya salió el empujador o se sabe que no sale
    # caja real que vio la cámara: solo para medir el error, el rastreo no la usa
    caja_id: int = -1
    vista_c1: bool = False               # ya pasó por la cámara 2
    # volvió por el retorno: el avance se sabe por encoder, pero el empujador del reingreso la
    # deja de costado donde la frena la fricción, con unos centímetros de incertidumbre
    reingresada: bool = False
    # en la cola: quieta contra el tope o contra la de adelante, según el rastreo
    quieta: bool = False
    t_quieta: float = math.inf
    t_medida: float = -math.inf          # última medición de la cámara 3 estando quieta
    historial: list[tuple[float, float, float, float]] = field(default_factory=list)   # t, x, y, giro


class Rastreo:
    def __init__(self, tramos: list, tope: float | None = None, resolucion: float = 0.0, recta=None,
                 acumula=()):
        """`tramos`: los tramos de la línea en orden, colineales o no (cada uno con `desde`,
        `direccion`, `largo` y `avance`). `recta`: la recta final (C1 entera), donde se cuenta el
        avance de la cola; por defecto, el último tramo. `tope`: avance en la recta de la cara
        del tope, si lo hay. `resolucion`: m por pulso de los encoders (0 = sin cuantizar).
        `acumula`: nombres de los tramos que son zonas de acumulación sin presión."""
        self.tramos = tramos
        self.recta = recta if recta is not None else tramos[-1]
        self.acumula = frozenset(acumula)
        # (x, y del comienzo, dirección, largo, tramo): para buscar rápido el tramo de cada pista
        self._tabla = [(*np.asarray(tr.desde, dtype=float).tolist(), *np.asarray(tr.direccion, dtype=float).tolist(),
                        float(tr.largo), tr) for tr in tramos]
        self.tope = tope
        self.resolucion = resolucion
        self.pistas: list[Pista] = []           # las que se rastrean ahora
        self.todas: list[Pista] = []            # todas las que se capturaron, para medir
        self._encoder: dict[str, float] | None = None
        # anomalías de la cámara 2: con la línea en orden tienen que quedar en 0
        self.sin_pista = 0               # vio una caja y no había pista esperándola cerca
        self.otro_formato = 0            # la pista esperada era de otro formato
        self.cola_sin_caja = 0           # la cámara 3 no vio una caja donde había una pista quieta
        self._n = 0
        self._t = 0.0

    def captura(self, t: float, formato: str, largo: float, p: np.ndarray, giro: float,
                caja_id: int = -1) -> Pista:
        pista = Pista(self._n, formato, largo, np.asarray(p, dtype=float).copy(), giro, t, caja_id=caja_id)
        self._n += 1
        self.pistas.append(pista)
        self.todas.append(pista)
        return pista

    def reingreso(self, t: float, formato: str, largo: float, p: np.ndarray, giro: float,
                  caja_id: int = -1, aceptada: bool = True) -> Pista:
        """Una caja vuelve a C1 desde el retorno: pista nueva, con lo que ya decidió la balanza."""
        pista = self.captura(t, formato, largo, p, giro, caja_id)
        pista.aceptada, pista.empuje_resuelto, pista.reingresada = aceptada, True, True
        pista.volteada = True
        return pista

    def volteada(self, esquina: np.ndarray, largos: dict[str, float]) -> Pista | None:
        """El volteador terminó con la primera que no pasó por él: quedó de canto, con lo que era su
        frente en la esquina de la L. De costado no se corrió."""
        pista = next((pi for pi in self.pistas if not pi.volteada), None)
        if pista is None:
            self.sin_pista += 1
            return None
        pista.volteada, pista.largo = True, largos[pista.formato]
        d = self.recta.direccion
        pista.p = pista.p + d * (float(np.dot(esquina - pista.p, d)) + pista.largo / 2)
        return pista

    def recaptura(self, formato: str, p: np.ndarray, giro: float, distancia_max: float) -> Pista | None:
        """Lectura de la cámara 2: corrige la pose de la pista más cercana a lo medido entre las que
        todavía no pasaron por ella, si está a menos de `distancia_max` (a lo largo de la cinta,
        si volvió por el retorno: de costado no se sabe dónde quedó). Una pista que la cámara no
        reconoció queda sin ver y no tapa a las que vienen atrás: el delta no la toma y, cuando
        llega al final de C1, sale por el retorno."""
        p = np.asarray(p, dtype=float)
        error, pista = min(((abs(self.recta.avance(pi.p) - self.recta.avance(p)) if pi.reingresada
                             else float(np.linalg.norm(pi.p - p)), pi) for pi in self.pistas if not pi.vista_c1),
                           key=lambda x: x[0], default=(math.inf, None))
        if error > distancia_max:
            self.sin_pista += 1
            return None
        if pista.formato != formato:
            self.otro_formato += 1
        pista.p, pista.giro, pista.vista_c1 = p.copy(), giro, True
        return pista

    def _pulsos(self, valor: float) -> float:
        if self.resolucion <= 0:
            return valor
        return math.floor(valor / self.resolucion) * self.resolucion

    def scan(self, encoders: dict[str, float], t: float = 0.0) -> None:
        """`encoders`: avance acumulado de cada tramo (m), como lo lee el PLC."""
        self._t = t
        lectura = {n: self._pulsos(v) for n, v in encoders.items()}
        if self._encoder is None:
            self._encoder = lectura
            return
        delta = {n: lectura[n] - self._encoder[n] for n in lectura}
        self._encoder = lectura
        for pista in self.pistas:
            tr = self._tramo_bajo(pista.p)
            if tr is not None and tr.nombre in self.acumula:
                # zona de acumulación: quieta mientras su motor no avanza
                if delta[tr.nombre] == 0.0:
                    if not pista.quieta:
                        pista.quieta, pista.t_quieta = True, t
                    continue
                if pista.quieta:
                    pista.quieta, pista.t_quieta, pista.t_medida = False, math.inf, -math.inf
            elif pista.quieta and pista.t_medida > pista.t_quieta:
                continue                    # la vio la cámara 3: está donde la vio
            if tr is not None:
                pista.p = pista.p + tr.direccion * delta[tr.nombre]
        if not self.acumula:
            self._cola()

    def _tramo_bajo(self, p: np.ndarray):
        x, y = p.tolist()
        for x0, y0, dx, dy, largo, tr in self._tabla:
            if 0.0 <= (x - x0) * dx + (y - y0) * dy < largo:
                return tr
        return None

    def _cola(self) -> None:
        """En el último tramo, ninguna pasa del tope ni se monta sobre la de adelante."""
        if self.tope is None:
            return
        ult = self.recta
        sobre = sorted((pi for pi in self.pistas if 0.0 <= ult.avance(pi.p) <= self.tope),
                       key=lambda pi: -ult.avance(pi.p))
        limite = self.tope
        for pi in sobre:
            s = ult.avance(pi.p)
            if s > limite - pi.largo / 2:
                pi.p = pi.p + ult.direccion * (limite - pi.largo / 2 - s)
                s = limite - pi.largo / 2
                if not pi.quieta:
                    pi.quieta, pi.t_quieta = True, self._t
            limite = s - pi.largo / 2

    def medir_cola(self, t: float, vistas: list[tuple[str, np.ndarray, float]], distancia_max: float,
                   campo: tuple[float, float, float, float] | None = None) -> None:
        """Imagen de la cámara 3: (formato, centro, giro) de cada caja que ve en su `campo`
        (x0, x1, y0, y1). Corrige las pistas quietas del campo que pasaron el asiento con la
        caja vista más cercana."""
        for pi in self.pistas:
            if not pi.quieta or t - pi.t_quieta < ASIENTO_COLA:
                continue
            if campo is not None and not (campo[0] <= pi.p[0] <= campo[1] and campo[2] <= pi.p[1] <= campo[3]):
                continue
            cerca = [(float(np.linalg.norm(p - pi.p)), p, g) for f, p, g in vistas if f == pi.formato]
            dist, p, g = min(cerca, key=lambda x: x[0], default=(math.inf, None, 0.0))
            if dist > distancia_max:
                self.cola_sin_caja += 1
                continue
            pi.p, pi.giro, pi.t_medida = np.asarray(p, dtype=float).copy(), g, t

    def medida_en_cola(self, pi: Pista) -> bool:
        """Quieta en la cola y medida por la cámara 3 desde que se detuvo."""
        return pi.quieta and pi.t_medida > pi.t_quieta

    def decidir(self, aceptada: bool) -> Pista | None:
        """Decisión de la balanza para la primera pista sin decidir."""
        for pista in self.pistas:
            if pista.aceptada is None:
                pista.aceptada = aceptada
                return pista
        return None

    def empuje(self, salio: bool) -> Pista | None:
        """El PLC resolvió el empuje de la primera rechazada pendiente: si el empujador salió,
        la caja se va a la tolva y deja de rastrearse; si no (S2 no la confirmó), sigue."""
        for pista in self.pistas:
            if pista.aceptada is False and not pista.empuje_resuelto:
                pista.empuje_resuelto = True
                if salio:
                    self.pistas.remove(pista)
                return pista
        return None

    def quitar(self, pista: Pista) -> None:
        """Deja de rastrearla. Si estaba en la cola contra el tope, las de atrás vuelven a
        avanzar hasta la nueva cola."""
        ult = self.recta
        s = ult.avance(pista.p)
        self.pistas.remove(pista)
        if 0.0 <= s <= ult.largo and not self.acumula:
            for pi in self.pistas:
                if 0.0 <= ult.avance(pi.p) < s:
                    pi.quieta, pi.t_quieta, pi.t_medida = False, math.inf, -math.inf

    def primera(self) -> Pista | None:
        """La pista más adelantada en la recta final."""
        ult = self.recta
        en_ult = [pi for pi in self.pistas if ult.avance(pi.p) >= 0.0]
        return max(en_ult, key=lambda pi: ult.avance(pi.p), default=None)

    def registrar(self, t: float) -> None:
        for pi in self.pistas:
            pi.historial.append((t, float(pi.p[0]), float(pi.p[1]), pi.giro))
