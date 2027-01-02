# F8 · Visión real

> **Estado:** en curso. Confirmada por el autor el 31/12/2026, con YOLO-OBB y todo el repo en AGPL-3.0.

## Objetivo

Que la línea trabaje con lo que ve una cámara y no con la posición que le da el simulador: imágenes renderizadas, una red entrenada con imágenes sintéticas y sus errores de verdad.

Criterio del anteproyecto: la visión real reemplaza a la simulada y el rechazo funciona con cajas y packs dañados.

## Punto de partida

- **Hoy la visión es simulada.** Las cámaras informan el formato exacto y la posición real con un poco de ruido.
- **Son cuatro cámaras:** la 1 ve entrar cada caja, la 2 vuelve a medirla, la 3 mira la zona del delta 20 veces por segundo y la de packs revisa que estén completos y con el film sano.
- **No hay cajas dañadas.** Hay que crearlas y decidir dónde se rechazan.

## Decisiones

1. **Con qué se entrena. Elegido por el autor (31/12/2026): YOLO-OBB de Ultralytics.** Da posición, tamaño, giro y clase de cada caja, y exporta a ONNX. Se parte de la versión nano, `yolo26n-obb` (2,4 M de parámetros).
   - **La licencia. Confirmada por el autor (31/12/2026): todo el repo pasa a AGPL-3.0.** Es la de YOLO. Según Ultralytics, alcanza al código y a los modelos entrenados, y pide abrir el proyecto entero, no solo la parte que usa YOLO. Lo ya publicado con MIT sigue siendo MIT.
   - **Separar solo `vision/`** no alcanza, según esa lectura. Además la simulación carga el modelo: lo que ve la cámara decide qué toma el delta, así que no se puede calcular aparte.
   - **La página pública** tiene que enlazar al repo, porque la AGPL pide ofrecer el código a quien usa el programa por la red.
   - **Descartado, para seguir en MIT:** una red propia en PyTorch o RF-DETR (Apache 2.0), que da el contorno en vez del giro.
2. **Dónde se entrena.** **Propuesta:** en la placa de video de la PC (RTX 4050), sin cuentas ni subir nada. Colab o Kaggle quedan de respaldo.
3. **Qué daños.** **Propuesta:** caja aplastada y caja abierta, más los dos defectos de pack que ya existen. La caja dañada se saca con el empujador de la balanza, que ya está.
4. **Qué cámaras pasan a visión real.** **Propuesta:** las cuatro. La 1, la 2 y la 3 usan la misma red.
5. **En qué universos.** **Propuesta:** uno nuevo, "Visión real", con cajas dañadas, y Modo pack. Los demás quedan como están, y así se puede comparar.

## Lo que había que averiguar primero

Medido el 31/12/2026 con `scripts/prueba_camara.py`: imágenes de la cámara 3 en 60 s de línea en régimen (110 s simulados), en la RTX 4050. Todavía sin red.

- **Se repite igual.** Dos procesos separados dan las mismas imágenes, byte a byte, en color y en profundidad. Hay que apagar el suavizado de bordes: junto con las sombras cambiaba 1 nivel en un par de píxeles. Falta comprobar lo mismo con la red.
- **El tiempo alcanza.** 2,8 ms por imagen de 640 × 192 y 5,5 ms de 1024 × 320. Las 15.600 de 13 minutos serían 44 y 86 s, contra los 30 a 40 minutos de la simulación (estimado con estos tramos). Falta sumar la red.
- **La posición puede alcanzar.** Con la caja separada a la perfección y la profundidad, el error medio es 0,26 mm y el máximo 0,5 (15 medidas). La visión simulada usa un ruido de 0,3 mm. Es el piso: la red va a sumar el suyo.

**Lo que apareció**

