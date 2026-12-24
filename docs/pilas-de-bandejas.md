# Pilas de bandejas entre las dos cintas

> **Estado:** idea del autor del 24/12/2026, confirmada el mismo día con una sola torre de vacías por vez. Reemplaza a la torre sobre C2 (`docs/torre-de-bandejas.md`). La comparación de abajo se hizo antes de construirla; lo medido está al final.

![Las pilas, de costado y en corte](dibujos/pilas-de-bandejas.svg)

## Cómo funciona

1. Entre C1 y C2, donde hoy está el pulmón, hay cuatro pilas de bandejas vacías. El delta llena la de arriba de cada una, en cualquier orden.
2. Al completarse una, un carro la corre de costado hasta un hueco de C2, y el elevador de esa pila sube la siguiente.
3. En el otro extremo, el SCARA vacía las bandejas y un apilador las junta de a 10.
4. Cuando a una pila le quedan 3, suena la alerta y sale hacia ella una pila de 10, por una cinta que corre por debajo.
5. Cuando se queda sin bandejas, su elevador baja, toma la pila nueva y sube.

## Comparación

| | Torre sobre C2 | Pilas entre las cintas |
| --- | --- | --- |
| Alcance que le pide al delta | 587 mm | 516 mm |
| Brazos del delta | 450 y 950 mm | Los de hoy, 400 y 900 mm |
| Ciclo medio del delta | 1,25 s | 1,04 s |
| Bandeja nueva después de completar una | 3 a 4 s, según lo que venga por C2 | 1,3 s, más la espera de un hueco |
| Qué lleva C2 | Kits, vacías y huecos, coordinados | Solo kits |
| Sin vacías por un momento | La base espera | Quedan 3 de reserva |
| Movimientos nuevos | 4 elevadores cortos | 4 elevadores largos, 4 carros, un apilador y la cinta de abajo |
| Pausa por reposición | No tiene | Unos 5 s cada 10 kits de esa pila (estimado); siguen las otras tres |

**Las pilas son mejores.** El delta trabaja más cerca y más rápido, y C2 no tiene que coordinar nada. A cambio, hay más máquinas para construir.

**El ritmo final sería parecido en las dos,** porque el límite pasa a ser el SCARA: 3,8 s por kit, unos 15,7 kits por minuto. Hoy la línea hace unos 12. Con las pilas, el delta queda con margen: por ciclo daría unos 19.

## El paso de costado

Era el mayor riesgo. Con una bandeja cargada, 300 mm, 8 variantes por caso:

| Superficie | Tiempo | Corrimiento de las cajas |
| --- | --- | --- |
| Mesa lisa | 0,5 a 1 s | 5 a 9 mm, aun despacio |
| **Rodillos** | **0,8 s** | **0,11 mm** |
| Rodillos | 0,6 s | 0,34 mm |

## Cómo juntar las vacías

La idea original forma en el otro extremo una torre de vacías por cada pila, con la misma cantidad que salió de ella. La alternativa es **una sola torre por vez, siempre de 10**, que va a la pila que dio la alerta. La cantidad también coincide: cada pila gasta 10 y recibe 10.

Tiempo que una pila pasa sin bandejas, con cuatro pilas de 10 y la línea al máximo (6 corridas de 30 min por caso, sin física):

| Bandejas en total | Una torre por pila | Una sola torre |
| --- | --- | --- |
| 50 | 14 % en promedio, 31 % la peor | 0,4 %, 2 % la peor |
| 60 | 0,4 %, 2 % la peor | 0,3 %, 1 % la peor |

Las dos sirven, y los kits por minuto dan igual en todos los casos. Se recomienda la torre única porque necesita un apilador en vez de cuatro y 10 bandejas menos.

## Tareas

