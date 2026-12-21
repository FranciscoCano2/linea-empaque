"""Planificador del delta: qué caja tomar, cuándo usar el pulmón y cuándo avisar a C2.

Ve lo mismo que el PLC, no el simulador:
  - el rastreo de las cajas, con la pose de las cámaras 1, 2 y 3 y los encoders;
  - el sensor de vacío de la ventosa;
  - si C2 está quieta y lista para indexar.

Cada vez que el delta queda libre elige un movimiento completo: tomar una caja y dejarla.
Toma de C1 (en movimiento, o quieta en la cola y ya medida por la cámara 3) o del pulmón. Deja
en la bandeja o en el pulmón. En orden:
  1. **Una caja que falta en el kit:** de todas las que puede tomar, la que deja el kit antes.
     Las del pulmón tienen una ventaja chica, porque liberan lugar. Si la bandeja está
     indexando, sale igual y llega cuando la bandeja nueva está quieta.
  2. **Al pulmón:** si nada de lo que falta está al alcance y la cola, contando las cajas que
     vienen, llega cerca del borde de la zona, lleva al pulmón una que no hace falta. Prefiere
     el formato que menos hay en el pulmón.
  3. **Esperar:** si nada de eso se puede, espera un momento y vuelve a mirar. Si estaba
     apoyado sobre una caja, primero sube.

Una caja en movimiento solo se toma si el delta la levanta antes de que llegue a la cola (así
no se toma mientras frena contra la de adelante) y sin salir de la zona.

Cuando la tercera caja del kit queda en la bandeja y la ventosa ya subió por encima del kit,
avisa a C2: kit completo. En F2 el aviso va directo a C2; en F3 pasa por el PLC.

Todo sale de un plan de tramos (`Trayectoria`): el mismo universo da siempre el mismo plan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..cinematica.trayectoria import Limites, Marco, Recta, Seguimiento, Trayectoria, trasladar
from .rastreo import Pista, Rastreo

ESPERA_TOMA = 0.06       # s sobre la caja con vacío antes de subir (hace vacío)
RETROCESO = 0.0015       # m que se aparta la caja de la cola de la de adelante antes de subir
T_RETROCESO = 0.04       # s que tarda en apartarse
MARGEN_LLEGADA = 0.10    # s entre que la caja de la cola sube y llega a su lugar la que viene atrás
ESPERA_SUELTA = 0.04     # s sobre la caja sin vacío antes de subir (se rompe el vacío)
Z_ESPERA = 0.90          # m: donde espera el TCP cuando no tiene nada que hacer
MARGEN_ZONA = 0.03       # m hacia adentro del borde de la zona
MARGEN_COLA = 0.05       # s: la caja en movimiento tiene que estar arriba esto antes de llegar a la cola
BORDE_COLA = 0.15        # m: si la cola llega a esto del borde de la zona, se descarga al pulmón
VENTAJA_PULMON = 0.15    # s que se le descuentan a una toma del pulmón al elegir
VENTAJA_COLA = 0.30      # s que se le descuentan a una toma de la cola: solo sale de atrás para adelante
CASTIGO_REPETIDO = 0.3   # s que se le suman por cada caja del mismo formato que ya hay en el pulmón
PASO_ESPERA = 0.02       # s entre dos miradas cuando espera


@dataclass(frozen=True)
class Celda:
    """Lo que el planificador sabe de la celda del delta: medidas fijas, no el estado."""

    c1: object                                  # tramo de C1 (desde, direccion, largo, angulo, avance)
    v_c1: float                                 # m/s
    tope: float                                 # avance de la cara del tope en C1
    centro: np.ndarray                          # centro de la zona del delta
    radio: float
    z_cinta: float
    altos: dict[str, float]                     # alto de cada formato
    largos: dict[str, float]                    # largo a lo largo de la cinta
    lugares_pulmon: tuple[np.ndarray, ...]
    kit: dict[str, np.ndarray]                  # formato -> centro de su lugar en la bandeja quieta
    giro_bandeja: float                         # rad, hacia dónde avanza C2
    z_bandeja: float                            # cara de arriba de la bandeja
    duracion_indexado: float                    # s que tarda C2 en traer la bandeja siguiente
    reposo: tuple[float, float, float, float]   # x, y, z, giro del TCP al empezar


@dataclass(frozen=True)
class OrdenDelta:
    tcp: np.ndarray
    v_tcp: np.ndarray
    giro: float
    v_giro: float
    vacio: bool
    kit_completo: bool


@dataclass
class _Origen:
    tipo: str                    # c1 · pulmon
    formato: str
    marco: Marco
    z: float                     # TCP sobre la cara de arriba de la caja
    giro: float                  # giro de la caja en el mundo (= giro de la ventosa al tomarla)
    pista: Pista | None = None
    lugar: int = -1
    en_cola: bool = False


@dataclass
class _Plan:
    origen: _Origen
    destino: str                 # bandeja · pulmon
    lugar: int
    toma: object
    seguir: Seguimiento
    aparta: Recta | None
    llevar: object
    espera: float                # s que espera quieto antes de salir

    @property
    def fin(self) -> float:
        return self.llevar.t1 + ESPERA_SUELTA


def _envolver_medio(a: float) -> float:
    """Ángulo en [−π/2, π/2): las cajas son simétricas a 180°."""
    return (a + math.pi / 2) % math.pi - math.pi / 2


class Planificador:
    def __init__(self, celda: Celda, lim: Limites = Limites()):
        self.celda, self.lim = celda, lim
        self.formatos_kit = sorted(celda.kit)
        self.tray = Trayectoria(celda.reposo)
        self.libre = 0.0                                     # desde cuándo puede planear
        self.vacio_eventos: list[tuple[float, bool]] = []
        self.pendientes: list[tuple[float, str, _Plan]] = []
        self.pulmon: list[str | None] = [None] * len(celda.lugares_pulmon)
        self.en_kit: set[str] = set()
        self.bandeja_lista = 0.0                             # cuándo hay bandeja vacía quieta
        self.aviso = False                                   # kit completo, falta avisar a C2
        self.z_libre = celda.z_bandeja + max(celda.altos.values()) + 0.02
        c = celda
        lat = np.array([-c.c1.direccion[1], c.c1.direccion[0]])
        d_lat = float(np.dot(c.centro - c.c1.desde, lat))
        r = c.radio - MARGEN_ZONA
        self.s_entrada = c.c1.avance(c.centro) - math.sqrt(max(r * r - d_lat * d_lat, 0.0))
        self.ocioso = 0.0
        self.registro: list[dict] = []
        self.contadores = {"kits": 0, "tomas": 0, "tomas_fallidas": 0, "de_cola": 0, "en_movimiento": 0,
                           "del_pulmon": 0, "al_pulmon": 0, "pulmon_max": 0, "cola_mas_alla_del_borde": 0}

    # --- scan --------------------------------------------------------------------------------

    def __call__(self, t: float, rastreo: Rastreo, vacio: bool, c2_lista: bool) -> OrdenDelta:
        while self.pendientes and self.pendientes[0][0] <= t + 1e-12:
            _, tipo, plan = self.pendientes.pop(0)
            self._cumplir(tipo, plan, rastreo, vacio)
        kit_completo = False
        if self.aviso and c2_lista and self.tray.estado(t)[0][2] >= self.z_libre:
            kit_completo, self.aviso = True, False
            self.en_kit = set()
            self.bandeja_lista = t + self.celda.duracion_indexado + 0.05
            self.contadores["kits"] += 1
        if t >= self.libre - 1e-12:
            self._planear(t, rastreo)
        p, v, psi = self.tray.estado(t)
        h = 1e-4
        w = (self.tray.estado(t + h)[2] - self.tray.estado(t - h)[2]) / (2 * h)
        vac = False
        for tv, on in self.vacio_eventos:
            if tv > t + 1e-12:
                break
            vac = on
        return OrdenDelta(p, v, psi, w, vac, kit_completo)

    def _cumplir(self, tipo: str, plan: _Plan, rastreo: Rastreo, vacio: bool) -> None:
        o = plan.origen
        if tipo == "toma":
            if not vacio:
                self.contadores["tomas_fallidas"] += 1
                plan.origen.tipo = "fallida"
                return
            self.contadores["tomas"] += 1
            if o.pista is not None and o.pista in rastreo.pistas:
                rastreo.quitar(o.pista)
            if o.tipo == "pulmon":
                self.pulmon[o.lugar] = None
        elif tipo == "suelta" and o.tipo != "fallida":
            if plan.destino == "bandeja":
                self.en_kit.add(o.formato)
                if self.en_kit >= set(self.formatos_kit):
                    self.aviso = True
            else:
                self.pulmon[plan.lugar] = o.formato
                self.contadores["pulmon_max"] = max(self.contadores["pulmon_max"],
                                                    sum(f is not None for f in self.pulmon))

    # --- planear -----------------------------------------------------------------------------

    def _planear(self, t: float, rastreo: Rastreo) -> None:
        pos, psi = self.tray.final()
        c = self.celda
        if self.aviso and pos[2] < Z_ESPERA - 1e-6:
            # con el kit completo, sube antes que nada: C2 no indexa con la ventosa sobre el kit
            self._subir(t, pos, psi)
            return
        cola, tope_cola = self._cola_prevista(rastreo)
        self._en_c1 = [pi for pi in rastreo.pistas if 0.0 <= c.c1.avance(pi.p) <= c.tope]
        if tope_cola < self.s_entrada:
            self.contadores["cola_mas_alla_del_borde"] += 1
        faltan = [] if self.aviso else [f for f in self.formatos_kit if f not in self.en_kit]
        origenes = self._origenes(t, rastreo)

        mejor, puntos = None, math.inf
        for o in origenes:
            if o.formato not in faltan:
                continue
            plan = self._armar(t, pos, psi, o, "bandeja", -1, cola)
            if plan is None:
                continue
            pts = plan.fin - (VENTAJA_PULMON if o.tipo == "pulmon" else VENTAJA_COLA if o.en_cola else 0.0)
            if pts < puntos:
                mejor, puntos = plan, pts
        libres = [k for k, f in enumerate(self.pulmon) if f is None]
        if mejor is None and libres and tope_cola < self.s_entrada + BORDE_COLA:
            for o in origenes:
                if o.tipo != "c1":
                    continue
                lugar = min(libres, key=lambda k: float(np.linalg.norm(c.lugares_pulmon[k] - o.marco.en(t))))
                plan = self._armar(t, pos, psi, o, "pulmon", lugar, cola)
                if plan is None:
                    continue
                pts = plan.fin + CASTIGO_REPETIDO * sum(f == o.formato for f in self.pulmon)
                if pts < puntos:
                    mejor, puntos = plan, pts
        if mejor is None:
            if pos[2] < Z_ESPERA - 1e-6:
                self._subir(t, pos, psi)
            else:
                self.ocioso += PASO_ESPERA
                self.libre = t + PASO_ESPERA
            return
        self._ejecutar(mejor)

    def _subir(self, t: float, pos, psi: float) -> None:
        m = Marco.quieto(float(pos[0]), float(pos[1]))
        sube = min(self.lim.despegue, self.lim.z_paso - pos[2])
        tr = trasladar(t, m, float(pos[2]), psi, m, Z_ESPERA, psi, self.lim, despegue=(sube, 0.0))
        self.tray.agregar(tr)
        self.libre = tr.t1

    def _origenes(self, t: float, rastreo: Rastreo) -> list[_Origen]:
        c = self.celda
        out = []
        for k, f in enumerate(self.pulmon):
            if f is not None:
                lp = c.lugares_pulmon[k]
                out.append(_Origen("pulmon", f, Marco.quieto(float(lp[0]), float(lp[1])), c.z_cinta + c.altos[f],
                                   0.0, lugar=k))
        v = c.v_c1 * np.asarray(c.c1.direccion, dtype=float)
        for pi in rastreo.pistas:
            if pi.aceptada is not True or not pi.vista_c1:
                continue
            s = c.c1.avance(pi.p)
            if not (0.0 <= s <= c.tope):
                continue
            if pi.quieta and not rastreo.medida_en_cola(pi):
                continue                         # quieta, pero la cámara 3 todavía no la midió
            en_cola = rastreo.medida_en_cola(pi)
            if en_cola and not self._ultima_de_la_cola(pi, rastreo):
                continue                         # en medio de la cola: la empujan las de atrás
            marco = Marco(pi.p.copy(), np.zeros(2) if en_cola else v.copy(), t)
            out.append(_Origen("c1", pi.formato, marco, c.z_cinta + c.altos[pi.formato],
                               c.c1.angulo + pi.giro, pista=pi, en_cola=en_cola))
        return out

    def _ultima_de_la_cola(self, pi, rastreo: Rastreo) -> bool:
        """Si ninguna caja quieta está pegada atrás: la de la cola que se puede tomar sin
        arrastrar a otra al subir (la de adelante la suelta el retroceso)."""
        c = self.celda
        s = c.c1.avance(pi.p)
        for otra in rastreo.pistas:
            if otra is pi or not otra.quieta:
                continue
            so = c.c1.avance(otra.p)
            if so < s and s - pi.largo / 2 - (so + otra.largo / 2) < 0.005:
                return False
        return True

    def _cola_prevista(self, rastreo: Rastreo) -> tuple[dict[int, float], float]:
        """Dónde se va a detener cada caja de C1 (avance de su centro) si nadie la toma, y
        hasta dónde llega la cola así formada."""
        c = self.celda
        sobre = sorted((pi for pi in rastreo.pistas if 0.0 <= c.c1.avance(pi.p) <= c.tope),
                       key=lambda pi: -c.c1.avance(pi.p))
        limite, parada = c.tope, {}
        for pi in sobre:
            s = c.c1.avance(pi.p) if pi.quieta else limite - pi.largo / 2
            parada[pi.id] = s
            limite = s - pi.largo / 2
        return parada, limite

    def _en_zona(self, p) -> bool:
        return float(np.linalg.norm(np.asarray(p) - self.celda.centro)) <= self.celda.radio - MARGEN_ZONA

    def _armar(self, t: float, pos, psi: float, o: _Origen, destino: str, lugar: int,
               cola: dict[int, float]) -> _Plan | None:
        c, lim = self.celda, self.lim
        desde = Marco.quieto(float(pos[0]), float(pos[1]))
        z0 = float(pos[2])
        sube = 0.0 if z0 >= Z_ESPERA - 1e-6 else lim.despegue
        if destino == "bandeja":
            hacia = c.kit[o.formato]
            z1 = c.z_bandeja + c.altos[o.formato]
            giro_final = c.giro_bandeja
            llegar = self.bandeja_lista
        else:
            hacia = c.lugares_pulmon[lugar]
            z1 = c.z_cinta + c.altos[o.formato]
            giro_final = 0.0
            llegar = -math.inf
        hacia_m = Marco.quieto(float(hacia[0]), float(hacia[1]))
        psi1 = o.giro + _envolver_medio(giro_final - o.giro)
        t0 = t
        for _ in range(4):
            toma = trasladar(t0, desde, z0, psi, o.marco, o.z, o.giro, lim, despegue=(sube, lim.despegue))
            seguir = Seguimiento(toma.t1, toma.t1 + ESPERA_TOMA, o.marco, o.z, o.giro)
            aparta, sale, t_sale = None, o.marco, seguir.t1
            if o.en_cola:
                # se aparta de la de adelante antes de subir: si no, el roce la levanta
                p0 = o.marco.en(seguir.t1)
                p1 = p0 - RETROCESO * np.asarray(c.c1.direccion, dtype=float)
                aparta = Recta(seguir.t1, seguir.t1 + T_RETROCESO, tuple(p0), tuple(p1), o.z, o.giro)
                sale, t_sale = Marco.quieto(float(p1[0]), float(p1[1])), aparta.t1
            llevar = trasladar(t_sale, sale, o.z, o.giro, hacia_m, z1, psi1, lim)
            if llevar.t1 >= llegar - 1e-9:
                break
            t0 += llegar - llevar.t1
        else:
            return None
        if o.tipo == "c1" and not o.en_cola:
            # en movimiento: dentro de la zona hasta que deja de seguirla, y arriba antes de la cola
            if not (self._en_zona(o.marco.en(toma.t1)) and self._en_zona(o.marco.en(llevar.t_h0))):
                return None
            s_ahora = c.c1.avance(o.pista.p)
            llega_cola = t + (cola.get(o.pista.id, c.tope) - s_ahora) / c.v_c1
            if llevar.t_h0 > llega_cola - MARGEN_COLA:
                return None
        elif not self._en_zona(o.marco.en(toma.t1)):
            return None
        elif o.en_cola and not self._libre_atras(t, o, llevar, cola):
            return None
        return _Plan(o, destino, lugar, toma, seguir, aparta, llevar, t0 - t)

    def _libre_atras(self, t: float, o: _Origen, llevar, cola: dict[int, float]) -> bool:
        """Que la caja que viene por C1 no llegue a la que se toma de la cola antes de que suba."""
        c = self.celda
        s = c.c1.avance(o.pista.p) - RETROCESO
        t_arriba = llevar.t_h0                   # ya subió el despegue
        for pi in self._en_c1:
            if pi is o.pista or pi.quieta:
                continue
            so = c.c1.avance(pi.p)
            if so < s:
                llega = t + (s - o.pista.largo / 2 - (so + pi.largo / 2)) / c.v_c1
                if llega < t_arriba + MARGEN_LLEGADA:
                    return False
        return True

    def _ejecutar(self, plan: _Plan) -> None:
        o = plan.origen
        self.ocioso += plan.espera
        self.tray.agregar(plan.toma)
        self.tray.agregar(plan.seguir)
        if plan.aparta is not None:
            self.tray.agregar(plan.aparta)
        self.tray.agregar(plan.llevar)
        self.vacio_eventos += [(plan.toma.t1, True), (plan.llevar.t1, False)]
        self.pendientes += [(plan.seguir.t1 - 0.0015, "toma", plan), (plan.llevar.t1, "suelta", plan)]
        self.pendientes.sort(key=lambda x: x[0])
        self.libre = plan.fin
        if o.tipo == "pulmon":
            self.contadores["del_pulmon"] += 1
        elif o.en_cola:
            self.contadores["de_cola"] += 1
        else:
            self.contadores["en_movimiento"] += 1
        if plan.destino == "pulmon":
            self.contadores["al_pulmon"] += 1
        self.registro.append({
            "t": plan.toma.t0 - plan.espera, "origen": o.tipo, "en_cola": o.en_cola, "formato": o.formato,
            "pista": o.pista.id if o.pista is not None else None,
            "caja_id": o.pista.caja_id if o.pista is not None else None,
            "destino": plan.destino, "lugar": plan.lugar, "t_toma": plan.toma.t1, "t_suelta": plan.llevar.t1,
        })
