"""PLC de lo que abastece al final de la línea: bandejas, cajas de envío y palets.

Como los robots (`encajonado.py`), cada estación es una secuencia escrita como corrutina.

- **Elevadores:** las bandejas dan la vuelta por debajo de C2. Con los dos elevadores arriba,
  C2 indexa: la bandeja vacía pasa al elevador que baja y la que espera en el otro entra a C2.
  Después bajan los dos, la cinta de vuelta indexa (deja una bandeja en un elevador y se lleva
  la del otro) y suben. En los dos, la cinta del elevador arrima la bandeja contra un tope
  hasta que la ve el sensor: ahí se corrige lo que se corrió en la vuelta anterior.
- **Formadora:** la pila de planchas sube hasta las ventosas del carro, que toma la de arriba y
  la lleva al túnel del comienzo de C3; ahí se arma la caja.
- **Palets:** el transportador avanza un puesto cuando el palet está completo, si la salida está
  libre y queda un palet vacío en la pila (lo pide el paletizador).
"""

from __future__ import annotations

T_VACIO = 0.10           # s que se queda quieto para hacer o cortar el vacío
T_ARRIMO_MAX = 1.5       # s: si el sensor del tope no ve la bandeja, algo se trabó


class Secuencia:
    """Una estación del PLC: `ciclo` es la corrutina y `scan` la avanza un paso."""

    def __init__(self):
        self.t = 0.0
        self.estado = ""
        self.estados: list[tuple[float, str]] = []
        self.motivo_falla = ""                           # con la estación en falla, por qué
        self.rearme = False                              # señal: alguien la revisó y puede seguir
        self._ciclo = None

    def _pasar(self, estado: str) -> None:
        if estado != self.estado:
            self.estado = estado
            self.estados.append((self.t, estado))

    def _esperar(self, dt: float):
        fin = self.t + dt
        while self.t < fin:
            yield

    def _fallar(self, motivo: str):
        """Queda detenida donde está hasta que la rearman."""
        antes, self.rearme = self.estado, False
        self._pasar("falla")
        self.motivo_falla = motivo
        while not self.rearme:
            yield
        self.rearme, self.motivo_falla = False, ""
        self._pasar(antes)

    def ciclo(self):
        raise NotImplementedError

    def scan(self, t: float) -> None:
        if self._ciclo is not None and t <= self.t:
            return                                           # línea detenida: la secuencia tampoco avanza, ni corta un vacío
        self.t = t
        if self._ciclo is None:
            self._ciclo = self.ciclo()
        next(self._ciclo)


class Elevadores(Secuencia):
    def __init__(self, perfil_c2, perfil_vuelta, t_mov: float, v_arrimo: float):
        super().__init__()
        self.perfil_c2, self.perfil_vuelta = perfil_c2, perfil_vuelta
        self.t_mov, self.v_arrimo = t_mov, v_arrimo
        self.lista = False                               # C2 puede indexar
        self.tope_baja = self.tope_sube = False          # sensores: hay una bandeja contra el tope
        self.movimientos: list[tuple[float, int]] = []   # de los dos elevadores: t, 1 sube o 0 baja
        self.vueltas = 0
        self._arranco = False
        self._modo = ""

    def c2_arranca(self) -> None:
        if not self.lista:
            raise RuntimeError(f"t = {self.t:.3f} s: C2 indexa con los elevadores ocupados")
        self._arranco, self.lista = True, False

    def velocidades(self, t: float) -> tuple[float, float]:
        """De las cintas del elevador que baja y del que sube, en +x."""
        if self._modo == "c2":
            v = -self.perfil_c2.velocidad(t)
            return v, v
        if self._modo == "vuelta":
            v = self.perfil_vuelta.velocidad(t)
            return v, v
        return (-self.v_arrimo if self._modo == "arrimo_baja" else 0.0,
                self.v_arrimo if self._modo == "arrimo_sube" else 0.0)

    def _arrimar(self, cual: str):
        fin = self.t + T_ARRIMO_MAX
        self._modo = f"arrimo_{cual}"
        while not getattr(self, f"tope_{cual}"):
            if self.t > fin:
                self._modo = ""
                yield from self._fallar(f"la bandeja no llegó al tope del elevador que {cual}")
                self._modo, fin = f"arrimo_{cual}", self.t + T_ARRIMO_MAX
            yield
        self._modo = ""

    def _llevar(self, destino: int):
        self.movimientos.append((self.t, destino))
        yield from self._esperar(self.t_mov)

    def ciclo(self):
        while True:
            self._pasar("arriba")
            self.lista = True
            while not self._arranco:
                yield
            self._arranco = False
            self._pasar("cambiando_en_c2")
            self._modo = "c2"
            while self.perfil_c2.en_movimiento(self.t):
                yield
            yield from self._arrimar("baja")
            self._pasar("bajando")
            yield from self._llevar(0)
            self._pasar("cambiando_en_la_vuelta")
            while not self.perfil_vuelta.arrancar(self.t):
                yield
            self._modo = "vuelta"
            while self.perfil_vuelta.en_movimiento(self.t):
                yield
            yield from self._arrimar("sube")
            self._pasar("subiendo")
            yield from self._llevar(1)
            self.vueltas += 1


