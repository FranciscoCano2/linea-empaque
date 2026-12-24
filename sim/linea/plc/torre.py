"""PLC de la torre de bandejas: cuatro bases sobre C2 donde el delta arma varios kits a la vez.

Cada base es un elevador corto con dos rieles, uno a cada costado de C2, que toman la bandeja por sus
alas. Arriba, el delta la llena; abajo, los rieles quedan por debajo de las alas y las bandejas de C2
pasan entre ellos sin tocarlos. No hace falta otro movimiento.

El cambio de una bandeja completa por una vacía:
  1. La base espera un **hueco** de C2 debajo, baja y deja el kit en la cinta.
  2. Sigue abajo mientras C2 se lleva el kit. Las que vienen de otras bases le pasan por encima.
  3. Cuando se detiene una **vacía** en su puesto, sube con ella.

Una base sin bandeja nunca espera arriba: al bajar, los rieles chocarían contra las alas de la que
esté debajo.

C2 avanza un puesto cuando alguna base necesita un hueco o una vacía que no tiene debajo, y solo con
todas las bases quietas. Del elevador entra lo que falta: por cada kit, un hueco y una vacía (ver `toca`).
"""

from __future__ import annotations

import math

HUECO, VACIA, KIT = "", "vacia", "kit"

ARRIBA, BAJANDO, ABAJO, SUBIENDO, FALLA = "arriba", "bajando", "abajo", "subiendo", "falla"


class Base:
    def __init__(self, puesto: int, arriba: bool = True):
        self.puesto = puesto                             # puesto de C2 que tiene debajo
        self.estado = ARRIBA if arriba else ABAJO
        self.completa = False                            # el delta terminó el kit y salió de arriba
        self.fin = 0.0                                   # s, cuándo termina el movimiento
        self.movimientos: list[tuple[float, int]] = []   # t, 1 sube o 0 baja


class Torre:
    """`puestos` es lo que hay en cada puesto de C2, del elevador hacia el SCARA."""

    def __init__(self, puestos: list[str], bases: list[int], t_mov: float, arriba: bool = True):
        if sorted(set(bases)) != sorted(bases) or not all(0 <= p < len(puestos) for p in bases):
            raise ValueError("cada base va sobre un puesto distinto de C2")
        self.puestos, self.t_mov = list(puestos), t_mov
        self.bases = [Base(p, arriba) for p in bases]
        self.t = 0.0
        self.cambios: list[tuple[float, float, int]] = []        # s en que se completó y en que hubo vacía, y la base
        self._completa_desde: dict[int, float] = {}
        self.motivo_falla = ""

    # --- lo que ve el resto de la línea ---------------------------------------------------

    def recibe(self, k: int) -> bool:
        """La base tiene una bandeja quieta arriba y le faltan cajas."""
        b = self.bases[k]
        return b.estado == ARRIBA and not b.completa

    @property
    def quieta(self) -> bool:
        """Ninguna base se mueve: C2 puede avanzar."""
        return all(b.estado in (ARRIBA, ABAJO) for b in self.bases)

    @property
    def pide_avance(self) -> bool:
        """Alguna base necesita lo que todavía no tiene debajo."""
        return any(self._necesita(b) not in (None, self.puestos[b.puesto]) for b in self.bases)

    @staticmethod
    def _necesita(b: Base) -> str | None:
        if b.estado == ARRIBA:
            return HUECO if b.completa else None
        return VACIA if b.estado == ABAJO else None

    @property
    def toca(self) -> str:
        """Lo que conviene que entre a C2 en el próximo avance: lo primero que le falta a una base y no viene
        ya en camino, desde la que hace más que espera. Si no falta nada, alterna."""
        libres = set(range(len(self.puestos)))
        esperan = sorted((self._completa_desde.get(k, math.inf), -b.puesto, k) for k, b in enumerate(self.bases)
                         if self._necesita(b) is not None)
        for _, _, k in esperan:
            b = self.bases[k]
            for que in (HUECO, VACIA) if b.estado == ARRIBA else (VACIA,):
                p = next((p for p in range(b.puesto, -1, -1) if p in libres and self.puestos[p] == que), None)
                if p is None:
                    return que
                libres.discard(p)
        return VACIA if self.puestos[0] == HUECO else HUECO

    # --- órdenes --------------------------------------------------------------------------

    def completar(self, k: int) -> None:
        """El delta avisa que terminó el kit de la base y que la ventosa ya está por arriba."""
        if not self.recibe(k):
            raise RuntimeError(f"t = {self.t:.3f} s: la base {k + 1} no estaba recibiendo cajas")
        self.bases[k].completa = True
        self._completa_desde[k] = self.t

    def avanzar(self, entra: str) -> str:
        """C2 empieza a avanzar un puesto. Devuelve lo que sale por el final."""
        if not self.quieta:
            raise RuntimeError(f"t = {self.t:.3f} s: C2 avanza con una base en movimiento")
        self.puestos.insert(0, entra)
        return self.puestos.pop()

    def vaciar(self, puesto: int) -> None:
        """El SCARA se llevó el kit de ese puesto: queda la bandeja vacía."""
        self.puestos[puesto] = VACIA

    def scan(self, t: float, c2_quieta: bool, en_rieles: list[bool], en_cinta: list[bool]) -> None:
        """Cada base tiene dos sensores: uno viaja con los rieles y ve si llevan una bandeja; el otro mira
        su puesto de C2. Si no ven lo que la base espera, queda en falla donde está, y C2 no avanza."""
        self.t = t
        for k, b in enumerate(self.bases):
            if b.estado in (BAJANDO, SUBIENDO):
                if t < b.fin:
                    continue
                if b.estado == BAJANDO:
                    if not en_cinta[k]:
                        self._fallar(b, f"la base {k + 1} bajó y la bandeja no quedó en C2")
                        continue
                    self.puestos[b.puesto], b.estado, b.completa = KIT, ABAJO, False
                else:
                    if not en_rieles[k]:
                        self._fallar(b, f"la base {k + 1} subió sin la bandeja")
                        continue
                    self.puestos[b.puesto], b.estado = HUECO, ARRIBA
                    if k in self._completa_desde:
                        self.cambios.append((self._completa_desde.pop(k), t, k))
            elif c2_quieta and b.estado != FALLA and self._necesita(b) == self.puestos[b.puesto]:
                sube = b.estado == ABAJO
                if en_cinta[k] != sube:
                    self._fallar(b, f"{'no hay' if sube else 'hay'} una bandeja debajo de la base {k + 1}")
                    continue
                b.estado, b.fin = SUBIENDO if sube else BAJANDO, t + self.t_mov
                b.movimientos.append((t, int(sube)))

    def _fallar(self, b: Base, motivo: str) -> None:
        b.estado, self.motivo_falla = FALLA, motivo
