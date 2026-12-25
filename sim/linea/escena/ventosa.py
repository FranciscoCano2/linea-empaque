"""Ventosa del delta y placa del SCARA: pega la caja al tocarla y la suelta al cortar el vacío.

Como dice el anteproyecto, no se simula el vacío: al tocar, una soldadura (restricción
`weld` de MuJoCo) une la caja a la plataforma del delta con la pose relativa que tenían en
ese momento. La caja sigue siendo un cuerpo libre, con gravedad y choques: si el robot la
lleva contra otra caja o contra una guía, chocan de verdad. Al cortar el vacío se apaga la
soldadura y la caja vuelve a la física con la velocidad que llevaba.

"Tocar" es que la punta de la ventosa (el TCP) esté sobre la cara de arriba de la caja: su
centro dentro de la cara y a no más de `TOQUE` por encima (el fuelle de la ventosa cede) ni
más de `HUNDIDA` por debajo.

Hay una soldadura por cuerpo de caja, todas apagadas al armar el modelo (`agregar_soldaduras`).
"""

from __future__ import annotations

from dataclasses import dataclass

import mujoco
import numpy as np

TOQUE = 0.003        # m: el fuelle cede esto, así que toca hasta esta distancia sobre la cara
HUNDIDA = 0.002      # m: más abajo la punta estaría metida en la caja (error de pose)
# constante de tiempo de la soldadura: rígida (2 pasos de 1 ms) para que la caja no se atrase
# con las aceleraciones del delta (30 m/s² con 0,002 s dan unos 0,1 mm)
SOLREF_SOLDADURA = [0.002, 1.0]


def nombre_soldadura(cuerpo: str, prefijo: str = "ventosa") -> str:
    return f"{prefijo}_{cuerpo}"


def agregar_soldaduras(spec: mujoco.MjSpec, plataforma: str, cuerpos: list[str],
                       prefijo: str = "ventosa") -> None:
    for c in cuerpos:
        spec.add_equality(name=nombre_soldadura(c, prefijo), type=mujoco.mjtEq.mjEQ_WELD,
                          objtype=mujoco.mjtObj.mjOBJ_BODY, name1=plataforma, name2=c,
                          active=False, solref=SOLREF_SOLDADURA)


@dataclass
class Toma:
    t: float
    cuerpo: int
    relpos: np.ndarray          # m, centro de la caja en el marco de la plataforma
    relquat: np.ndarray         # orientación de la caja respecto de la plataforma


