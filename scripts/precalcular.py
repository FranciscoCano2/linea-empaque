"""Precálculo de un universo: simula y escribe el guion en salidas/guiones/.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/precalcular.py universos/f0-prueba.json
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.simulacion import correr  # noqa: E402
from linea.escena.universo import UniversoLinea, cargar  # noqa: E402
from linea.guion.formato import Guion, escribir  # noqa: E402


def catalogo(salidas: Path) -> None:
    """Los universos que ofrece el reproductor (`universos/catalogo.json`) y ya tienen guion."""
    out = []
    for c in json.loads((RAIZ / "universos" / "catalogo.json").read_text(encoding="utf-8")):
        ruta = salidas / f"{c['nombre']}.guion"
        if ruta.exists():
            enc = Guion.de_bytes(ruta.read_bytes()).encabezado
            out.append({**c, "descripcion": c.get("descripcion", enc["config"]["descripcion"]), "duracion_s": enc["duracion_s"]})
    (salidas / "catalogo.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo", nargs="+", help="archivos JSON de universos")
    ap.add_argument("--salidas", default=str(RAIZ / "salidas" / "guiones"))
    ap.add_argument("--duracion", type=float, help="simular solo estos segundos (para comprobaciones rápidas)")
    args = ap.parse_args()
    for ruta in args.universo:
        u = cargar(ruta)
        if args.duracion is not None:
            u = dataclasses.replace(u, duracion=args.duracion)
        t0 = time.perf_counter()
        r = correr_linea(u) if isinstance(u, UniversoLinea) else correr(u)
        destino = escribir(r, Path(args.salidas) / f"{u.nombre}.guion")
        reloj = time.perf_counter() - t0
        datos = destino.read_bytes()
        mb_min = len(datos) / 1e6 / (u.duracion / 60)
        print(
            f"{u.nombre}: {len(r.piezas)} cajas, hasta {r.max_en_escena} a la vez, "
            f"{len(datos) / 1e3:.1f} kB ({mb_min:.3f} MB por minuto simulado), "
            f"{reloj:.1f} s de reloj, sha256 {hashlib.sha256(datos).hexdigest()[:16]} -> {destino}"
        )
    catalogo(Path(args.salidas))


if __name__ == "__main__":
    main()
