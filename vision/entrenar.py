"""Entrena la red, YOLO-OBB, con las imágenes de `generar.py`.

Parte de la versión nano ya entrenada (`yolo26n-obb.pt`, de https://github.com/ultralytics/assets/releases) y le enseña
nuestras clases. Deja la corrida en `~/linea-datos/vision/corridas/<nombre>/`, con los pesos en `weights/best.pt`.

Uso (desde la raíz del repo, con el entorno de `requirements.lock`):
    ~/linea-datos/entorno-vision/Scripts/python vision/entrenar.py v1
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rutas import CORRIDAS, DATOS, PESOS, aislar_ultralytics  # noqa: E402

# El generador ya cambia luz, color, giro, foco y ruido. Acá solo lo que no cuesta nada y no inventa imágenes imposibles:
# espejar, agrandar un poco y correr. Sin mosaico: achica las cajas y corta las etiquetas, y acá importa el milímetro
AUMENTO = dict(mosaic=0.0, mixup=0.0, copy_paste=0.0, degrees=0.0, shear=0.0, perspective=0.0, translate=0.05, scale=0.3, fliplr=0.5,
               flipud=0.5, hsv_h=0.02, hsv_s=0.2, hsv_v=0.2)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("datos", help="carpeta de imágenes dentro de los datos de visión")
    ap.add_argument("--nombre", help="de la corrida; si no, el de los datos")
    ap.add_argument("--desde", default="yolo26n-obb.pt")
    ap.add_argument("--epocas", type=int, default=30)
    ap.add_argument("--lado", type=int, default=640, help="píxeles del lado más largo")
    ap.add_argument("--lote", type=int, default=16)
    ap.add_argument("--carga", type=int, default=0, help="procesos que leen imágenes; cada uno suma 1 a 2 GB de memoria")
    ap.add_argument("--parte", type=float, default=1.0, help="qué parte de las imágenes usa, para probar")
    a = ap.parse_args()
    aislar_ultralytics()
    import torch
    from ultralytics import YOLO
    if not torch.cuda.is_available():
        sys.exit("no se ve la placa de video")
    # YOLO pide la ruta entera: la de data.yaml es relativa para poder mover la carpeta
    datos = DATOS / a.datos
    yaml = datos / "data-local.yaml"
    yaml.write_text((datos / "data.yaml").read_text(encoding="utf-8").replace("path: .", f"path: {datos.as_posix()}"), encoding="utf-8")
    YOLO(PESOS / a.desde).train(data=str(yaml), epochs=a.epocas, imgsz=a.lado, batch=a.lote, fraction=a.parte, device=0, workers=a.carga, seed=0,
                                deterministic=True, plots=False, cache="disk", project=str(CORRIDAS), name=a.nombre or a.datos, exist_ok=False, **AUMENTO)


if __name__ == "__main__":
    main()
