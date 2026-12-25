# Una torre de bandejas para los cuatro puestos

> **Estado:** idea del autor, confirmada el 24/12/2026, con las bandejas de a una. Reemplaza a las cuatro pilas (`docs/pilas-de-bandejas.md`). Los cinco formatos y las recetas siguen como en `docs/torre-de-bandejas.md`.

## Cómo funciona

1. Entre C1 y C2 hay **cuatro puestos**. En cada uno hay dos bandejas: la que llena el delta y una de repuesto debajo. El delta los llena en cualquier orden.
2. Al completarse una, un empujador la pasa de costado a un hueco de C2 y sube la de repuesto.
3. **Una sola torre de vacías**, al lado de los puestos, suelta la bandeja de abajo sobre la cinta inferior. La cinta la lleva al puesto que hace más que espera, y la horquilla de ese puesto la sube.
4. En la otra punta de C2, después del SCARA, el **apilador** junta las vacías.
5. Cuando a la torre le quedan 3 suena la **alerta** y sale la pila del apilador, si tiene 8 o más. Entra debajo de la torre, la horquilla la sube y las que quedaban siguen encima. Una pila que llega a 10 sale sin esperar la alerta y aguarda al lado.

## Comparación con las cuatro pilas

| | Cuatro pilas | Torre única |
| --- | --- | --- |
| Lugares para reponer | 4 | 1 |
| Viajes de la cinta, a 15 kits por minuto | 1 cada 40 s | 1 cada 4 s |
| Un puesto sin bandeja debajo | unos 40 s cada 10 kits, hasta 75 | unos 4 s por kit, hasta 11 |
| Si falla la reposición | se queda sin bandejas una pila | se quedan los cuatro puestos |
| Cinta inferior | una, a 0,5 m/s | tres tramos; el de reparto, a 0,8 m/s |

## Medidas

| | |
| --- | --- |
| Puestos | cada 300 mm, igual que el avance de C2; centro a 265 mm |
| Torre | 300 mm antes del primer puesto; 12 bandejas al arrancar y 13 como máximo |
| Apoyo de la torre | a 610 mm del piso: una pila de 10 entra por debajo con 20 mm de luz |
| Cinta inferior | a 440 mm del piso: reposición, torre y reparto, una detrás de otra; cada una, 0,3 mm más baja que la anterior |
| Bandejas en total | 28. Con 34 el circuito se podría trabar, y el código no deja arrancar |
| Bandeja | 270 × 200 × 15 mm; la base mide 250 y la tapa sobresale 10 en cada punta |
| Delta | el de hoy; en la caja más lejana, los brazos quedan a 4° de su límite |

**Los rieles.** La bandeja que se llena no se apoya en la de repuesto: rozaría al salir y correría las cajas. Se apoya en dos rieles con rodillos que la toman por las alas. Para cambiarla, los rieles se abren, la horquilla sube la de repuesto y se cierran debajo de ella. La torre usa el mismo mecanismo al revés, con uñas comunes en vez de rodillos.

## Cuántas bandejas

Sin física, con una caja cada 1,3 s y el SCARA a 3,8 s por kit (2 corridas de 20 min por caso):

| Bandejas | Mínimo para reponer | Kits por minuto | Torre sin bandejas | Viajes de reposición |
| --- | --- | --- | --- | --- |
| 14 | 5 | 13,6 | 34 % del tiempo | 54 |
| 18 | 5 | 14,8 | 27 % | 58 |
| 24 | 5 | 14,8 | 0 % | 56 |
| **28** | **8** | **14,8** | **0 %** | **32** |

Con el SCARA más rápido (1,5 s) y una caja cada 1,1 s llega a 17,7. Hoy la línea hace unos 12.

## Lo medido con física

`sim/experimentos/f7_torre.py`: el circuito completo, con los dos robots simplificados. Cuatro corridas de 60 s, con distintas semillas y ritmos, dos de ellas arrancando con la torre casi vacía.

