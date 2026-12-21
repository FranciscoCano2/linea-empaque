"""Cinemática del delta rotativo: IK y FK analíticas, y la pose de cada pieza para dibujarlo.

Marco de la base: origen en el centro de los ejes de los motores, z hacia arriba, ejes x e y
paralelos a los del mundo. El brazo k sale en la dirección `phi_k = giro_base + k * 2π/3`.

- Hombro k: `S_k = R (cos phi_k, sin phi_k, 0)`; el eje del motor es tangente, en el plano.
- Codo k: `J_k = S_k + L1 (cos θ_k cos phi_k, cos θ_k sin phi_k, −sin θ_k)`. θ positivo baja
  el brazo.
- La plataforma no gira ni se inclina: es la gracia del paralelogramo de cada antebrazo. Su
  centro es `P` y el antebrazo k llega a `A_k = P + r (cos phi_k, sin phi_k, 0)`, con
  `|A_k − J_k| = L2`.
- La ventosa cuelga `largo_ventosa` debajo del centro de la plataforma, con el cuarto eje
  (giro ψ alrededor de z). El TCP es la punta de la ventosa.

IK: para cada brazo, en el plano del brazo, `a cos θ − z sin θ = K` tiene dos soluciones; se
toma la del codo hacia afuera (la de mayor `cos θ`). FK: intersección de tres esferas de
radio L2 centradas en los codos corridos −r hacia el centro; se toma la de abajo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

TERCIO = 2 * math.pi / 3


class FueraDeAlcance(ValueError):
    """La pose pedida no tiene solución o pasa un límite articular."""


@dataclass(frozen=True)
class Delta:
    base: np.ndarray                 # m, (x, y, z) del centro de la base en el mundo
    giro_base: float                 # rad, dirección del brazo 0 en el plano
    radio_base: float                # m, R: del centro a cada eje de motor
    radio_plataforma: float          # m, r: del centro de la plataforma a cada rótula
    brazo: float                     # m, L1
    antebrazo: float                 # m, L2
    separacion: float                # m entre las dos barras de cada antebrazo
    largo_ventosa: float             # m, del centro de la plataforma a la punta
    diametro_ventosa: float          # m
    limites_brazo: tuple[float, float]   # rad, θ mínimo y máximo
    cono_max: float                  # rad, inclinación máxima de la rótula fuera del plano del brazo
    zona_radio: float                # m, cilindro de trabajo del TCP alrededor del eje de la base
    zona_z: tuple[float, float]      # m, alturas del TCP en el mundo

    @property
    def phis(self) -> np.ndarray:
        return self.giro_base + TERCIO * np.arange(3)

    # --- marcos ---------------------------------------------------------------------------

    def plataforma_de_tcp(self, tcp) -> np.ndarray:
        """Centro de la plataforma en el marco de la base, desde el TCP en el mundo."""
        tcp = np.asarray(tcp, dtype=float)
        return tcp - self.base + np.array([0.0, 0.0, self.largo_ventosa])

    def tcp_de_plataforma(self, p) -> np.ndarray:
        return np.asarray(p, dtype=float) + self.base - np.array([0.0, 0.0, self.largo_ventosa])

    # --- IK -------------------------------------------------------------------------------

    def ik(self, tcp, verificar: bool = True) -> np.ndarray:
        """Ángulos θ (rad) de los tres brazos para llevar el TCP a `tcp` (mundo)."""
        p = self.plataforma_de_tcp(tcp)
        R, r, L1, L2 = self.radio_base, self.radio_plataforma, self.brazo, self.antebrazo
        th = np.empty(3)
        for k, phi in enumerate(self.phis):
            c, s = math.cos(phi), math.sin(phi)
            a = c * p[0] + s * p[1] + r - R          # radial, desde el hombro
            y = -s * p[0] + c * p[1]                 # fuera del plano del brazo
            z = p[2]
            K = (a * a + y * y + z * z + L1 * L1 - L2 * L2) / (2 * L1)
            rho = math.hypot(a, z)
            if rho == 0.0 or abs(K) > rho:
                raise FueraDeAlcance(f"brazo {k}: el antebrazo no llega a {np.round(tcp, 4).tolist()}")
            # a cos θ − z sin θ = rho cos(θ + β), con β = atan2(z, a)
            beta = math.atan2(z, a)
            d = math.acos(K / rho)
            cands = [_envolver(-beta + d), _envolver(-beta - d)]
            th[k] = max(cands, key=math.cos)           # codo hacia afuera
        if verificar:
            self.verificar(th, p)
        return th

    def verificar(self, th, p=None) -> None:
        """Límites del brazo y de la rótula; `p` (marco de la base) se calcula si falta."""
        lo, hi = self.limites_brazo
        for k, t in enumerate(th):
            if not lo - 1e-12 <= t <= hi + 1e-12:
                raise FueraDeAlcance(f"brazo {k}: θ = {math.degrees(t):.1f}° fuera de "
                                     f"[{math.degrees(lo):.0f}°, {math.degrees(hi):.0f}°]")
        if p is None:
            p = self.fk_plataforma(th)
        conos = self.conos(th, p)
        k = int(np.argmax(conos))
        if conos[k] > self.cono_max + 1e-12:
            raise FueraDeAlcance(f"rótula {k}: {math.degrees(conos[k]):.1f}° fuera del plano del brazo")

    # --- FK -------------------------------------------------------------------------------

    def codos(self, th) -> np.ndarray:
        """Codos J_k en el marco de la base, (3, 3)."""
        th = np.asarray(th, dtype=float)
        c, s = np.cos(self.phis), np.sin(self.phis)
        radial = self.radio_base + self.brazo * np.cos(th)
        return np.stack([radial * c, radial * s, -self.brazo * np.sin(th)], axis=1)

    def fk_plataforma(self, th) -> np.ndarray:
        """Centro de la plataforma en el marco de la base."""
        c, s = np.cos(self.phis), np.sin(self.phis)
        centros = self.codos(th) - self.radio_plataforma * np.stack([c, s, np.zeros(3)], axis=1)
        return _tres_esferas(centros, self.antebrazo)

    def fk(self, th) -> np.ndarray:
        """TCP en el mundo."""
        return self.tcp_de_plataforma(self.fk_plataforma(th))

    # --- pasivos y dibujo -----------------------------------------------------------------

    def conos(self, th, p) -> np.ndarray:
        """Inclinación de cada antebrazo fuera del plano de su brazo (rad)."""
        c, s = np.cos(self.phis), np.sin(self.phis)
        A = np.asarray(p) + self.radio_plataforma * np.stack([c, s, np.zeros(3)], axis=1)
        f = (A - self.codos(th)) / self.antebrazo
        fuera = -s * f[:, 0] + c * f[:, 1]
        return np.arcsin(np.clip(np.abs(fuera), 0.0, 1.0))

    def poses(self, th, giro: float = 0.0) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Pose en el mundo (pos, quat w x y z) de cada pieza móvil, para dibujar:
        brazo_k (centro del brazo; x a lo largo del brazo, y por el eje del motor),
        barra_k_j (centro de cada barra del antebrazo; z a lo largo) y plataforma (centro,
        girada `giro` alrededor de z)."""
        th = np.asarray(th, dtype=float)
        p = self.fk_plataforma(th)
        J = self.codos(th)
        out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for k, phi in enumerate(self.phis):
            c, s = math.cos(phi), math.sin(phi)
            S = np.array([self.radio_base * c, self.radio_base * s, 0.0])
            # brazo: girar phi alrededor de z y después θ alrededor del eje y local (baja con θ > 0)
            q = _qmul(_qz(phi), _qy(th[k]))
            out[f"brazo_{k}"] = (self.base + (S + J[k]) / 2, q)
            A = p + self.radio_plataforma * np.array([c, s, 0.0])
            tang = np.array([-s, c, 0.0])
            q_barra = _quat_z_a(A - J[k])
            for j, lado in enumerate((-0.5, 0.5)):
                off = tang * lado * self.separacion
                out[f"barra_{k}_{j}"] = (self.base + (J[k] + A) / 2 + off, q_barra)
        out["plataforma"] = (self.base + p, _qz(giro))
        return out


