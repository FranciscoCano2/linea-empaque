# F6 · Modo pack simple (cierre de la v0.1)

> **Estado:** consigna confirmada por el autor el 23/12/2026, con las seis decisiones como están.

## Objetivo

Que la misma línea trabaje también en modo pack: junta 6 cajas iguales, las termocontrae, revisa el pack y desde ahí sigue igual que hoy, con un pack en el lugar de cada caja. Con esto se cierra la línea mínima (v0.1).

Criterio del anteproyecto: en los dos modos completa un palet sin trabarse, rechaza todas las cajas fuera de peso y respeta la orientación que elige el optimizador.

## Punto de partida

- **El modo suelto está completo**, de la balanza al cambio de palet, con cajas acostadas (`linea-suelto`) y de canto (`linea-canto`).
- **Ya existe la operación clave del túnel:** la cerradora convierte la caja de envío y lo que lleva adentro en un solo cuerpo rígido. El pack termocontraído es lo mismo con 6 cajas.
- **El peso y la visión simulada no cambian.** Cada caja se pesa suelta, antes de agruparse; el pack no se pesa.

### Lo que condiciona la fase

Cuentas hechas con las medidas actuales:

- **Un pack de las cajas de hoy no entra en la línea.** Seis F3 en 2 × 3 ocupan 300 × 280 mm. Las bandejas tienen 320 × 200 para los tres formatos juntos y las ventosas del SCARA están cada 105 mm.
- **El ritmo baja unas 6 veces.** La entrada da unas 50 cajas por minuto: 79 packs y 26 kits en 10 minutos, contra 116 kits de `linea-suelto`. Un palet como el de hoy lleva 72 kits: no se completaría.
- **Hace falta lugar.** Agrupadora, túnel, cámara 2 y su rechazo van entre la balanza y C1. Hoy ahí está solo la salida, de 480 mm.
- **Acostado gana siempre.** Con packs de hasta 100 × 138 × 40 mm entran 4 kits acostados y ninguno de canto. El volteador no se usa en este modo.

## Decisiones confirmadas con la consigna (23/12/2026)

1. **Un universo nuevo, `linea-pack`, con cajas chicas:** 50 × 46 mm y 20, 30 y 40 mm de alto. El pack ocupa 100 × 138 mm, lo mismo que una F3 de hoy. Así el delta, el SCARA y las bandejas quedan como están.
   - **La alternativa** es agrandar bandejas, pinza y caja de envío para packs de las cajas actuales. Se ve más, pero obliga a rehacer la geometría de C2, los elevadores y C3.
2. **Pack de 2 × 3 en una sola capa.** La disposición es un dato del universo: se prueba también 1 × 6 y 3 × 2 en tests. Apilar cajas en altura queda para después.
3. **Entrada por lotes de un formato:** entran 6 aceptadas de F1, 6 de F2 y 6 de F3. Si una se rechaza, el lote sigue hasta juntar 6.
   - **La alternativa** son 3 carriles, uno por formato. Suma un desvío y dos cintas; conviene para F7, si el ritmo lo pide.
4. **La caja de envío lleva 2 kits y el palet, 9 cajas en una capa.** Son 18 kits, unas 340 cajas chicas: entran en 10 minutos con margen.
5. **El túnel es una espera de 3 s** que convierte las 6 cajas en un cuerpo. El film se ve como una envoltura translúcida; sin deformación.
6. **La cámara 2 es simulada**, como la 1: cuenta las cajas y da la pose. Se inyectan packs incompletos y con el film roto, y un empujador los saca.

## Fuera de alcance

- Visión real y film que se deforma: después de la v0.1.
- Packs de canto y acomodos mixtos.
- Búsqueda de parámetros y catálogo final (F7).

## Tareas

Se hacen en la sesión principal; el agente indica con qué modelo delegar si conviene.

- [ ] Prueba corta: 6 cajas chicas contra los topes de la agrupadora, para ver si quedan alineadas (agente: opus)
- [ ] Generador por lotes, con reposición de rechazos (agente: sonnet)
- [ ] Agrupadora: escena, estación del PLC y señales (agente: opus)
- [ ] Túnel: el grupo pasa a ser un cuerpo rígido (agente: sonnet)
- [ ] Cámara 2 simulada, con packs defectuosos y su rechazo (agente: sonnet)
- [ ] Universo `linea-pack`, con su disposición (agente: opus)
- [ ] Reproductor y HMI: packs, estaciones nuevas y contador de packs (agente: sonnet)
- [ ] `scripts/criterio_f6.py` (agente: sonnet)

## Cierre de la fase (al final, todo junto)

1. **Tests:** agrupadora con cada disposición; lote con un rechazo en el medio; pack incompleto y con film roto; parada con un grupo a medio juntar.
2. **Auditoría** por un subagente que no escribió el código (opus).
3. **Criterio de cierre**, sobre `linea-pack` (10 minutos) y los universos de F5:
   - `linea-pack` completa un palet y lo cambia, sin trabarse.
   - Todas las cajas fuera de peso y todos los packs defectuosos van a rechazo; ninguno bueno se rechaza.
   - Cada pack tiene 6 cajas del mismo formato, a menos de 2 mm de su lugar.
   - La línea respeta la orientación que elige el optimizador.
   - Se siguen cumpliendo los criterios de F3, F4 y F5 que apliquen, y los universos anteriores salen idénticos a la referencia.
   - El guion se repite byte a byte y pesa menos de 0,5 MB por minuto.
   - 60 fps en Chrome de escritorio y 30 o más en el celular del autor.
4. **Informe:** `docs/informes/AAAA-MM-DD-rNN-fase-6-modo-pack.md`, con el cierre de la v0.1.

## Riesgos

- **Juntar cajas empujándolas contra topes puede torcerlas.** Es lo primero que se prueba.
- **La línea se alarga.** Hay que ver si la entrada se corre hacia atrás, como con el volteador, o si la agrupadora va en un tramo propio.
- **La secuencia de cajas depende de los rechazos** (pendiente de F2). Con lotes se nota más: conviene resolverlo acá y no en F7.