- **La cámara 2 es la que más importa.** En la línea completa el delta toma casi todas las cajas en movimiento, a 0,25 m/s, con lo que midió la cámara 2 y el encoder: de 46 tomadas, 1 estaba quieta. Con rachas, 2 de 36. La cámara 3 solo corrige las que se detienen. Entonces la 2 también pasa a visión real, y hay que medir su error primero. Saca una sola imagen por caja.
- **Los brazos del delta tapan a la cámara 3, pero no molesta.** Desde arriba se ven enteras el 64 % de las veces en la línea completa y el 88 % con rachas. Las 15 detenciones medidas tuvieron una imagen entera enseguida, así que alcanza con descartar las cajas tapadas. Mirando desde un costado, a 60°, sube a 91 y 99 %: queda de respaldo.
- **El color delata el formato.** Cada tamaño tiene su color para que se entienda en pantalla. Para que la red mida y no adivine por el color, en las imágenes de entrenamiento se sortea.

## El generador de imágenes

`vision/generar.py` pone cajas al azar sobre la línea, sin simular, y saca la imagen con las cámaras de `sim/linea/escena/camaras.py`. Usa el entorno de la simulación. `vision/hoja.py` dibuja las etiquetas encima para revisarlas.

- **La clase es el estado de la caja, no su formato:** `caja`, `abierta` o `aplastada`. Una dañada se etiqueta como sana si el daño no se ve, porque quedó tapado o fuera de la foto: si no, la red aprendería a adivinar. El formato sale de las medidas: los píxeles dan el rectángulo y la profundidad, la altura y los mm. Hace falta la altura, porque las cajas del modo pack tienen la misma base y solo cambian en eso.
- **Los packs tienen tres clases más:** `pack`, `incompleto` y `film_roto`. La cámara de packs los ve de a uno y en los tres estados por igual. A las cámaras 2 y 3 les llegan después de la revisión, así que ahí siete de cada diez están sanos. Se marca el contorno del pack entero, no cada caja.
- **Se marca la cara de arriba,** que es donde apoya la ventosa. Una caja se etiqueta si se le ve al menos la mitad de esa cara.
- **Una de cada cinco cajas está abierta y otra de cada cinco, aplastada.** Son muchas más que en la línea, para que haya de dónde aprender. Cambian el largo y el ángulo de la solapa, la esquina y cuánto se hunde. Las aplastadas salen de 120 formas fijas, sorteadas una vez: sus mallas no se pueden estirar en cada imagen.
- **Cambia en cada imagen:** tamaño (dos de cada tres son del catálogo y el resto, medidas cualquiera), color, giro, luces y sombras, color de la cinta, movimiento, foco, exposición y ruido. Hay cajas pegadas, cortadas por el borde, tapadas por el delta y cintas vacías.
- **El film es el mismo del reproductor** (`sim/linea/escena/film.py`): entero, una envoltura translúcida tensa sobre el hueco si falta una caja; roto, un pedazo por caja, del borde hacia adentro. En las imágenes cambia cuánto tapa. La mitad de los rotos tiene las cajas alineadas, como llegan en la línea (menos de 0,2 mm de desvío), y la otra mitad, corridas.
- **Los defectos se distinguen.** En 500 imágenes de prueba, antes del ruido, el film roto cambia el color al menos 10 niveles de 255 en las 165 que lo tienen. El hueco se aparta menos de 6 niveles de las cajas en 1 de 155. Con los tres colores de la línea, incluido el casi blanco, el film cambia entre 30 y 44 niveles.
- **Una rareza del dibujo:** con luz rasante, sobre el film aparece a veces un rayado fino. Es un defecto de las sombras de MuJoCo. Sale igual en packs sanos y rotos, así que no delata nada.
- **Cámaras 1, 2 y la de packs:** 640 × 512, 0,4 mm por píxel sobre la cinta, a 255 mm de altura, donde ya está dibujado su cuerpo. **Cámara 3:** 1024 × 320, 0,68 mm por píxel.
- **Medido:** 4.000 imágenes en 250 s y 2,7 GB, con cuatro procesos. Con uno o con cuatro salen los mismos archivos, byte a byte.
- **Los datos van fuera del repo,** en `~/linea-datos/vision`: el repo está en OneDrive, que subiría miles de imágenes a la nube y traba las carpetas mientras sincroniza. Se cambia con la variable `LINEA_DATOS`.

**Para cuando la visión entre en la línea**

