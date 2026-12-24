"""PLC del final de la línea: SCARA que encajona, cerradora, C3 y paletizador.

Cada robot es una secuencia escrita como corrutina: cada `yield` es un paso del PLC, y entre
un movimiento y el siguiente se consultan las señales. Los movimientos son de quieto a quieto
(`Recorrido`), en coordenadas cilíndricas alrededor de la base de cada robot.

- **SCARA:** espera un kit en la última bandeja de C2, baja con una ventosa por caja del kit,
  lo sube entero, lo lleva y lo deja en la caja de envío. Para dejarlo, cada ventosa baja con su
  propio cilindro hasta que su caja apoya (las de abajo tienen alturas distintas) y recién con
  todas apoyadas se corta el vacío. Los kits van de a dos por capa; las capas impares van
  giradas 180°, así la caja más alta queda sobre la más baja y cada par de capas, parejo.
- **C2** no indexa mientras haya un kit sin tomar en la última bandeja o el SCARA esté abajo.
- **C3** indexa cuando la caja de envío está llena, la siguiente ya está armada, la cerradora
  terminó y el último puesto está libre.
- **Paletizador:** toma la caja cerrada del final de C3 y arma columnas sin trabar. Con el
  palet completo pide que avance el transportador: espera si la salida está ocupada o no
  quedan palets vacíos.

Lo que abastece a estas estaciones está en `abastecimiento.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..cinematica.brazos import LimitesBrazo, LimitesEjes, Recorrido
from .abastecimiento import T_VACIO, Secuencia
from .emergencia import RAMPA

SUELTA_SOBRE = 0.001     # m entre la caja y donde apoya, al soltarla
# (r, φ, z, giro): m/s y rad/s; m/s² y rad/s²
LIMITES_SCARA = LimitesBrazo((1.5, 6.0, 0.8, 8.0), (12.0, 30.0, 10.0, 60.0))
# articulaciones del SCARA: valores propios, por debajo de lo que publican los comerciales de unos 500 mm de
# alcance (±132 a ±140° y 415 °/s en el hombro, ±150° en el codo, 1 m/s en altura, 2400 °/s en el giro)
EJES_SCARA = LimitesEjes(v=(np.radians(400), np.radians(600), 1.0, np.radians(1000)), a=(25.0, 40.0, 10.0, 60.0),
                         recorrido=(np.radians(270), np.radians(290), 0.20, np.radians(720)), centro=(None, 0.0, None, None),
                         rampa=RAMPA)
V_CILINDRO, A_CILINDRO = 0.14, 3.0       # m/s y m/s²: ninguna caja tiene que apoyar a más de 0,15 m/s
CARRERA = 0.025                          # m, de cada cilindro
T_APOYO = 0.05                           # s que se espera la señal de apoyo con el cilindro en la punta
LIMITES_PALETIZADOR = LimitesBrazo((1.2, 1.6, 0.8, 2.5), (3.0, 4.0, 4.0, 8.0))
# Torreta, brazo, antebrazo y muñeca. Valores propios: las velocidades, por debajo de las publicadas en tres
# hojas de datos de paletizadores (`docs/fase-5.md`); las aceleraciones no se publican, son una estimación.
# El brazo va de 5 a 130° y el antebrazo, de −120 a 20°, medidos desde la horizontal
EJES_PALETIZADOR = LimitesEjes(v=(np.radians(120), np.radians(85), np.radians(110), np.radians(250)), a=(8.0, 8.0, 8.0, 15.0),
                               recorrido=(np.radians(330), np.radians(125), np.radians(140), np.radians(600)),
                               centro=(None, np.radians(67.5), np.radians(-50), None), rampa=RAMPA)


class Cilindro:
    """Cilindro neumático de una ventosa: 0 adentro, `CARRERA` afuera. Arranca con rampa y se frena
    en seco, al apoyar la caja o al llegar a la punta. `movimientos`: [t, desde, hasta]; con eso solo
    se sabe la posición en cualquier instante (el reproductor hace la misma cuenta)."""

    def __init__(self):
        self.movimientos: list[list[float]] = []

    def estado(self, t: float) -> tuple[float, float]:
        """(posición, velocidad)."""
        if not self.movimientos:
            return 0.0, 0.0
        t0, a, b = self.movimientos[-1]
        tau, tr = max(t - t0, 0.0), V_CILINDRO / A_CILINDRO
        s = A_CILINDRO * tau * tau / 2 if tau < tr else V_CILINDRO * (tau - tr / 2)
        if s >= abs(b - a):
            return b, 0.0
        sentido = 1.0 if b > a else -1.0
        return a + sentido * s, sentido * min(A_CILINDRO * tau, V_CILINDRO)

    def quieto(self, t: float) -> bool:
        return not self.movimientos or self.estado(t)[0] == self.movimientos[-1][2]

    def ir(self, t: float, hasta: float) -> None:
        if (desde := self.estado(t)[0]) != hasta:
            self.movimientos.append([t, desde, hasta])

    def frenar(self, t: float) -> None:
        if not self.quieto(t):
            self.movimientos[-1][2] = self.estado(t)[0]


class _Robot(Secuencia):
    def __init__(self, brazo, limites: LimitesBrazo, reposo, ejes: LimitesEjes | None = None):
        super().__init__()
        self.rec = Recorrido(brazo, limites, reposo, ejes)
        self.vacio = False

    def _mover(self, r=None, phi=None, z=None, giro=None):
        destino = [a if b is None else b for a, b in zip(self.rec.b, (r, phi, z, giro))]
        self.rec.ir(self.t, destino)
        while not self.rec.quieto(self.t):
            yield


@dataclass
class Lugar:
    """Punto de trabajo en coordenadas cilíndricas de un robot."""
    r: float
    phi: float
    z: float
    giro: float


@dataclass
class SenalesScara:
    kit: bool = False            # hay un kit en la última bandeja y C2 está quieta
    caja: bool = False           # hay una caja abierta en su puesto y C3 está quieta
    tomadas: int = 0             # ventosas con vacío
    apoyadas: list[bool] = field(default_factory=list)      # por ventosa: su caja apoyó


class Encajonador(_Robot):
    """`lugares`: dónde queda el TCP al soltar cada kit de una caja, en orden."""

    def __init__(self, brazo, toma: Lugar, lugares: list[Lugar], z_alto: float, ventosas: int):
        super().__init__(brazo, LIMITES_SCARA, (toma.r, toma.phi, z_alto, toma.giro), EJES_SCARA)
        self.toma, self.lugares, self.z_alto, self.ventosas = toma, lugares, z_alto, ventosas
        self.e = SenalesScara(apoyadas=[False] * ventosas)
        self.cilindros = [Cilindro() for _ in range(ventosas)]
        self.bajar = False               # orden: cilindros afuera
        self.en_caja = 0                 # kits en la caja actual
        self.llena = False               # caja completa y el SCARA afuera: C3 puede indexar
        self.sobre_c2 = False
        self.kits = 0
        self.tomas_fallidas = 0
        self.sin_apoyo = 0
        self.dejadas: list[tuple[float, int]] = []

    def ciclo(self):
        while True:
            self._pasar("espera")
            while not self.e.kit:
                yield
            self._pasar("tomando")
            self.sobre_c2 = True
            yield from self._mover(z=self.toma.z)
            self.vacio = True
            yield from self._esperar(T_VACIO)
            while self.e.tomadas < self.ventosas:
                self.tomas_fallidas += 1
                yield from self._fallar("una ventosa no tomó su caja")
            yield from self._mover(z=self.z_alto)
            self.sobre_c2 = False
            if self.llena or not self.e.caja:
                self._pasar("espera_caja")
                while self.llena or not self.e.caja:
                    yield
            self._pasar("encajonando")
            p = self.lugares[self.en_caja]
            yield from self._mover(p.r, p.phi, None, p.giro)
            yield from self._mover(z=p.z)
            yield from self._apoyar()
            self.vacio = False
            yield from self._esperar(T_VACIO)
            self.bajar = False
            for c in self.cilindros:                         # suben mientras el SCARA se va
                c.ir(self.t, 0.0)
            yield from self._mover(z=self.z_alto)
            self.en_caja += 1
            self.kits += 1
            self.dejadas.append((self.t, self.en_caja))
            if self.en_caja == len(self.lugares):
                self.llena, self.en_caja = True, 0
            self._pasar("volviendo")
            yield from self._mover(self.toma.r, self.toma.phi, None, self.toma.giro)

    def _apoyar(self):
        """Los cilindros bajan y cada uno frena cuando su caja apoya; si pierde el apoyo, sigue
        bajando. No suelta nada hasta que las tres señales están juntas. Si una ventosa se queda en
        la punta sin apoyar, falla; al rearmarla, sube los cilindros y prueba de nuevo."""
        self._pasar("apoyando")
        while True:
            self.bajar = True
            en_punta = None                                  # desde cuándo no queda ninguno por bajar
            while en_punta is None or self.t - en_punta < T_APOYO:
                for c, apoyo in zip(self.cilindros, self.e.apoyadas):
                    if apoyo:
                        c.frenar(self.t)
                    elif c.quieto(self.t):
                        c.ir(self.t, CARRERA)
                yield
                if all(self.e.apoyadas):
                    for c in self.cilindros:
                        c.frenar(self.t)
                    return
                bajando = any(not a and not c.quieto(self.t) for c, a in zip(self.cilindros, self.e.apoyadas))
                en_punta = None if bajando else self.t if en_punta is None else en_punta
            self.sin_apoyo += 1
            yield from self._fallar("una ventosa llegó al final de su carrera sin apoyar la caja")
            yield from self._subir_cilindros()

    def _subir_cilindros(self):
        self.bajar = False
        for c in self.cilindros:
            c.ir(self.t, 0.0)
        while not all(c.quieto(self.t) for c in self.cilindros):
            yield

    def c3_indexo(self) -> None:
        self.llena = False


@dataclass
class SenalesPaletizador:
    caja: bool = False           # hay una caja cerrada en el último puesto y C3 está quieta
    tomada: bool = False
    salida_libre: bool = True    # no hay un palet lleno esperando que lo retiren
    quedan_palets: bool = True   # hay un palet vacío en la pila


class Paletizado(_Robot):
    def __init__(self, brazo, toma: Lugar, lugares: list[Lugar], z_alto: float, t_palet: float):
        super().__init__(brazo, LIMITES_PALETIZADOR, (toma.r, toma.phi, z_alto, toma.giro), EJES_PALETIZADOR)
        self.toma, self.lugares, self.z_alto = toma, lugares, z_alto
        self.t_palet = t_palet
        self.e = SenalesPaletizador()
        self.en_palet = 0
        self.sobre_c3 = False
        self.palets = 0
        self.cajas = 0
        self.tomas_fallidas = 0
        self.dejadas: list[tuple[float, int]] = []
        self.avanzar = False                                 # orden: el transportador avanza un puesto
        self.llego = False                                   # orden: el palet lleno está en la salida

    def ciclo(self):
        while True:
            self._pasar("espera")
            while not self.e.caja:
                yield
            self._pasar("tomando")
            self.sobre_c3 = True
            yield from self._mover(z=self.toma.z)
            self.vacio = True
            yield from self._esperar(T_VACIO)
            while not self.e.tomada:
                self.tomas_fallidas += 1
                yield from self._fallar("la ventosa no tomó la caja")
            yield from self._mover(z=self.z_alto)
            self.sobre_c3 = False
            self._pasar("paletizando")
            p = self.lugares[self.en_palet]
            yield from self._mover(p.r, p.phi, None, p.giro)
            yield from self._mover(z=p.z)
            self.vacio = False
            yield from self._esperar(T_VACIO)
            yield from self._mover(z=self.z_alto)
            self.en_palet += 1
            self.cajas += 1
            self.dejadas.append((self.t, self.en_palet))
            self._pasar("volviendo")
            yield from self._mover(self.toma.r, self.toma.phi, None, self.toma.giro)
            if self.en_palet == len(self.lugares):
                while not (self.e.salida_libre and self.e.quedan_palets):
                    self._pasar("sin_palets" if self.e.salida_libre else "salida_ocupada")
                    yield
                self._pasar("cambio_palet")
                self.avanzar = True
                yield from self._esperar(self.t_palet)
                self.palets += 1
                self.llego = True
                self.en_palet = 0
                yield


@dataclass
class Final:
    """Registros de desplazamiento de C2 y C3, y los permisos para indexar."""
    puestos_c2: int
    puesto_delta: int
    puestos_c3: int
    puesto_carga: int
    puesto_cierre: int
    t_cierre: float
    c2: list[bool] = field(init=False)                       # kit en cada puesto
    c3: list[str] = field(init=False)                        # "" · abierta · cerrada
    cierre_desde: float | None = None

    def __post_init__(self):
        self.c2 = [False] * self.puestos_c2
        self.c3 = ["abierta" if k == self.puesto_carga else "" for k in range(self.puestos_c3)]

    def kit_completo(self) -> None:
        """El delta terminó el kit y C2 empieza a indexar."""
        self.c2[self.puesto_delta] = True
        if self.c2[-1]:
            raise RuntimeError("C2 indexa con un kit sin tomar en la última bandeja")
        self.c2 = [False] + self.c2[:-1]

    def c3_puede(self, llena: bool) -> bool:
        return ((llena or self.c3[self.puesto_carga] == "") and self.c3[0] == "abierta" and self.c3[-1] == ""
                and self.c3[self.puesto_cierre] != "abierta")

    def c3_indexa(self) -> None:
        self.c3 = [""] + self.c3[:-1]

    def cerrar(self, t: float, c3_quieta: bool) -> bool:
        """True en el paso en que la cerradora termina."""
        if self.c3[self.puesto_cierre] != "abierta" or not c3_quieta:
            return False
        if self.cierre_desde is None:
            self.cierre_desde = t
        if t < self.cierre_desde + self.t_cierre:
            return False
        self.c3[self.puesto_cierre], self.cierre_desde = "cerrada", None
        return True


def lugares_en_grilla(x: tuple[float, float], y: tuple[float, float], largo: float, ancho: float,
                      luz: float) -> list[np.ndarray]:
    """Centros de las cajas de una capa, sin girar, centradas en el palet. Por filas en x, las
    más lejanas en y primero (el paletizador está del lado de y chico)."""
    nx, ny = int((x[1] - x[0] + luz) // (largo + luz)), int((y[1] - y[0] + luz) // (ancho + luz))
    if nx < 1 or ny < 1:
        raise ValueError("la caja de envío no entra en el palet")
    cx, cy = (x[0] + x[1]) / 2, (y[0] + y[1]) / 2
    return [np.array([cx + (i - (nx - 1) / 2) * (largo + luz), cy + (j - (ny - 1) / 2) * (ancho + luz)])
            for j in reversed(range(ny)) for i in range(nx)]