| Medido | Resultado |
| --- | --- |
| Corrimiento de una caja en su bandeja, hasta el SCARA | 0,80 mm y 0,21° como máximo |
| Bandeja respecto de su lugar, en los rieles y en C2 | 0,8 mm como máximo |
| Bandeja respecto del centro, en la torre y en las horquillas | 1,4 mm como máximo |
| Cambio de bandeja | 1,8 s con repuesto y un hueco en C2; mediana de 1,8 a 2,6 s |
| Repuesto nuevo en el puesto | mediana de 3,6 a 5,9 s, máximo 11,4 s |
| Viaje de reparto | de 1,1 a 2,2 s |

Problema que apareció: la torre sobre rodillos se fue de costado 9 mm en 10 s, porque un rodillo ideal no frena nada. Por eso lleva uñas comunes, y a los rodillos de los puestos se les puso la resistencia de los reales (0,01).

## Tareas

- [x] Lógica de la torre, los puestos, el reparto, el apilador y la reposición: `sim/linea/plc/bandejas.py` (agente: opus)
- [x] Banco con física del circuito completo (agente: opus)
- [x] Planta `en-u-torre` y universo `linea-torre` (agente: sonnet)
- [x] Planificador con varias bandejas abiertas y recetas: `sim/linea/plc/planificador_puestos.py` (agente: opus)
- [x] La torre y los puestos en la escena, el PLC y las paradas de la línea: `sim/linea/escena/puestos.py` (agente: opus)
- [x] SCARA, caja de envío y palet con las medidas nuevas (agente: sonnet)
- [x] Guion, reproductor y HMI, con la alerta de pocas bandejas (agente: opus, por el formato del guion)
- [x] Corridas y criterio: `scripts/criterio_torre.py` (agente: sonnet)

## En la línea

El delta elige, entre todas las cajas que alcanza y todos los puestos donde sirven, el movimiento que termina antes, con una ventaja de 0,12 s por cada caja que el kit ya tiene. Al dejar la tercera y subir la ventosa, avisa y sigue con otro puesto.

Tres corridas de 10 minutos con distintas secuencias de cajas y dos con cinco paradas de emergencia. Las cinco cumplen todo lo que se pudo medir en su duración (`scripts/criterio_torre.py`); las de paradas son cortas y no completan un palet:

| Medido | Corrida 1 | Corrida 2 | Corrida 3 | Paradas, 260 s | Paradas, 200 s |
| --- | --- | --- | --- | --- | --- |
| Kits del delta (por minuto) | 148 (14,8) | 144 (14,4) | 147 (14,7) | 56 (12,9) | 39 (11,7) |
| Cajas de envío cerradas / en el palet | 34 / 31 | 34 / 31 | 35 / 32 | 12 / 9 | 8 / 5 |
| Kits incompletos, bandejas perdidas, estaciones en falla | 0 | 0 | 0 | 0 | 0 |
| Caja más corrida de su lugar en el kit | 1,33 mm | 1,32 mm | 1,26 mm | 1,72 mm | 1,36 mm |
| La misma, ya en la caja de envío | 2,21 mm | 2,22 mm | 1,92 mm | 2,03 mm | 1,75 mm |
| Bandejas y cajas de envío respecto de su lugar en C2 y C3 | 0,32 mm | 0,42 mm | 0,38 mm | 0,22 mm | 0,15 mm |
| Reposiciones de la torre | 14 | 14 | 14 | 5 | 3 |

El guion de la primera pesa 886 kB y sale idéntico al repetirlo.

El límite de esa configuración era la entrada: llegaban 47 cajas por minuto, que alcanzan para 15 kits descontando las rechazadas. La búsqueda de parámetros la subió a 51 (`docs/fase-7.md`), y desde ahí el límite es el SCARA. Los números de la tabla son los de antes de ese cambio.

Lo que se comprobó en la escena:

