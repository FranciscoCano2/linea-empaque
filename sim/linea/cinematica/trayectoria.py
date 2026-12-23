"""Trayectorias del TCP del delta: quínticas (5.º orden) en arco, con seguimiento de la cinta.

Un **traslado** lleva el TCP de un marco a otro. Un marco es un punto que puede moverse a
velocidad constante: la caja sobre C1 (a la velocidad de la cinta), la bandeja detenida o el
pulmón (quietos). El traslado tiene tres partes que se solapan, y por eso sale un arco:

1. **Vertical:** una quíntica sube de `z0` a `z_paso` y otra baja de `z_paso` a `z1`. Cada una
   arranca y termina quieta.
2. **Horizontal:** mientras el TCP no subió `despegue` sobre `z0`, sigue al marco de origen
   (la caja sube derecho, sin arrastrarse contra las vecinas). Después, una quíntica general
   (posición, velocidad y aceleración en las dos puntas) lo lleva hasta el marco de destino,
   con la velocidad de ese marco, y llega cuando todavía le falta bajar `despegue`. Desde ahí
   baja derecho, siguiendo al destino. Siempre se toma y se deja desde arriba.
3. **Giro de la ventosa:** una quíntica de `psi0` a `psi1` mientras dura la parte horizontal.

Las dos puntas de la quíntica horizontal tienen aceleración cero, igual que los tramos a
velocidad constante que la rodean, así que el TCP es continuo en posición, velocidad y
aceleración. La duración horizontal es la mínima (con resolución de 0,5 ms) que respeta los
límites de velocidad y de aceleración del TCP, sumando lo vertical y lo horizontal.

Un **seguimiento** mantiene el TCP sobre un marco a altura fija: mientras la ventosa hace
vacío sobre la caja que se mueve, o mientras suelta.

Todo es función pura del tiempo: el mismo plan da siempre las mismas poses.

Cada cuenta que se repite en todos los pasos tiene dos versiones: la de arreglos (`muestras`) y
una para un solo instante, con números simples (`uno`, `giro_en`), que da los mismos valores
hasta el último bit. La búsqueda de la duración usa una versión compacta de las muestras que
solo mira los módulos de velocidad y aceleración.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np


@dataclass(frozen=True)
class Limites:
    v_max: float = 3.0               # m/s del TCP
    a_max: float = 30.0              # m/s² del TCP
    # parte de los límites para lo vertical, que deja margen para el solape con lo horizontal;
    # 0,6 dio el ciclo más corto en un barrido de 0,3 a 0,7 (toma en C1, dejada en la bandeja)
    fraccion_vertical: float = 0.6
    w_max: float = 15.0              # rad/s del giro
    # m que sube o baja derecho, sin moverse en el plano: por defecto, más que la caja más alta
    # (40 mm), para tomar de la cola o dejar entre cajas; el planificador lo achica donde puede.
    # Con cajas más altas, `para_cajas_de` lo agranda
    despegue: float = 0.045
    # m: altura mínima del TCP al cruzar. Con la caja más alta colgada, su base pasa 25 mm sobre
    # la cara de arriba de un kit en la bandeja (0,855 m); el planificador la baja si va vacío
    z_paso: float = 0.92
    resolucion: float = 0.0005       # s, de la búsqueda de la duración horizontal
    dt_control: float = 0.002        # s entre muestras al verificar los límites

    @staticmethod
    def para_cajas_de(alto: float, z_bandeja: float) -> "Limites":
        """`alto`: el de la caja más alta. Con 40 mm da los valores por defecto."""
        return Limites(despegue=round(alto + 0.005, 6), z_paso=round(z_bandeja + 2 * alto + 0.025, 6))


@dataclass(frozen=True)
class Marco:
    """Punto que se mueve en el plano a velocidad constante: `p(t) = p0 + v (t − t_ref)`."""

    p0: np.ndarray                   # m, (x, y)
    v: np.ndarray = field(default_factory=lambda: np.zeros(2))   # m/s, (vx, vy)
    t_ref: float = 0.0

    def en(self, t):
        t = np.asarray(t, dtype=float)
        return self.p0 + np.multiply.outer(t - self.t_ref, self.v)

    def punto(self, t: float) -> tuple[float, float]:
        """`en` para un solo instante."""
        dt = t - self.t_ref
        (x, y), (vx, vy) = self.p0.tolist(), self.v.tolist()
        return x + dt * vx, y + dt * vy

    @staticmethod
    def quieto(x: float, y: float) -> "Marco":
        return Marco(np.array([x, y], dtype=float))


# --- quínticas ------------------------------------------------------------------------------

S_COEF = np.array([0.0, 0.0, 0.0, 10.0, -15.0, 6.0])       # s(τ) de reposo a reposo


def coef_quintica(T: float, p0, v0, a0, p1, v1, a1) -> np.ndarray:
    """Coeficientes en τ = (t − t0) / T, forma (6, n), con posición, velocidad y aceleración
    dadas en las dos puntas."""
    p0, v0, a0, p1, v1, a1 = np.broadcast_arrays(*(np.atleast_1d(np.asarray(x, dtype=float))
                                                   for x in (p0, v0, a0, p1, v1, a1)))
    d = p1 - p0
    return np.stack([
        p0,
        v0 * T,
        a0 * T * T / 2,
        10 * d - (6 * v0 + 4 * v1) * T - (3 * a0 - a1) * T * T / 2,
        -15 * d + (8 * v0 + 7 * v1) * T + (3 * a0 - 2 * a1) * T * T / 2,
        6 * d - (3 * v0 + 3 * v1) * T - (a0 - a1) * T * T / 2,
    ])


def eval_quintica(c: np.ndarray, T: float, tau):
    """Posición, velocidad y aceleración en `tau` (arreglo), forma (len(tau), n)."""
    tau = np.clip(np.atleast_1d(np.asarray(tau, dtype=float)), 0.0, 1.0)
    pot = np.stack([tau ** k for k in range(6)], axis=1)                     # (m, 6)
    dpot = np.stack([k * tau ** (k - 1) if k else 0 * tau for k in range(6)], axis=1)
    ddpot = np.stack([k * (k - 1) * tau ** (k - 2) if k > 1 else 0 * tau for k in range(6)], axis=1)
    return pot @ c, dpot @ c / T, ddpot @ c / (T * T)


def _pot(tau: float) -> np.ndarray:
    return np.array([[1.0, tau, tau * tau, tau ** 3, tau ** 4, tau ** 5]])


def _pot_1(tau: float) -> np.ndarray:
    return np.array([[0.0, 1.0, 2 * tau, 3 * (tau * tau), 4 * tau ** 3, 5 * tau ** 4]])


def duracion_reposo(distancia: float, v_max: float, a_max: float) -> float:
    """Duración mínima de una quíntica de reposo a reposo: v pico 1,875 d/T, a pico 5,7735 d/T²."""
    d = abs(distancia)
    if d == 0.0:
        return 0.0
    return max(1.875 * d / v_max, math.sqrt(10 / math.sqrt(3) * d / a_max))


@lru_cache(maxsize=4096)
def fraccion_de_avance(f: float) -> float:
    """τ en el que la quíntica de reposo a reposo recorrió la fracción `f` (bisección)."""
    lo, hi = 0.0, 1.0
    for _ in range(60):
        m = (lo + hi) / 2
        if 10 * m ** 3 - 15 * m ** 4 + 6 * m ** 5 < f:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


# --- tramos ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Seguimiento:
    """El TCP sobre un marco, a altura fija y con el giro quieto."""

    t0: float
    t1: float
    marco: Marco
    z: float
    psi: float

    def muestras(self, t):
        t = np.atleast_1d(np.asarray(t, dtype=float))
        p = np.column_stack([self.marco.en(t), np.full(len(t), self.z)])
        v = np.tile([*self.marco.v, 0.0], (len(t), 1))
        return p, v, np.zeros_like(p), np.full(len(t), self.psi)

    def uno(self, t: float) -> tuple[list[float], list[float], float]:
        """Posición, velocidad y giro en un instante: lo mismo que `muestras`."""
        return [*self.marco.punto(t), self.z], [*self.marco.v.tolist(), 0.0], self.psi

    def giro_en(self, t: float) -> float:
        return self.psi


@dataclass(frozen=True)
class Traslado:
    t0: float
    t1: float
    desde: Marco
    hacia: Marco
    z0: float
    z1: float
    z_paso: float
    psi0: float
    psi1: float
    t_sube: float            # duración de la subida
    t_baja: float            # duración de la bajada
    t_h0: float              # empieza la parte horizontal
    t_h1: float              # termina
    c_h: np.ndarray          # coeficientes de la quíntica horizontal, (6, 2)
    c_psi: np.ndarray        # (6, 1)

    @property
    def t_baja0(self) -> float:
        return self.t1 - self.t_baja

    def muestras(self, t):
        """Posición, velocidad y aceleración del TCP y giro, para un arreglo de instantes."""
        t = np.atleast_1d(np.asarray(t, dtype=float))
        n = len(t)
        p = np.empty((n, 3))
        v = np.empty((n, 3))
        a = np.empty((n, 3))
        # horizontal: sigue al origen, quíntica, sigue al destino
        Th = self.t_h1 - self.t_h0
        antes, despues = t < self.t_h0, t > self.t_h1
        medio = ~(antes | despues)
        p[antes, :2] = self.desde.en(t[antes])
        v[antes, :2] = self.desde.v
        p[despues, :2] = self.hacia.en(t[despues])
        v[despues, :2] = self.hacia.v
        a[:, :2] = 0.0
        if medio.any():
            ph, vh, ah = eval_quintica(self.c_h, Th, (t[medio] - self.t_h0) / Th)
            p[medio, :2], v[medio, :2], a[medio, :2] = ph, vh, ah
        # vertical: sube, cruza a z_paso, baja
        p[:, 2], v[:, 2], a[:, 2] = self.z_paso, 0.0, 0.0
        su = t < self.t0 + self.t_sube
        if su.any():
            s, ds, dds = _s(np.maximum(t[su] - self.t0, 0.0) / self.t_sube)
            h = self.z_paso - self.z0
            p[su, 2] = self.z0 + h * s
            v[su, 2] = h * ds / self.t_sube
            a[su, 2] = h * dds / self.t_sube ** 2
        ba = t > self.t_baja0
        if ba.any():
            s, ds, dds = _s(np.minimum(t[ba] - self.t_baja0, self.t_baja) / self.t_baja)
            h = self.z_paso - self.z1
            p[ba, 2] = self.z_paso - h * s
            v[ba, 2] = -h * ds / self.t_baja
            a[ba, 2] = -h * dds / self.t_baja ** 2
        psi, _, _ = eval_quintica(self.c_psi, Th, (t - self.t_h0) / Th)
        return p, v, a, psi[:, 0]

    def uno(self, t: float) -> tuple[list[float], list[float], float]:
        """Posición, velocidad y giro en un instante: lo mismo que `muestras`."""
        t = float(t)
        Th = self.t_h1 - self.t_h0
        if t < self.t_h0:
            (x, y), (vx, vy) = self.desde.punto(t), self.desde.v.tolist()
        elif t > self.t_h1:
            (x, y), (vx, vy) = self.hacia.punto(t), self.hacia.v.tolist()
        else:
            tau = min(max((t - self.t_h0) / Th, 0.0), 1.0)
            x, y = (_pot(tau) @ self.c_h)[0].tolist()
            vx, vy = (_pot_1(tau) @ self.c_h)[0].tolist()
            vx, vy = vx / Th, vy / Th
        z, vz = self.z_paso, 0.0
        if t < self.t0 + self.t_sube:
            s, ds = _s_uno(max(t - self.t0, 0.0) / self.t_sube)
            h = self.z_paso - self.z0
            z, vz = self.z0 + h * s, h * ds / self.t_sube
        if t > self.t_baja0:
            s, ds = _s_uno(min(t - self.t_baja0, self.t_baja) / self.t_baja)
            h = self.z_paso - self.z1
            z, vz = self.z_paso - h * s, -h * ds / self.t_baja
        return [x, y, z], [vx, vy, vz], self.giro_en(t)

    def giro_en(self, t: float) -> float:
        tau = min(max((t - self.t_h0) / (self.t_h1 - self.t_h0), 0.0), 1.0)
        return float((_pot(tau) @ self.c_psi)[0, 0])


def _s_uno(tau: float) -> tuple[float, float]:
    """s y ds/dτ de `_s` para un solo valor."""
    tau = min(max(tau, 0.0), 1.0)
    r = 1 - tau
    return tau ** 3 * (10 - 15 * tau + 6 * tau * tau), 30 * tau * tau * (r * r)


def _s(tau):
    """s, ds/dτ y d²s/dτ² de la quíntica de reposo a reposo."""
    tau = np.clip(tau, 0.0, 1.0)
    s = tau ** 3 * (10 - 15 * tau + 6 * tau * tau)
    ds = 30 * tau * tau * (1 - tau) ** 2
    dds = 60 * tau * (1 - tau) * (1 - 2 * tau)
    return s, ds, dds


def trasladar(t0: float, desde: Marco, z0: float, psi0: float,
              hacia: Marco, z1: float, psi1: float, lim: Limites = Limites(),
              z_paso: float | None = None, despegue: tuple[float, float] | None = None) -> Traslado:
    """El traslado más corto que respeta los límites. El destino puede moverse: la quíntica
    horizontal llega al punto donde va a estar el marco en ese momento, con su velocidad.

    `z_paso` y `despegue` (al subir, al bajar) reemplazan a los de `lim` para este traslado:
    el planificador los elige según lo que haya alrededor de la toma y de la dejada."""
    d_su, d_ba = despegue if despegue is not None else (lim.despegue, lim.despegue)
    z_paso = max(lim.z_paso if z_paso is None else z_paso, z0 + d_su, z1 + d_ba)
    vz, az = lim.v_max * lim.fraccion_vertical, lim.a_max * lim.fraccion_vertical
    h_su, h_ba = z_paso - z0, z_paso - z1
    t_sube, t_baja = duracion_reposo(h_su, vz, az), duracion_reposo(h_ba, vz, az)
    t_h0 = t0 + fraccion_de_avance(d_su / h_su) * t_sube
    sigma = fraccion_de_avance(1 - d_ba / h_ba)          # en la bajada, cuando faltan `despegue`
    # la bajada no puede empezar antes de que termine la subida
    th_min = max(t0 + t_sube + sigma * t_baja - t_h0, 1.875 * abs(psi1 - psi0) / lim.w_max, lim.resolucion)

    def armar(Th: float) -> Traslado:
        t_h1 = t_h0 + Th
        c_h = coef_quintica(Th, desde.en(t_h0), desde.v, 0.0, hacia.en(t_h1), hacia.v, 0.0)
        c_psi = coef_quintica(Th, psi0, 0.0, 0.0, psi1, 0.0, 0.0)
        t1 = t_h1 - sigma * t_baja + t_baja
        return Traslado(t0, t1, desde, hacia, z0, z1, z_paso, psi0, psi1, t_sube, t_baja, t_h0, t_h1, c_h, c_psi)

    v2_max, a2_max = (lim.v_max * (1 + 1e-9)) ** 2, (lim.a_max * (1 + 1e-9)) ** 2
    vd, vh = desde.v.tolist(), hacia.v.tolist()
    v2_d, v2_h = vd[0] * vd[0] + vd[1] * vd[1], vh[0] * vh[0] + vh[1] * vh[1]
    pd = desde.punto(t_h0)

    def se_pasa(t: float, Th: float, t1: float, coefs) -> bool:
        """Si en ese instante se pasa de un límite, con margen para el redondeo."""
        v2 = a2 = 0.0
        tau = (t - t_h0) / Th
        if 0.0 < tau < 1.0:
            for w0, c3, c4, c5 in coefs:
                ve = (w0 + tau * tau * (3 * c3 + tau * (4 * c4 + tau * (5 * c5)))) / Th
                ae = tau * (6 * c3 + tau * (12 * c4 + tau * (20 * c5))) / (Th * Th)
                v2, a2 = v2 + ve * ve, a2 + ae * ae
        vz = az = 0.0
        if t < t0 + t_sube:
            x, h, T = (t - t0) / t_sube, h_su, t_sube
        elif t > t1 - t_baja:
            x, h, T = (t - t1 + t_baja) / t_baja, h_ba, t_baja
        else:
            h = 0.0
        if h:
            r = x * (1 - x)
            vz, az = h * 30 * r * r / T, h * 60 * r * (1 - 2 * x) / (T * T)
        return v2 + vz * vz > v2_max * (1 + 1e-6) or a2 + az * az > a2_max * (1 + 1e-6)

    def cumple(Th: float) -> bool:
        """Si el traslado con esa duración horizontal respeta los límites en las muestras cada
        `dt_control`: |v|² y |a|², con lo horizontal y lo vertical sumados."""
        t_h1 = t_h0 + Th
        t1 = t_h1 - sigma * t_baja + t_baja
        n = max(int(math.ceil((t1 - t0) / lim.dt_control)), 2) + 1
        ph = hacia.punto(t_h1)
        coefs = []
        for e in (0, 1):
            d, w0, w1 = ph[e] - pd[e], vd[e] * Th, vh[e] * Th
            coefs.append((w0, 10 * d - 6 * w0 - 4 * w1, -15 * d + 8 * w0 + 7 * w1, 6 * d - 3 * w0 - 3 * w1))
        # la mayoría de las duraciones cortas se pasa en los picos de la quíntica horizontal
        # (aceleración en τ = 0,21 y 0,79; velocidad en 0,5): mirar primero esas muestras
        paso_t = (t1 - t0) / (n - 1)
        for pico in (0.21, 0.79, 0.5):
            i = round((t_h0 + pico * Th - t0) / paso_t)
            if 0 < i < n - 1 and se_pasa(t0 + i * paso_t, Th, t1, coefs):
                return False
        t = np.linspace(t0, t1, n)
        v2, a2 = np.empty(n), np.zeros(n)
        i, j = np.searchsorted(t, t_h0, "left"), np.searchsorted(t, t_h1, "right")
        v2[:i], v2[j:] = v2_d, v2_h
        if j > i:
            T = t_h1 - t_h0
            tau = np.clip((t[i:j] - t_h0) / T, 0.0, 1.0)
            sv, sa = 0.0, 0.0
            for w0, c3, c4, c5 in coefs:
                ve = w0 + tau * tau * (3 * c3 + tau * (4 * c4 + tau * (5 * c5)))
                ae = tau * (6 * c3 + tau * (12 * c4 + tau * (20 * c5)))
                sv, sa = sv + ve * ve, sa + ae * ae
            v2[i:j], a2[i:j] = sv / (T * T), sa / (T * T * T * T)
        vz, az = np.zeros(n), np.zeros(n)
        i = np.searchsorted(t, t0 + t_sube, "left")
        if i:
            _, ds, dds = _s((t[:i] - t0) / t_sube)
            vz[:i], az[:i] = h_su * ds / t_sube, h_su * dds / t_sube ** 2
        t_baja0 = t1 - t_baja
        i = np.searchsorted(t, t_baja0, "right")
        if i < n:
            _, ds, dds = _s((t[i:] - t_baja0) / t_baja)
            vz[i:], az[i:] = h_ba * ds / t_baja, h_ba * dds / t_baja ** 2
        return bool((v2 + vz * vz).max() <= v2_max and (a2 + az * az).max() <= a2_max)

    # primero de a 10 ms hasta que cumpla, después bisección hasta la resolución
    paso = 0.01
    lo, hi = th_min, th_min
    while not cumple(hi):
        lo, hi = hi, hi + paso
        if hi - th_min > 10.0:
            raise ValueError("no hay traslado que respete los límites en 10 s")
    if hi > th_min:
        while hi - lo > lim.resolucion:
            m = (lo + hi) / 2
            if cumple(m):
                hi = m
            else:
                lo = m
    return armar(hi)


# --- plan completo --------------------------------------------------------------------------

@dataclass
class Trayectoria:
    """Tramos encadenados en el tiempo. Entre tramos y antes del primero el TCP queda quieto
    donde terminó el anterior (o en `reposo`)."""

    reposo: tuple[float, float, float, float]       # x, y, z, psi
    tramos: list = field(default_factory=list)

    def __post_init__(self):
        self._inicios = [tr.t0 for tr in self.tramos]
        self._fin: tuple | None = None              # (tramo, cómo termina) del último consultado

    def _final_de(self, tr) -> tuple[list[float], list[float], float]:
        if self._fin is None or self._fin[0] is not tr:
            self._fin = (tr, tr.uno(tr.t1))
        return self._fin[1]

    def _tramo_en(self, t: float):
        k = bisect.bisect_right(self._inicios, t) - 1
        return None if k < 0 else self.tramos[k]

    def agregar(self, tramo) -> None:
        """Encadena un tramo: tiene que empezar donde y como terminó el anterior. Después de un
        tramo que termina en movimiento (siguiendo la cinta) no puede haber pausa."""
        if self.tramos:
            ant = self.tramos[-1]
            if tramo.t0 < ant.t1 - 1e-12:
                raise ValueError("los tramos se solapan")
            p0, v0, _, psi0 = ant.muestras(ant.t1)
            p1, v1, _, psi1 = tramo.muestras(tramo.t0)
            if tramo.t0 > ant.t1 + 1e-12 and np.linalg.norm(v0) > 1e-9:
                raise ValueError("pausa después de un tramo que termina en movimiento")
            if (np.linalg.norm(p1 - p0) > 1e-9 or np.linalg.norm(v1 - v0) > 1e-9
                    or abs(psi1[0] - psi0[0]) > 1e-12):
                raise ValueError("el tramo no empieza donde terminó el anterior")
        else:
            p1, v1, _, psi1 = tramo.muestras(tramo.t0)
            if np.linalg.norm(p1[0] - np.array(self.reposo[:3])) > 1e-9 or np.linalg.norm(v1) > 1e-9:
                raise ValueError("el primer tramo no empieza quieto en el reposo")
        self.tramos.append(tramo)
        self._inicios.append(tramo.t0)

    @property
    def t_fin(self) -> float:
        return self.tramos[-1].t1 if self.tramos else -math.inf

    def final(self) -> tuple[np.ndarray, float]:
        """Dónde queda el TCP (x, y, z) y el giro al terminar el último tramo."""
        if not self.tramos:
            x, y, z, psi = self.reposo
            return np.array([x, y, z]), psi
        p, _, psi = self._final_de(self.tramos[-1])
        return np.array(p), psi

    def estado(self, t: float) -> tuple[np.ndarray, np.ndarray, float]:
        """Posición y velocidad del TCP y giro en `t`."""
        tr = self._tramo_en(t)
        if tr is None:
            x, y, z, psi = self.reposo
            return np.array([x, y, z]), np.zeros(3), psi
        if t > tr.t1:                               # quieto donde terminó, salvo que siga un marco
            p, _, psi = self._final_de(tr)
            return np.array(p), np.zeros(3), psi
        p, v, psi = tr.uno(t)
        return np.array(p), np.array(v), psi

    def giro(self, t: float) -> float:
        """Solo el giro de `estado`."""
        tr = self._tramo_en(t)
        if tr is None:
            return self.reposo[3]
        return self._final_de(tr)[2] if t > tr.t1 else tr.giro_en(t)
