"""Escribe docs/tabla-es.md desde la declaración de señales (`sim/linea/plc/senales.py`).

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/tabla_es.py
"""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.plc.senales import tabla_md  # noqa: E402

if __name__ == "__main__":
    (RAIZ / "docs" / "tabla-es.md").write_text(tabla_md(), encoding="utf-8")