- **La cámara 1 tiene que sacar la foto 20 mm después** de que la caja corta el haz. En ese momento la compuerta abierta todavía tapa la cola de las cajas de 84 mm.
- **La cámara de packs, 50 mm después:** antes, la cola del pack sigue adentro del túnel. Son 0,2 s, y el haz que decide está 160 mm más adelante, así que alcanza.
- **En la simulación un pack sellado es una sola caja lisa.** Para la foto hay que dibujarle las seis cajas y el film.
- **La cámara 3 no tiene cuerpo ni soporte en la escena.** Las otras sí. Hay que dibujarla y colgarla de algo.
- **Las luces se agregan solo para las imágenes** (`agregar_luces`): la simulación no las usa.

## El entorno de entrenamiento

- **Va en `~/linea-datos/entorno-vision`,** no en `vision/.venv`: el repo está en OneDrive y subiría varios GB a la nube. Las versiones están en `vision/requirements.lock`, con las instrucciones para instalarlo.
- **Python 3.10, PyTorch 2.9.1 con CUDA 13.0 y Ultralytics 8.4.271.** Son 2 GB de descarga.
- **Ultralytics trabaja sin conexión** (`aislar_ultralytics`, en `vision/rutas.py`): no manda estadísticas de uso, no baja archivos y no instala paquetes por su cuenta.
- **`vision/entrenar.py`** parte de `yolo26n-obb.pt`. No usa el mosaico de YOLO: achica las cajas y corta las etiquetas.
- **La memoria de la PC es lo que limita, no la placa.** Con tres procesos leyendo imágenes, la RAM libre llegó a 0; sin ninguno quedan 3 GB. Guardar las imágenes ya abiertas en el disco compensa buena parte de la velocidad: 26 s por vuelta de prueba en vez de 35.

## Primer entrenamiento

Hecho el 2/1/2027 con `vision/entrenar.py v1`: 30 vueltas a 3.600 imágenes en 51 minutos. Medido con `vision/medir.py v1 --red v1` en las otras 400, que no se usaron para aprender. Tienen 949 cajas y packs. Son más difíciles que la línea: luz, tamaño, giro y color al azar, con cajas pegadas y tapadas.

| | Cámara 1 | Cámara 2 | Cámara 3 | Packs |
| --- | --- | --- | --- | --- |
| Error del centro, mediana | 0,16 mm | 0,20 mm | 0,29 mm | 0,26 mm |
| Error del centro, 95 de cada 100 | 0,54 mm | 0,76 mm | 0,92 mm | 0,51 mm |
| Error del centro, el peor | 7,0 mm | 6,8 mm | 2,9 mm | 0,6 mm |
| Error de giro, 95 de cada 100 | 0,73° | 0,62° | 0,71° | 0,46° |
| Defectuosas que tomó por sanas | 3 de 67 | 3 de 63 | 14 de 181 | 0 de 63 |
| Sanas que tomó por defectuosas | 1 de 122 | 1 de 113 | 4 de 306 | 1 de 34 |

El error de posición se mide en las que se ven enteras, con la altura verdadera de la caja. El de estado, en todas.

- **La posición ya sirve en la mayoría.** La visión simulada usa un ruido de 0,3 mm.
- **Los errores de 7 mm son de medida.** En uno la red sumó la tapa de la caja vecina, del mismo color; en el otro cortó la caja 12 mm antes. Comparar lo medido con la tabla de formatos tendría que descubrirlos. Falta probarlo.
- **Los packs casi no fallan.** En su cámara no se le pasó ningún defecto.
- **Las cajas dañadas todavía no alcanzan el criterio,** que pide rechazarlas todas. De las que se ven enteras en la cámara 1 falló 1 abierta de 17. Falta medirlo con las cajas y la luz de la línea.
- **Si la red marca dos veces la misma caja, queda la más segura.** Es lo que va a hacer el PLC. Sin eso contaba 22 cajas repetidas.

## Cajas dañadas

Confirmadas por el autor el 2/1/2027.

![Sana, abierta y aplastada: lo que ve la cámara, arriba, y en perspectiva, abajo](dibujos/cajas-danadas.png)

El dibujo es el boceto de la propuesta, hecho con MuJoCo sobre una cinta sola. En la vista de abajo el orden es el inverso.

