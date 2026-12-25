"""PLC de las bandejas: una torre de vacías abastece de a una a los cuatro puestos donde el delta arma los kits.

Los puestos van entre C1 y C2. En cada uno, la bandeja que se llena se apoya en dos **rieles** con rodillos, uno en
cada punta, y la de repuesto espera sobre una **horquilla**, dos milímetros más abajo. Así la completa sale de
costado rodando, sin rozar a la otra.

- **Cambio de bandeja** (`Puesto`): el empujador pasa la completa a un hueco de C2 y vuelve; los rieles se abren,
  la horquilla sube la de repuesto y los rieles se cierran debajo de sus alas. Después la horquilla baja hasta la
  cinta de abajo a buscar otra.
- **Torre** (`Torre`): guarda las vacías sobre un par de rieles iguales. Suelta la de abajo: la horquilla sostiene
  la torre, los rieles se abren, baja una bandeja, los rieles toman la que sigue y la suelta llega a la cinta.
- **Reparto** (`Reparto`): lleva la que soltó la torre al puesto que hace más que la espera.
- **Apilador** (`Apilador`): en el último puesto de C2, junta las vacías que deja el SCARA.
- **Reposición** (`Reposicion`): cuando a la torre le quedan pocas suena la alerta y sale la pila que haya juntado el
  apilador, si tiene un mínimo. Entra debajo de la torre, la horquilla la sube y las que quedaban siguen encima. Una
  pila completa sale aunque no haya alerta, y espera al lado.

La cinta de abajo son tres tramos: la de reposición, la de la torre, que anda con la que esté pasando algo, y la de
reparto.

Los huecos de C2 se reservan desde el puesto que hace más que espera (`Circuito.hueco`). Si no, con la cinta cargada
los primeros se los quedan todos y el último no entrega nunca. C2 avanza cuando lleva algo, el último lugar está
libre, el SCARA terminó con el suyo y ningún empujador está metido en la cinta.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .abastecimiento import Secuencia

HUECO, VACIA, KIT = "", "vacia", "kit"
T_ARRIMO_MAX = 1.5       # s: si el sensor no ve la bandeja, algo se trabó
A_HORQUILLA = 2.8        # m/s² de pico en los recorridos largos de la horquilla
T_DESPEGUE = 0.25        # s desde que la horquilla empieza a subir hasta que la bandeja y ella dejan libre la cinta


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
        self.x = self.x0 = x                             # destino del último movimiento, y dónde empezó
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


def _ultimo(lista: list, t: float):
    """El último que empezó en `t` o antes, o None. Casi siempre es el del final."""
    return next((x for x in reversed(lista) if x[0] <= t), None)


class Cinta:
    """Avances de cualquier largo con perfil trapezoidal, y un arrimo lento hasta el sensor."""

    def __init__(self, v: float, a: float, v_arrimo: float):
        self.v, self.a, self.v_arrimo = v, a, v_arrimo
        self.avances: list[tuple[float, float]] = []     # t, m
        self.arrimos: list[tuple[float, float]] = []     # t desde, t hasta (inf mientras dura)

    def duracion(self, m: float) -> float:
        return m / self.v + self.v / self.a if m >= self.v ** 2 / self.a else 2 * math.sqrt(m / self.a)

    def recorrido(self, t: float) -> float:
        """m del último avance ya hechos en `t`."""
        t0, m = self.avances[-1]
        s, dur = t - t0, self.duracion(m)
        rampa = min(self.v / self.a, dur / 2)
        if s >= dur:
            return m
        if s > dur - rampa:
            return m - self.a * (dur - s) ** 2 / 2
        return self.a * s * s / 2 if s < rampa else self.a * rampa * (s - rampa / 2)

    def velocidad(self, t: float) -> float:
        """m/s en `t`, que puede ser un instante que ya pasó."""
        arrimo, avance = _ultimo(self.arrimos, t), _ultimo(self.avances, t)
        if arrimo is not None and t < arrimo[1]:
            return self.v_arrimo
        if avance is None:
            return 0.0
        t0, m = avance
        return max(0.0, min(self.v, self.a * (t - t0), self.a * (t0 + self.duracion(m) - t)))

    def quiebres(self) -> list[float]:
        """Los instantes en que cambia la aceleración."""
        out = [t for a in self.arrimos for t in a]
        for t0, m in self.avances:
            dur = self.duracion(m)
            rampa = min(self.v / self.a, dur / 2)
            out += [t0, t0 + rampa, t0 + dur - rampa, t0 + dur]
        return out


class CintaTorre:
    """El tramo que está debajo de la torre: copia a la cinta con la que comparte la bandeja y después frena."""

    def __init__(self):
        self.ordenes: list[list] = []                    # t desde, cinta que copia, t en que la suelta

    def seguir(self, t: float, cinta: Cinta) -> None:
        self.ordenes.append([t, cinta, math.inf])

    def soltar(self, t: float) -> None:
        self.ordenes[-1][2] = t

    def velocidad(self, t: float) -> float:
        orden = _ultimo(self.ordenes, t)
        if orden is None:
            return 0.0
        _, cinta, hasta = orden
        return cinta.velocidad(t) if t < hasta else max(0.0, cinta.velocidad(hasta) - cinta.a * (t - hasta))

    def quiebres(self) -> list[float]:
        out = []
        for desde, cinta, hasta in self.ordenes:
            out += [desde, *(t for t in cinta.quiebres() if desde < t < hasta)]
            if hasta < math.inf:
                out += [hasta, hasta + cinta.velocidad(hasta) / cinta.a]
        return out


def tramos(cinta, fin: float) -> list[tuple[float, float, float]]:
    """La marcha de una cinta hasta `fin` como tramos de aceleración constante: t, m/s al empezar y m/s²."""
    cortes = sorted({t for t in cinta.quiebres() if t < fin})
    out: list[tuple[float, float, float]] = []
    for a, b in zip(cortes, [*cortes[1:], fin]):
        if b - a < 1e-7:
            continue
        # adentro del tramo es una recta: dos puntos alcanzan
        v1, v2 = cinta.velocidad(a + (b - a) / 4), cinta.velocidad(b - (b - a) / 4)
        ac = 2 * (v2 - v1) / (b - a)
        out.append((a, max(0.0, v1 - ac * (b - a) / 4), ac))
    return out


class _ConHorquilla(Secuencia):
    """Lo que comparten la torre, los puestos y el apilador: los rieles y la horquilla."""

    def __init__(self, circuito: Circuito, z: Alturas, tm: Tiempos, n: int, z0: float):
        super().__init__()
        self.circuito, self.z, self.tm = circuito, z, tm
        self.n = n                                       # bandejas apiladas
        self.en_rieles = self.en_cinta = False           # sensores: hay una bandeja en los rieles, y en su lugar de la cinta
        self.rieles: list[tuple[float, int]] = []        # t, 1 abiertos o 0 cerrados
        self.empujador: list[tuple[float, int]] = []     # t, 1 afuera o 0 en su lugar
        self.horquilla = Eje(z0)

    def _mover(self, lista: list, destino: int, dur: float):
        lista.append((self.t, destino))
        yield from self._esperar(dur)

    def _elevar(self, z: float, dur: float | None = None):
        """Sin `dur`, lo que tarda a la aceleración de los recorridos largos."""
        dur = max(0.10, math.sqrt(6 * abs(z - self.horquilla.x) / A_HORQUILLA)) if dur is None else dur
        self.horquilla.ir(self.t, z, dur)
        yield from self._esperar(dur)


class _Estacion(_ConHorquilla):
    """Las que además tienen un lugar en C2 y un empujador."""

    def __init__(self, circuito, puesto: int, z: Alturas, tm: Tiempos, n: int):
        super().__init__(circuito, z, tm, n, z.con(n))
        self.puesto = puesto


class Puesto(_Estacion):
    """Donde el delta arma un kit. `n` es la bandeja de repuesto: 1 o 0."""

    def __init__(self, circuito, nombre: str, puesto: int, z: Alturas, tm: Tiempos):
        super().__init__(circuito, puesto, z, tm, 1)
        self.nombre = nombre
        self.en_rieles = True
        self.completa = False                            # el delta terminó el kit y salió de arriba
        self.carga = 0                                   # lo que lleva: cajas o, con el rompecabezas, módulos ocupados
        self.vacia_desde = math.inf                      # s en que se quedó sin repuesto
        self.bajando = self.abajo = False                # la horquilla baja, o ya espera la bandeja
        self.en_estacion = False                         # sensor: hay una bandeja sobre la horquilla baja
        self.llego = False                               # señal del reparto
        self.cambios: list[tuple[float, float]] = []     # s en que se completó una y en que hubo otra lista
        self.recargas: list[tuple[float, float]] = []    # s en que se quedó sin repuesto y en que lo tuvo
        self._t_completa = 0.0
        self._cambiando = False
        self._abasto = self._recargar()

    @property
    def recibe(self) -> bool:
        return self.estado == "llenando" and not self.completa

    def completar(self, carga: int = 0) -> None:
        """El delta avisa que terminó el kit y que la ventosa ya está por arriba. `carga` viaja con la bandeja por
        C2: con eso el SCARA sabe cuánto tiene que tomar."""
        if not self.recibe:
            raise RuntimeError(f"t = {self.t:.3f} s: el {self.nombre} no estaba recibiendo cajas")
        self.completa, self._t_completa, self.carga = True, self.t, carga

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
                yield from self._fallar(f"la bandeja del {self.nombre} no llegó a C2")
            c.puestos[self.puesto], c.cargas[self.puesto], self.completa = KIT, self.carga, False
            self._pasar("volviendo")
            yield from self._mover(self.empujador, 0, tm.suelta)
            c.ocupan.discard(self.puesto)
            yield from self._esperar(tm.vuelta - tm.suelta)
            self._pasar("espera_bandeja")
            while self.n == 0:
                yield
            self._pasar("cambiando")
            self._cambiando = True
            yield from self._mover(self.rieles, 1, tm.rieles)
            yield from self._elevar(z.rieles + z.alza, tm.paso)
            yield from self._mover(self.rieles, 0, tm.rieles)
            yield from self._elevar(z.con(0), tm.asiento)
            self.n = 0
            self._cambiando = False
            while not self.en_rieles:
                yield from self._fallar(f"el {self.nombre} subió la horquilla y no hay una bandeja en los rieles")
            self.cambios.append((self._t_completa, self.t))

    def _recargar(self):
        while True:
            while self.n or self._cambiando:
                yield
            self.vacia_desde = t0 = self.t
            while self.circuito.reparto.pasa_por(self):  # la que va a un puesto más lejano chocaría con la horquilla
                yield
            self.bajando = True
            yield from self._elevar(self.z.abajo, self.tm.elevador)
            self.bajando, self.abajo = False, True
            while not self.llego:
                yield
            self.llego = self.abajo = False
            yield from self._elevar(self.z.con(1), self.tm.elevador)
            self.n, self.vacia_desde = 1, math.inf
            self.recargas.append((t0, self.t))

    def scan(self, t: float) -> None:
        antes = self.t
        super().scan(t)
        if self.t > antes or not self.estados[1:]:
            next(self._abasto)


class Torre(_ConHorquilla):
    """`n` son las que están en la torre, sin contar la que ya soltó."""

    def __init__(self, circuito, z: Alturas, tm: Tiempos, n: int, aviso: int):
        super().__init__(circuito, z, tm, n, z.abajo)
        self.aviso = aviso
        self.en_estacion = False                         # sensor: la pila nueva llegó a su lugar
        self.suelta = False                              # hay una bandeja sobre su cinta, lista para el reparto
        self.despejada = False                           # señal del reparto: ya salió
        self.pide_pila = False                           # la cinta está libre y espera que entre la pila nueva
        self.llego = 0                                   # señal de la reposición: bandejas de la pila que entró

    @property
    def alerta(self) -> bool:
        return self.n <= self.aviso

    def ciclo(self):
        z, tm, repone = self.z, self.tm, self.circuito.reposicion
        arriba = z.rieles + z.alza                       # sostiene a toda la torre, apenas por encima de los rieles
        while True:
            if self.alerta and repone.espera:
                self._pasar("recibiendo")
                self.pide_pila = True
                while not self.llego:
                    yield
                m, self.llego, self.pide_pila = self.llego, 0, False
                yield from self._elevar(arriba - m * z.paso)
                yield from self._mover(self.rieles, 1, tm.rieles)
                yield from self._elevar(arriba)
                yield from self._mover(self.rieles, 0, tm.rieles)
                self.n += m
            elif self.n:
                self._pasar("soltando")
                if self.horquilla.x != arriba:
                    yield from self._elevar(arriba)
                yield from self._mover(self.rieles, 1, tm.rieles)
                yield from self._elevar(arriba - z.paso, tm.paso)
                yield from self._mover(self.rieles, 0, tm.rieles)
                self.n -= 1
                yield from self._elevar(z.abajo)
                while not self.en_cinta or (self.n and not self.en_rieles):
                    yield from self._fallar("la torre no soltó bien una bandeja")
                self._pasar("lista")
                self.suelta = True
                while not self.despejada:
                    yield
                self.despejada = False
            else:
                self._pasar("sin_bandejas")
                yield


class Apilador(_Estacion):
    def __init__(self, circuito, puesto: int, z: Alturas, tm: Tiempos, n: int, tope: int):
        super().__init__(circuito, puesto, z, tm, n)
        self.tope = tope                                 # bandejas de una pila completa
        self.entregar = False                            # señal de la reposición: la cinta de abajo espera la pila
        self.entregada = False
        self.despejada = False                           # señal de la reposición: la pila ya salió de encima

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


class Reparto(Secuencia):
    """Lleva una bandeja por vez, de la torre a un puesto. `x`: m desde la torre a cada uno."""

    def __init__(self, circuito, cinta: Cinta, x: list[float], sale: float, antes: float = 0.008):
        super().__init__()
        self.circuito, self.cinta, self.x, self.sale, self.antes = circuito, cinta, x, sale, antes
        self.para: Puesto | None = None                  # a quién va la que está en camino
        self.viajes: list[tuple[float, float, int]] = [] # t de salida, t de llegada y puesto

    def pasa_por(self, p: Puesto) -> bool:
        """La que está en camino, ¿pasa por debajo de ese puesto?"""
        return self.para is not None and self.x[self.para.puesto] > self.x[p.puesto]

    def _elegir(self) -> bool:
        """De los que ya tienen la horquilla abajo, el que hace más que espera; que no haya otra bajando en el camino."""
        c = self.circuito
        p = min((p for p in c.recibidores if p.abajo), key=lambda p: p.vacia_desde, default=None)
        if p is None or any(q.bajando and self.x[p.puesto] > self.x[q.puesto] for q in c.recibidores):
            return False
        self.para = p
        return True

    def ciclo(self):
        c = self.circuito
        while True:
            self._pasar("espera")
            while not (c.torre.suelta and self._elegir()):
                yield
            self._pasar("llevando")
            c.torre.suelta, p, sale = False, self.para, self.t
            fin = self.t + self.cinta.duracion(m := self.x[p.puesto] - self.antes)
            self.cinta.avances.append((self.t, m))
            c.cinta_torre.seguir(self.t, self.cinta)
            while self.cinta.recorrido(self.t) < self.sale:
                yield
            c.cinta_torre.soltar(self.t)
            c.torre.despejada = True
            yield from self._esperar(fin - self.t + 0.03)
            yield from _arrimar(self, [self.cinta], lambda: p.en_estacion, f"la bandeja no llegó al {p.nombre}")
            self.viajes.append((sale, self.t, p.puesto))
            p.llego, self.para = True, None
            yield from self._esperar(T_DESPEGUE)


class Reposicion(Secuencia):
    """Lleva la pila del apilador a la torre. Primero hasta la espera, a un puesto de la torre."""

    def __init__(self, circuito, cinta: Cinta, x_espera: float, x_torre: float, minimo: int, antes: float = 0.008):
        super().__init__()
        self.circuito, self.cinta, self.minimo, self.antes = circuito, cinta, minimo, antes
        self.x_espera, self.x_torre = x_espera, x_torre
        self.espera = 0                                  # bandejas de la pila que está al lado de la torre
        self.viajes: list[tuple[float, float, int]] = [] # t de salida, t en que entró a la torre y cuántas eran

    def _avanzar(self, m: float):
        self.cinta.avances.append((self.t, m))
        yield from self._esperar(self.cinta.duracion(m) + 0.05)

    def ciclo(self):
        c = self.circuito
        ap, torre = c.apilador, c.torre
        while True:
            self._pasar("espera")
            while ap.estado != "espera" or not (ap.n == ap.tope or (torre.alerta and ap.n >= self.minimo)):
                yield
            self._pasar("cargando")
            ap.entregar, n = True, ap.n
            while not ap.entregada:
                yield
            ap.entregada, sale = False, self.t
            self._pasar("llevando")
            yield from self._avanzar(self.x_espera)
            ap.despejada, self.espera = True, n
            self._pasar("espera_torre")
            while not torre.pide_pila:
                yield
            self._pasar("entrando")
            c.cinta_torre.seguir(self.t, self.cinta)
            yield from self._avanzar(self.x_torre - self.x_espera - self.antes)
            yield from _arrimar(self, [self.cinta], lambda: torre.en_estacion, "la pila de vacías no llegó a la torre")
            c.cinta_torre.soltar(self.t)
            self.espera, torre.llego = 0, n
            self.viajes.append((sale, self.t, n))
            yield from self._esperar(T_DESPEGUE)


def _arrimar(sec: Secuencia, cintas: list[Cinta], llego, motivo: str):
    while not llego():
        for x in cintas:
            x.arrimos.append((sec.t, math.inf))
        fin = sec.t + T_ARRIMO_MAX
        while not llego() and sec.t < fin:
            yield
        for x in cintas:
            x.arrimos[-1] = (x.arrimos[-1][0], sec.t)
        if not llego():
            yield from sec._fallar(motivo)
    yield from sec._esperar(0.05)


@dataclass(frozen=True)
class Recorridos:
    """m."""
    reposicion: float            # del apilador a la espera
    entrada: float               # del apilador a la torre
    reparto: tuple[float, ...]   # de la torre a cada puesto
    sale: float                  # lo que avanza una bandeja hasta dejar libre la cinta de la torre


class Circuito:
    """Todo el circuito de bandejas. `lugares` es cuántos tiene C2, desde el primer puesto: los del comienzo son los
    de los puestos, el anteúltimo es el del SCARA y el último, el del apilador. Cada puesto arranca con dos bandejas."""

    def __init__(self, lugares: int, en_torre: int, apiladas: int, tope: int, minimo: int, aviso: int, z: Alturas, z_apilador: Alturas,
                 z_torre: Alturas, cintas: tuple[Cinta, Cinta], x: Recorridos, tm: Tiempos = Tiempos()):
        """`cintas`: la de reposición y la de reparto."""
        k = len(x.reparto)
        if lugares < k + 2:
            raise ValueError("C2 lleva un lugar por puesto, el del SCARA y el del apilador")
        if not 0 < aviso or not 1 <= minimo <= tope or not 0 <= apiladas <= tope or not 0 <= en_torre <= aviso + tope:
            raise ValueError("no se puede arrancar con esa cantidad de bandejas")
        # C2 se traba si el apilador está lleno, hay otra pila completa esperando, la torre no la acepta, los puestos
        # tienen sus dos bandejas y el último lugar de C2 está ocupado
        self.total, traba = 2 * k + en_torre + apiladas, 2 * tope + aviso + 2 * k + 3
        if self.total >= traba:
            raise ValueError(f"con {traba} bandejas o más el circuito se puede trabar")
        self.puestos, self.quieta, self.t = [HUECO] * lugares, True, 0.0
        self.cargas = [0] * lugares                      # de cada lugar de C2, lo que lleva su bandeja
        self.ocupan: set[int] = set()                    # lugares con un empujador metido en C2
        self.recibidores = [Puesto(self, f"puesto {i + 1}", i, z, tm) for i in range(k)]
        self.apilador = Apilador(self, lugares - 1, z_apilador, tm, apiladas, tope)
        self.cinta_reposicion, self.cinta_reparto = cintas
        self.cinta_torre = CintaTorre()
        self.torre = Torre(self, z_torre, tm, en_torre, aviso)
        self.reposicion = Reposicion(self, cintas[0], x.reposicion, x.entrada, minimo)
        self.reparto = Reparto(self, cintas[1], list(x.reparto), x.sale)
        self.alertas: list[float] = []                   # s en que a la torre le quedaron pocas
        self.en_torre: list[tuple[float, int]] = [(0.0, en_torre)]   # s y cuántas quedan desde ahí

    @property
    def estaciones(self) -> list[Secuencia]:
        return [*self.recibidores, self.apilador, self.torre, self.reparto, self.reposicion]

    @property
    def motivo_falla(self) -> str:
        return next((e.motivo_falla for e in self.estaciones if e.motivo_falla), "")

    def hueco(self, puesto: Puesto) -> bool:
        """¿Puede entregar ahora? Cada uno reserva el primer hueco que le va a llegar, desde el que más espera."""
        if not self.quieta or self.puestos[puesto.puesto] != HUECO:
            return False
        libres = {k for k, c in enumerate(self.puestos) if c == HUECO and k not in self.ocupan}
        for p in sorted((p for p in self.recibidores if p.estado == "espera_hueco"), key=lambda p: p._t_completa):
            suyo = next((k for k in range(p.puesto, -1, -1) if k in libres), None)
            if p is puesto:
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
        for lista, nuevo in ((self.puestos, HUECO), (self.cargas, 0)):
            lista.pop()
            lista.insert(0, nuevo)
        self.quieta = False

    def vaciar(self) -> None:
        """El SCARA se llevó el kit: queda la bandeja vacía."""
        self.puestos[-2], self.cargas[-2] = VACIA, 0

    def scan(self, t: float, c2_quieta: bool) -> None:
        self.t, self.quieta = t, c2_quieta
        antes = self.torre.alerta
        for e in self.estaciones:
            e.scan(t)
        if self.torre.alerta and not antes:
            self.alertas.append(t)
        if self.torre.n != self.en_torre[-1][1]:
            self.en_torre.append((t, self.torre.n))
