# Línea de empaque

Una línea de fin de empaque farmacéutico completa, simulada con física: pesa cada caja, arma bandejas con un robot delta, las encajona con un SCARA, cierra las cajas de envío y las paletiza.

[![La línea trabajando: el delta arma bandejas, el SCARA las encajona y el paletizador apila las cajas](docs/media/linea.gif)](https://arya.tail6c6463.ts.net/linea/)

**[Abrir la demo](https://arya.tail6c6463.ts.net/linea/)** · [Video de 45 segundos](https://arya.tail6c6463.ts.net/linea/linea.mp4)

La demo anda en el navegador, también en el celular. Se puede mover la cámara, adelantar el tiempo y ver qué hace cada estación y por qué espera.

## Qué hace la línea

1. **Balanza.** Pesa cada caja sin frenarla y manda al rechazo las que están fuera de peso.
2. **Delta.** Arma cuatro bandejas a la vez. Cada una es un rompecabezas de 5 a 7 cajas de seis tamaños, y se resuelve con las que van llegando.
3. **Torre de bandejas.** Repone las vacías de a una y se vuelve a llenar sola.
4. **SCARA.** Toma la bandeja entera con una ventosa por módulo y la apoya en la caja de envío.
5. **Cerradora y paletizador.** La caja llena pasa a otra cinta, se cierra y se apila unos 9 segundos después.

Un PLC virtual coordina todo con máquinas de estado, enclavamientos y parada de emergencia. La demo trae siete corridas distintas: cajas que llegan en rachas, cajas que conviene poner de canto, packs envueltos en film, una parada de emergencia y otras.

![La mesa de control, con el estado de cada estación, los pesos y las bandejas en armado](docs/media/mesa.png)

## Los números

En la corrida principal, 13 minutos de línea con física a pasos de 1 ms:

| | |
| --- | --- |
| Cajas pesadas | 669, con 43 rechazadas |
| Bandejas armadas | 96, **todas llenas**, con 71 dibujos distintos |
| Cajas de envío cerradas | 23 |
| Mayor error al encajonar | 2,0 mm y 0,7° en 600 cajas |
| Choques de los robots | 0 |

Hay 1.683 formas de llenar una bandeja. El algoritmo elige la caja, la bandeja, el lugar y el giro que más acercan a completarla, y nunca deja una caja donde ya no se pueda terminar. La corrida «Sin planificar» muestra las mismas cajas puestas en el primer lugar libre: casi ninguna bandeja sale llena.

## Cómo está hecho

**La simulación corre antes, en una PC, y el navegador solo la reproduce.** Así la demo se sirve como archivos estáticos, sin GPU ni cálculo en el servidor.

| Parte | Con qué | Qué hace |
| --- | --- | --- |
| `sim/` | Python y MuJoCo | Física, PLC virtual, cinemática de los robots y optimización (búsqueda exhaustiva y Optuna) |
| Guion | Formato propio | Lo que pasó en la corrida, en menos de 0,1 MB por minuto. La misma configuración da siempre el mismo archivo, byte a byte |
| `web/` | TypeScript y three.js | Lee el guion, interpola, calcula la cinemática directa y dibuja la línea y la mesa de control |

**Qué está simplificado.** Los robots son genéricos y siguen su trayectoria sin simular los motores. El cartón pasa de plancha a caja dentro del túnel, sin plegarse, y el film de los packs no se encoge. La cámara que revisa los packs está emulada: la visión con IA es la próxima etapa.

## Correrlo

Hace falta Python 3.10 y Node. Los comandos son para Windows, desde la raíz del repo:

```powershell
py -3.10 -m venv sim/.venv
sim/.venv/Scripts/python -m pip install -r sim/requirements.txt
sim/.venv/Scripts/python scripts/precalcular.py universos/linea-corto.json
npm --prefix web ci
npm --prefix web run dev
```

Después, abrir `http://localhost:5173/?guion=linea-corto`. Esa corrida dura un minuto y se calcula en unos dos. La principal, `universos/linea-rompecabezas.json`, tarda cerca de una hora.

Pruebas: `sim/.venv/Scripts/python -m pytest sim` y `npm --prefix web test`.

## Documentación

- [Anteproyecto](docs/anteproyecto.md): el diseño y las decisiones.
- [Línea completa](docs/linea-completa.md), [bandejas como rompecabezas](docs/rompecabezas.md) y [torre de bandejas](docs/torre-unica.md).
- [Tabla de entradas y salidas](docs/tabla-es.md) del PLC.
- [Informes](docs/informes/) de cada fase: qué se probó, qué se midió y qué quedó abierto.
- [Cómo se publica la demo](docs/publicar.md) y cómo se graban el GIF y el video.

## Licencia

[MIT](LICENSE)
