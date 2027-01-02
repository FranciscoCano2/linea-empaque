"""Dónde van los datos de la visión: fuera del repo, porque está en OneDrive y subiría miles de imágenes a la nube."""

from __future__ import annotations

import os
from pathlib import Path

DATOS = Path(os.environ.get("LINEA_DATOS", Path.home() / "linea-datos")) / "vision"
PESOS = DATOS / "pesos"             # la red de la que se parte y las entrenadas
CORRIDAS = DATOS / "corridas"       # una carpeta por entrenamiento


def aislar_ultralytics() -> None:
    """Sin conexión: que no mande estadísticas, no baje archivos ni instale paquetes por su cuenta. Va antes de importarlo."""
    os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", YOLO_CONFIG_DIR=str(DATOS / "ultralytics"))
    (DATOS / "ultralytics").mkdir(parents=True, exist_ok=True)
    from ultralytics import settings
    settings.update(sync=False, datasets_dir=str(DATOS), weights_dir=str(PESOS), runs_dir=str(CORRIDAS))
