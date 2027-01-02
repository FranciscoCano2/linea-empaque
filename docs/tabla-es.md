# Tabla de E/S

Generada desde `sim/linea/plc/senales.py` con `scripts/tabla_es.py`. No editar a mano.

Clases: **DI** entrada digital, **DO** salida digital, **AI** entrada analógica, **CNT** encoder, **M** marca interna. El guion graba los flancos de las digitales y las marcas, salvo `camara3`: es una imagen cada 50 ms.

## General

| Señal | Clase | Descripción |
| --- | --- | --- |
| `emergencia` | DI | Pulsador de emergencia apretado |
| `rearme` | DI | Pulsador de rearme |
| `marcha` | DI | Pulsador de marcha |

## Entrada

| Señal | Clase | Descripción |
| --- | --- | --- |
| `sa` | DI | Haz antes de la compuerta: hay una caja contra la paleta o por llegar |
| `compuerta_abrir` | DO | Compuerta arriba |
| `s0` | DI | Haz después de la compuerta: pasa una caja liberada |
| `camara1` | DI | Haz de la cámara 1: en el flanco informa formato y pose |
| `camara1_dano` | DI | La cámara 1 ve un daño en la caja que tiene debajo |
| `s1` | DI | Haz a la entrada de la balanza |
| `celda_carga` | AI | Celda de carga de la balanza |
| `encoder_balanza` | CNT | Encoder de la balanza y la salida |
| `s2` | DI | Haz antes del empujador: confirma una caja rechazada |
| `empujador` | DO | Empujador de rechazo afuera |

## Volteador

| Señal | Clase | Descripción |
| --- | --- | --- |
| `volteador_entrada` | DI | Haz al comienzo de la cinta del volteador: hay una caja entrando |
| `volteador_tope` | DI | Haz antes de los dedos: hay una caja contra ellos |
| `volteador_cinta` | DO | Motor de la cinta del volteador |
| `volteador_girar` | DO | La L gira hacia adelante; sin la orden, vuelve |
| `volteador_de_canto` | DI | Haz alto después de los dedos: la caja quedó parada |

## Agrupadora

| Señal | Clase | Descripción |
| --- | --- | --- |
| `grupo_fila` | DI | Fotocélula sobre el último lugar de la fila: cuenta las cajas que llegan |
| `grupo_tope` | DI | Fotocélula sobre el tope del carril: la primera de la fila está en su lugar |
| `carril_cinta` | DO | Motor del carril |
| `grupo_empujar` | DO | Empujador que pasa la fila a la cinta del grupo |
| `grupo_cinta` | DO | Motor de la cinta del grupo |
| `grupo_tope_subir` | DO | Tope del grupo arriba: puede salir hacia el túnel |
| `permiso_grupo` | M | La agrupadora tiene lugar para otra caja: la compuerta puede liberar |

## Túnel

| Señal | Clase | Descripción |
| --- | --- | --- |
| `tunel_llega` | DI | Haz del túnel: el frente del grupo llegó a su lugar |
| `tunel_cinta` | DO | Motor de la cinta del túnel |
| `tunel_calor` | DO | Sellado en curso |
| `tunel_listo` | M | El túnel está vacío: la agrupadora puede entregar |

## Revisión

| Señal | Clase | Descripción |
| --- | --- | --- |
| `camara_packs` | DI | Haz de la cámara de packs: en el flanco informa formato, cajas, film y pose |
| `pack_en_empujador` | DI | Haz frente al empujador de packs: confirma que llegó el pack y que la cinta quedó libre |
| `pack_adelante` | DI | Haz sobre la primera fila del pack centrado: confirma que tampoco quedó una caja ahí |
| `revision_cinta` | DO | Motor de la cinta de revisión |
| `pack_empujar` | DO | Empujador que saca un pack defectuoso |
| `revision_lista` | M | La revisión está libre: el túnel puede entregar |

## C1 y retorno