- [x] Lógica de las pilas, el apilador y el transporte en el PLC: `sim/linea/plc/pilas.py` (agente: opus)
- [x] Banco con física del circuito completo: `sim/experimentos/f7_pilas.py` (agente: opus)
- [x] Planta `en-u-pilas` y universo `linea-pilas`. Cargan; la línea todavía no corre con ellos (agente: sonnet)
- [ ] Planificador con varias bandejas abiertas y recetas (agente: opus)
- [ ] Las pilas en la escena, el PLC y las paradas de la línea (agente: opus)
- [ ] SCARA, caja de envío y palet con las medidas nuevas (agente: sonnet)
- [ ] Reproductor y HMI, con la alerta de pocas bandejas (agente: sonnet)
- [ ] Corridas y criterio (agente: sonnet)

## Cómo quedó (24/12/2026)

### Los rieles

En la idea original, la bandeja que se llena se apoya en la pila. Al empujarla rozaría contra la de abajo, y ese roce es el que corría las cajas. Por eso **se apoya en dos rieles con rodillos**, uno en cada punta, que la toman por unas alas de 10 mm. El resto de la pila espera 2 mm más abajo, sobre la horquilla del elevador.

El cambio completo: el empujador pasa la bandeja a C2 y vuelve, los rieles se abren, la horquilla sube una bandeja y los rieles se cierran debajo de sus alas. Al cerrarse, además la centran.

El apilador es la misma estación al revés: el empujador trae la vacía desde C2 y la horquilla la baja a su pila.

### Medidas

| | |
| --- | --- |
| Distancia entre pilas y avance de C2 | 300 mm |
| Bandeja | 270 × 200 × 15 mm; la base mide 250 y la tapa sobresale 10 en cada punta |
| Centro de las pilas | 265 mm de C1 y 285 de C2 |
| Puesto del SCARA y apilador | los dos últimos de los 11 puestos de C2 |
| Cinta de abajo | a 440 mm del piso; una pila de 10 pasa a 10 mm o más de las horquillas |
| Delta | el de hoy; en la caja más lejana, los brazos quedan a 4° de su límite |

### Problemas que aparecieron al probar

- **El circuito se trababa.** Con 40 bandejas o más, el apilador se llenaba mientras la pila nueva esperaba a una pila que todavía tenía. Con 32 no puede pasar, y el código no deja arrancar con más.
- **La pila nueva no se asigna a la que dio la alerta,** sino a la primera que se quede sin bandejas debajo.
- **La última pila casi no entregaba:** las de adelante se quedaban con todos los huecos de C2. Ahora cada hueco se reserva para la que hace más que espera.
- **C2 arrancaba con el empujador del apilador cruzado** y la bandeja siguiente lo chocaba. Ahora espera a que vuelva.

### Lo medido

**Con física,** el circuito completo con robots simplificados. Cuatro corridas de 75 s con distintas semillas y ritmos, y dos de 60 s:

| Medido | Resultado |
| --- | --- |
| Corrimiento de una caja en su bandeja, hasta el SCARA | 0,55 mm como máximo |
| Bandeja respecto de su lugar, en los rieles y en C2 | 0,9 mm como máximo |
| Bandeja respecto del centro, dentro de una pila | 1,5 mm como máximo |
| Cambio de bandeja | 1,8 s si hay un hueco en C2; mediana de 1,8 a 2,6 s |
| Bajar la horquilla, recibir la pila nueva y subir | 4,5 a 5 s, mientras el delta llena la última bandeja |

**Sin física,** 15 minutos con 3 semillas: 14,7 kits por minuto con el SCARA a 3,8 s por kit, y 17,4 con el SCARA a 1,5 s. Hoy la línea hace unos 12.

**Con 32 bandejas, una pila suele esperar a que se junten las 10 vacías:** unos 40 s de mediana y 75 como máximo, de los que unos 13 los cubre la última bandeja. Las otras tres siguen trabajando y el ritmo no baja: al delta le falta lugar el 2 % del tiempo si las cajas entran al ritmo del SCARA.

## Falta comprobar

- El choque del delta con los empujadores y los rieles, que se mide en la escena.
- Que las patas de C1 y de C2 dejen lugar a las horquillas y a la cinta de abajo.
- El SCARA en su puesto nuevo, 90 mm más atrás que hoy.
