"""Criterio de cierre de F1: corre un universo, escribe su guion y mide cada punto del criterio.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/criterio_f1.py universos/f1-suelto.json [--guion ruta]

Imprime una tabla y deja el detalle en salidas/criterio/<universo>.json. El observador solo
mira (penetración de los contactos en cada paso): no cambia la simulación, así que el guion
sale igual que con scripts/precalcular.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena import disposicion as disp_mod  # noqa: E402
from linea.escena.danos import TIPO  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import escribir  # noqa: E402

V_QUIETA = 0.02          # m/s: por debajo, la caja está quieta en la cola (V_COLA de linea.py)
CERCA_LIMITE = 0.2e-3    # kg: cajas tan cerca del límite de tolerancia se informan aparte


class Penetracion:
    """Peor penetración (dist < 0 en los contactos) en toda la corrida, por categoría:
    caja-caja, caja-cinta (cintas y balanza), caja-fijo (tope, guías, tolva, piso),
    caja-empujador y soportes (bandejas y cajas de envío sobre C2 y C3)."""

    def __init__(self, m, disp, umbral: float = 1e-3):
        import mujoco
        self.umbral = umbral
        nombres = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or f"geom{g}" for g in range(m.ngeom)]
        self.nombres = nombres
        cintas = set(disp.cintas)
        paletas = {"empujador", *(f"empujador_{n}" for n in disp.empujadores)}
        clase = np.zeros(m.ngeom, dtype=int)            # 0 fijo · 1 cinta · 2 caja · 3 soporte · 4 empujador
        for g, n in enumerate(nombres):
            if n in cintas:
                clase[g] = 1
            elif n[:3] in ("F1_", "F2_", "F3_"):
                clase[g] = 2
            elif n.startswith(("bandeja_", "caja_envio_")):
                clase[g] = 3
            elif n in paletas:
                clase[g] = 4
        self.clase = clase
        self.piso_tolva = nombres.index("tolva_piso")
        x0, x1, y0, y1, _, _ = disp.tolva
        self.tolva_xy = (x0 - 0.03, x1 + 0.03, y0 - 0.03, y1 + 0.03)   # con las paredes
        self.peor: dict[str, dict] = {}
        self.pasos_sobre_umbral: dict[str, int] = {}
        self.por_zona: dict[str, dict] = {}

    NOMBRE = {0: "fijo", 1: "cinta", 2: "caja", 3: "soporte", 4: "empujador"}

    def __call__(self, t, m, d, activas, soportes=()):
        n = d.ncon
        if n == 0:
            return
        dist = d.contact.dist[:n]
        sel = dist < 0
        if not sel.any():
            return
        geom = d.contact.geom[:n]
        a, b = self.clase[geom[:, 0]], self.clase[geom[:, 1]]
        codigo = np.maximum(a, b) * 5 + np.minimum(a, b)
        for c in np.unique(codigo[sel]):
            idx = np.nonzero(sel & (codigo == c))[0]
            i = idx[np.argmin(dist[idx])]
            pen = -float(dist[i])
            cat = f"{self.NOMBRE[c // 5]}-{self.NOMBRE[c % 5]}"
            if pen * 1000 > self.peor.get(cat, {}).get("mm", 0.0):
                g1, g2 = geom[i]
                self.peor[cat] = {"mm": round(pen * 1000, 4), "t_s": round(float(t), 3),
                                  "entre": [self.nombres[g1], self.nombres[g2]]}
            if pen > self.umbral:
                self.pasos_sobre_umbral[cat] = self.pasos_sobre_umbral.get(cat, 0) + 1
        # zonas del criterio: línea (cintas y cola), empujador, paredes de la tolva, caída en la tolva
        pos = d.contact.pos[:n]
        x0, x1, y0, y1 = self.tolva_xy
        en_tolva = (pos[:, 0] > x0) & (pos[:, 0] < x1) & (pos[:, 1] > y0) & (pos[:, 1] < y1)
        con_emp = (a == 4) | (b == 4)
        caida = en_tolva & ~con_emp & (((a == 2) & (b == 2)) | (geom[:, 0] == self.piso_tolva)
                                       | (geom[:, 1] == self.piso_tolva))
        zonas = {"linea": sel & ~en_tolva & ~con_emp, "empujador": sel & con_emp,
                 "tolva_paredes": sel & en_tolva & ~con_emp & ~caida, "tolva_caida": sel & caida}
        for z, msk in zonas.items():
            if msk.any():
                idx = np.nonzero(msk)[0]
                i = idx[np.argmin(dist[idx])]
                pen = -float(dist[i]) * 1000
                if pen > self.por_zona.get(z, {}).get("mm", 0.0):
                    g1, g2 = geom[i]
                    self.por_zona[z] = {"mm": round(pen, 4), "t_s": round(float(t), 3),
                                        "entre": [self.nombres[g1], self.nombres[g2]]}


# Solape máximo por zona (criterio de cierre de F1, con las tolerancias que decidió el autor
# el 21/12/2026: el paso de 1 ms no alcanza para los golpes a 2,5–2,8 m/s del camino de rechazo).
LIMITE_SOLAPE_MM = {"linea": 1.0, "empujador": 5.0, "tolva_paredes": 5.0, "tolva_caida": 8.0}
GOLPE = 0.3              # s después de que una caja llega a la cola: el golpe la empuja, no es temblor

HUECO_COLA = 0.005       # m: dos cajas están apoyadas si las separa menos que esto (giros de hasta 2°)
ASENTADA = 0.2           # s en la cola antes de contar su velocidad (la llegada no es temblor)
APOYADA = 0.0004         # m: más alta que esto ya no está sobre la cinta (el retiro la empezó a subir)


def cola(u, r, disp) -> dict:
    """La cola es la cadena de cajas apoyadas una contra otra desde la más adelantada sobre
    el último tramo de C1; está contra el tope si la primera toca el tope. Se mide sobre
    las muestras a 100 Hz: largo de la cadena y velocidad de las cajas que llevan al menos
    `ASENTADA` en ella cuando la primera lleva al menos `ASENTADA` contra el tope (fuera de
    eso, la cola avanza a propósito después de cada retiro). El temblor se mide fuera de los
    `GOLPE` s que siguen a cada llegada a la cola; lo de esos instantes se informa aparte."""
    c1 = disp.recta("c1")
    z, x_tope = disp.z_cinta, c1.hasta[0]
    por_k: dict[int, list] = {}
    for p in r.piezas:
        t, pos = np.asarray(p.t), np.asarray(p.pos)
        hx, _, hz = u.formatos[p.caja.formato].medias
        k = np.round(t * 100).astype(int)
        exacta = np.abs(t * 100 - k) < 1e-6
        en = exacta & (pos[:, 0] >= c1.desde[0]) & (pos[:, 0] <= x_tope) & (np.abs(pos[:, 1]) < 0.1) \
            & (np.abs(pos[:, 2] - z - hz) < APOYADA)
        for i in np.nonzero(en)[0]:
            por_k.setdefault(int(k[i]), []).append((p.caja.id, pos[i, 0], hx))
    pasos = range(int(u.duracion * 100) + 1)
    largo = np.zeros(len(pasos), dtype=int)
    contra_tope = np.zeros(len(pasos), dtype=bool)
    previa: dict[int, float] = {}        # id -> x en la muestra anterior
    desde: dict[int, int] = {}           # id -> desde qué muestra está en la cadena
    velocidades, tras_golpe = [], []
    ultima_llegada = -10**9
    tope_desde = None                    # desde qué muestra la primera está contra el tope sin cortes
    for k in pasos:
        cajas = sorted(por_k.get(k, []), key=lambda c: -c[1])
        cadena = []
        for c in cajas:
            if not cadena or (cadena[-1][1] - cadena[-1][2]) - (c[1] + c[2]) < HUECO_COLA:
                cadena.append(c)
            else:
                break
        largo[k] = len(cadena)
        contra_tope[k] = bool(cadena) and cadena[0][1] + cadena[0][2] >= x_tope - 0.003
        ids = {c[0] for c in cadena}
        if ids - desde.keys():
            ultima_llegada = k
        desde = {i: desde.get(i, k) for i in ids}
        tope_desde = (tope_desde if tope_desde is not None else k) if contra_tope[k] else None
        if contra_tope[k] and k - tope_desde >= ASENTADA * 100:
            for i, x, _ in cadena:
                if i in previa and k - desde[i] >= ASENTADA * 100:
                    v_i = abs(x - previa[i]) * 100
                    (tras_golpe if k - ultima_llegada < GOLPE * 100 else velocidades).append(v_i)
        previa = {c[0]: c[1] for c in cajas}
    lleno = np.nonzero(largo >= u.cola_objetivo)[0]
    inicio = int(lleno[0]) if lleno.size else len(largo)
    tras = largo[inicio:]
    v = np.asarray(velocidades)
    vg = np.asarray(tras_golpe)
    return {
        "max_cajas": int(largo.max()),
        "llega_al_objetivo_s": inicio / 100,
        "largo_tras_llenarse": {"min": int(tras.min()) if tras.size else 0,
                                "mediana": float(np.median(tras)) if tras.size else 0.0,
                                "fraccion_con_objetivo": float((tras >= u.cola_objetivo).mean()) if tras.size else 0.0},
        "fraccion_contra_tope": float(contra_tope[inicio:].mean()) if tras.size else 0.0,
        "velocidad_asentadas_mm_s": {"media": float(v.mean() * 1000) if v.size else float("nan"),
                                     "p99": float(np.percentile(v, 99) * 1000) if v.size else float("nan"),
                                     "muestras": int(v.size)},
        "velocidad_tras_golpe_mm_s": {"media": float(vg.mean() * 1000) if vg.size else float("nan"),
                                      "p99": float(np.percentile(vg, 99) * 1000) if vg.size else float("nan"),
                                      "muestras": int(vg.size)},
    }


def clasificacion(u, r) -> dict:
    """Peso real fuera de tolerancia, o caja dañada ↔ termina en la tolva."""
    pes = {e["id"]: e for e in r.eventos if e["tipo"] == "pesaje" and "id" in e}
    res = {"pesadas": 0, "fuera_de_tolerancia": 0, "fuera_en_tolva": 0, "dentro_en_tolva": 0,
           "cerca_del_limite": 0, "en_transito_al_final": 0, "danadas": 0, "danadas_en_tolva": 0}
    malas = []
    for p in r.piezas:
        e = pes.get(p.caja.id)
        if e is None or e.get("interrumpida"):
            continue                                # la que se pesaba en una parada se rechaza siempre
        res["pesadas"] += 1
        f = u.formatos[p.caja.formato]
        margen = abs(p.caja.peso - f.peso) - u.tolerancia_sigma * f.sigma
        danada = p.caja.defecto in TIPO
        if abs(margen) < CERCA_LIMITE and not danada:
            res["cerca_del_limite"] += 1
            continue
        if not e["aceptada"] and p.destino == "" and e["t"] > u.duracion - 2.0:
            res["en_transito_al_final"] += 1        # decidida, todavía camino al empujador
            continue
        fuera = margen > 0
        en_tolva = p.destino == "rechazo"
        if danada:
            fuera = True                            # se rechaza siempre, pese lo que pese
            res["danadas"] += 1
            res["danadas_en_tolva"] += en_tolva
        else:
            res["fuera_de_tolerancia"] += fuera
            res["fuera_en_tolva"] += fuera and en_tolva
            res["dentro_en_tolva"] += not fuera and en_tolva
        if fuera != en_tolva:
            malas.append({"id": p.caja.id, "defecto": p.caja.defecto, "destino": p.destino})
    res["mal_clasificadas"] = malas
    return res


def flancos(u, r, disp) -> dict:
    """Cuántas cajas pasaron el frente por cada haz, contra los flancos de subida grabados."""
    lugares = {"camara": disp.camara1[0], "s1": disp.sensores["s1"].pos[0], "s2": disp.sensores["s2"].pos[0]}
    subidas = {"camara": sum(e["tipo"] == "camara" for e in r.eventos),
               "s1": sum(e["tipo"] == "s1" and e["valor"] == 1 for e in r.eventos),
               "s2": sum(e["tipo"] == "s2" and e["valor"] == 1 for e in r.eventos)}
    pasaron = {}
    for n, x in lugares.items():
        pasaron[n] = sum(
            1 for p in r.piezas
            if len(p.pos) and (np.asarray(p.pos)[:, 0] + u.formatos[p.caja.formato].medias[0]).max() >= x
        )
    return {n: {"flancos": subidas[n], "cajas": pasaron[n]} for n in lugares}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--guion", help="dónde escribir el guion (por defecto salidas/guiones/<universo>.guion)")
    args = ap.parse_args()
    u = cargar(args.universo)
    disp = disp_mod.cargar(u.disposicion)
    from linea.escena.linea import armar_modelo
    pen = Penetracion(armar_modelo(u).m, disp)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=pen)
    reloj = time.perf_counter() - t0
    destino = Path(args.guion) if args.guion else RAIZ / "salidas" / "guiones" / f"{u.nombre}.guion"
    escribir(r, destino)
    datos = destino.read_bytes()
    from linea.guion.formato import Guion
    met = Guion.de_bytes(datos).encabezado["metricas"]
    c = r.contadores
    informe = {
        "universo": u.nombre,
        "reloj_s": round(reloj, 1),
        "cajas": len(r.piezas),
        "max_en_escena": r.max_en_escena,
        "contadores": c,
        "metricas_guion": met,
        "penetracion_por_zona": pen.por_zona,
        "penetracion_limite_mm": LIMITE_SOLAPE_MM,
        "penetracion_por_categoria": pen.peor,
        "pasos_con_penetracion_sobre_1mm": pen.pasos_sobre_umbral,
        "cola": cola(u, r, disp),
        "clasificacion": clasificacion(u, r),
        "flancos": flancos(u, r, disp),
        "guion": {"ruta": str(destino.relative_to(RAIZ)) if destino.is_relative_to(RAIZ) else str(destino),
                  "kB": round(len(datos) / 1e3, 1),
                  "MB_por_min": round(len(datos) / 1e6 / (u.duracion / 60), 4),
                  "sha256": hashlib.sha256(datos).hexdigest()},
    }
    sal = RAIZ / "salidas" / "criterio" / f"{u.nombre}-{destino.stem}.json"
    sal.parent.mkdir(parents=True, exist_ok=True)
    sal.write_text(json.dumps(informe, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    print(json.dumps(informe, indent=2, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main()
