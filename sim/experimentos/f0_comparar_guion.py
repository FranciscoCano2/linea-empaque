"""F0 · Formato del guion: propio (JSON + binario) contra animaciones glTF (.glb).

Toma el guion propio ya generado y arma un .glb con exactamente las mismas claves:
un nodo por pieza con su malla de caja y tres canales de animación (traslación y giro
lineales, y escala en escalón 0 -> 1 -> 0 para aparecer y desaparecer, que glTF no
tiene de otro modo). Compara tamaños crudos y comprimidos con gzip, y como referencia,
el volcado de todas las poses a 30 Hz sin reducir.

Uso (desde la raíz, después de scripts/precalcular.py universos/f0-prueba.json):
    sim/.venv/Scripts/python sim/experimentos/f0_comparar_guion.py salidas/guiones/f0-prueba.guion
"""

from __future__ import annotations

import gzip
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from linea.guion.formato import Guion  # noqa: E402

FLOAT, SHORT = 5126, 5122


def glb(g: Guion) -> bytes:
    enc, claves = g.encabezado, g.claves
    hx, hy, hz = next(iter(enc["formas"].values()))["medias"]
    binario = bytearray()
    vistas, accesores = [], []

    def agregar(arr: np.ndarray, tipo: str, comp: int, normalizado=False, minmax=False) -> int:
        while len(binario) % 4:
            binario.append(0)
        vistas.append({"buffer": 0, "byteOffset": len(binario), "byteLength": arr.nbytes})
        binario.extend(arr.tobytes())
        acc = {"bufferView": len(vistas) - 1, "componentType": comp, "count": len(arr), "type": tipo}
        if normalizado:
            acc["normalized"] = True
        if minmax:
            acc["min"], acc["max"] = [float(arr.min())], [float(arr.max())]
        accesores.append(acc)
        return len(accesores) - 1

    # malla de caja: 8 vértices y 36 índices (sin normales, para no inflar)
    v = np.array([[sx * hx, sy * hy, sz * hz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], np.float32)
    caras = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    idx = np.array([i for a, b, c, d in caras for i in (a, b, c, a, c, d)], np.uint16)
    a_pos = agregar(v, "VEC3", FLOAT)
    accesores[a_pos]["min"], accesores[a_pos]["max"] = v.min(0).tolist(), v.max(0).tolist()
    a_idx = agregar(idx, "SCALAR", 5123)

    nodos, canales, muestreadores = [], [], []
    inicio = 0
    for p in enc["piezas"]:
        c = claves[inicio:inicio + p["claves"]]
        inicio += p["claves"]
        n = len(nodos)
        nodos.append({"mesh": 0, "scale": [0, 0, 0]})
        a_t = agregar(c["t"].astype(np.float32), "SCALAR", FLOAT, minmax=True)
        a_tr = agregar(c["p"].astype(np.float32), "VEC3", FLOAT)
        q = c["q"][:, [1, 2, 3, 0]].copy()          # glTF: x, y, z, w
        a_rot = agregar(q.astype(np.int16), "VEC4", SHORT, normalizado=True)
        if p["aparece_s"] > 0:
            te = np.array([0.0, p["aparece_s"], p["desaparece_s"]], np.float32)
            esc = np.array([[0, 0, 0], [1, 1, 1], [0, 0, 0]], np.float32)
        else:   # glTF pide tiempos estrictamente crecientes
            te = np.array([0.0, p["desaparece_s"]], np.float32)
            esc = np.array([[1, 1, 1], [0, 0, 0]], np.float32)
        a_te = agregar(te, "SCALAR", FLOAT, minmax=True)
        a_esc = agregar(esc, "VEC3", FLOAT)
        for camino, entrada, salida, interp in (
            ("translation", a_t, a_tr, "LINEAR"),
            ("rotation", a_t, a_rot, "LINEAR"),
            ("scale", a_te, a_esc, "STEP"),
        ):
            muestreadores.append({"input": entrada, "output": salida, "interpolation": interp})
            canales.append({"sampler": len(muestreadores) - 1, "target": {"node": n, "path": camino}})

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodos)))}],
        "nodes": nodos,
        "meshes": [{"primitives": [{"attributes": {"POSITION": a_pos}, "indices": a_idx}]}],
        "animations": [{"channels": canales, "samplers": muestreadores}],
        "buffers": [{"byteLength": len(binario)}],
        "bufferViews": vistas,
        "accessors": accesores,
    }
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    while len(binario) % 4:
        binario.append(0)
    cuerpo = struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(binario), b"BIN\0") + bytes(binario)
    return struct.pack("<4sII", b"glTF", 2, 12 + len(cuerpo)) + cuerpo


def main() -> None:
    ruta = Path(sys.argv[1])
    datos = ruta.read_bytes()
    g = Guion.de_bytes(datos)
    enc = g.encabezado
    minutos = enc["duracion_s"] / 60
    b = glb(g)
    destino = ruta.parent.parent / "experimentos" / ruta.with_suffix(".glb").name
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(b)

    n_claves = np.array([p["claves"] for p in enc["piezas"]])
    vida = np.array([p["desaparece_s"] - p["aparece_s"] for p in enc["piezas"]])
    volcado = int(np.sum(vida) * 30 * (4 + 7 * 4))     # t + pos + quat en f32, 30 Hz
    js_len = struct.unpack_from("<I", datos, 8)[0]

    def fila(nombre, crudo):
        z = len(gzip.compress(crudo, 9)) if isinstance(crudo, bytes) else None
        n = len(crudo) if isinstance(crudo, bytes) else crudo
        zs = f"{z / 1e3:8.1f} kB" if z else "        -"
        print(f"{nombre:34s} {n / 1e3:8.1f} kB  {zs}   {n / 1e6 / minutos:6.3f} MB/min")

    print(f"{len(enc['piezas'])} piezas, {len(g.claves)} claves "
          f"(mediana {int(np.median(n_claves))} por pieza, máx {n_claves.max()}), {minutos:.1f} min simulados")
    print(f"{'formato':34s} {'crudo':>11s}  {'gzip -9':>11s}   {'por minuto':>10s}")
    fila("propio (JSON + binario)", datos)
    print(f"{'   de eso, encabezado JSON':34s} {js_len / 1e3:8.1f} kB")
    fila("glTF binario (.glb)", b)
    fila("volcado sin reducir a 30 Hz (f32)", volcado)


if __name__ == "__main__":
    main()
