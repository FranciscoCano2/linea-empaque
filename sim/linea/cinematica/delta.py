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
from functools import cached_property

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

    @cached_property
    def phis(self) -> np.ndarray:
        return self.giro_base + TERCIO * np.arange(3)

    @cached_property
    def _base(self) -> tuple[float, float, float]:
        return tuple(np.asarray(self.base, dtype=float).tolist())

    @cached_property
    def _brazos(self) -> tuple[tuple[float, float, float], ...]:
        """(phi, cos phi, sin phi) de cada brazo."""
        return tuple((phi, math.cos(phi), math.sin(phi)) for phi in self.phis.tolist())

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
        p = self.plataforma_de_tcp(tcp).tolist()
        R, r, L1, L2 = self.radio_base, self.radio_plataforma, self.brazo, self.antebrazo
        th = np.empty(3)
        for k, (_, c, s) in enumerate(self._brazos):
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
        th = np.asarray(th, dtype=float).tolist()
        for k, t in enumerate(th):
            if not lo - 1e-12 <= t <= hi + 1e-12:
                raise FueraDeAlcance(f"brazo {k}: θ = {math.degrees(t):.1f}° fuera de "
                                     f"[{math.degrees(lo):.0f}°, {math.degrees(hi):.0f}°]")
        if p is None:
            p = self.fk_plataforma(th)
        conos = self._conos(th, p)
        k = conos.index(max(conos))
        if conos[k] > self.cono_max + 1e-12:
            raise FueraDeAlcance(f"rótula {k}: {math.degrees(conos[k]):.1f}° fuera del plano del brazo")

    # --- FK -------------------------------------------------------------------------------

    def codos(self, th) -> np.ndarray:
        """Codos J_k en el marco de la base, (3, 3)."""
        return np.array(self._codos(np.asarray(th, dtype=float).tolist()))

    def _codos(self, th: list[float]) -> list[list[float]]:
        out = []
        for t, (_, c, s) in zip(th, self._brazos):
            radial = self.radio_base + self.brazo * math.cos(t)
            out.append([radial * c, radial * s, -self.brazo * math.sin(t)])
        return out

    def fk_plataforma(self, th) -> np.ndarray:
        """Centro de la plataforma en el marco de la base."""
        return np.array(self._fk(self._codos(np.asarray(th, dtype=float).tolist())))

    def fk_lote(self, th: np.ndarray) -> np.ndarray:
        """`fk_plataforma` para muchas poses a la vez: (n, 3) ángulos -> (n, 3) centros."""
        th = np.asarray(th, dtype=float)
        dirs = np.array([[c, s] for _, c, s in self._brazos])
        radial = self.radio_base + self.brazo * np.cos(th) - self.radio_plataforma
        c = np.concatenate([radial[..., None] * dirs, -self.brazo * np.sin(th)[..., None]], axis=2)
        ex = c[:, 1] - c[:, 0]
        d = np.linalg.norm(ex, axis=1, keepdims=True)
        ex = ex / d
        v = c[:, 2] - c[:, 0]
        i = (ex * v).sum(axis=1, keepdims=True)
        ey = v - i * ex
        j = np.linalg.norm(ey, axis=1, keepdims=True)
        ey = ey / j
        ez = np.cross(ex, ey)
        x = d / 2
        y = (i * i + j * j - 2 * i * x) / (2 * j)
        z2 = self.antebrazo ** 2 - x * x - y * y
        if (z2 < 0).any():
            raise FueraDeAlcance("los antebrazos no se cruzan: ángulos imposibles")
        return c[:, 0] + x * ex + y * ey - np.sign(ez[:, 2:]) * np.sqrt(z2) * ez

    def _fk(self, J: list[list[float]]) -> list[float]:
        r = self.radio_plataforma
        return _tres_esferas([[x - r * c, y - r * s, z] for (x, y, z), (_, c, s) in zip(J, self._brazos)],
                             self.antebrazo)

    def fk(self, th) -> np.ndarray:
        """TCP en el mundo."""
        return self.tcp_de_plataforma(self.fk_plataforma(th))

    # --- pasivos y dibujo -----------------------------------------------------------------

    def conos(self, th, p) -> np.ndarray:
        """Inclinación de cada antebrazo fuera del plano de su brazo (rad)."""
        return np.array(self._conos(np.asarray(th, dtype=float).tolist(), p))

    def _conos(self, th: list[float], p) -> list[float]:
        r, out = self.radio_plataforma, []
        for J, (_, c, s) in zip(self._codos(th), self._brazos):
            fx = (float(p[0]) + r * c - J[0]) / self.antebrazo
            fy = (float(p[1]) + r * s - J[1]) / self.antebrazo
            out.append(math.asin(min(abs(-s * fx + c * fy), 1.0)))
        return out

    def poses(self, th, giro: float = 0.0) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Pose en el mundo (pos, quat w x y z) de cada pieza móvil, para dibujar:
        brazo_k (centro del brazo; x a lo largo del brazo, y por el eje del motor),
        barra_k_j (centro de cada barra del antebrazo; z a lo largo) y plataforma (centro,
        girada `giro` alrededor de z)."""
        th = np.asarray(th, dtype=float).tolist()
        J = self._codos(th)
        px, py, pz = self._fk(J)
        bx, by, bz = self._base
        R, r = self.radio_base, self.radio_plataforma
        out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for k, (phi, c, s) in enumerate(self._brazos):
            jx, jy, jz = J[k]
            # brazo: girar phi alrededor de z y después θ alrededor del eje y local (baja con θ > 0)
            out[f"brazo_{k}"] = (np.array([bx + (R * c + jx) / 2, by + (R * s + jy) / 2, bz + (0.0 + jz) / 2]),
                                 _qmul(_qz(phi), _qy(th[k])))
            ax, ay = px + r * c, py + r * s
            q_barra = _quat_z_a((ax - jx, ay - jy, pz - jz))
            for j, lado in enumerate((-0.5, 0.5)):
                out[f"barra_{k}_{j}"] = (np.array([bx + (jx + ax) / 2 + -s * lado * self.separacion,
                                                   by + (jy + ay) / 2 + c * lado * self.separacion,
                                                   bz + (jz + pz) / 2]), q_barra)
        out["plataforma"] = (np.array([bx + px, by + py, bz + pz]), _qz(giro))
        return out


def _envolver(t: float) -> float:
    return (t + math.pi) % (2 * math.pi) - math.pi


def _tres_esferas(c, radio: float) -> list[float]:
    """Punto de abajo a distancia `radio` de los tres centros (filas de `c`)."""
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = c
    ex, ey, ez = bx - ax, by - ay, bz - az
    d = math.sqrt(ex * ex + ey * ey + ez * ez)
    ex, ey, ez = ex / d, ey / d, ez / d
    vx, vy, vz = cx - ax, cy - ay, cz - az
    i = ex * vx + ey * vy + ez * vz
    fx, fy, fz = vx - i * ex, vy - i * ey, vz - i * ez
    j = math.sqrt(fx * fx + fy * fy + fz * fz)
    fx, fy, fz = fx / j, fy / j, fz / j
    gx, gy, gz = ey * fz - ez * fy, ez * fx - ex * fz, ex * fy - ey * fx
    x = d / 2                                   # radios iguales
    y = (i * i + j * j - 2 * i * x) / (2 * j)
    z2 = radio * radio - x * x - y * y
    if z2 < 0:
        raise FueraDeAlcance("los antebrazos no se cruzan: ángulos imposibles")
    z = math.sqrt(z2)
    mx, my, mz = ax + x * ex + y * fx, ay + x * ey + y * fy, az + x * ez + y * fz
    if mz + z * gz < mz - z * gz:
        return [mx + z * gx, my + z * gy, mz + z * gz]
    return [mx - z * gx, my - z * gy, mz - z * gz]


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
    x, y, z = v
    n = math.sqrt(x * x + y * y + z * z)
    x, y, z = x / n, y / n, z / n
    w = 1.0 + z
    if w < 1e-12:                               # v = −z
        return np.array([0.0, 1.0, 0.0, 0.0])
    n = math.sqrt(w * w + y * y + x * x)
    return np.array([w / n, -y / n, x / n, 0.0])
