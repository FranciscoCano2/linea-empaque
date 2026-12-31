# F8 · Visión real

> **Estado:** propuesta. El autor eligió YOLO el 31/12/2026; falta confirmar la licencia del repo y empezar.

## Objetivo

Que la línea trabaje con lo que ve una cámara y no con la posición que le da el simulador: imágenes renderizadas, una red entrenada con imágenes sintéticas y sus errores de verdad.

Criterio del anteproyecto: la visión real reemplaza a la simulada y el rechazo funciona con cajas y packs dañados.

## Punto de partida

- **Hoy la visión es simulada.** Las cámaras informan el formato exacto y la posición real con un poco de ruido.
- **Son cuatro cámaras:** la 1 ve entrar cada caja, la 2 vuelve a medirla, la 3 mira la zona del delta 20 veces por segundo y la de packs revisa que estén completos y con el film sano.
- **No hay cajas dañadas.** Hay que crearlas y decidir dónde se rechazan.

## Decisiones a confirmar

1. **Con qué se entrena. Elegido por el autor (31/12/2026): YOLO-OBB de Ultralytics.** Da posición, tamaño, giro y clase de cada caja, y exporta a ONNX. Se parte de la versión nano, `yolo26n-obb` (2,4 M de parámetros).
   - **La licencia, sin confirmar.** Es AGPL-3.0. Según Ultralytics, alcanza al código y a los modelos entrenados, y pide abrir el proyecto entero, no solo la parte que usa YOLO. **Propuesta:** pasar todo el repo de MIT a AGPL-3.0. Lo ya publicado con MIT sigue siendo MIT.
   - **Separar solo `vision/`** no alcanza, según esa lectura. Además la simulación carga el modelo: lo que ve la cámara decide qué toma el delta, así que no se puede calcular aparte.
   - **La página pública** tiene que enlazar al repo, porque la AGPL pide ofrecer el código a quien usa el programa por la red.
   - **Si se prefiere seguir en MIT:** una red propia en PyTorch o RF-DETR (Apache 2.0), que da el contorno en vez del giro.
2. **Dónde se entrena.** **Propuesta:** en la placa de video de la PC (RTX 4050), sin cuentas ni subir nada. Colab o Kaggle quedan de respaldo.
3. **Qué daños.** **Propuesta:** caja aplastada y caja abierta, más los dos defectos de pack que ya existen. La caja dañada se saca con el empujador de la balanza, que ya está.
4. **Qué cámaras pasan a visión real.** **Propuesta:** la 1, la 3 y la de packs. La 2 usa la misma red que la 1.
5. **En qué universos.** **Propuesta:** uno nuevo, "Visión real", con cajas dañadas, y Modo pack. Los demás quedan como están, y así se puede comparar.

## Lo que hay que averiguar primero

- **Si el guion se repite igual.** Las imágenes salen de la placa de video y podrían cambiar en algún píxel. Si pasa, se guardan las detecciones de la primera corrida.
- **Cuánto tarda.** La cámara 3 son unas 15.600 imágenes en 13 minutos. Se mide antes de elegir el tamaño de la red.
- **Si la posición le alcanza al delta.** Necesita un error de milímetros. Si YOLO no llega, la posición se corrige con la imagen de profundidad.

## Tareas

- [ ] Cambio de licencia y enlace al código en la página (agente: haiku)
- [ ] Prueba corta: renderizar una cámara, medir el tiempo y si se repite igual (agente: opus)
- [ ] Generador de imágenes con etiquetas: luz, color de la cinta, ruido, desenfoque y cajas pegadas (agente: sonnet)
- [ ] Cajas dañadas en la simulación y su rechazo (agente: opus)
- [ ] Entorno propio en `vision/.venv`, con versiones fijas (agente: haiku)
- [ ] Entrenamiento de YOLO-OBB y export a ONNX, con sus métricas en imágenes no vistas (agente: opus)
- [ ] Reemplazo de la visión simulada, con el respaldo a un parámetro de distancia (agente: opus)
- [ ] Reproductor: vista de la cámara con las detecciones encima (agente: sonnet)
- [ ] `scripts/criterio_f8.py` y catálogo (agente: sonnet)

## Criterio de cierre propuesto

- La línea completa la corrida sin fallas con la visión real y cumple los criterios de F3 a F6.
- Se rechazan todas las cajas y los packs dañados que se inyectan, y como mucho el 1 % de los sanos.
- El error de posición se mide contra el simulador y queda en el informe.
- El guion se repite igual y el reproductor mantiene 60 fps en la PC y 30 o más en el celular.

## Fuentes

Leídas el 31/12/2026: [licencia de Ultralytics](https://www.ultralytics.com/license), [YOLO-OBB](https://docs.ultralytics.com/tasks/obb) y [el paquete](https://pypi.org/project/ultralytics/) (8.4.271). La página de la licencia no dice nada de los modelos en ONNX ni de las detecciones. Es la lectura del proveedor, no un consejo legal.

## Fuera de alcance

- DataMatrix y trazabilidad, capas cruzadas y plegado visible del cartón.