- **Delta:** pasa a 29 mm o más de los rieles y los empujadores (45 s de marcha).
- **Mecanismos:** en todo su recorrido no tocan nada fijo. Hubo que cambiar dos cosas de la planta: el cilindro del desvío al retorno ocupaba el lugar del puesto 2, y ahora es uno delgado que entra entre las bandejas de los puestos 1 y 2; y el poste del empujador de rechazo cruzaba la cinta de abajo.
- **Formadora:** había quedado en el lugar de la caja vieja y armaba la nueva 27 mm corrida. Ahora el código no deja arrancar si no coincide con el primer puesto de C3.
- **Paradas de emergencia:** si la parada caía justo al comienzo de un empuje, la bandeja recién impulsada seguía rodando sola hasta 80 mm. Al volver la marcha el empujador la golpeaba y corría las cajas. Los rodillos de los puestos y del apilador tienen ahora un **freno a resorte**, que se aprieta solo cuando se corta la marcha. El primero que se probó era demasiado fuerte y se soltaba tarde: el empujador arrastraba la bandeja contra los rodillos frenados y el kit se corría hasta 6 mm. Ahora frena apenas más que el empujador (1,2 m/s²) y se suelta al volver la marcha: con paradas en cuatro momentos del empuje, el kit se corre 1,2 mm como máximo, contra 1,0 sin parada.
- **Juntas de las cintas de abajo:** estaban a la misma altura, y a veces el borde de la bandeja chocaba con el canto de la cinta siguiente. En dos corridas, 3 de 148 bandejas salieron de la torre giradas casi 2°. Al subir al puesto, una bandeja torcida puede enganchar el empujador y salir despedida: dejó sin bandeja al puesto 3 en dos corridas. Ahora cada cinta va 0,3 mm más baja que la anterior (en un banco los tirones desaparecen desde 0,2 mm) y la planta no se carga si no es así. Además, la luz entre la bandeja y el empujador pasó de 0,5 a 1 mm, y el criterio la mide en cada subida.

## En el reproductor

- **Guion:** las horquillas llevan movimientos entre posiciones cualesquiera, y las tres cintas de abajo, tramos de aceleración constante. Comparado con la simulación en 32 s con dos paradas, cada mecanismo queda a menos de 0,5 mm.
- **Alerta:** el contador “bandejas en la torre” pasa a “quedan pocas bandejas”, y cada aviso tiene su marca en la línea de tiempo. La ayuda explica los puestos y la torre.
- **“Ver la torre”:** la torre está entre C1 y C2 y por debajo, así que desde afuera no se ve. El botón acerca la cámara y deja translúcido lo que la tapa; no cambia nada de la simulación.
- **Estructura:** cada horquilla sale de un carro que corre por una columna, en los 11 mm libres entre la cinta de abajo y C2, y cuatro guías contienen a la torre. Son parte del modelo físico, no un dibujo.
- **Costo:** dibujar un cuadro cuesta lo mismo que en `linea-suelto`.

Los rieles y los empujadores de los puestos se mueven, pero todavía no tienen a la vista lo que los mueve.

## Las juntas de C1 quedan a la misma altura

En C1 también pasa que el borde de una caja choque con el canto de la zona siguiente. Se probó corregirlo con una bajada en cada junta, que la cinta recupera en su largo para que el circuito de C1 y el retorno cierre. **Se descartó:** elimina el choque, pero en C1 las cajas se detienen a hacer cola, y a caballo de un escalón una caja apenas girada queda vibrando. En el banco (`sim/experimentos/f7_juntas.py`), con cajas giradas 2°:

| Bajada en cada junta | Cajas que pegan al cruzar | Detenidas que siguen vibrando | La más rápida |
| --- | --- | --- | --- |
| 0 (como está) | 6 de 300 | 2 de 123 | 7,7 mm/s |
| 0,02 mm | 0 de 300 | 34 de 123 | 7,8 mm/s |
| 0,05 mm | 0 de 300 | 52 de 123 | 13,5 mm/s |
| 0,2 mm | 0 de 300 | 51 de 123 | 17,7 mm/s |

En la línea, con 0,2 mm, una caja no quedaba quieta en las paradas y la balanza leía con 0,31 g de error, sobre un máximo de 0,2.

El choque, en cambio, no tiene consecuencias medibles. En tres corridas (210 s en total) pegaron 8 de 163 cajas, y las 7 que llegaron a un kit quedaron a 0,18–1,01 mm de su lugar, dentro de lo que se corren las demás (hasta 1,27). Las cámaras 2 y 3 vuelven a medir cada caja antes de que el delta la tome.
