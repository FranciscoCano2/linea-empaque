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
| Cinta inferior | a 440 mm del piso: reposición, torre y reparto, una detrás de otra |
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
- [x] Planta `en-u-torre` y universo `linea-torre`. Cargan; la línea todavía no corre con ellos (agente: sonnet)
- [ ] Planificador con varias bandejas abiertas y recetas (agente: opus)
- [ ] La torre y los puestos en la escena, el PLC y las paradas de la línea (agente: opus)
- [ ] SCARA, caja de envío y palet con las medidas nuevas (agente: sonnet)
- [ ] Reproductor y HMI, con la alerta de pocas bandejas (agente: sonnet)
- [ ] Corridas y criterio (agente: sonnet)

## Falta comprobar

- El choque del delta con los empujadores, los rieles y la torre, que se mide en la escena.
- Que las patas de C1 y de C2 dejen lugar a las horquillas y a la cinta inferior.
- El SCARA en su lugar nuevo, 90 mm más atrás que hoy.
