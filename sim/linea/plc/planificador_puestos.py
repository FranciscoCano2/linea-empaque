"""Planificador del delta con varios puestos: arma un kit en cada uno, en cualquier orden.

Ve y se mueve igual que el de una sola bandeja (`planificador.Planificador`). Lo que cambia es dónde deja:
cada kit lleva una caja por lugar y en cada lugar sirve cualquiera de sus formatos, así que una caja puede ir a
cualquier puesto que esté recibiendo y tenga ese lugar vacío. Cada vez que queda libre:
  1. **A un puesto:** de todas las cajas que puede tomar y todos los puestos donde sirven, el movimiento que
     termina antes. Los kits más avanzados tienen una ventaja chica: completar uno libera un puesto.
  2. **Al retorno:** si ninguna sirve y C1 está llena en su alcance, como siempre.
  3. **Esperar.**

Cuando un kit se completa y la ventosa ya subió, avisa al PLC de las bandejas y sigue con otro puesto.
"""

from __future__ import annotations

import math

import numpy as np

from .acumulacion import Acumulacion
from .bandejas import Circuito
from .planificador import PASO_ESPERA, Celda, Planificador
from .rastreo import Rastreo
from .retorno import Retorno

VENTAJA_AVANZADO = 0.12  # s que se le descuentan a una toma por cada caja que ya tiene su kit


class PlanificadorPuestos(Planificador):
    """`grupos`: qué formatos van en cada lugar del kit. `centros`: el de cada puesto. En `celda.kit`, los lugares
    van respecto del centro de la bandeja."""

    def __init__(self, celda: Celda, acum: Acumulacion, circuito: Circuito, grupos: tuple[tuple[str, ...], ...],
                 centros: list[np.ndarray], retorno: Retorno | None = None):
        super().__init__(celda, acum, retorno=retorno)
        self.circuito = circuito
        self.grupos = grupos
        self.lugar_de = {f: n for n, g in enumerate(grupos) for f in g}
        self._avance = np.array([math.cos(celda.giro_bandeja), math.sin(celda.giro_bandeja)])
        self.destinos = [{f: c + s for f, s in celda.kit.items()} for c in centros]
        self.puestos: list[dict[int, str]] = [{} for _ in centros]       # por puesto: lugar -> formato que ya tiene
        self.avisos: list[int] = []                      # puestos con el kit completo, a la espera de que suba la ventosa
        self.completados: list[int] = []                 # los que se avisaron en este scan

    def abiertos(self) -> list[int]:
        """Los puestos donde se puede dejar una caja."""
        return [k for k, p in enumerate(self.circuito.recibidores) if p.recibe and k not in self.avisos]

    def faltan(self, k: int) -> list[str]:
        return [f for n, g in enumerate(self.grupos) if n not in self.puestos[k] for f in g]

    def _avisar(self, t: float) -> None:
        self.completados = []
        if self.avisos and self.tray.estado(t)[0][2] >= self.z_libre:
            self.completados, self.avisos = self.avisos, []
            for k in self.completados:
                self._completar(k)
                self.contadores["kits"] += 1
        self.aviso = bool(self.avisos)

    def _completar(self, k: int) -> None:
        self.circuito.recibidores[k].completar(len(self.grupos))
        self.puestos[k] = {}

    def esperadas(self, k: int) -> list[tuple[str, float, float, float]]:
        """De la bandeja recién completada en ese puesto: formato, lugar en la bandeja (m) y giro de cada caja."""
        return [(f, float(np.dot(s, self._avance)), 0.0, 0.0) for f, s in self.celda.kit.items()]

    def __call__(self, t: float, rastreo: Rastreo, vacio: bool, c2_arranco: bool = False):
        self._avisar(t)
        return super().__call__(t, rastreo, vacio, False)

    def _en_bandeja(self, formato: str, lugar: int, pieza) -> tuple[np.ndarray, float, float]:
        return self.destinos[lugar][formato], self.celda.giro_bandeja, -math.inf

    def _dejada(self, plan) -> None:
        kit, formato = self.puestos[plan.lugar], plan.origen.formato
        kit[self.lugar_de[formato]] = formato
        if len(kit) == len(self.grupos):
            self.avisos.append(plan.lugar)
            self.aviso = True

    def _planear(self, t: float, rastreo: Rastreo) -> None:
        pos, psi = self.tray.final()
        self._prevision = None
        lleno = all(self.acum.e.cuenta[k] > 0 for k in self.zonas_alcance)
        if lleno:
            self.contadores["alcance_lleno"] += 1
        abiertos = self.abiertos()
        faltan = {k: set(self.faltan(k)) for k in abiertos}
        sirven = [f for f in self.celda.altos if any(f in v for v in faltan.values())]
        mejor, puntos = None, math.inf
        for o in self._de_c1(t, rastreo, sirven):
            for k in abiertos:
                if o.formato not in faltan[k]:
                    continue
                plan = self._armar(t, pos, psi, o, "bandeja", k)
                if plan is not None and (pts := plan.fin - VENTAJA_AVANZADO * len(self.puestos[k])) < puntos:
                    mejor, puntos = plan, pts
        if self.retorno is not None:
            # urge un lugar del que no hay ninguna caja en la línea: cualquiera de sus formatos lo llena
            hay = {self.lugar_de[pi.formato] for pi in rastreo.pistas if pi.aceptada and pi.formato in self.lugar_de}
            self.retorno.mirar({f for f in sirven if self.lugar_de[f] not in hay}, mejor is None and lleno)
            if mejor is None and lleno and abiertos:
                self._desviar(t, rastreo, sirven)
        if mejor is not None:
            self._ejecutar(mejor)
        elif pos[2] < self.celda.z_espera - 1e-6:
            self._subir(t, pos, psi)
        else:
            self.ocioso += PASO_ESPERA
            self.libre = t + PASO_ESPERA

    def esperados(self) -> list[str]:
        """Los formatos que le sirven a algún puesto abierto."""
        abiertos = self.abiertos()
        return [f for n, g in enumerate(self.grupos) if any(n not in self.puestos[k] for k in abiertos) for f in g]
