"""SCARA (R2) y paletizador (R3): cinemática directa e inversa analíticas y trayectorias.

Los dos giran alrededor de una columna vertical y llevan la herramienta siempre vertical, así
que comparten las coordenadas de trabajo: cilíndricas alrededor de la base (r, φ, z) más el
giro de la herramienta en el mundo. El TCP es la punta de la herramienta.

SCARA, 4 GDL, q = (θ1, θ2, h, θ4): dos eslabones horizontales (θ1 respecto del mundo, θ2
respecto del primero), la caña que sube y baja (h: altura del TCP sobre la base) y el giro de
la herramienta. Giro en el mundo = θ1 + θ2 + θ4.

Paletizador, 4 GDL con paralelogramo, q = (φ, α, β, θ4): giro de la torreta y elevación del
brazo (α) y del antebrazo (β), los dos medidos desde la horizontal. El paralelogramo hace que
β no dependa de α y que la muñeca quede horizontal sola. Giro en el mundo = φ + θ4.

En los dos, el giro en el mundo y las coordenadas de la herramienta son funciones de q que el
reproductor repite (web/src/reproductor/brazos.ts): cualquier cambio va en los dos lados.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .delta import FueraDeAlcance, _qmul, _qy, _qz

# m, de la articulación al arranque de cada biela del paralelogramo, en el plano del brazo (r, z):
# la primera va paralela al brazo (de la torreta al triángulo del codo) y la segunda, paralela al
# antebrazo (del triángulo a la muñeca)
BIELA_1 = (-0.13, 0.0)
BIELA_2 = (0.0, 0.11)


@dataclass(frozen=True)
class Scara:
    base: tuple[float, float, float]     # m, eje de la columna a la altura del piso de trabajo (z = 0 del robot)
    l1: float
    l2: float
    codo: int                            # +1 o -1: hacia qué lado dobla
    z_brazos: float                      # m sobre la base: plano de los eslabones (para dibujar)
    tipo = "scara"

    def ik(self, r: float, phi: float, z: float, giro: float) -> tuple[float, float, float, float]:
        c2 = (r * r - self.l1 ** 2 - self.l2 ** 2) / (2 * self.l1 * self.l2)
        if abs(c2) > 1.0:
            raise FueraDeAlcance(f"SCARA: radio {r:.3f} m fuera de alcance")
        t2 = self.codo * math.acos(c2)
        t1 = phi - math.atan2(self.l2 * math.sin(t2), self.l1 + self.l2 * c2)
        return t1, t2, z - self.base[2], giro - t1 - t2

    def fk(self, q: np.ndarray) -> np.ndarray:
        """TCP en el mundo, por filas de `q` (n, 4)."""
        a, b = q[:, 0], q[:, 0] + q[:, 1]
        return np.stack([self.base[0] + self.l1 * np.cos(a) + self.l2 * np.cos(b),
                         self.base[1] + self.l1 * np.sin(a) + self.l2 * np.sin(b), self.base[2] + q[:, 2]], axis=1)

    @staticmethod
    def giro(q: np.ndarray) -> np.ndarray:
        return q[:, 0] + q[:, 1] + q[:, 3]

    def poses(self, q) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Pose (pos, quat w x y z) de cada pieza móvil: los eslabones por su articulación de
        arranque, con x a lo largo, y la herramienta por el TCP."""
        t1, t2, h, t4 = map(float, q)
        x, y, z = self.base
        cx, cy = x + self.l1 * math.cos(t1), y + self.l1 * math.sin(t1)
        px, py = cx + self.l2 * math.cos(t1 + t2), cy + self.l2 * math.sin(t1 + t2)
        zb = z + self.z_brazos
        return {"brazo": (np.array([x, y, zb]), _qz(t1)), "antebrazo": (np.array([cx, cy, zb]), _qz(t1 + t2)),
                "herramienta": (np.array([px, py, z + h]), _qz(t1 + t2 + t4))}


