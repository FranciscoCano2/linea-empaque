"""PLC de C4: lleva cada caja de envío de C3 a la cerradora y de ahí al paletizador.

C3 avanza de a un puesto y solo cuando hay una caja llena, así que una caja que viajara en ella tardaría
varios ciclos en llegar al robot. Por eso, apenas se llena, pasa a C4, que está partida en zonas iguales con un
motor y un haz cada una:
  - la primera pasa por adentro de la cerradora. Recibe la caja copiando el avance de C3 (las dos cintas llevan
    la misma velocidad y las mismas rampas), la tiene quieta mientras se cierra y la entrega;
  - las del medio son lugares de espera: si adelante no hay lugar, la caja para ahí y C3 no se entera;
  - en la última, la caja espera al paletizador.

Una caja pasa a la zona siguiente si está vacía y quieta: las dos arrancan juntas. Si al llegar al haz la de
adelante está libre, sigue de largo. El haz está de modo que, cuando el frente lo corta, la caja ya dejó la zona
anterior: al frenar queda apoyada en una sola cinta.
"""

from __future__ import annotations

from .agrupadora import LIBRE, _ConCinta


class Zona(_ConCinta):
    """`largo` y `haz_en`: m de la zona y dónde está su haz, desde el comienzo; `pase`: m entre las partes planas de
    dos cintas."""

    def __init__(self, largo: float, haz_en: float, pase: float, v: float, rampa: float):
        super().__init__(v, rampa, False)
        self.largo, self.haz_en, self.pase = largo, haz_en, pase
        self.sigue: Zona | None = None
        self.haz = False                 # sensor: hay una caja en el haz
        self.carga = ""                  # "" · abierta · cerrada: la caja que tiene o que está entrando
        self.viene = False               # la anterior le está pasando una caja
        self.llevada = False             # señal: el robot se la llevó

    @property
    def libre(self) -> bool:
        """Vacía y quieta: puede recibir."""
        return self.carga == "" and self.estado == "libre"

    @property
    def lista(self) -> bool:
        """Tiene su caja, quieta contra el haz."""
        return self.estado == "espera_lugar" and self.vel == 0.0 and self.haz

    def recibir(self, carga: str) -> None:
        if not self.libre:
            raise RuntimeError(f"t = {self.t:.3f} s: C4 recibe una caja en una zona ocupada")
        self.carga, self.viene = carga, True

    def _parar(self):
        self._cinta(False)
        while self.vel > 0.0:
            yield

    def _traer(self):
        """La caja entra; si adelante hay lugar, no frena."""
        self._cinta(True)
        yield from self._hasta(lambda: self.haz, self.largo + self.haz_en, "una caja no llegó al final de su zona")

    def _entregar(self):
        s = self.sigue
        if s is None or not s.libre:
            self._pasar("espera_lugar")
            self._cinta(False)
            while (not self.llevada) if s is None else not (s.libre and self.vel == 0.0):
                yield
        if s is None:
            self.llevada = False
        else:
            self._pasar("entregando")
            s.recibir(self.carga)
            self._cinta(True)
            yield from self._hasta(lambda: not self.haz, self.largo, "una caja no salió de su zona")
            # el haz ve pasar el borde trasero antes del final: falta ese tramo y el pase
            yield from self._avanzar_hasta(self.avance, self.largo - self.haz_en + self.pase + LIBRE)
        self.carga = ""
        yield from self._parar()

    def ciclo(self):
        while True:
            self._pasar("libre")
            while not self.viene:
                yield
            self.viene = False
            self._pasar("recibiendo")
            yield from self._traer()
            yield from self._entregar()


class Cierre(Zona):
    """La primera zona. `t_avance`: lo que dura el avance de C3."""

    def __init__(self, largo: float, haz_en: float, pase: float, v: float, rampa: float, t_avance: float, t_cierre: float):
        super().__init__(largo, haz_en, pase, v, rampa)
        self.t_marcha, self.t_cierre = t_avance - v / rampa, t_cierre
        self.recien_cerrada = False      # orden: en este paso la caja quedó cerrada

    def _traer(self):
        self._cinta(True)
        yield from self._esperar(self.t_marcha - 1e-9)
        yield from self._parar()
        yield from self._hasta(lambda: self.haz, 0.0, "la caja no quedó en la cerradora")
        self._pasar("cerrando")
        yield from self._esperar(self.t_cierre)
        self.carga, self.recien_cerrada = "cerrada", True


class C4:
    def __init__(self, zonas: int, largo: float, haz_en: float, pase: float, v: float, rampa: float, t_avance: float, t_cierre: float):
        self.zonas = [Cierre(largo, haz_en, pase, v, rampa, t_avance, t_cierre),
                      *(Zona(largo, haz_en, pase, v, rampa) for _ in range(zonas - 1))]
        for a, b in zip(self.zonas, self.zonas[1:]):
            a.sigue = b

    @property
    def cierre(self) -> Cierre:
        return self.zonas[0]

    @property
    def descarga(self) -> Zona:
        return self.zonas[-1]

    def scan(self, t: float, haces: list[bool]) -> None:
        self.cierre.recien_cerrada = False
        for z, h in zip(self.zonas, haces):      # en el orden en que avanzan: la que recibe arranca en el mismo paso
            z.haz = h
            z.scan(t)
