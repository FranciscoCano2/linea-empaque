# Línea de empaque

[English](README.md) · **Español**

[![Pruebas](https://github.com/FranciscoCano2/packaging-line/actions/workflows/pruebas.yml/badge.svg?branch=main)](https://github.com/FranciscoCano2/packaging-line/actions/workflows/pruebas.yml)

Una línea de fin de empaque farmacéutico completa, simulada con física: pesa cada caja, arma bandejas con un robot delta, las encajona con un SCARA, cierra las cajas de envío y las paletiza.

[![La línea trabajando: el delta arma bandejas, el SCARA las encajona y el paletizador apila las cajas](docs/media/linea.gif)](https://arya.tail6c6463.ts.net/linea/?lang=es)

**[Abrir la demo](https://arya.tail6c6463.ts.net/linea/?lang=es)** · [Video de 45 segundos](https://arya.tail6c6463.ts.net/linea/linea.mp4) (en inglés)

La demo anda en el navegador, sin instalar nada. Se puede mover la cámara, adelantar el tiempo y ver qué hace cada estación y por qué espera. Abre en inglés y se puede cambiar a español.

## Qué hace la línea

1. **Balanza.** Pesa cada caja sin frenarla y manda al rechazo las que están fuera de peso.
2. **Delta.** Arma cuatro bandejas a la vez. En la corrida principal, cada una es un rompecabezas de 5 a 7 cajas de seis tamaños, y se resuelve con las que van llegando.
3. **Torre de bandejas.** Repone las vacías de a una y se vuelve a llenar sola.
4. **SCARA.** Toma la bandeja entera con una placa de 48 ventosas y la apoya en la caja de envío.
5. **Cerradora y paletizador.** La caja llena pasa a otra cinta, se cierra y se apila unos 9 segundos después.

Un PLC virtual coordina todo con máquinas de estado, enclavamientos y parada de emergencia.

![La mesa de control, con el estado de cada estación, los pesos y las bandejas en armado](docs/media/mesa.es.png)

### Las siete corridas

| Corrida | Qué muestra |
| --- | --- |
| Línea completa | De la caja suelta al palet, con bandejas armadas como rompecabezas |
| Cajas en rachas | Llegan de a dos a cuatro iguales seguidas |
| Sin planificar | Las mismas cajas que la primera, puestas en el primer lugar libre |
| Kits de tres | Siempre una caja chica, una mediana y una grande |
| Cajas de canto | Un volteador las gira 90° y entran 6 kits por caja de envío en lugar de 4 |
| Modo pack | Las cajas chicas se juntan de a seis y se envuelven en film |
| Parada de emergencia | La línea frena con los dos robots cargados, se rearma y sigue |

## Los números

En la corrida principal, 13 minutos de línea con física a pasos de 1 ms:

| | |
| --- | --- |
| Cajas pesadas | 669, con 43 rechazadas |
| Bandejas armadas | 96, **todas llenas**, con 71 dibujos distintos |
| Cajas de envío cerradas | 23 |
| Mayor error al encajonar | 2,0 mm y 0,7° en 600 cajas |
| Choques de los robots | 0 |

Hay 1.683 formas de llenar una bandeja. El algoritmo elige la caja, la bandeja, el lugar y el giro que más acercan a completarla, y nunca deja una caja donde ya no se pueda terminar. En «Sin planificar» casi ninguna bandeja sale llena.

## Arquitectura

**La simulación corre antes, en una PC, y el navegador solo la reproduce.** Así la demo se sirve como archivos estáticos, sin GPU ni cálculo en el servidor.

```mermaid
flowchart LR
  U["universos/ y modelos/<br/>configuración, semillas y planta"] --> S
  subgraph PC["Fuera de línea: Python"]
    S["Física en MuJoCo"] <--> P["PLC virtual"]
    P <--> C["Cinemática y planificador"]
    O["Búsqueda de parámetros<br/>Optuna"] -.->|configuración elegida| S
  end
  S --> G["Guion<br/>menos de 0,1 MB por minuto"]
  G --> W
  subgraph NAV["Navegador: TypeScript y three.js"]
    W["Reproductor"] --> D["Escena 3D y mesa de control"]
  end
```

| Carpeta | Qué hay |
| --- | --- |
| `sim/linea/` | Escena y física, PLC, cinemática, optimizador y exportador del guion |
| `sim/tests/` | Pruebas de la simulación |
| `universos/`, `modelos/` | Las corridas (configuración y semillas) y la disposición de la planta |
| `scripts/` | Precálculo, búsqueda de parámetros, criterios de cada fase y publicación |
| `web/` | El reproductor: lee el guion, interpola, calcula la cinemática directa y dibuja |
| `docs/` | Diseño, decisiones e informes |

El guion guarda lo que pasó en la corrida. En la misma PC, la misma configuración da siempre el mismo archivo, byte a byte.

## Correrlo

Hace falta Python 3.10 y Node 22.12 o más nuevo (24 o 26; la 23 y la 25 no sirven). Los comandos son para Windows, desde la raíz del repo:

```powershell
py -3.10 -m venv sim/.venv
sim/.venv/Scripts/python -m pip install -r sim/requirements.lock
sim/.venv/Scripts/python scripts/precalcular.py universos/linea-corto.json
npm --prefix web ci
npm --prefix web run dev
```

Después, abrir `http://localhost:5173/?guion=linea-corto`. Esa corrida dura un minuto y se calcula en dos o tres. La principal, `universos/linea-rompecabezas.json`, tarda cerca de una hora. Los guiones no están en el repo: hay que calcularlos.

### Pruebas

```powershell
sim/.venv/Scripts/python -m pytest sim
npm --prefix web test
```

La primera simula tramos de la línea y tarda varios minutos. En la segunda, hasta cinco pruebas se saltean si no están calculados `f0-prueba` y `f1-corto`.

## Qué está simplificado

- **Las cámaras son simuladas.** Informan el formato exacto y la posición real con un poco de ruido. No hay imágenes ni IA.
- **Los robots** son genéricos y siguen su trayectoria sin simular los motores.
- **El cartón** pasa de plancha a caja dentro del túnel, sin plegarse, y el film de los packs no se encoge.

## Planificado, todavía no hecho

La etapa en curso es **visión real** ([consigna](docs/fase-8.md)). Nada de esto funciona todavía:

- [ ] Imágenes sintéticas con etiquetas para entrenar
- [ ] Una red entrenada que reemplace a las cámaras simuladas
- [ ] Cajas dañadas y su rechazo
- [ ] La vista de la cámara, con las detecciones, en la demo

## Documentación

- [Anteproyecto](docs/anteproyecto.md): el diseño y las decisiones.
- [Línea completa](docs/linea-completa.md), [bandejas como rompecabezas](docs/rompecabezas.md) y [torre de bandejas](docs/torre-unica.md).
- [Tabla de entradas y salidas](docs/tabla-es.md) del PLC.
- [Informes](docs/informes/) de cada fase: qué se probó, qué se midió y qué quedó abierto.
- [Cómo se publica la demo](docs/publicar.md) y cómo se graban el GIF y el video.

## Licencia

Copyright (C) 2026 Francisco Cano. [AGPL-3.0](LICENSE), sin garantía: se puede usar, modificar y redistribuir, pero hay que publicar el código con la misma licencia, también si se lo ofrece como servicio por la red.

Hasta el 31/12/2026 el proyecto se publicó con licencia MIT, y esas versiones la conservan. Cambió porque la visión real se entrena con YOLO de Ultralytics, que es AGPL-3.0.