| Señal | Clase | Descripción |
| --- | --- | --- |
| `s3` | DI | Haz justo antes de C1: una caja, o un pack, entra a C1 |
| `camara2` | DI | Haz de la cámara 2: en el flanco vuelve a medir la pose |
| `zona_01` | DI | Haz al final de la zona 1 de C1 |
| `zona_02` | DI | Haz al final de la zona 2 de C1 |
| `zona_03` | DI | Haz al final de la zona 3 de C1 |
| `zona_04` | DI | Haz al final de la zona 4 de C1 |
| `zona_05` | DI | Haz al final de la zona 5 de C1 |
| `zona_06` | DI | Haz al final de la zona 6 de C1 |
| `zona_07` | DI | Haz al final de la zona 7 de C1 |
| `zona_08` | DI | Haz al final de la zona 8 de C1 |
| `zona_09` | DI | Haz al final de la zona 9 de C1 |
| `zona_10` | DI | Haz al final de la zona 10 de C1 |
| `zona_11` | DI | Haz al final de la zona 11 de C1 |
| `zona_12` | DI | Haz al final de la zona 12 de C1 |
| `motor_01` | DO | Motor de la zona 1 de C1 |
| `motor_02` | DO | Motor de la zona 2 de C1 |
| `motor_03` | DO | Motor de la zona 3 de C1 |
| `motor_04` | DO | Motor de la zona 4 de C1 |
| `motor_05` | DO | Motor de la zona 5 de C1 |
| `motor_06` | DO | Motor de la zona 6 de C1 |
| `motor_07` | DO | Motor de la zona 7 de C1 |
| `motor_08` | DO | Motor de la zona 8 de C1 |
| `motor_09` | DO | Motor de la zona 9 de C1 |
| `motor_10` | DO | Motor de la zona 10 de C1 |
| `motor_11` | DO | Motor de la zona 11 de C1 |
| `motor_12` | DO | Motor de la zona 12 de C1 |
| `encoders_c1` | CNT | Encoder de cada zona de C1 |
| `motor_retorno` | DO | Motor de la cinta de retorno |
| `desvio` | DO | Empujador que pasa una caja de C1 al retorno |
| `reingreso` | DO | Empujador que devuelve una caja del retorno a C1 |
| `permiso_c1` | M | C1 tiene lugar para otra caja: la compuerta puede liberar |

## Delta

| Señal | Clase | Descripción |
| --- | --- | --- |
| `camara3` | DI | Cámara 3: imagen de las cajas quietas en la zona del delta, 20 por segundo |
| `delta_vacio` | DO | Vacío de la ventosa del delta |
| `delta_tomada` | DI | Vacuostato del delta: hay una caja pegada |
| `kit_completo` | M | La bandeja tiene sus tres cajas y el delta está arriba |

## Puestos de armado

| Señal | Clase | Descripción |
| --- | --- | --- |
| `puesto_1_bandeja` | DI | Hay una bandeja en los rieles del puesto 1 |
| `puesto_1_en_c2` | DI | Hay una bandeja en C2 frente al puesto 1 |
| `puesto_1_llega` | DI | Llegó una bandeja sobre la horquilla baja del puesto 1 |
| `puesto_1_completa` | M | El kit del puesto 1 está completo y espera pasar a C2 |
| `puesto_1_empujar` | DO | Empujador del puesto 1 hacia C2 |
| `puesto_1_abrir` | DO | Rieles del puesto 1 abiertos |
| `puesto_2_bandeja` | DI | Hay una bandeja en los rieles del puesto 2 |
| `puesto_2_en_c2` | DI | Hay una bandeja en C2 frente al puesto 2 |
| `puesto_2_llega` | DI | Llegó una bandeja sobre la horquilla baja del puesto 2 |
| `puesto_2_completa` | M | El kit del puesto 2 está completo y espera pasar a C2 |
| `puesto_2_empujar` | DO | Empujador del puesto 2 hacia C2 |
| `puesto_2_abrir` | DO | Rieles del puesto 2 abiertos |
| `puesto_3_bandeja` | DI | Hay una bandeja en los rieles del puesto 3 |
| `puesto_3_en_c2` | DI | Hay una bandeja en C2 frente al puesto 3 |
| `puesto_3_llega` | DI | Llegó una bandeja sobre la horquilla baja del puesto 3 |
| `puesto_3_completa` | M | El kit del puesto 3 está completo y espera pasar a C2 |
| `puesto_3_empujar` | DO | Empujador del puesto 3 hacia C2 |
| `puesto_3_abrir` | DO | Rieles del puesto 3 abiertos |
| `puesto_4_bandeja` | DI | Hay una bandeja en los rieles del puesto 4 |
| `puesto_4_en_c2` | DI | Hay una bandeja en C2 frente al puesto 4 |
| `puesto_4_llega` | DI | Llegó una bandeja sobre la horquilla baja del puesto 4 |
| `puesto_4_completa` | M | El kit del puesto 4 está completo y espera pasar a C2 |
| `puesto_4_empujar` | DO | Empujador del puesto 4 hacia C2 |
| `puesto_4_abrir` | DO | Rieles del puesto 4 abiertos |

## Torre de bandejas

