# Pilas de bandejas entre las dos cintas

> **Estado:** idea del autor del 24/12/2026, comparada con la torre sobre C2 (`docs/torre-de-bandejas.md`). Recomendada en su lugar; falta la confirmación. Los números son cuentas, salvo el paso de costado, que se probó con física.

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

## Qué sirve de lo hecho

- **Queda:** los cinco formatos, las recetas, el universo `linea-torre`, la caja de envío y el optimizador.
- **Se rehace:** la lógica de las bases, su banco y la planta `en-u-torre`. El delta más largo y el pórtico más alto dejan de hacer falta por alcance.

## Falta comprobar

- Que los elevadores, los carros y la cinta de abajo entren entre C1 y C2, donde hay 300 mm libres y la bandeja mide 200.
- Cuánto tarda de verdad la reposición de una pila.
- Que una pila de 10 no se desarme al viajar. Lo previsto es que las bandejas encastren entre sí.