@dataclass(frozen=True)
class Paletizador:
    base: tuple[float, float, float]     # m, eje de la torreta a la altura del hombro
    l1: float
    l2: float
    muneca: float                        # m del eje de la muñeca a la punta de la herramienta (TCP), hacia abajo
    tipo = "paletizador"

    def ik(self, r: float, phi: float, z: float, giro: float) -> tuple[float, float, float, float]:
        h = z + self.muneca - self.base[2]
        d2 = r * r + h * h
        c = (d2 - self.l1 ** 2 - self.l2 ** 2) / (2 * self.l1 * self.l2)
        if abs(c) > 1.0:
            raise FueraDeAlcance(f"paletizador: ({r:.3f}, {h:.3f}) m fuera de alcance")
        dobla = -math.acos(c)                                # codo arriba: el antebrazo cae respecto del brazo
        a = math.atan2(h, r) - math.atan2(self.l2 * math.sin(dobla), self.l1 + self.l2 * c)
        return phi, a, a + dobla, giro - phi

    def fk(self, q: np.ndarray) -> np.ndarray:
        r = self.l1 * np.cos(q[:, 1]) + self.l2 * np.cos(q[:, 2])
        z = self.l1 * np.sin(q[:, 1]) + self.l2 * np.sin(q[:, 2])
        return np.stack([self.base[0] + r * np.cos(q[:, 0]), self.base[1] + r * np.sin(q[:, 0]),
                         self.base[2] + z - self.muneca], axis=1)

    @staticmethod
    def giro(q: np.ndarray) -> np.ndarray:
        return q[:, 0] + q[:, 3]

    def poses(self, q) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Pose de cada pieza móvil. Brazo, antebrazo y las dos bielas del paralelogramo van por su
        articulación de arranque, con x a lo largo; la torreta, el triángulo del codo y la muñeca
        solo giran con φ: es lo que logra el paralelogramo."""
        phi, a, b, t4 = map(float, q)
        c, s = math.cos(phi), math.sin(phi)
        B = np.array(self.base)

        def en_plano(r, z):                   # del plano del brazo al mundo, desde el hombro
            return B + np.array([r * c, r * s, z])

        codo = (self.l1 * math.cos(a), self.l1 * math.sin(a))
        mun = (codo[0] + self.l2 * math.cos(b), codo[1] + self.l2 * math.sin(b))
        ux, uz = BIELA_1
        wx, wz = BIELA_2
        qa, qb, qf = _qmul(_qz(phi), _qy(-a)), _qmul(_qz(phi), _qy(-b)), _qz(phi)
        return {"torreta": (en_plano(0, 0), qf), "brazo": (en_plano(0, 0), qa), "antebrazo": (en_plano(*codo), qb),
                "biela_1": (en_plano(ux, uz), qa), "biela_2": (en_plano(codo[0] + wx, codo[1] + wz), qb),
                "triangulo": (en_plano(*codo), qf), "muneca": (en_plano(*mun), qf),
                "herramienta": (en_plano(mun[0], mun[1] - self.muneca), _qz(phi + t4))}


@dataclass(frozen=True)
class LimitesBrazo:
    """Velocidad y aceleración máximas en (r, φ, z, giro): m/s, rad/s y m/s², rad/s²."""
    v: tuple[float, float, float, float]
    a: tuple[float, float, float, float]


def duracion_quintica(d: float, v: float, a: float) -> float:
    """Tiempo del polinomio de 5.º orden, de quieto a quieto, sin pasar v ni a."""
    return max(1.875 * d / v, math.sqrt(10 / math.sqrt(3) * d / a))


@dataclass(frozen=True)
class LimitesEjes:
    """Límites de las cuatro articulaciones: velocidad (rad/s, m/s), aceleración y recorrido total.
    `centro`: el medio del recorrido, o None si la base o la herramienta se montan orientadas para
    que lo que hace falta caiga adentro."""
    v: tuple[float, float, float, float]
    a: tuple[float, float, float, float]
    recorrido: tuple[float, float, float, float]
    centro: tuple[float | None, ...] = (None, None, None, None)
    # s que tarda una parada de emergencia en frenar todo: con ella, la aceleración deja lugar para
    # la del frenado, que se suma en el peor instante del movimiento
    rampa: float = math.inf

    def fuera_de_recorrido(self, q: np.ndarray) -> str | None:
        """Qué eje se pasa de su recorrido en las poses `q` (n, 4), o None."""
        for k, (lo, hi, rec, c) in enumerate(zip(q.min(axis=0), q.max(axis=0), self.recorrido, self.centro)):
            if hi - lo > rec + 1e-9 or (c is not None and max(hi - c, c - lo) > rec / 2 + 1e-9):
                return f"eje {k + 1}: de {lo:.3f} a {hi:.3f}, con {rec:.3f} de recorrido"
        return None


MUESTRAS_EJES = 201      # puntos de cada movimiento en los que se miran los ejes


def quintica(u):
    return u * u * u * (10 - 15 * u + 6 * u * u)


class Recorrido:
    """Movimientos de quieto a quieto entre puntos (r, φ, z, giro), con todos los ejes
    sincronizados. Un punto a la vez: `ir` encadena desde donde termina el anterior. Con `ejes`,
    un movimiento que pasaría la velocidad o la aceleración de una articulación se alarga."""

    def __init__(self, brazo, limites: LimitesBrazo, reposo: tuple[float, float, float, float],
                 ejes: LimitesEjes | None = None):
        self.brazo, self.lim, self.ejes = brazo, limites, ejes
        self.a = self.b = tuple(map(float, reposo))
        self.t0 = self.t1 = 0.0

    def ir(self, t: float, destino) -> float:
        """Sale ahora hacia `destino` y devuelve cuándo llega. Solo con el brazo quieto."""
        if t < self.t1 - 1e-9:
            raise RuntimeError("el brazo todavía se está moviendo")
        self.a, self.b, self.t0 = self.b, tuple(map(float, destino)), t
        T = max(duracion_quintica(abs(y - x), v, a) for x, y, v, a in zip(self.a, self.b, self.lim.v, self.lim.a))
        if self.ejes is not None and T > 0:
            T *= self._alargar(T)
        self.t1 = t + T
        return self.t1

    def _alargar(self, T: float) -> float:
        """Por cuánto hay que multiplicar la duración para que ninguna articulación pase sus
        límites, ni siquiera si la frenan a mitad de camino. Con la misma curva, si la duración
        crece `s` veces la velocidad baja con s y la aceleración, con s²."""
        u = np.linspace(0.0, 1.0, MUESTRAS_EJES)
        puntos = np.array(self.a) + quintica(u)[:, None] * (np.array(self.b) - np.array(self.a))
        q = np.array([self.brazo.ik(*p) for p in puntos.tolist()])
        du = u[1]
        v = np.abs(np.diff(q, axis=0)) / (du * T)
        a = np.abs(np.diff(q, 2, axis=0)) / (du * T) ** 2
        # en cada punto, a / s² + v / (rampa · s) <= límite: la mayor raíz en s
        frena, tope = np.maximum(v[1:], v[:-1]) / self.ejes.rampa, np.array(self.ejes.a)
        s = (frena + np.sqrt(frena ** 2 + 4 * a * tope)) / (2 * tope)
        return max(1.0, float(np.max(v / self.ejes.v)), float(s.max()))

    def quieto(self, t: float) -> bool:
        return t >= self.t1

    def estado(self, t: float) -> tuple[list[float], list[float]]:
        """(posición, velocidad) en (r, φ, z, giro)."""
        T = self.t1 - self.t0
        if t >= self.t1 or T <= 0:
            return list(self.b), [0.0] * 4
        s = max((t - self.t0) / T, 0.0)
        f = quintica(s)
        g = 30 * s * s * (1 - s) ** 2 / T
        return ([x + f * (y - x) for x, y in zip(self.a, self.b)], [g * (y - x) for x, y in zip(self.a, self.b)])

    def herramienta(self, t: float) -> tuple[tuple[float, float, float], float, tuple[float, float, float], float]:
        """TCP, giro, velocidad del TCP y del giro, en el mundo."""
        (r, phi, z, giro), (vr, vphi, vz, w) = self.estado(t)
        c, s = math.cos(phi), math.sin(phi)
        bx, by, _ = self.brazo.base
        return ((bx + r * c, by + r * s, z), giro, (vr * c - r * vphi * s, vr * s + r * vphi * c, vz), w)