def _envolver(t: float) -> float:
    return (t + math.pi) % (2 * math.pi) - math.pi


def _tres_esferas(c: np.ndarray, radio: float) -> np.ndarray:
    """Punto de abajo a distancia `radio` de los tres centros (filas de `c`)."""
    ex = c[1] - c[0]
    d = np.linalg.norm(ex)
    ex = ex / d
    v = c[2] - c[0]
    i = float(np.dot(ex, v))
    ey = v - i * ex
    j = np.linalg.norm(ey)
    ey = ey / j
    ez = np.cross(ex, ey)
    x = d / 2                                   # radios iguales
    y = (i * i + j * j - 2 * i * x) / (2 * j)
    z2 = radio * radio - x * x - y * y
    if z2 < 0:
        raise FueraDeAlcance("los antebrazos no se cruzan: ángulos imposibles")
    z = math.sqrt(z2)
    p1 = c[0] + x * ex + y * ey + z * ez
    p2 = c[0] + x * ex + y * ey - z * ez
    return p1 if p1[2] < p2[2] else p2


def _qz(a: float) -> np.ndarray:
    return np.array([math.cos(a / 2), 0.0, 0.0, math.sin(a / 2)])


def _qy(a: float) -> np.ndarray:
    return np.array([math.cos(a / 2), 0.0, math.sin(a / 2), 0.0])


def _qmul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ])


def _quat_z_a(v) -> np.ndarray:
    """Cuaternión que lleva el eje z a la dirección de `v` (el giro más corto)."""
    v = np.asarray(v, dtype=float)
    v = v / np.linalg.norm(v)
    w = 1.0 + v[2]
    if w < 1e-12:                               # v = −z
        return np.array([0.0, 1.0, 0.0, 0.0])
    q = np.array([w, -v[1], v[0], 0.0])
    return q / np.linalg.norm(q)