| Señal | Clase | Descripción |
| --- | --- | --- |
| `torre_bandeja` | DI | Hay una bandeja en los rieles de la torre |
| `torre_solto` | DI | Hay una bandeja sobre la cinta de la torre |
| `torre_pila` | DI | Llegó algo a su lugar debajo de la torre |
| `torre_abrir` | DO | Rieles de la torre abiertos |
| `torre_lista` | M | La bandeja que soltó la torre espera al reparto |
| `torre_pocas` | M | Alerta: quedan pocas bandejas en la torre |
| `reparto_cinta` | DO | Motor de la cinta que lleva las bandejas a los puestos |
| `torre_cinta` | DO | Motor de la cinta de abajo de la torre |
| `reposicion_cinta` | DO | Motor de la cinta que trae la pila de vacías |

## C2 y elevadores

| Señal | Clase | Descripción |
| --- | --- | --- |
| `c2_quieta` | DI | Fin de carrera del indexado de C2 |
| `c2_indexar` | DO | C2 avanza un puesto |
| `tope_baja` | DI | Bandeja contra el tope del elevador que baja |
| `tope_sube` | DI | Bandeja contra el tope del elevador que sube |
| `elevadores_arriba` | DO | Elevadores arriba |
| `elevadores_listos` | M | Los dos elevadores están arriba y con su bandeja en posición |

## SCARA

| Señal | Clase | Descripción |
| --- | --- | --- |
| `kit_en_descarga` | M | Hay un kit en la última bandeja y C2 está quieta |
| `scara_vacio` | DO | Vacío de las ventosas del SCARA |
| `scara_tomada` | DI | Vacuostatos del SCARA: todas las ventosas tienen su caja |
| `scara_sobre_c2` | M | El SCARA está abajo, sobre la última bandeja |
| `scara_bajar` | DO | Cilindros de las ventosas afuera |
| `scara_apoyo_1` | DI | La ventosa 1 dejó de bajar: su caja apoyó |
| `scara_apoyo_2` | DI | La ventosa 2 dejó de bajar: su caja apoyó |
| `scara_apoyo_3` | DI | La ventosa 3 dejó de bajar: su caja apoyó |

## Apilador

| Señal | Clase | Descripción |
| --- | --- | --- |
| `apilador_llega` | DI | Hay una bandeja en el último lugar de C2 |
| `apilador_bandeja` | DI | Hay una bandeja en los rieles del apilador |
| `apilador_empujar` | DO | Empujador del apilador: saca la vacía de C2 |
| `apilador_abrir` | DO | Rieles del apilador abiertos |
| `apilador_completa` | M | La pila de vacías está completa |

## Formadora

| Señal | Clase | Descripción |
| --- | --- | --- |
| `plancha_vacio` | DO | Vacío del carro de la formadora |
| `plancha_tomada` | DI | Vacuostato del carro: tiene una plancha |
| `carro_al_tunel` | DO | Carro de la formadora hacia el túnel |
| `caja_armada` | M | Hay una caja de envío armada en el primer puesto de C3 |

## C3

| Señal | Clase | Descripción |
| --- | --- | --- |
| `c3_quieta` | DI | Fin de carrera del indexado de C3 |
| `caja_llena` | M | La caja del puesto de carga tiene todos sus kits |
| `c3_indexar` | DO | C3 avanza un puesto |

## Cerradora

| Señal | Clase | Descripción |
| --- | --- | --- |
| `cerradora_marcha` | DO | Ciclo de cierre en curso |

## C4

| Señal | Clase | Descripción |
| --- | --- | --- |
| `c4_libre` | M | La primera zona de C4, la de la cerradora, está vacía: C3 puede avanzar |
| `c4_zona_1` | DI | Haz al final de la zona 1 de C4 |
| `c4_zona_2` | DI | Haz al final de la zona 2 de C4 |
| `c4_zona_3` | DI | Haz al final de la zona 3 de C4 |
| `c4_zona_4` | DI | Haz al final de la zona 4 de C4 |
| `c4_motor_1` | DO | Motor de la zona 1 de C4 |
| `c4_motor_2` | DO | Motor de la zona 2 de C4 |
| `c4_motor_3` | DO | Motor de la zona 3 de C4 |
| `c4_motor_4` | DO | Motor de la zona 4 de C4 |

## Paletizador

| Señal | Clase | Descripción |
| --- | --- | --- |
| `caja_en_descarga` | M | Hay una caja cerrada al final de C4, quieta |
| `paletizador_vacio` | DO | Vacío de la herramienta del paletizador |
| `paletizador_tomada` | DI | Vacuostato del paletizador: tiene una caja |
| `palet_completo` | M | El palet tiene todas sus cajas |

## Cambio de palet

| Señal | Clase | Descripción |
| --- | --- | --- |
| `palets_avanzar` | DO | El transportador lleva el palet lleno a la salida y trae uno vacío |
| `salida_libre` | DI | No hay un palet lleno en la salida |
| `quedan_palets` | DI | Hay palets vacíos en la pila |