1. **Dos daños, con cuerpo de verdad.** La forma que se ve es la que choca.
   - **Abierta:** la solapa de una punta queda afuera, unos 20 mm, hacia un costado de la cinta. En las cajas de la línea las puntas miran a los costados, así que no cambia el largo que mide el sensor ni el espacio entre cajas.
   - **Aplastada:** una esquina hundida, entre un tercio y la mitad de la altura. La cara de arriba deja de ser plana y la ventosa no podría tomarla bien.
2. **El peso no cambia:** la balanza las daría por buenas. Solo las encuentra la cámara.
3. **Las ve la cámara 1 y las saca el empujador de la balanza,** a la misma tolva. El PLC rechaza si falla el peso o si la cámara informa un daño, y anota el motivo. La cámara 2 solo cuenta las que se escaparon, para medir el error: después del empujador no hay dónde sacarlas, y por el retorno darían vueltas sin fin.
4. **Cuántas:** 4 de cada 100, mitad de cada tipo, además de las que fallan por peso. Las rechazadas se reponen, como ahora.
5. **Dónde:** solo en el universo nuevo "Visión real" (`linea-vision`). Los siete actuales no cambian.
6. **En dos pasos:** primero la línea entera con la cámara simulada informando el daño, para probar el rechazo. Después se cambia por la red.

**Cómo quedó** (`sim/linea/escena/danos.py`)

- **Tres formas por tamaño:** una abierta y dos aplastadas, con la esquina hundida un 35 o un 50 % del alto. Cada una puede venir dada vuelta, así que el daño aparece en cualquier punta o esquina.
- **Los daños salen de los mismos números que ya se sorteaban.** Con la misma semilla, las cajas que no están dañadas son las mismas que sin daños.
- **La cámara 1 simulada no se equivoca nunca.** El error lo va a traer la red. `danadas_camara2` cuenta las que pasan.
- **Señal nueva del PLC:** `camara1_dano`, solo en este universo.
- **En el reproductor:** las dañadas tienen su contador, su marca con el motivo y un paso en la ayuda. No entran en el histograma de pesos, porque la mayoría pesa bien.
- **Todavía no se combinan** con el modo pack ni con las cajas de canto: el universo no se puede cargar así.
- **No está en el catálogo** hasta que la visión sea de verdad.

**Medido el 2/1/2027** en los 13 minutos de `linea-vision` (MuJoCo 3.17.0)

| | Cajas |
| --- | --- |
| Pesadas | 671 |
| Dañadas, y todas a la tolva | 28: 14 abiertas y 14 aplastadas |
| Sanas con el peso mal, y todas a la tolva | 23 |
| Sanas a menos de 0,2 g del límite de peso | 4: las 2 que se pasaban, a la tolva, y las otras 2 siguieron |
| Sanas con el peso bien que terminaron en la tolva | 0 |

- **Ninguna caja perdida, ninguna toma fallida y ninguna estación en falla.** La cámara 2 no vio pasar ninguna dañada.
- **El ritmo es el de Línea completa:** 93 bandejas encajonadas, 23 cajas de envío cerradas y 22 paletizadas, igual que allá. Son semillas distintas.
- **El guion** pesa 1,16 MB y tarda 32 minutos en calcularse.

## Tareas

- [x] Cambio de licencia y enlace al código en la página (agente: haiku)
- [x] Prueba corta: renderizar una cámara, medir el tiempo y si se repite igual (agente: opus)
- [x] Generador de imágenes con etiquetas, para cajas sanas: luz, color de la cinta, color de las cajas, ruido, desenfoque y cajas pegadas (agente: sonnet)
- [x] Cajas dañadas en la simulación y su rechazo, y sumarlas al generador (agente: opus)
- [x] Packs en el generador: sanos, incompletos y con el film roto, con la cámara de packs (agente: opus)
- [x] Entorno propio, con versiones fijas (agente: haiku)
- [x] Primer entrenamiento de YOLO-OBB, con sus métricas en imágenes no vistas (agente: opus)
- [ ] Export a ONNX, y medir con las cajas y la luz de la línea (agente: opus)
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
