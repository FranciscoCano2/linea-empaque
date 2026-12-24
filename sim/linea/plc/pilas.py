"""PLC de las pilas de bandejas: el delta arma varios kits a la vez, uno sobre cada pila.

Las pilas van entre C1 y C2. La bandeja que se llena no se apoya en las de abajo sino en dos **rieles** con
rodillos, uno en cada punta; el resto de la pila espera sobre una **horquilla**, dos milímetros más abajo.
Así la completa sale de costado rodando, sin rozar a la siguiente.

- **Cambio de bandeja** (`Pila`): el empujador pasa la completa a un hueco de C2 y vuelve; los rieles se abren,
  la horquilla sube una bandeja, los rieles se cierran debajo de sus alas y la pila baja esos milímetros.
- **Apilador** (`Apilador`): lo mismo al revés, en el último puesto de C2. Recibe cada vacía en sus rieles y la
  suma arriba de su pila.
- **Transporte** (`Transporte`): cuando a una pila le quedan pocas suena la alerta y sale la próxima pila
  completa del apilador. Viaja por la cinta de abajo, espera cerca y va a la primera que se quede sin bandejas
  debajo. Mientras el delta llena la última, que está en los rieles, la horquilla baja, toma la pila nueva y sube.
  No se le asigna a la que dio la alerta: si otra se vacía antes, esperarían las dos.

Los huecos de C2 se reservan desde la pila que hace más que espera (`Pilas.hueco`). Si no, con la cinta cargada
las primeras se los quedan todos y la última no entrega nunca.

C2 avanza un puesto cuando lleva algo, el último puesto está libre, el SCARA terminó con el suyo y ningún
empujador está metido en la cinta.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .abastecimiento import Secuencia

HUECO, VACIA, KIT = "", "vacia", "kit"
T_ARRIMO_MAX = 1.5       # s: si el sensor de la estación no ve la pila, algo se trabó


@dataclass(frozen=True)
class Tiempos:
    """s de cada movimiento."""
    empuje: float = 0.8
    vuelta: float = 0.4          # el empujador, de regreso
    suelta: float = 0.12         # desde que empieza a volver hasta que C2 puede moverse
    rieles: float = 0.12
    paso: float = 0.25           # la horquilla, una bandeja
    asiento: float = 0.10        # y los milímetros de luz
    elevador: float = 0.9        # la horquilla, de una punta a la otra


@dataclass(frozen=True)
class Alturas:
    """m. La horquilla se mide en su cara de arriba y las bandejas, en su apoyo."""
    rieles: float                # apoyo de la bandeja que está en los rieles
    paso: float                  # entre dos bandejas apiladas
    abajo: float                 # horquilla abajo, metida entre los rodillos de la cinta de pilas
    luz: float = 0.002           # entre la de los rieles y la primera de la pila
    alza: float = 0.001          # lo que pasa por encima de los rieles para que se cierren o se abran

    def con(self, n: int) -> float:
        """Horquilla en espera, con `n` bandejas."""
        return self.rieles - self.luz - n * self.paso


class Eje:
    """Un movimiento por vez entre dos posiciones cualesquiera, con smoothstep."""

    def __init__(self, x: float):
        self.x = x                                       # destino del último movimiento
        self.movimientos: list[tuple[float, float, float, float]] = []   # t, desde, hasta, s

    def ir(self, t: float, hasta: float, dur: float) -> None:
        self.movimientos.append((t, self.x, hasta, dur))
        self.x = hasta

    def en(self, t: float) -> tuple[float, float]:
        if not self.movimientos:
            return self.x, 0.0
        t0, a, b, dur = self.movimientos[-1]
        s = (t - t0) / dur
        if s >= 1.0:
            return b, 0.0
        return a + (b - a) * s * s * (3 - 2 * s), (b - a) * 6 * s * (1 - s) / dur


class CintaDePilas:
    """La de abajo: avances de cualquier largo con perfil trapezoidal, y un arrimo lento hasta el sensor."""

    def __init__(self, v: float, a: float, v_arrimo: float):
        self.v, self.a, self.v_arrimo = v, a, v_arrimo
        self.avances: list[tuple[float, float]] = []     # t, m
        self.arrimos: list[tuple[float, float]] = []     # t desde, t hasta (inf mientras dura)

    def duracion(self, m: float) -> float:
        return m / self.v + self.v / self.a if m >= self.v ** 2 / self.a else 2 * math.sqrt(m / self.a)

    def arrancar(self, t: float, m: float) -> float:
        self.avances.append((t, m))
        return self.duracion(m)

    def velocidad(self, t: float) -> float:
        if self.arrimos and self.arrimos[-1][0] <= t < self.arrimos[-1][1]:
            return self.v_arrimo
        if not self.avances:
            return 0.0
        t0, m = self.avances[-1]
        return max(0.0, min(self.v, self.a * (t - t0), self.a * (t0 + self.duracion(m) - t)))


class _Estacion(Secuencia):
    """Lo que comparten las pilas y el apilador: rieles, empujador y horquilla."""

    def __init__(self, circuito: Pilas, puesto: int, z: Alturas, tm: Tiempos, n: int):
        super().__init__()
        self.circuito, self.puesto, self.z, self.tm = circuito, puesto, z, tm
        self.n = n                                       # bandejas sobre la horquilla
        self.en_rieles = self.en_cinta = False           # sensores: hay una bandeja en los rieles, y en su puesto de C2
        self.rieles: list[tuple[float, int]] = []        # t, 1 abiertos o 0 cerrados
        self.empujador: list[tuple[float, int]] = []     # t, 1 afuera o 0 en su lugar
        self.horquilla = Eje(z.con(n))

    def _mover(self, lista: list, destino: int, dur: float):
        lista.append((self.t, destino))
        yield from self._esperar(dur)

    def _elevar(self, z: float, dur: float):
        self.horquilla.ir(self.t, z, dur)
        yield from self._esperar(dur)


class Pila(_Estacion):
    def __init__(self, circuito, nombre: str, puesto: int, z: Alturas, tm: Tiempos, n: int):
        super().__init__(circuito, puesto, z, tm, n)
        self.nombre = nombre
        self.completa = False                            # el delta terminó el kit y salió de arriba
        self.pedida = False                              # ya sonó la alerta
        self.vacia_desde = math.inf                      # s en que se quedó sin bandejas debajo
        self.abajo = False                               # la horquilla vacía espera la pila nueva
        self.llego = 0                                   # señal del transporte: bandejas de la pila que trajo
        self.cambios: list[tuple[float, float]] = []     # s en que se completó una y en que hubo otra lista
        self.recargas: list[tuple[float, float]] = []    # s en que se quedó sin bandejas debajo y en que las tuvo
        self._t_completa = 0.0
        self._cambiando = False
        self._abasto = self._recargar()

    @property
    def recibe(self) -> bool:
        return self.estado == "llenando" and not self.completa

    @property
    def quedan(self) -> int:
        """Contando la que se llena."""
        return self.n + (self.estado == "llenando")

    def completar(self) -> None:
        """El delta avisa que terminó el kit y que la ventosa ya está por arriba."""
        if not self.recibe:
            raise RuntimeError(f"t = {self.t:.3f} s: la {self.nombre} no estaba recibiendo cajas")
        self.completa, self._t_completa = True, self.t

    def ciclo(self):
        c, z, tm = self.circuito, self.z, self.tm
        while True:
            self._pasar("llenando")
            while not self.completa:
                yield
            self._pasar("espera_hueco")
            while not c.hueco(self):
                yield
            c.ocupan.add(self.puesto)
            self._pasar("pasando")
            yield from self._mover(self.empujador, 1, tm.empuje)
            while not self.en_cinta or self.en_rieles:
                yield from self._fallar(f"la bandeja de la {self.nombre} no llegó a C2")
            c.puestos[self.puesto], self.completa = KIT, False
            self._pasar("volviendo")
            yield from self._mover(self.empujador, 0, tm.suelta)
            c.ocupan.discard(self.puesto)
            yield from self._esperar(tm.vuelta - tm.suelta)
            self._pasar("espera_bandejas")
            while self.n == 0:
                yield
            self._pasar("cambiando")
            self._cambiando = True
            yield from self._mover(self.rieles, 1, tm.rieles)
            yield from self._elevar(z.con(self.n) + z.paso + z.luz + z.alza, tm.paso)
            yield from self._mover(self.rieles, 0, tm.rieles)
            yield from self._elevar(z.con(self.n - 1), tm.asiento)
            self.n -= 1
            self._cambiando = False
            while not self.en_rieles:
                yield from self._fallar(f"la {self.nombre} subió y no hay una bandeja en los rieles")
            self.cambios.append((self._t_completa, self.t))

    def _recargar(self):
        while True:
            while self.n or self._cambiando:
                yield
            self.vacia_desde = t0 = self.t
            while self.circuito.transporte.para is not self:      # solo baja la que espera una pila: las que pasan no la chocan
                yield
            yield from self._elevar(self.z.abajo, self.tm.elevador)
            self.abajo = True
            while not self.llego:
                yield
            yield from self._elevar(self.z.con(self.llego), self.tm.elevador)
            self.n, self.llego, self.abajo, self.pedida, self.vacia_desde = self.llego, 0, False, False, math.inf
            self.recargas.append((t0, self.t))

    def scan(self, t: float) -> None:
        antes = self.t
        super().scan(t)
        if self.t > antes or not self.estados[1:]:
            next(self._abasto)


class Apilador(_Estacion):
    def __init__(self, circuito, puesto: int, z: Alturas, tm: Tiempos, n: int, tope: int):
        super().__init__(circuito, puesto, z, tm, n)
        self.tope = tope                                 # bandejas de una pila completa
        self.entregar = False                            # señal del transporte: la cinta de abajo espera la pila
        self.entregada = False
        self.despejada = False                           # señal del transporte: la pila ya salió de encima

    @property
    def lista(self) -> bool:
        return self.n == self.tope and self.estado == "espera"

    def ciclo(self):
        c, z, tm = self.circuito, self.z, self.tm
        while True:
            self._pasar("espera")
            if self.entregar:
                self._pasar("entregando")
                self.entregar = False
                yield from self._elevar(z.abajo, tm.elevador)
                self.entregada = True
                while not self.despejada:
                    yield
                self.despejada, self.n = False, 0
                yield from self._elevar(z.con(0), tm.elevador)
            elif self.n < self.tope and c.quieta and c.puestos[self.puesto] == VACIA:
                self._pasar("apilando")
                c.ocupan.add(self.puesto)
                yield from self._mover(self.empujador, 1, tm.empuje)
                while not self.en_rieles or self.en_cinta:
                    yield from self._fallar("la bandeja vacía no llegó al apilador")
                c.puestos[self.puesto] = HUECO
                # este empujador cruza toda C2 y la bandeja que sigue lo chocaría: C2 espera a que vuelva del todo.
                # Mientras tanto trabaja la horquilla
                self.empujador.append((self.t, 0))
                vuelve = self.t + tm.vuelta
                yield from self._elevar(z.con(self.n) + z.luz + z.alza, tm.asiento)
                yield from self._mover(self.rieles, 1, tm.rieles)
                self.horquilla.ir(self.t, z.con(self.n + 1), tm.paso)
                fin = self.t + tm.paso
                yield from self._esperar(vuelve - self.t)
                c.ocupan.discard(self.puesto)
                yield from self._esperar(fin - self.t)
                yield from self._mover(self.rieles, 0, tm.rieles)
                self.n += 1
            else:
                yield


class Transporte(Secuencia):
    """Lleva una pila por vez. `x` son los recorridos desde el apilador: a la espera y a cada pila."""

    def __init__(self, circuito, cinta: CintaDePilas, x_espera: float, x_pilas: list[float], antes: float = 0.008):
        super().__init__()
        self.circuito, self.cinta = circuito, cinta
        self.x_espera, self.x_pilas, self.antes = x_espera, x_pilas, antes
        self.para: Pila | None = None                    # a quién le toca la pila que está en camino
        self.en_estacion = False                         # sensor de la estación de `para`: llegó la pila
        self.viajes: list[tuple[float, float, int]] = [] # t de salida, t de llegada y número de pila

    def _avanzar(self, m: float):
        yield from self._esperar(self.cinta.arrancar(self.t, m) + 0.05)

    def _arrimar(self):
        while not self.en_estacion:
            self.cinta.arrimos.append((self.t, math.inf))
            fin = self.t + T_ARRIMO_MAX
            while not self.en_estacion and self.t < fin:
                yield
            self.cinta.arrimos[-1] = (self.cinta.arrimos[-1][0], self.t)
            if not self.en_estacion:
                yield from self._fallar(f"la pila de vacías no llegó a la {self.para.nombre}")
        yield from self._esperar(0.05)

    def _elegir(self) -> bool:
        """La pila nueva va a la que hace más que se quedó sin bandejas debajo."""
        p = min(self.circuito.pilas, key=lambda p: p.vacia_desde)
        self.para = p if p.vacia_desde < math.inf else None
        return self.para is not None

    def ciclo(self):
        ap, pilas = self.circuito.apilador, self.circuito.pilas
        while True:
            self._pasar("espera")
            # sale con una alerta, o sin ella si hay otra vacía esperando y el apilador está lleno
            while not ap.lista or not (any(p.pedida for p in pilas) or self.circuito.puestos[ap.puesto] == VACIA):
                yield
            self._pasar("cargando")
            self._elegir()
            ap.entregar, n = True, ap.n
            while not ap.entregada:
                yield
            ap.entregada = False
            sale = self.t
            self._pasar("llevando")
            hecho = 0.0
            if self.para is None or not self.para.abajo:
                yield from self._avanzar(self.x_espera)
                ap.despejada, hecho = True, self.x_espera
                self._pasar("espera_pila")
                while self.para is None and not self._elegir():
                    yield
                while not self.para.abajo:
                    yield
                self._pasar("llevando")
            k = pilas.index(self.para)
            yield from self._avanzar(self.x_pilas[k] - hecho - self.antes)
            if not hecho:
                ap.despejada = True
            yield from self._arrimar()
            self.viajes.append((sale, self.t, k))
            para, para.llego = self.para, n
            while para.abajo:
                yield
            self.para = None


class Pilas:
    """Todo el circuito de bandejas. `puestos` es lo que hay en cada puesto de C2, desde la primera pila: los del
    comienzo son los de las pilas, el anteúltimo es el del SCARA y el último, el del apilador."""

    def __init__(self, puestos: int, bandejas: list[int], apiladas: int, por_pila: int, aviso: int, z: Alturas, z_apilador: Alturas,
                 cinta: CintaDePilas, x_espera: float, x_pilas: list[float], tm: Tiempos = Tiempos()):
        k = len(bandejas)
        if puestos < k + 2 or len(x_pilas) != k:
            raise ValueError("C2 lleva un puesto por pila, el del SCARA y el del apilador")
        if not all(1 <= n <= por_pila + 1 for n in bandejas) or not 0 <= apiladas <= por_pila or not 0 < aviso < por_pila:
            raise ValueError("no se puede arrancar con esa cantidad de bandejas")
        # C2 se traba si el apilador está lleno, hay otra pila esperando, el último puesto de C2 y los de las pilas
        # están ocupados y a ninguna se le terminaron las bandejas: hacen falta 2·por_pila + 1 + 3 por pila
        if sum(bandejas) + apiladas > 2 * por_pila + 3 * k:
            raise ValueError(f"con más de {2 * por_pila + 3 * k} bandejas el circuito se puede trabar")
        self.puestos, self.quieta, self.aviso, self.t = [HUECO] * puestos, True, aviso, 0.0
        self.ocupan: set[int] = set()                    # puestos con un empujador metido en C2
        self.pilas = [Pila(self, f"pila {i + 1}", i, z, tm, n - 1) for i, n in enumerate(bandejas)]
        for p in self.pilas:
            p.en_rieles = True
        self.apilador = Apilador(self, puestos - 1, z_apilador, tm, apiladas, por_pila)
        self.transporte = Transporte(self, cinta, x_espera, x_pilas)
        self.alertas: list[tuple[float, int]] = []       # s y número de pila

    @property
    def estaciones(self) -> list[Secuencia]:
        return [*self.pilas, self.apilador, self.transporte]

    @property
    def motivo_falla(self) -> str:
        return next((e.motivo_falla for e in self.estaciones if e.motivo_falla), "")

    @property
    def bandejas(self) -> int:
        """Las que hay en total, contando la pila que viaja. Solo vale con las estaciones en espera."""
        t = self.transporte
        viaja = self.apilador.tope if t.estado in ("llevando", "espera_pila") and self.apilador.estado != "entregando" else 0
        return sum(p.n + (p.estado in ("llenando", "espera_hueco")) for p in self.pilas) + self.apilador.n + viaja + \
            sum(c != HUECO for c in self.puestos)

    def hueco(self, pila: Pila) -> bool:
        """¿Puede entregar ahora? Cada una reserva el primer hueco que le va a llegar, desde la que más espera."""
        if not self.quieta or self.puestos[pila.puesto] != HUECO:
            return False
        libres = {k for k, c in enumerate(self.puestos) if c == HUECO and k not in self.ocupan}
        for p in sorted((p for p in self.pilas if p.estado == "espera_hueco"), key=lambda p: p._t_completa):
            suyo = next((k for k in range(p.puesto, -1, -1) if k in libres), None)
            if p is pila:
                return suyo == p.puesto
            libres.discard(suyo)
        return False

    @property
    def pide_avance(self) -> bool:
        p = self.puestos
        return self.quieta and not self.ocupan and p[-1] == HUECO and p[-2] != KIT and any(p)

    def avanzar(self) -> None:
        """C2 empieza a avanzar un puesto."""
        if not self.pide_avance:
            raise RuntimeError(f"t = {self.t:.3f} s: C2 no puede avanzar")
        self.puestos.pop()
        self.puestos.insert(0, HUECO)
        self.quieta = False

    def vaciar(self) -> None:
        """El SCARA se llevó el kit: queda la bandeja vacía."""
        self.puestos[-2] = VACIA

    def scan(self, t: float, c2_quieta: bool) -> None:
        self.t, self.quieta = t, c2_quieta
        for e in self.estaciones:
            e.scan(t)
        for i, p in enumerate(self.pilas):
            if not p.pedida and p.quedan <= self.aviso and p.estado == "llenando":
                p.pedida = True
                self.alertas.append((t, i))
