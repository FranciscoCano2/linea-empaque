"""Referencia de movimientos: que un cambio no altere cómo se mueve la línea sin querer.

La vigente se fijó al cerrar F7: los de F1 se mueven igual que en F6; los demás cambiaron por la secuencia de cajas
que no depende de los rechazos, la torre única y C4.

La huella de un guion es el sha256 de todo lo que se mueve o se mide: claves de cajas y robots,
piezas, cintas, mecanismos, flancos, pesajes, kits y final de línea. Quedan afuera la sección
`plc` y las métricas, que cambian sin que cambien los movimientos.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/referencia_movimientos.py --fijar      guarda la huella de salidas/guiones/
    sim/.venv/Scripts/python scripts/referencia_movimientos.py [carpeta]    compara los guiones de una carpeta
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.guion.formato import VERSION_LINEA, Guion  # noqa: E402

REFERENCIA = RAIZ / "sim" / "tests" / "datos" / "movimientos-f7.json"
FUERA = ("plc", "metricas", "acomodo")


def huella(ruta: Path) -> str | None:
    g = Guion.de_bytes(ruta.read_bytes())
    if g.encabezado["version"] != VERSION_LINEA:
        return None                                   # el de F0 no es una línea
    enc = {k: v for k, v in g.encabezado.items() if k not in FUERA}
    h = hashlib.sha256(json.dumps(enc, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    for c in (g.claves, g.claves_delta, *g.claves_robots):
        h.update(c.tobytes())
    return h.hexdigest()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("carpeta", nargs="?", default=str(RAIZ / "salidas" / "guiones"))
    ap.add_argument("--fijar", action="store_true")
    ap.add_argument("--referencia", type=Path, default=REFERENCIA)
    args = ap.parse_args()
    huellas = {r.stem: h for r in sorted(Path(args.carpeta).glob("*.guion")) if (h := huella(r)) is not None}
    if args.fijar:
        args.referencia.parent.mkdir(parents=True, exist_ok=True)
        args.referencia.write_text(json.dumps(huellas, indent=2) + "\n", encoding="utf-8")
        print(f"referencia de {len(huellas)} universos en {args.referencia}")
        return 0
    ref = json.loads(args.referencia.read_text(encoding="utf-8"))
    ultimo = max((p for c in ("sim/linea", "modelos", "universos") for p in (RAIZ / c).rglob("*") if p.suffix in (".py", ".json", ".xml") and p.name != "parametros.py"),      # la búsqueda no cambia lo que hace la línea
                 key=lambda p: p.stat().st_mtime)
    distintos = viejos = 0
    for n, h in huellas.items():
        estado = "sin referencia" if n not in ref else "idéntico" if ref[n] == h else "DISTINTO"
        distintos += estado == "DISTINTO"
        viejo = (Path(args.carpeta) / f"{n}.guion").stat().st_mtime < ultimo.stat().st_mtime
        viejos += viejo
        print(f"{n}: {estado}{' (guion viejo)' if viejo else ''}")
    if viejos:
        print(f"{viejos} guiones son anteriores al último cambio ({ultimo.relative_to(RAIZ).as_posix()}): no prueban el código de hoy, hay que rehacerlos")
    faltan = sorted(ref.keys() - huellas.keys())
    if faltan:
        print("faltan guiones:", ", ".join(faltan))
    return 1 if distintos or faltan or viejos else 0


if __name__ == "__main__":
    sys.exit(main())
