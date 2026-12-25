"""Planificador del delta con bandejas rompecabezas: arma varias a la vez, cada una con el dibujo que permiten las
cajas que van llegando.

Ve, se mueve y desvía cajas igual que el de los kits (`planificador_puestos.PlanificadorPuestos`). Lo que cambia es
qué puede ir a cada bandeja: lo dice la regla del universo (`optimizador/rompecabezas.py`). Cada vez que queda libre
compara todas las cajas que puede tomar con todas las bandejas abiertas y elige la que más acerca a completar una,
descontando lo que tarda cada movimiento.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np

from ..optimizador.rompecabezas import REGLAS, VACIA, Estado, Pieza, Tablero
from .acumulacion import Acumulacion
from .bandejas import Circuito
from .planificador import PASO_ESPERA, Celda, _envolver_medio
from .planificador_puestos import PlanificadorPuestos
from .rastreo import Rastreo
from .retorno import Retorno

PESO_TIEMPO = 1.0        # cajas de ganancia que se descuentan por cada segundo que tarda el movimiento


class PlanificadorRompecabezas(PlanificadorPuestos):
    def __init__(self, celda: Celda, acum: Acumulacion, circuito: Circuito, tablero: Tablero, modulo: float, regla: str,
                 centros: list[np.ndarray], retorno: Retorno | None = None):
        super().__init__(celda, acum, circuito, (), centros, retorno)
        self.tablero, self.modulo, self.regla, self.centros = tablero, modulo, REGLAS[regla](tablero), centros
        self.formatos = [f for f, _, _ in tablero.formatos]
        # hasta que la bandeja sale, sus cajas en el orden en que las dejó
        self.armadas: list[list[Pieza]] = [[] for _ in centros]
        self.estados = [VACIA] * len(centros)
        self.salidas: list[list[Pieza]] = [[] for _ in centros]      # la última que salió de cada puesto
        self.sin_completar = 0                           # bandejas que salieron con lugares libres
        # lo que muestra la HMI, en tiempo de máquina: (t, puesto, pieza) al dejar una caja, y (t, puesto) al salir la bandeja
        self.dejadas: list[tuple[float, int, Pieza]] = []
        self.salieron: list[tuple[float, int]] = []

    def _completar(self, k: int) -> None:
        self.circuito.recibidores[k].completar(self.estados[k].ocupados.bit_count())
        self.salidas[k], self.armadas[k], self.estados[k] = self.armadas[k], [], VACIA
        self.salieron.append((self.circuito.recibidores[k].t, k))

    def _giro(self, p: Pieza) -> float:
        return math.pi / 2 if p.girada else 0.0

    def esperadas(self, k: int) -> list[tuple[str, float, float, float]]:
        return [(p.formato, *self.tablero.centro(p, self.modulo), self._giro(p)) for p in self.salidas[k]]

    def _en_bandeja(self, formato: str, lugar: int, pieza: Pieza) -> tuple[np.ndarray, float, float]:
        x, y = self.tablero.centro(pieza, self.modulo)
        ax, ay = self._avance
        return self.centros[lugar] + np.array([x * ax - y * ay, x * ay + y * ax]), _envolver_medio(self.celda.giro_bandeja + self._giro(pieza)), -math.inf

    def _dejada(self, plan) -> None:
        k, e = plan.lugar, self.estados[plan.lugar]
        self.armadas[k].append(plan.pieza)
        self.dejadas.append((plan.llevar.t1, k, plan.pieza))
        self.estados[k] = Estado(e.ocupados | plan.pieza.mascara, e.cajas + 1)
        if self.regla.terminada(self.estados[k]):
            self.avisos.append(k)
            self.aviso = True

    def _al_alcance(self, rastreo: Rastreo) -> Counter:
        """Cuántas cajas aceptadas de cada formato hay sobre C1 en la zona del delta."""
        c1 = self.celda.c1
        return Counter(pi.formato for pi in rastreo.pistas
                       if pi.aceptada is True and pi.vista_c1 and self.s_entrada <= c1.avance(pi.p) <= self.celda.tope)

    def _planear(self, t: float, rastreo: Rastreo) -> None:
        pos, psi = self.tray.final()
        self._prevision = None
        lleno = all(self.acum.e.cuenta[k] > 0 for k in self.zonas_alcance)
        if lleno:
            self.contadores["alcance_lleno"] += 1
        abiertos, hay = self.abiertos(), self._al_alcance(rastreo)
        lugares = {(f, k): u for f in self.formatos for k in abiertos if (u := self.regla.ubicar(f, self.estados[k], hay)) is not None}
        sirven = [f for f in self.formatos if any((f, k) in lugares for k in abiertos)]
        mejor, puntos = None, -math.inf
        for o in self._de_c1(t, rastreo, sirven):
            for k in abiertos:
                if (u := lugares.get((o.formato, k))) is None:
                    continue
                plan = self._armar(t, pos, psi, o, "bandeja", k, u[1])
                if plan is not None and (pts := u[0] - PESO_TIEMPO * (plan.fin - t)) > puntos:
                    mejor, puntos = plan, pts
        if mejor is None and lleno and abiertos and not any(f in sirven for f in hay):
            # ninguna de las que hay a mano entra: según la regla, sale una como esté
            if (i := self.regla.soltar([self.estados[k] for k in abiertos])) is not None:
                self.avisos.append(abiertos[i])
                self.aviso = True
                self.sin_completar += 1
        if self.retorno is not None:
            # urge un formato que serviría y no está en la línea, si tampoco hay otro que sirva
            en_linea = {pi.formato for pi in rastreo.pistas if pi.aceptada}
            self.retorno.mirar(set() if en_linea & set(sirven) else set(sirven), mejor is None and lleno)
            if mejor is None and lleno and abiertos and not self.avisos:
                self._desviar(t, rastreo, sirven)
        if mejor is not None:
            self._ejecutar(mejor)
        elif pos[2] < self.celda.z_espera - 1e-6:
            self._subir(t, pos, psi)
        else:
            self.ocioso += PASO_ESPERA
            self.libre = t + PASO_ESPERA

    def esperados(self) -> list[str]:
        abiertos = self.abiertos()
        return [f for f in self.formatos if any(self.regla.sirve(f, self.estados[k]) for k in abiertos)]
