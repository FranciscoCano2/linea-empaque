"""PLC de la revisión de packs: los mira una cámara y saca los que están mal.

El túnel avisa que viene un pack y de qué formato (`viene`). Después:
  1. la cámara informa, en el flanco de su haz, el formato, cuántas cajas ve, si el film está entero
     y la pose (`ver`);
  2. si todo coincide con lo que se espera, el pack sigue a C1. La estación queda ocupada hasta que
     libra el haz que está frente al empujador;
  3. si no, la cinta se detiene con el pack centrado frente al empujador, que lo saca hacia la tolva
     de packs. Ese haz ve la última fila y otro, `delante`, la primera: con el film roto las cajas van
     sueltas y puede quedar una sola. Si algo sigue ahí, la estación queda en falla.

Se detiene para empujar, a diferencia del rechazo de la balanza, porque un pack con el film roto son
cajas sueltas: con la cinta en marcha, la paleta las desarmaría contra los costados. No frena la línea:
los packs llegan cada varios segundos y el túnel no entrega otro hasta que la revisión está `lista`.
"""

from __future__ import annotations

from dataclasses import dataclass

from .agrupadora import _ConCinta

INCOMPLETO, FILM_ROTO, OTRO_FORMATO = "incompleto", "con el film roto", "de otro formato"


@dataclass(frozen=True)
class GeometriaRevision:
    a_camara: float          # m que recorre el frente del pack desde el haz del túnel hasta la cámara
    a_haz: float             # m desde la cámara hasta el haz que está frente al empujador
    centrar: float           # m que avanza desde que corta ese haz hasta quedar centrado con el empujador
    largo: float             # m, del pack
    sale: float              # m desde ese haz hasta el final de la cinta
    t_empuje: float          # s, ciclo entero del empujador


@dataclass(frozen=True)
class VistaPack:
    """Lo que informa la cámara de un pack."""
    formato: str
    cajas: int
    film: bool               # está entero


class Revision(_ConCinta):
    def __init__(self, g: GeometriaRevision, v_marcha: float, rampa: float, cajas: int, no_llega):
        """`cajas`: las que tiene un pack; `no_llega()`: le avisa a C1 que un pack entregado por el túnel se rechazó."""
        super().__init__(v_marcha, rampa, marcha=True)
        if g.centrar < self.frenado:
            raise ValueError("la cinta de revisión no frena a tiempo para centrar el pack con el empujador")
        self.g, self.cajas, self._no_llega = g, cajas, no_llega
        self.haz = False                                     # señal: hay algo frente al empujador
        self.delante = False                                 # señal: hay algo en la primera fila de un pack centrado
        self.decisiones: list[tuple[float, str]] = []        # por pack revisado: cuándo y por qué se rechaza ("": está bien)
        self.empujes: list[float] = []                       # s, cuándo salió el empujador
        self.rechazados = 0                                  # los que ya sacó
        self._paso: float | None = None                      # avance de la cinta cuando el último pack bueno libró el haz
        self._viene = ""                                     # formato del pack que entregó el túnel
        self._vista: VistaPack | None = None

    # --- lo que avisan las demás ---------------------------------------------------------------

    def viene(self, formato: str) -> None:
        if not self.lista:
            raise RuntimeError(f"t = {self.t:.3f} s: el túnel entrega un pack con la revisión ocupada")
        self._viene = formato

    @property
    def lista(self) -> bool:
        return self.estado == "espera" and not self._viene

    @property
    def saliendo(self) -> bool:
        """El último pack bueno todavía está sobre la cinta. Ya no ocupa la estación: puede venir otro."""
        return self._paso is not None and self.avance - self._paso < self.g.sale

    @property
    def mirando(self) -> bool:
        """Falta que la cámara vea el pack: lo que informe después es otra parte del mismo."""
        return bool(self._viene) and self.estado in ("espera", "revisando") and self._vista is None

    def ver(self, vista: VistaPack) -> None:
        self._vista = vista

    # --- secuencia -------------------------------------------------------------------------------

    def juzgar(self, v: VistaPack) -> str:
        """Por qué hay que rechazar el pack; vacío si está bien."""
        if v.formato != self._viene:
            return OTRO_FORMATO
        if v.cajas != self.cajas:
            return INCOMPLETO
        return "" if v.film else FILM_ROTO

    def ciclo(self):
        g = self.g
        while True:
            self._pasar("espera")
            while not self._viene:
                yield
            self._pasar("revisando")
            yield from self._hasta(lambda: self._vista is not None, g.a_camara, "el pack no llegó a la cámara")
            motivo = self.juzgar(self._vista)
            self.decisiones.append((self.t, motivo))
            self._pasar("rechazando" if motivo else "pasando")
            yield from self._hasta(lambda: self.haz, g.a_haz, "el pack no llegó al empujador")
            if not motivo:
                yield from self._hasta(lambda: not self.haz, g.largo, "el pack quedó frente al empujador")
                self._paso = self.avance
            else:
                yield from self._avanzar_hasta(self.avance, g.centrar - self.frenado)
                self._cinta(False)
                while self.vel > 0.0:
                    yield
                self.empujes.append(self.t)
                yield from self._esperar(g.t_empuje)
                while self.haz or self.delante:
                    yield from self._en_falla("el pack rechazado no salió de la cinta")
                self.rechazados += 1
                self._no_llega()
                self._cinta(True)
            self._viene, self._vista = "", None