class Ventosa:
    def __init__(self, m: mujoco.MjModel, plataforma: int, largo: float, cuerpos: dict[int, np.ndarray],
                 prefijo: str = "ventosa", punta: np.ndarray | None = None):
        """`cuerpos`: cuerpo de caja -> medias (m) de la caja. La punta está `largo` debajo
        del centro de la plataforma, o en `punta` (en el marco de la herramienta) si se da.
        `prefijo`: el de las soldaduras de este robot."""
        self.punta = punta
        self.m = m
        self.plataforma = plataforma
        self.largo = largo
        self.cuerpos = np.array(sorted(cuerpos), dtype=np.int64)
        self.medias = np.array([cuerpos[b] for b in self.cuerpos])
        self.eq = {b: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_EQUALITY,
                                        nombre_soldadura(mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b), prefijo))
                   for b in self.cuerpos.tolist()}
        if min(self.eq.values()) < 0:
            raise ValueError("falta la soldadura de la ventosa de algún cuerpo de caja")
        self.pegada: Toma | None = None

    @property
    def vacio(self) -> bool:
        """Sensor de vacío: hay una caja pegada."""
        return self.pegada is not None

    def tcp(self, d: mujoco.MjData) -> np.ndarray:
        if self.punta is not None:
            return d.xpos[self.plataforma] + d.xmat[self.plataforma].reshape(3, 3) @ self.punta
        return d.xpos[self.plataforma] - d.xmat[self.plataforma].reshape(3, 3)[:, 2] * self.largo

    def bajo_la_punta(self, d: mujoco.MjData, habilitados=None) -> int:
        """Cuerpo de caja que la punta está tocando, o -1."""
        p = self.tcp(d)
        R = d.xmat[self.cuerpos].reshape(-1, 3, 3)
        local = np.einsum("nji,nj->ni", R, p - d.xpos[self.cuerpos])     # Rᵀ (p - c)
        h = self.medias
        toca = ((np.abs(local[:, 0]) <= h[:, 0]) & (np.abs(local[:, 1]) <= h[:, 1])
                & (local[:, 2] <= h[:, 2] + TOQUE) & (local[:, 2] >= h[:, 2] - HUNDIDA))
        if habilitados is not None:
            toca &= np.isin(self.cuerpos, habilitados)
        idx = np.nonzero(toca)[0]
        if idx.size == 0:
            return -1
        # si toca dos (no debería), la de la cara más alta
        return int(self.cuerpos[idx[np.argmax(d.xpos[self.cuerpos[idx], 2] + h[idx, 2])]])

    def scan(self, t: float, d: mujoco.MjData, vacio: bool, habilitados=None) -> tuple[str, int] | None:
        """Un paso. Con vacío pedido y nada pegado, pega lo que esté tocando; sin vacío, suelta.
        Devuelve ("toma", cuerpo), ("suelta", cuerpo) o None."""
        if vacio and self.pegada is None:
            b = self.bajo_la_punta(d, habilitados)
            if b < 0:
                return None
            return self.pegar(t, d, b)
        if not vacio and self.pegada is not None:
            b = self.pegada.cuerpo
            d.eq_active[self.eq[b]] = 0
            self.pegada = None
            return ("suelta", b)
        return None

    def pegar(self, t: float, d: mujoco.MjData, b: int) -> tuple[str, int]:
        """Suelda la caja con la pose relativa que tiene ahora."""
        pp, qp = d.xpos[self.plataforma], d.xquat[self.plataforma]
        Rp = d.xmat[self.plataforma].reshape(3, 3)
        relpos = Rp.T @ (d.xpos[b] - pp)
        qinv = np.empty(4)
        mujoco.mju_negQuat(qinv, qp)
        relquat = np.empty(4)
        mujoco.mju_mulQuat(relquat, qinv, d.xquat[b])
        e = self.eq[b]
        self.m.eq_data[e, 0:3] = 0.0              # ancla en el centro de la caja
        self.m.eq_data[e, 3:6] = relpos
        self.m.eq_data[e, 6:10] = relquat
        self.m.eq_data[e, 10] = 1.0               # escala de par
        d.eq_active[e] = 1
        self.pegada = Toma(t, b, relpos, relquat)
        return ("toma", b)


class PlacaVentosas:
    """Muchas ventosas chicas en una placa, con válvula propia: la que no toca una caja se cierra y no le quita vacío a
    las demás. Una caja queda tomada si la tapan enteras al menos `MIN_VENTOSAS`; la pega una sola soldadura."""

    MIN_VENTOSAS = 3

    def __init__(self, m: mujoco.MjModel, plataforma: int, puntas: np.ndarray, radio: float, cuerpos: dict[int, np.ndarray], prefijo: str):
        """`puntas`: (n, 2), m en el marco de la placa, que tiene el origen en el plano de las ventosas."""
        self.puntas = np.column_stack([puntas, np.zeros(len(puntas))])
        self.radio, self.plataforma = radio, plataforma
        self.una = {b: Ventosa(m, plataforma, 0.0, {b: h}, prefijo) for b, h in cuerpos.items()}
        self.medias = cuerpos
        self.con_vacio: dict[int, int] = {}              # caja pegada -> ventosas que la tienen

    @property
    def vacio(self) -> bool:
        return bool(self.con_vacio)

    @property
    def cerradas(self) -> int:
        """Vacuostatos: cuántas ventosas tienen una caja."""
        return sum(self.con_vacio.values())

    def scan(self, t: float, d: mujoco.MjData, vacio: bool, habilitados=None) -> list[tuple[str, int]]:
        if not vacio:
            sueltas = [self.una[b].scan(t, d, False) for b in self.con_vacio]
            self.con_vacio = {}
            return sueltas
        out = []
        p = d.xpos[self.plataforma] + self.puntas @ d.xmat[self.plataforma].reshape(3, 3).T
        for b in habilitados or ():
            if b in self.con_vacio or b not in self.una or np.hypot(*(d.xpos[b] - d.xpos[self.plataforma])[:2]) > 0.3:
                continue
            q = (p - d.xpos[b]) @ d.xmat[b].reshape(3, 3)
            h = self.medias[b]
            n = int(np.count_nonzero((np.abs(q[:, 0]) <= h[0] - self.radio) & (np.abs(q[:, 1]) <= h[1] - self.radio)
                                     & (q[:, 2] <= h[2] + TOQUE) & (q[:, 2] >= h[2] - HUNDIDA)))
            if n >= self.MIN_VENTOSAS:
                self.una[b].pegar(t, d, b)
                self.con_vacio[b] = n
                out.append(("toma", b))
        return out
