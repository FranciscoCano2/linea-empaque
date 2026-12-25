"""Planificador del delta: qué caja tomar, cuándo usar el pulmón y cuándo avisar a C2.

Ve lo mismo que el PLC, no el simulador:
  - el rastreo de las cajas, con la pose de las cámaras 1, 2 y 3 y los encoders;
  - el PLC de las zonas de C1 (cuentas, sensores y motores), para prever cómo se van a mover;
  - el sensor de vacío de la ventosa;
  - si C2 arrancó con el kit. Cuándo arranca lo decide el PLC de C2 (`estaciones.IndexadoC2`).

Cada vez que el delta queda libre elige un movimiento completo: tomar una caja y dejarla.
Toma de C1 o del pulmón; deja en la bandeja o en el pulmón. En orden:
  1. **Una caja que falta en el kit:** de todas las que puede tomar, la que deja el kit antes.
     Las del pulmón tienen una ventaja chica, porque liberan lugar. Si la bandeja está
     indexando, sale igual y llega cuando la bandeja nueva está quieta.
  2. **Al retorno:** si nada de lo que falta está al alcance y todas las zonas de C1 al
     alcance del delta están ocupadas, manda al retorno la caja quieta de la última zona, si no
     hace falta para el kit, y espera a que avancen las de atrás. El desvío no ocupa al delta.
     En cada mirada le dice al retorno si tiene que devolver cajas (`Retorno.mirar`).
  2b. **Al pulmón:** si no se puede desviar (el retorno está ocupado o la última no sobra),
     lleva al pulmón una que no hace falta. Prefiere el formato que menos hay en el pulmón, y
     no guarda más de `TOPE_PULMON` cajas de un formato.
  3. **Esperar:** si nada de eso se puede, espera un momento y vuelve a mirar. Si estaba
     apoyado sobre una caja, primero sube.

C1 acumula sin presión: las cajas quietas no se tocan, así que se puede tomar cualquiera. De
C1 se toma una caja que va a velocidad constante desde ahora hasta que el delta la levanta:
en marcha (siguiéndola, sin salir de la zona) o quieta y ya medida por la cámara 3. Cuándo
arranca o frena cada zona lo dice la previsión del PLC de las zonas.

Cuando la tercera caja del kit queda en la bandeja y la ventosa ya subió por encima del kit,
avisa a C2: kit completo. En F2 el aviso va directo a C2; en F3 pasa por el PLC.

Todo sale de un plan de tramos (`Trayectoria`): el mismo universo da siempre el mismo plan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..cinematica.trayectoria import Limites, Marco, Seguimiento, Trayectoria, trasladar
from .acumulacion import Acumulacion
from .rastreo import Pista, Rastreo
from .retorno import CajaRetorno, Retorno

ESPERA_TOMA = 0.06       # s sobre la caja con vacío antes de subir (hace vacío)
ESPERA_SUELTA = 0.04     # s sobre la caja sin vacío antes de subir (se rompe el vacío)
Z_ESPERA = 0.045         # m sobre un kit en la bandeja: donde espera el TCP cuando no tiene nada que hacer
MARGEN_ZONA = 0.03       # m hacia adentro del borde de la zona
MARGEN_CAMBIO = 0.05     # s: la caja tiene que estar arriba esto antes de que su zona arranque o frene
HORIZONTE = 2.5          # s de previsión de las zonas de C1
VENTAJA_PULMON = 0.15    # s que se le descuentan a una toma del pulmón al elegir
CASTIGO_REPETIDO = 0.3   # s que se le suman por cada caja del mismo formato que ya hay en el pulmón
PASO_ESPERA = 0.02       # s entre dos miradas cuando espera
TOPE_PULMON = 2          # cajas de un mismo formato que guarda el pulmón como mucho
TORCIDA = math.radians(5)   # desde este giro, una caja ocupa a lo largo de C1 más que su largo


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
    anchos: dict[str, float]                    # ancho de cada formato
    lugares_pulmon: tuple[np.ndarray, ...]
    kit: dict[str, np.ndarray]                  # formato -> centro de su lugar en la bandeja quieta
    giro_bandeja: float                         # rad, hacia dónde avanza C2
    z_bandeja: float                            # cara de arriba de la bandeja
    duracion_indexado: float                    # s que tarda C2 en traer la bandeja siguiente

    @property
    def z_espera(self) -> float:
        return round(self.z_bandeja + max(self.altos.values()) + Z_ESPERA, 6)

    @property
    def reposo(self) -> tuple[float, float, float, float]:
        """x, y, z y giro del TCP al empezar."""
        return float(self.centro[0]), float(self.centro[1]), self.z_espera, 0.0


@dataclass(frozen=True)
class OrdenDelta:
    tcp: np.ndarray
    v_tcp: np.ndarray
    giro: float
    v_giro: float
    vacio: bool


@dataclass
class _Origen:
    tipo: str                    # c1 · pulmon
    formato: str
    marco: Marco
    z: float                     # TCP sobre la cara de arriba de la caja
    giro: float                  # giro de la caja en el mundo (= giro de la ventosa al tomarla)
    pista: Pista | None = None
    lugar: int = -1
    quieta: bool = False         # quieta en una zona de C1 (si no, en marcha)
    hasta: float = math.inf      # hasta cuándo sigue en marcha o quieta, según la previsión


@dataclass
class _Plan:
    origen: _Origen
    destino: str                 # bandeja · pulmon
    lugar: int
    toma: object
    seguir: Seguimiento
    llevar: object
    espera: float                # s que espera quieto antes de salir
    pieza: object = None         # con el rompecabezas, qué módulos de la bandeja ocupa

    @property
    def fin(self) -> float:
        return self.llevar.t1 + ESPERA_SUELTA


def _envolver_medio(a: float) -> float:
    """Ángulo en [−π/2, π/2): las cajas son simétricas a 180°."""
    return (a + math.pi / 2) % math.pi - math.pi / 2


class Planificador:
    def __init__(self, celda: Celda, acum: Acumulacion, lim: Limites | None = None, retorno: Retorno | None = None):
        self.celda, self.acum, self.retorno = celda, acum, retorno
        self.lim = lim if lim is not None else Limites.para_cajas_de(max(celda.altos.values()), celda.z_bandeja)
        self.formatos_kit = sorted(celda.kit)
        self.tray = Trayectoria(celda.reposo)
        self.libre = 0.0                                     # desde cuándo puede planear
        self.vacio_eventos: list[tuple[float, bool]] = []    # en orden de tiempo
        self._k_vacio = 0                                    # cuántos de esos eventos ya pasaron
        self.vacio = False                                   # orden de vacío de este scan
        self.pendientes: list[tuple[float, str, _Plan]] = []
        self.pulmon: list[str | None] = [None] * len(celda.lugares_pulmon)
        self.en_kit: set[str] = set()
        self.bandeja_lista = 0.0                             # cuándo hay bandeja vacía quieta
        self.aviso = False                                   # kit completo, falta que C2 se lo lleve
        self._tarea = (0.0, 0.0, "")                         # (desde, hasta, qué) del movimiento en curso
        self.z_libre = celda.z_bandeja + max(celda.altos.values()) + 0.02
        c = celda
        lat = np.array([-c.c1.direccion[1], c.c1.direccion[0]])
        d_lat = float(np.dot(c.centro - c.c1.desde, lat))
        r = c.radio - MARGEN_ZONA
        self.s_entrada = c.c1.avance(c.centro) - math.sqrt(max(r * r - d_lat * d_lat, 0.0))
        # zonas al alcance: una caja que se detiene al final de la zona queda dentro de la del delta
        largo_max = max(c.largos.values())
        self.zonas_alcance = [k for k, p in enumerate(acum.pos) if p - largo_max / 2 >= self.s_entrada]
        self.ocioso = 0.0
        self.registro: list[dict] = []
        self.contadores = {"kits": 0, "tomas": 0, "tomas_fallidas": 0, "quietas": 0, "en_movimiento": 0,
                           "del_pulmon": 0, "al_pulmon": 0, "pulmon_max": 0, "alcance_lleno": 0, "al_retorno": 0}

    # --- scan --------------------------------------------------------------------------------

    def kit_listo(self, t: float) -> bool:
        """Señal para C2: la bandeja tiene el kit completo y la ventosa ya está por arriba."""
        return self.aviso and self.tray.estado(t)[0][2] >= self.z_libre

    def tarea_en(self, t: float) -> str | None:
        """Qué está haciendo, si se está moviendo o tomando."""
        desde, hasta, que = self._tarea
        return que if desde - 1e-12 <= t < hasta else None

    def con_plan(self, t: float) -> bool:
        """Ya eligió una caja y espera para salir."""
        return t < self._tarea[0]

    def __call__(self, t: float, rastreo: Rastreo, vacio: bool, c2_arranco: bool) -> OrdenDelta:
        """`c2_arranco`: C2 empezó a llevarse el kit en este scan."""
        while self.pendientes and self.pendientes[0][0] <= t + 1e-12:
            _, tipo, plan = self.pendientes.pop(0)
            self._cumplir(t, tipo, plan, rastreo, vacio)
        if c2_arranco:
            self.aviso = False
            self.en_kit = set()
            self.bandeja_lista = t + self.celda.duracion_indexado + 0.05
            self.contadores["kits"] += 1
        if t >= self.libre - 1e-12:
            self._planear(t, rastreo)
        p, v, psi = self.tray.estado(t)
        h = 1e-4
        w = (self.tray.giro(t + h) - self.tray.giro(t - h)) / (2 * h)
        while self._k_vacio < len(self.vacio_eventos) and self.vacio_eventos[self._k_vacio][0] <= t + 1e-12:
            self._k_vacio += 1
        vac = self.vacio = self._k_vacio > 0 and self.vacio_eventos[self._k_vacio - 1][1]
        return OrdenDelta(p, v, psi, w, vac)

    def _cumplir(self, t: float, tipo: str, plan: _Plan, rastreo: Rastreo, vacio: bool) -> None:
        o = plan.origen
        if tipo == "toma":
            if not vacio:
                self.contadores["tomas_fallidas"] += 1
                plan.origen.tipo = "fallida"
                return
            self.contadores["tomas"] += 1
            if o.pista is not None and o.pista in rastreo.pistas:
                # la caja sale de su zona de C1: el PLC de las zonas lo tiene que saber
                self.acum.retirar(t, *self._extremos(o.pista), en_marcha=not o.quieta)
                rastreo.quitar(o.pista)
            if o.tipo == "pulmon":
                self.pulmon[o.lugar] = None
        elif tipo == "suelta" and o.tipo != "fallida":
            if plan.destino == "bandeja":
                self._dejada(plan)
            else:
                self.pulmon[plan.lugar] = o.formato
                self.contadores["pulmon_max"] = max(self.contadores["pulmon_max"],
                                                    sum(f is not None for f in self.pulmon))

    def _dejada(self, plan: _Plan) -> None:
        self.en_kit.add(plan.origen.formato)
        if self.en_kit >= set(self.formatos_kit):
            self.aviso = True

    def _extremos(self, pi: Pista) -> tuple[float, float]:
        """Dónde empieza y dónde termina la caja en la recta de C1. Una de canto es angosta: girada
        tapa sensores que derecha no tapa, y sin contarlo parece que su zona estuviera por arrancar."""
        s, medio = self.celda.c1.avance(pi.p), pi.largo / 2
        if abs(pi.giro) > TORCIDA:
            medio = (pi.largo * abs(math.cos(pi.giro)) + self.celda.anchos[pi.formato] * abs(math.sin(pi.giro))) / 2
        return s - medio, s + medio

    # --- planear -----------------------------------------------------------------------------

    def _planear(self, t: float, rastreo: Rastreo) -> None:
        pos, psi = self.tray.final()
        c = self.celda
        if self.aviso and pos[2] < c.z_espera - 1e-6:
            # con el kit completo, sube antes que nada: C2 no indexa con la ventosa sobre el kit
            self._subir(t, pos, psi)
            return
        self._prevision = None                           # se calcula solo si algún origen la necesita
        lleno = all(self.acum.e.cuenta[k] > 0 for k in self.zonas_alcance)
        if lleno:
            self.contadores["alcance_lleno"] += 1
        faltan = [] if self.aviso else [f for f in self.formatos_kit if f not in self.en_kit]

        mejor, puntos = None, math.inf
        for o in self._del_pulmon(faltan) + self._de_c1(t, rastreo, faltan):
            plan = self._armar(t, pos, psi, o, "bandeja", -1)
            if plan is None:
                continue
            pts = plan.fin - (VENTAJA_PULMON if o.tipo == "pulmon" else 0.0)
            if pts < puntos:
                mejor, puntos = plan, pts
        libres = [k for k, f in enumerate(self.pulmon) if f is None]
        if self.retorno is not None:
            hay = {pi.formato for pi in rastreo.pistas if pi.aceptada} | set(self.pulmon)
            self.retorno.mirar({f for f in faltan if f not in hay}, mejor is None and lleno)
        desviada = (mejor is None and lleno and self.retorno is not None
                    and self._desviar(t, rastreo, faltan))
        if mejor is None and libres and lleno and not desviada:
            for o in self._de_c1(t, rastreo, [f for f in c.altos if self.pulmon.count(f) < TOPE_PULMON]):
                lugar = min(libres, key=lambda k: float(np.linalg.norm(c.lugares_pulmon[k] - o.marco.en(t))))
                plan = self._armar(t, pos, psi, o, "pulmon", lugar)
                if plan is None:
                    continue
                pts = plan.fin + CASTIGO_REPETIDO * sum(f == o.formato for f in self.pulmon)
                if pts < puntos:
                    mejor, puntos = plan, pts
        if mejor is None:
            if pos[2] < c.z_espera - 1e-6:
                self._subir(t, pos, psi)
            else:
                self.ocioso += PASO_ESPERA
                self.libre = t + PASO_ESPERA
            return
        self._ejecutar(mejor)

    def _desviar(self, t: float, rastreo: Rastreo, faltan: list[str]) -> bool:
        """Manda al retorno la caja quieta de la última zona, si no hace falta para el kit.
        Devuelve si la mandó."""
        c, acum = self.celda, self.acum
        if not self.retorno.puede_desviar(t):
            return False
        inicio = acum.largo_zona * (acum.n - 1)
        ult = max(rastreo.pistas, key=lambda pi: c.c1.avance(pi.p), default=None)
        if ult is None or c.c1.avance(ult.p) - ult.largo / 2 < inicio - 0.01:
            return False
        if ult.formato in faltan or not rastreo.medida_en_cola(ult) or acum.e.cuenta[acum.n - 1] != 1:
            return False
        # va con la decisión de la balanza: una rechazada que el empujador no sacó no puede volver como buena
        self.retorno.pedir_desvio(CajaRetorno(ult.formato, ult.largo, c.anchos[ult.formato], ult.caja_id,
                                              self.retorno.s_de(ult.p), ult.aceptada is True))
        rastreo.quitar(ult)
        self.contadores["al_retorno"] += 1
        return True

    def _subir(self, t: float, pos, psi: float) -> None:
        m = Marco.quieto(float(pos[0]), float(pos[1]))
        sube = min(self.lim.despegue, self.lim.z_paso - pos[2])
        tr = trasladar(t, m, float(pos[2]), psi, m, self.celda.z_espera, psi, self.lim, despegue=(sube, 0.0))
        self.tray.agregar(tr)
        self.libre = tr.t1
        self._tarea = (tr.t0, tr.t1, "sube a esperar")

    def _prever(self, t: float, rastreo: Rastreo) -> dict:
        """La previsión de las zonas para este instante; una sola vez por planificación."""
        if self._prevision is None:
            c, cajas = self.celda, []
            for pi in rastreo.pistas:
                s = c.c1.avance(pi.p)
                if -pi.largo / 2 <= s <= c.tope:
                    cajas.append((pi.id, *self._extremos(pi)))
            self._prevision = self.acum.prever(t, cajas, HORIZONTE)
        return self._prevision

    def _del_pulmon(self, formatos: list[str]) -> list[_Origen]:
        c, out = self.celda, []
        for k, f in enumerate(self.pulmon):
            if f in formatos:
                lp = c.lugares_pulmon[k]
                out.append(_Origen("pulmon", f, Marco.quieto(float(lp[0]), float(lp[1])), c.z_cinta + c.altos[f],
                                   0.0, lugar=k))
        return out

    def _de_c1(self, t: float, rastreo: Rastreo, formatos: list[str]) -> list[_Origen]:
        """Cajas de C1 de esos formatos que se podrían tomar. Descarta sin calcular el traslado
        las que ya se sabe que no van a estar en la zona del delta."""
        c, out = self.celda, []
        v = c.v_c1 * np.asarray(c.c1.direccion, dtype=float)
        for pi in rastreo.pistas:
            if pi.aceptada is not True or not pi.vista_c1 or pi.formato not in formatos:
                continue
            s = c.c1.avance(pi.p)
            if not (0.0 <= s <= c.tope):
                continue
            if pi.quieta:
                if not self._en_zona(pi.p):
                    continue                     # no se mueve: no va a llegar
            else:
                t_entra = self._entra_en_zona(t, pi.p)
                if t_entra is None:
                    continue                     # ya se está yendo de la zona
            modo, hasta = self._prever(t, rastreo).get(pi.id, ("rampa", t))
            if modo == "rampa" or (modo == "quieta") != pi.quieta:
                continue                         # cambiando de velocidad, o el rastreo no está de acuerdo
            if modo == "quieta" and not rastreo.medida_en_cola(pi):
                continue                         # quieta, pero la cámara 3 todavía no la midió
            quieta = modo == "quieta"
            if not quieta and t_entra > hasta + 1e-6:
                continue                         # cambia de velocidad antes de entrar a la zona
            marco = Marco(pi.p.copy(), np.zeros(2) if quieta else v.copy(), t)
            out.append(_Origen("c1", pi.formato, marco, c.z_cinta + c.altos[pi.formato],
                               c.c1.angulo + pi.giro, pista=pi, quieta=quieta, hasta=hasta))
        return out

    def _en_zona(self, p) -> bool:
        return float(np.linalg.norm(np.asarray(p) - self.celda.centro)) <= self.celda.radio - MARGEN_ZONA

    def _entra_en_zona(self, t: float, p) -> float | None:
        """Cuándo entra a la zona una caja que sigue a la velocidad de C1 (puede haber pasado
        ya), o None si no entra más."""
        r = self.celda.radio - MARGEN_ZONA
        dx, dy = (np.asarray(p) - self.celda.centro).tolist()
        ux, uy = np.asarray(self.celda.c1.direccion, dtype=float).tolist()
        a = dx * ux + dy * uy
        resto = r * r - (dx * dx + dy * dy - a * a)
        if resto < -1e-9:
            return None
        medio = math.sqrt(max(resto, 0.0))
        return None if a > medio + 1e-6 else t + (-medio - a) / self.celda.v_c1

    def _en_bandeja(self, formato: str, lugar: int, pieza) -> tuple[np.ndarray, float, float]:
        """Dónde va esa caja, con qué giro, y desde cuándo hay una bandeja quieta para recibirla."""
        return self.celda.kit[formato], self.celda.giro_bandeja, self.bandeja_lista

    def _armar(self, t: float, pos, psi: float, o: _Origen, destino: str, lugar: int, pieza=None) -> _Plan | None:
        c, lim = self.celda, self.lim
        desde = Marco.quieto(float(pos[0]), float(pos[1]))
        z0 = float(pos[2])
        sube = 0.0 if z0 >= c.z_espera - 1e-6 else lim.despegue
        if destino == "bandeja":
            hacia, giro_final, llegar = self._en_bandeja(o.formato, lugar, pieza)
            z1 = c.z_bandeja + c.altos[o.formato]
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
            if llegar <= t and not self._en_zona(o.marco.en(toma.t1)):
                return None                      # no hay nada que esperar: esta toma es la definitiva
            seguir = Seguimiento(toma.t1, toma.t1 + ESPERA_TOMA, o.marco, o.z, o.giro)
            llevar = trasladar(seguir.t1, o.marco, o.z, o.giro, hacia_m, z1, psi1, lim)
            if llevar.t1 >= llegar - 1e-9:
                break
            t0 += llegar - llevar.t1
        else:
            return None
        if not self._en_zona(o.marco.en(toma.t1)):
            return None
        if o.tipo == "c1":
            # la caja sigue en marcha (o quieta) hasta que el delta la levanta, con margen
            if llevar.t_h0 > o.hasta - MARGEN_CAMBIO:
                return None
            if not o.quieta and not self._en_zona(o.marco.en(llevar.t_h0)):
                return None                      # en marcha: dentro de la zona hasta que deja de seguirla
        return _Plan(o, destino, lugar, toma, seguir, llevar, t0 - t, pieza)

    def _ejecutar(self, plan: _Plan) -> None:
        o = plan.origen
        self.ocioso += plan.espera
        self.tray.agregar(plan.toma)
        self.tray.agregar(plan.seguir)
        self.tray.agregar(plan.llevar)
        self.vacio_eventos += [(plan.toma.t1, True), (plan.llevar.t1, False)]
        self.pendientes += [(plan.seguir.t1 - 0.0015, "toma", plan), (plan.llevar.t1, "suelta", plan)]
        self.pendientes.sort(key=lambda x: x[0])
        self.libre = plan.fin
        self._tarea = (plan.toma.t0, plan.fin, f"guarda {o.formato} en el pulmón" if plan.destino == "pulmon" else
                       f"lleva {o.formato} {'del pulmón ' if o.tipo == 'pulmon' else ''}al kit")
        if o.tipo == "pulmon":
            self.contadores["del_pulmon"] += 1
        elif o.quieta:
            self.contadores["quietas"] += 1
        else:
            self.contadores["en_movimiento"] += 1
        if plan.destino == "pulmon":
            self.contadores["al_pulmon"] += 1
        self.registro.append({
            "t": plan.toma.t0 - plan.espera, "origen": o.tipo, "quieta": o.quieta, "formato": o.formato,
            "pista": o.pista.id if o.pista is not None else None,
            "caja_id": o.pista.caja_id if o.pista is not None else None,
            "destino": plan.destino, "lugar": plan.lugar, "t_toma": plan.toma.t1, "t_suelta": plan.llevar.t1,
        })
