"""Dónde van los datos de la visión: fuera del repo, porque está en OneDrive y subiría miles de imágenes a la nube."""

from __future__ import annotations

import os
from pathlib import Path

DATOS = Path(os.environ.get("LINEA_DATOS", Path.home() / "linea-datos")) / "vision"
