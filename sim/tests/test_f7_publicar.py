"""Tests de F7: qué se revisa antes de publicar y cómo sale el paquete (`scripts/publicar.py`)."""

from __future__ import annotations

import hashlib
import json
import sys
import tarfile
from types import SimpleNamespace

import pytest

from linea.escena.universo import RAIZ
from linea.guion.formato import VERSION_LINEA

sys.path.insert(0, str(RAIZ / "scripts"))

import publicar  # noqa: E402

CONFIG = {"nombre": "uno", "semilla": 1}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Un repo con un solo universo y su guion. El encabezado se puede cambiar desde el test."""
    (tmp_path / "universos").mkdir()
    (tmp_path / "guiones").mkdir()
    (tmp_path / "universos/catalogo.json").write_text(json.dumps([{"nombre": "uno", "titulo": "Uno"}]), encoding="utf-8")
    (tmp_path / "universos/uno.json").write_text(json.dumps(CONFIG), encoding="utf-8")
    (tmp_path / "guiones/uno.guion").write_bytes(b"guion")
    enc = {"version": VERSION_LINEA, "config": dict(CONFIG), "duracion_s": 60.0}
    monkeypatch.setattr(publicar, "RAIZ", tmp_path)
    monkeypatch.setattr(publicar, "GUIONES", tmp_path / "guiones")
    monkeypatch.setattr(publicar, "DESTINO", tmp_path)
    monkeypatch.setattr(publicar, "Guion", SimpleNamespace(de_bytes=lambda _: SimpleNamespace(encabezado=enc)))
    return SimpleNamespace(ruta=tmp_path, enc=enc)


def test_el_catalogo_publicado_lleva_la_duracion_de_cada_guion(repo):
    assert publicar.revisar_guiones() == [{"nombre": "uno", "titulo": "Uno", "duracion_s": 60.0}]


def test_no_se_publica_si_falta_un_guion(repo):
    (repo.ruta / "guiones/uno.guion").unlink()
    with pytest.raises(SystemExit, match="falta el guion"):
        publicar.revisar_guiones()


def test_no_se_publica_un_guion_de_otra_configuracion(repo):
    repo.enc["config"]["semilla"] = 2
    with pytest.raises(SystemExit, match="el universo cambió"):
        publicar.revisar_guiones()


def test_no_se_publica_un_guion_de_otra_version(repo):
    repo.enc["version"] = VERSION_LINEA - 1
    with pytest.raises(SystemExit, match="es de la versión"):
        publicar.revisar_guiones()


def test_el_paquete_se_puede_leer_en_el_servidor(repo):
    """Permisos de lectura para todos, sin el usuario de la PC, y el sha256 es el del archivo."""
    sitio = repo.ruta / "linea"
    (sitio / "assets").mkdir(parents=True)
    (sitio / "index.html").write_text("hola", encoding="utf-8")
    (sitio / "assets/a.js").write_text("1", encoding="utf-8")
    ruta, sha = publicar.empaquetar(sitio)
    assert sha == hashlib.sha256(ruta.read_bytes()).hexdigest()
    with tarfile.open(ruta) as t:
        partes = {m.name: m for m in t.getmembers()}
    assert set(partes) == {"linea", "linea/assets", "linea/index.html", "linea/assets/a.js"}
    assert all(m.mode == (0o755 if m.isdir() else 0o644) and not m.uname and m.uid == 0 for m in partes.values())