class Formadora(Secuencia):
    """`z_pila(n)`: altura del fondo de la pila que deja `n` planchas tocando las ventosas."""

    def __init__(self, planchas: int, z_pila, despegue: float, t_carro: float, t_cargador: float, t_forma: float):
        super().__init__()
        self.planchas, self.z_pila, self.despegue = planchas, z_pila, despegue
        self.t_carro, self.t_cargador, self.t_forma = t_carro, t_cargador, t_forma
        self.puesto_libre = False                        # señal: el puesto de C3 está vacío y quieto
        self.tomada = False                              # señal: las ventosas del carro tienen una plancha
        self.vacio = False
        self.formada = False                             # orden: la caja está armada
        self.tomar = False                               # orden: la plancha de arriba deja la pila
        self.carro: list[tuple[float, int]] = []         # t, 1 al túnel o 0 al cargador
        self.pila: list[tuple[float, float, float]] = [] # movimientos del cargador: t, desde, hasta
        self.z = z_pila(planchas) - despegue
        self.cajas = 0
        self.tomas_fallidas = 0

    def _mover_pila(self, z: float):
        self.pila.append((self.t, self.z, z))
        self.z = z
        yield from self._esperar(self.t_cargador)

    def altura(self, t: float) -> float:
        """Fondo de la pila, con smoothstep entre una altura y la siguiente."""
        if not self.pila:
            return self.z
        t0, a, b = self.pila[-1]
        s = min((t - t0) / self.t_cargador, 1.0)
        return a + (b - a) * s * s * (3 - 2 * s)

    def ciclo(self):
        while True:
            self._pasar("espera")
            while not self.puesto_libre:
                yield
            while self.planchas == 0:
                self._pasar("sin_planchas")
                yield
            self._pasar("tomando")
            yield from self._mover_pila(self.z_pila(self.planchas))
            self.tomar = self.vacio = True
            yield from self._esperar(T_VACIO)
            while not self.tomada:
                self.tomas_fallidas += 1
                yield from self._fallar("el carro no tomó la plancha")
            self.planchas -= 1
            yield from self._mover_pila(self.z_pila(self.planchas) - self.despegue)
            self._pasar("llevando")
            self.carro.append((self.t, 1))
            yield from self._esperar(self.t_carro)
            self.vacio = False
            yield from self._esperar(T_VACIO)
            self.carro.append((self.t, 0))
            yield from self._esperar(self.t_carro)
            self._pasar("formando")
            yield from self._esperar(self.t_forma)
            self.formada = True
            self.cajas += 1
            yield
            while not self.puesto_libre:                 # la caja armada espera a que C3 indexe
                self._pasar("espera")
                yield
