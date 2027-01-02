"""PNG sin dependencias: escribe y lee imágenes de 8 bits en RGB, sin filtros."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np


def escribir_png(ruta: Path, img: np.ndarray) -> None:
    alto, ancho, _ = img.shape
    crudo = np.zeros((alto, 1 + 3 * ancho), dtype=np.uint8)      # cada fila empieza con su filtro: 0, ninguno
    crudo[:, 1:] = img.reshape(alto, -1)
    partes = ((b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)), (b"IDAT", zlib.compress(crudo.tobytes(), 1)), (b"IEND", b""))
    ruta.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(x)) + n + x + struct.pack(">I", zlib.crc32(n + x)) for n, x in partes))


def leer_png(ruta: Path) -> np.ndarray:
    """Solo los que escribe `escribir_png`."""
    datos, i, idat = ruta.read_bytes(), 8, b""
    while i < len(datos):
        n, tipo = struct.unpack(">I4s", datos[i:i + 8])
        if tipo == b"IHDR":
            ancho, alto, *resto = struct.unpack(">IIBBBBB", datos[i + 8:i + 8 + n])
        elif tipo == b"IDAT":
            idat += datos[i + 8:i + 8 + n]
        i += 12 + n
    crudo = np.frombuffer(zlib.decompress(idat), dtype=np.uint8).reshape(alto, 1 + 3 * ancho)
    if resto != [8, 2, 0, 0, 0] or crudo[:, 0].any():
        raise ValueError(f"{ruta} no es un PNG de los que escribe el generador")
    return crudo[:, 1:].reshape(alto, ancho, 3)
