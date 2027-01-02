"""Mide la red con las imágenes de validación, que no vio al entrenar: aciertos de estado y error en mm y grados.

El mm se saca con la altura verdadera de cada caja. En la línea esa altura sale de la imagen de profundidad.

Uso (desde la raíz del repo, con el entorno de `requirements.lock`):
    ~/linea-datos/entorno-vision/Scripts/python vision/medir.py v1 --red v1
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rutas import CORRIDAS, DATOS, aislar_ultralytics  # noqa: E402

LADO = {"camara3": 1024}     # las demás, 640: cada imagen entra a la red en su tamaño
CERCA = 0.5                  # una detección es de una caja si su centro cae a menos de esta parte del lado corto
SANAS = ("caja", "pack")


def _rect(e: np.ndarray) -> tuple[np.ndarray, float, float, float]:
    """Centro, largo, ancho y giro (rad, entre 0 y pi) de cuatro esquinas. El largo es siempre el lado mayor."""
    a, b = e[1] - e[0], e[2] - e[1]
    a, b = (a, b) if np.hypot(*a) >= np.hypot(*b) else (b, a)
    return e.mean(0), float(np.hypot(*a)), float(np.hypot(*b)), float(np.arctan2(a[1], a[0]) % np.pi)


def sin_repetir(vistas: list[tuple[np.ndarray, int, float]]) -> list[tuple[np.ndarray, int, float]]:
    """Si la red marcó la misma caja dos veces, con dos estados, queda la más segura. `vistas`: (esquinas, clase, confianza)."""
    quedan: list = []
    for v in sorted(vistas, key=lambda v: -v[2]):
        c, _, w, _ = _rect(v[0])
        if all(np.hypot(*(_rect(o[0])[0] - c)) > CERCA * min(w, _rect(o[0])[2]) for o in quedan):
            quedan.append(v)
    return quedan


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("datos")
    ap.add_argument("--red", required=True, help="nombre de la corrida de entrenamiento")
    ap.add_argument("--confianza", type=float, default=0.4)
    ap.add_argument("--cuantas", type=int, default=10**6, help="imágenes por cámara")
    ap.add_argument("--donde", default="0", help="0: la placa de video; cpu")
    a = ap.parse_args()
    aislar_ultralytics()
    from ultralytics import YOLO
    base = DATOS / a.datos
    red = YOLO(CORRIDAS / a.red / "weights" / "best.pt")
    clases = list(red.names.values())
    opticas = json.loads((base / "camaras.json").read_text(encoding="utf-8"))
    verdad = {v["imagen"]: v["cajas"] for v in map(json.loads, (base / "verdad.jsonl").read_text(encoding="utf-8").splitlines())}
    confusion = np.zeros((len(clases) + 1, len(clases) + 1), dtype=int)     # fila, la verdad; la última es "no hay nada"
    sanas = [clases.index(n) for n in SANAS]
    malas = [k for k in range(len(clases)) if k not in sanas]
    for camara, o in opticas.items():
        ancho, alto = o["pixeles"]
        errores, peores, ms, asoman = [], [], [], 0
        cuenta = np.zeros_like(confusion)
        for ruta in sorted((base / "images/val").glob(f"{camara}-*.png"))[:a.cuantas]:
            r = red.predict(str(ruta), imgsz=LADO.get(camara, 640), conf=a.confianza, device=a.donde, verbose=False)[0]
            ms.append(sum(r.speed.values()))
            vistas = sin_repetir([(x, int(k), float(p)) for x, k, p in zip(r.obb.xyxyxyxy.cpu().numpy(), r.obb.cls.cpu().numpy(), r.obb.conf.cpu().numpy())])
            renglones = (base / "labels/val" / f"{ruta.stem}.txt").read_text(encoding="utf-8").splitlines()
            for renglon, caja in zip(renglones, verdad[ruta.stem], strict=True):
                esq = np.array(renglon.split()[1:], dtype=float).reshape(4, 2) * (ancho, alto)
                c, l, w, g = _rect(esq)
                k = int(renglon.split()[0])
                cerca = [(np.hypot(*(_rect(x)[0] - c)), i) for i, (x, _, _) in enumerate(vistas)]
                if not cerca or min(cerca)[0] > CERCA * w:
                    cuenta[k, -1] += 1
                    continue
                x, kx, _ = vistas.pop(min(cerca)[1])
                cuenta[k, kx] += 1
                # el error se mide en las que se ven enteras: a las cortadas por el borde la línea no las toma
                if caja["visible"] < 0.98 or np.any(esq < 1) or np.any(esq > np.array([ancho, alto]) - 1):
                    continue
                c2, l2, w2, g2 = _rect(x)
                mm = 1000 * (o["altura_m"] - caja["medidas_m"][2]) / o["foco_px"]
                giro = abs((g2 - g + np.pi / 2) % np.pi - np.pi / 2) if l > 1.1 * w else np.nan      # casi cuadrada: el lado mayor no dice nada
                errores.append((np.hypot(*(c2 - c)) * mm, abs(l2 - l) * mm, abs(w2 - w) * mm, np.degrees(giro)))
                peores.append((errores[-1][0], ruta.stem))
            for x, kx, _ in vistas:
                # las que se ven menos de la mitad no llevan etiqueta: marcarlas no es un error
                if np.any(x < 3) or np.any(x > np.array([ancho, alto]) - 3):
                    asoman += 1
                else:
                    cuenta[-1, kx] += 1
        e = np.array(errores).reshape(-1, 4)
        print(f"\n{camara}: {len(ms)} imágenes, {np.median(ms):.0f} ms cada una; {len(e)} cajas enteras")
        for n, x in zip(("centro mm", "largo mm", "ancho mm", "giro °"), e.T):
            x = x[~np.isnan(x)]
            if not len(x):
                continue
            print(f"  {n:10} mediana {np.median(x):5.2f}   95 % {np.percentile(x, 95):5.2f}   máximo {x.max():5.2f}")
        print(f"  defectuosas tomadas por sanas: {cuenta[np.ix_(malas, sanas)].sum()} de {cuenta[malas].sum()}; sanas por defectuosas: "
              f"{cuenta[np.ix_(sanas, malas)].sum()} de {cuenta[sanas].sum()}; sin ver: {cuenta[:-1, -1].sum()}; de más: {cuenta[-1].sum()}, y {asoman} asomando por el borde")
        print("  peores:", ", ".join(f"{n} ({v:.1f})" for v, n in sorted(peores, reverse=True)[:4]))
        confusion += cuenta
    nombres = [*clases, "nada"]
    print("\nfila: la verdad; columna: lo que dijo la red\n" + " " * 12 + "".join(f"{n:>11}" for n in nombres))
    for n, fila in zip(nombres, confusion):
        print(f"{n:12}" + "".join(f"{x:11d}" for x in fila))


if __name__ == "__main__":
    main()
