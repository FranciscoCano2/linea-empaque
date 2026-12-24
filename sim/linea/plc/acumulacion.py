"""Acumulación sin presión en C1.

C1 está partida en zonas iguales, cada una con su motor y un sensor de haz cerca de su final
(ver `Acumuladora` en la disposición). El PLC lleva la cuenta de cajas de cada zona:
  - una caja entra a la zona 0 cuando su borde trasero libera s3, al final de la salida;
  - pasa de la zona k a la k+1 cuando su borde trasero libera el sensor de la zona k;
  - sale de la zona donde está cuando el delta la toma: el planificador avisa (`retirar`).
    Al subir, la caja libera el sensor que tapaba; ese flanco no es un pase y se ignora.

Regla de cada motor: la zona k anda si su sensor está libre o si la zona k+1 está vacía. La
última anda solo con su sensor libre. Una caja que llega al final de su zona con la de adelante
ocupada se detiene ahí, a unos 17 mm del final (el sensor está 30 mm antes y el motor frena en
la rampa), así que las cajas quietas quedan separadas por lo menos ~25 mm y el delta puede
tomar cualquiera sin arrastrar a la vecina. La zona que queda vacía por una toma recién cuenta
como vacía `DESPEJE` segundos después, cuando la caja ya subió por encima de las que llegan.

Los motores arrancan y frenan con rampa. La caja sigue a la cinta mientras la rampa no pase de
mu·g.

Con la cinta de retorno (`retorno.py`), el PLC de las zonas además:
  - descuenta la caja desviada de la última zona cuando la paleta del desvío ya volvió (antes,
    la zona de atrás no le manda otra caja: la paleta, al volver, la golpearía). El flanco del
    sensor que tapaba se ignora;
  - frena a pedido las zonas del reingreso (`forzar`) y cuenta la caja que vuelve en su zona.

La compuerta pide permiso antes de abrir. Hay lugar si:
  - entre las cajas que hay en C1, las que ya liberó y todavía no entraron y la que va a liberar,
    quedan por lo menos `reserva` zonas vacías: `RESERVA`, o con el retorno, las que el reingreso
    necesita vacías más una. Con menos, las cajas quietas tapan el lugar del reingreso, el
    retorno no se vacía, no se puede desviar y la línea se traba. La zona de más deja entrar
    dos cajas seguidas del retorno. Las cajas se juntan adelante, así que las zonas
    vacías quedan atrás, en la entrada;
  - ninguna de las `ENTRADA` primeras zonas tiene una caja parada: la que llega no la alcanza;
  - no hay una caja del retorno esperando para volver: el reingreso tiene prioridad.

`prever` corre la misma lógica hacia adelante, en una dimensión, con las posiciones del
rastreo: el planificador la usa para saber hasta cuándo una caja sigue a velocidad constante
(o quieta). Lo que pasa atrás de una caja no cambia su movimiento, así que la previsión no
necesita las cajas que todavía no llegaron a C1.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass, field

DESPEJE = 0.15           # s desde el aviso de toma hasta que la zona cuenta como vacía
VENTANA_FLANCO = 0.2     # s en que se espera el flanco de un sensor que tapaba la caja tomada
MARGEN_SENSOR = 0.003    # m: dentro de esto de un sensor, manda lo que lee el sensor
ADELANTO_TOMA = 0.06     # s que una caja tomada en marcha puede seguir avanzando antes de subir
RESERVA = 3              # zonas que quedan vacías con todas las cajas liberadas adentro
ENTRADA = 2              # primeras zonas que no pueden tener una caja parada para liberar otra
PASO_PREVISION = 0.005   # s
TOLERANCIA_V = 1e-6      # m/s


@dataclass
class _Estado:
    """Lo que cambia scan a scan: se copia entero para prever."""

    cuenta: list[int]
    sensor: list[bool]
    vel: list[float]
    marcha: list[bool]
    ignorar: list[float]                  # hasta cuándo se ignora el próximo flanco de bajada
    forzada: list[bool]                   # frenada a pedido (reingreso desde el retorno)
    bajas: list[tuple[float, int]] = field(default_factory=list)   # (cuándo, zona) por tomas y desvíos

    def copia(self) -> _Estado:
        return _Estado(list(self.cuenta), list(self.sensor), list(self.vel), list(self.marcha),
                       list(self.ignorar), list(self.forzada), list(self.bajas))


class Acumulacion:
    def __init__(self, largo_zona: float, pos_sensores: tuple[float, ...], v_marcha: float, rampa: float,
                 zona_reingreso: int | None = None, t_transito: float = math.inf):
        """`t_transito`: lo que puede tardar como mucho una caja desde la compuerta hasta C1."""
        n = len(pos_sensores)
        # el reingreso pide vacías las zonas 0 a zona_reingreso + 1 (`libre_para_reingreso`)
        self.reserva = RESERVA if zona_reingreso is None else max(RESERVA, zona_reingreso + 3)
        self.largo_zona = largo_zona
        self.pos = tuple(pos_sensores)          # avance de cada sensor en la recta de C1
        self.v_marcha, self.rampa = v_marcha, rampa
        self.e = _Estado([0] * n, [False] * n, [v_marcha] * n, [True] * n, [-math.inf] * n, [False] * n)
        self.entrada_previa = False
        self._cambio = True                     # cambió algo que mira la lógica desde el último scan
        self.reingreso_pendiente = False        # lo pone el PLC del retorno
        self.en_camino = 0                      # liberadas por la compuerta que no entraron a C1
        self.t_transito = t_transito
        self._paso_algo = True                  # desde el último scan se liberó o se empujó una caja
        self._t_paso = 0.0                      # último movimiento de la cuenta de cajas en camino
        # (t, zona, 1 si arranca o 0 si para) de cada orden a un motor: lo que graba el guion
        self.movimientos: list[tuple[float, int, int]] = []
        self.contadores = {"entradas": 0, "pases": 0, "tomas": 0, "flancos_ignorados": 0, "flancos_en_reingreso": 0,
                           "cuenta_negativa": 0, "salida_por_el_final": 0, "entrada_con_zona_ocupada": 0,
                           "desvios": 0, "reingresos": 0, "en_camino_corregido": 0}

    @property
    def n(self) -> int:
        return len(self.pos)

    # --- E/S del PLC ---------------------------------------------------------------------------

    def liberada(self) -> None:
        """La compuerta liberó una caja (su frente cortó s0)."""
        self.en_camino += 1
        self._paso_algo = True

    def empujada(self) -> None:
        """El empujador sacó una rechazada: ya no llega a C1."""
        self.en_camino -= 1
        self._paso_algo = True

    def permiso(self) -> bool:
        e = self.e
        if self.reingreso_pendiente:
            return False
        if sum(e.cuenta) + self.en_camino + 1 + self.reserva > self.n:
            return False
        return not any(e.cuenta[k] > 0 and not e.marcha[k] for k in range(ENTRADA))

    def scan(self, t: float, entrada: bool, sensores: list[bool]) -> None:
        if self._paso_algo or entrada:
            self._paso_algo, self._t_paso = False, t
        elif self.en_camino != 0 and t - self._t_paso > self.t_transito:
            # nada entró ni salió en más de lo que tarda el recorrido: un sensor contó de más o de menos
            self.en_camino = 0
            self.contadores["en_camino_corregido"] += 1
        if self.entrada_previa and not entrada:
            self.en_camino -= 1
            self.contadores["entradas"] += 1
            if self.e.cuenta[0] > 0:
                self.contadores["entrada_con_zona_ocupada"] += 1
            self.e.cuenta[0] += 1
            self._cambio = True
        self.entrada_previa = entrada
        # con los mismos sensores y las mismas cuentas, los motores siguen como estaban
        if self._cambio or sensores != self.e.sensor or any(tb <= t + 1e-12 for tb, _ in self.e.bajas):
            self._logica(t, self.e, sensores, self.contadores, self.movimientos)
            self._cambio = False

    def avanzar(self, dt: float) -> list[float]:
        """Mueve los motores un paso con su rampa. Devuelve la velocidad media de cada zona en
        el paso (la que arrastra las cajas y suma el encoder)."""
        return self._avanzar(self.e, dt)

    def retirar(self, t: float, atras: float, adelante: float, en_marcha: bool) -> int:
        """El delta toma la caja que ocupa [atras, adelante] en la recta de C1 (según el
        rastreo). Devuelve la zona de la que sale."""
        e = self.e
        zona = 0
        for j, p in enumerate(self.pos):
            if abs(atras - p) <= MARGEN_SENSOR:
                # el borde trasero está sobre el sensor: si el sensor está libre, ya pasó
                if not e.sensor[j]:
                    zona = j + 1
            elif p < atras:
                zona = j + 1
        zona = min(zona, self.n - 1)
        hasta = adelante + MARGEN_SENSOR + (self.v_marcha * ADELANTO_TOMA if en_marcha else 0.0)
        # sensores que la caja tapa, o puede llegar a tapar antes de subir: al subir los libera
        for j, p in enumerate(self.pos):
            if abs(p - atras) <= MARGEN_SENSOR:
                tapa = e.sensor[j]
            elif atras < p < adelante:
                tapa = True
            elif adelante <= p <= hasta:
                tapa = e.sensor[j] or en_marcha
            else:
                tapa = False
            if tapa:
                e.ignorar[j] = t + VENTANA_FLANCO
        e.bajas.append((t + DESPEJE, zona))
        self.contadores["tomas"] += 1
        return zona

    def desviar(self, t: float, fin: float) -> None:
        """Sale el empujador del desvío con la caja de la última zona; `fin`: cuando vuelve."""
        k = self.n - 1
        self.e.ignorar[k] = fin + VENTANA_FLANCO
        self.e.bajas.append((fin, k))
        self.contadores["desvios"] += 1

    def forzar(self, zonas, frenar: bool) -> None:
        for k in zonas:
            self.e.forzada[k] = frenar
        self._cambio = True

    def libre_para_reingreso(self, zona: int) -> bool:
        """Las zonas hasta la siguiente a la de reingreso, vacías y con el sensor libre, y nada
        entrando a C1 ni en camino desde la compuerta (llegaría a una zona frenada)."""
        e = self.e
        return not self.entrada_previa and self.en_camino == 0 and all(e.cuenta[k] == 0 and not e.sensor[k] for k in range(zona + 2))

    def quietas(self, zonas) -> bool:
        return all(abs(self.e.vel[k]) <= TOLERANCIA_V for k in zonas)

    def reingresar(self, zona: int) -> None:
        """Sale el empujador del reingreso: la caja cae en `zona`, tapando su sensor."""
        self.e.cuenta[zona] += 1
        self._cambio = True
        self.contadores["reingresos"] += 1

    # --- lógica, compartida con la previsión ---------------------------------------------------

    def _logica(self, t: float, e: _Estado, sensores: list[bool], cont: dict | None,
                movimientos: list | None) -> None:
        n = self.n
        quedan = []
        for tb, k in e.bajas:
            if tb <= t + 1e-12:
                if e.cuenta[k] > 0:
                    e.cuenta[k] -= 1
                elif cont is not None:
                    cont["cuenta_negativa"] += 1
            else:
                quedan.append((tb, k))
        e.bajas = quedan
        for k in range(n):
            if e.sensor[k] and not sensores[k]:
                if e.forzada[k]:
                    # zona frenada por el reingreso: no puede entregar una caja. El haz se libera un
                    # instante mientras la que reingresa se acomoda de costado
                    if cont is not None:
                        cont["flancos_en_reingreso"] += 1
                elif e.ignorar[k] >= t:
                    e.ignorar[k] = -math.inf
                    if cont is not None:
                        cont["flancos_ignorados"] += 1
                else:
                    if e.cuenta[k] > 0:
                        e.cuenta[k] -= 1
                    elif cont is not None:
                        cont["cuenta_negativa"] += 1
                    if k + 1 < n:
                        e.cuenta[k + 1] += 1
                        if cont is not None:
                            cont["pases"] += 1
                    elif cont is not None:
                        cont["salida_por_el_final"] += 1
            elif e.ignorar[k] < t:
                e.ignorar[k] = -math.inf
            e.sensor[k] = sensores[k]
        for k in range(n):
            anda = (not e.sensor[k] or (k + 1 < n and e.cuenta[k + 1] == 0)) and not e.forzada[k]
            if anda != e.marcha[k]:
                e.marcha[k] = anda
                if movimientos is not None:
                    movimientos.append((t, k, int(anda)))

    def _avanzar(self, e: _Estado, dt: float) -> list[float]:
        dv = self.rampa * dt
        medias = []
        for k in range(self.n):
            v0 = e.vel[k]
            meta = self.v_marcha if e.marcha[k] else 0.0
            v1 = min(v0 + dv, meta) if v0 < meta else max(v0 - dv, meta)
            e.vel[k] = v1
            medias.append(0.5 * (v0 + v1))
        return medias

    # --- previsión -----------------------------------------------------------------------------

    def prever(self, t: float, cajas: list[tuple[object, float, float]], horizonte: float) -> dict:
        """Para cada caja (clave, atrás, adelante) en la recta de C1: (modo, hasta cuándo).
        modo: "marcha" (a la velocidad de C1), "quieta" o "rampa" (cambiando de velocidad);
        hasta cuándo sigue en ese modo, en tiempo absoluto (inf si no cambia en el horizonte).
        Supone que nadie saca cajas de C1 en el horizonte (salvo las tomas ya avisadas)."""
        e = self.e.copia()
        L, n, pos, vm = self.largo_zona, self.n, self.pos, self.v_marcha
        cajas = [[c, a, b] for c, a, b in cajas if a >= -1e-9 or (a + b) / 2 >= 0.0]
        vel, piso = e.vel, math.floor

        def modo(a: float, b: float) -> str:
            k0 = min(max(piso(a / L), 0), n - 1)
            k1 = min(max(piso((b - 1e-9) / L), 0), n - 1)
            vs = vel[k0:k1 + 1]
            if all([abs(v - vm) <= TOLERANCIA_V for v in vs]):
                return "marcha"
            if all([abs(v) <= TOLERANCIA_V for v in vs]):
                return "quieta"
            return "rampa"

        out = {}
        for c, a, b in cajas:
            m = modo(a, b)
            out[c] = (m, t if m == "rampa" else math.inf)
        abiertas = [x for x in cajas if out[x[0]][0] != "rampa"]
        tau, dt = t, PASO_PREVISION
        primero, estable, medias = True, False, []
        while abiertas and tau < t + horizonte:
            if not estable:
                antes = list(vel)
                medias = self._avanzar(e, dt)
                estable = vel == antes          # sin rampas: así siguen hasta que cambie un motor
            for x in cajas:
                k = piso((x[1] + x[2]) / 2 / L)
                mv = medias[0 if k < 0 else k if k < n else n - 1]
                if mv:
                    x[1] += mv * dt
                    x[2] += mv * dt
            tau += dt
            sensores = [False] * n
            for _, a, b in cajas:
                j = bisect_left(pos, a)
                while j < n and pos[j] <= b:
                    sensores[j] = True
                    j += 1
            if primero or sensores != e.sensor or (e.bajas and any(tb <= tau + 1e-12 for tb, _ in e.bajas)):
                self._logica(tau, e, sensores, None, None)
                primero = estable = False
            # el cambio se ve en el paso en que la velocidad de alguna zona bajo la caja deja
            # de ser la de su modo: la rampa empezó en el paso anterior
            sigue = []
            for x in abiertas:
                if modo(x[1], x[2]) != out[x[0]][0]:
                    out[x[0]] = (out[x[0]][0], tau - dt)
                else:
                    sigue.append(x)
            abiertas = sigue
        return out
