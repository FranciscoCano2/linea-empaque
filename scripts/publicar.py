"""Arma el sitio estático de la demo (el reproductor y los guiones del catálogo) y lo sube a arya.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/publicar.py             arma salidas/publicar/linea y su .tar.gz
    sim/.venv/Scripts/python scripts/publicar.py --probar    además lo sirve en http://localhost:8090/linea/
    sim/.venv/Scripts/python scripts/publicar.py --subir     además lo copia a arya (no lo publica)

`--subir` deja el paquete en la carpeta personal de arya y muestra su sha256. El paso que lo publica lo corre
una persona en el servidor, con su clave: ver docs/publicar.md.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import json
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.guion.formato import VERSION_LINEA, Guion  # noqa: E402

GUIONES = RAIZ / "salidas" / "guiones"
DESTINO = RAIZ / "salidas" / "publicar"
VIDEO = RAIZ / "docs" / "media" / "linea.mp4"  # el del README: GitHub no lo reproduce, la demo sí
SERVIDOR = "arya"
PUERTO = 8090
# la misma política que manda Caddy en arya: lo que acá se bloquea, allá también
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self' blob: data:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; font-src 'self'; frame-ancestors 'none'")


def revisar_guiones() -> list[dict]:
    """El catálogo con la duración de cada guion. Falla si falta alguno o si es de otra configuración."""
    problemas, salida = [], []
    for c in json.loads((RAIZ / "universos" / "catalogo.json").read_text(encoding="utf-8")):
        ruta = GUIONES / f"{c['nombre']}.guion"
        if not ruta.exists():
            problemas.append(f"{c['nombre']}: falta el guion")
            continue
        enc = Guion.de_bytes(ruta.read_bytes()).encabezado
        if enc["version"] != VERSION_LINEA:
            problemas.append(f"{c['nombre']}: el guion es de la versión {enc['version']}")
        elif enc["config"] != json.loads((RAIZ / "universos" / f"{c['nombre']}.json").read_text(encoding="utf-8")):
            problemas.append(f"{c['nombre']}: el universo cambió después de calcular el guion")
        salida.append({**c, "duracion_s": enc["duracion_s"]})
    if problemas:
        raise SystemExit("No se puede publicar:\n  " + "\n  ".join(problemas) + "\nSe recalculan con scripts/precalcular.py.")
    return salida


def version() -> str:
    git = lambda *a: subprocess.run(["git", *a], cwd=RAIZ, capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    return git("rev-parse", "--short=10", "HEAD") + ("-modificado" if git("status", "--porcelain") else "")


def vaciar(carpeta: Path) -> None:
    """Borra todos los archivos. Las carpetas pueden quedar: OneDrive las retiene mientras sincroniza."""
    for p in [p for p in carpeta.rglob("*") if p.is_file()]:
        for intento in range(10):
            try:
                p.unlink()
                break
            except PermissionError:
                if intento == 9:
                    raise
                time.sleep(0.5)


def armar() -> Path:
    cat = revisar_guiones()
    subprocess.run([shutil.which("npm") or "npm", "run", "build"], cwd=RAIZ / "web", check=True)
    sitio = DESTINO / "linea"
    vaciar(sitio)
    shutil.copytree(RAIZ / "web" / "dist", sitio, dirs_exist_ok=True)
    for c in cat:
        shutil.copyfile(GUIONES / f"{c['nombre']}.guion", sitio / f"{c['nombre']}.guion")
    shutil.copyfile(VIDEO, sitio / VIDEO.name)
    (sitio / "catalogo.json").write_text(json.dumps(cat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    (sitio / "version.txt").write_text(version() + "\n", encoding="utf-8", newline="\n")
    total = sum(p.stat().st_size for p in sitio.rglob("*") if p.is_file())
    print(f"{sitio}: {len(cat)} universos, {total / 1e6:.1f} MB")
    return sitio


def empaquetar(sitio: Path) -> tuple[Path, str]:
    """El .tar.gz con permisos de lectura para todos, y su sha256."""
    ruta = DESTINO / "linea.tar.gz"

    def permisos(t: tarfile.TarInfo) -> tarfile.TarInfo:
        t.mode, t.uid, t.gid, t.uname, t.gname = (0o755 if t.isdir() else 0o644), 0, 0, "", ""
        return t

    with tarfile.open(ruta, "w:gz") as tar:
        tar.add(sitio, arcname="linea", filter=permisos)
    sha = hashlib.sha256(ruta.read_bytes()).hexdigest()
    print(f"{ruta}: {ruta.stat().st_size / 1e6:.1f} MB, sha256 {sha}")
    return ruta, sha


class _ComoArya(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".guion": "application/octet-stream"}

    def do_GET(self) -> None:
        if self.path == "/linea":
            self.send_response(308)
            self.send_header("Location", "/linea/")
            self.end_headers()
        else:
            super().do_GET()

    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()


def probar() -> None:
    print(f"http://localhost:{PUERTO}/linea/ (Ctrl+C para cortar)", flush=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", PUERTO), functools.partial(_ComoArya, directory=str(DESTINO))).serve_forever()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--probar", action="store_true", help="servirlo en esta PC con las cabeceras de arya")
    ap.add_argument("--subir", action="store_true", help="copiar el paquete a arya")
    args = ap.parse_args()
    paquete, sha = empaquetar(armar())
    if args.subir:
        if version().endswith("-modificado"):
            raise SystemExit("Hay cambios sin commit: lo que se publica tiene que salir de un commit.")
        subprocess.run(["scp", str(paquete), f"{SERVIDOR}:linea.tar.gz"], check=True)
        print(f"Copiado a {SERVIDOR}. Falta publicarlo allá con publicar-linea.sh (README de arya-web) y este sha256:\n  {sha}")
    if args.probar:
        probar()


if __name__ == "__main__":
    main()
