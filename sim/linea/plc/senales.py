"""Tabla de E/S: las señales del PLC, declaradas una sola vez.

De acá salen `docs/tabla-es.md` (con `scripts/tabla_es.py`) y lo que graba el guion. Clases:
  DI  entrada digital (un sensor)      DO  salida digital (una orden)
  AI  entrada analógica                CNT contador de encoder
  M   marca interna: la calcula una estación y la lee otra

Las analógicas y los encoders no se graban muestra a muestra: el guion lleva los pesajes y el
movimiento de cada cinta.
"""

from __future__ import annotations

from dataclasses import dataclass

ZONAS_C1 = 12
VENTOSAS_SCARA = 3
ZONAS_C4 = 4                 # la de la cerradora, dos de espera y la de descarga
PUESTOS = 4                  # de armado, en las líneas con torre de bandejas
GRABADAS = ("DI", "DO", "M")


@dataclass(frozen=True)
class Senal:
    nombre: str
    clase: str
    estacion: str
    descripcion: str


# estaciones, en el orden en que las recorre una caja
ESTACIONES: dict[str, str] = {
    "entrada": "Entrada",
    "volteador": "Volteador",
    "agrupadora": "Agrupadora",
    "tunel": "Túnel",
    "revision": "Revisión",
    "c1": "C1 y retorno",
    "delta": "Delta",
    "puestos": "Puestos de armado",
    "torre": "Torre de bandejas",
    "c2": "C2 y elevadores",
    "scara": "SCARA",
    "apilador": "Apilador",
    "formadora": "Formadora",
    "c3": "C3",
    "cerradora": "Cerradora",
    "c4": "C4",
    "paletizador": "Paletizador",
    "palets": "Cambio de palet",
}


def _s(estacion: str, *filas: tuple[str, str, str]) -> list[Senal]:
    return [Senal(n, c, estacion, d) for n, c, d in filas]


SENALES: tuple[Senal, ...] = tuple([
    *_s("general",
        ("emergencia", "DI", "Pulsador de emergencia apretado"),
        ("rearme", "DI", "Pulsador de rearme"),
        ("marcha", "DI", "Pulsador de marcha")),
    *_s("entrada",
        ("sa", "DI", "Haz antes de la compuerta: hay una caja contra la paleta o por llegar"),
        ("compuerta_abrir", "DO", "Compuerta arriba"),
        ("s0", "DI", "Haz después de la compuerta: pasa una caja liberada"),
        ("camara1", "DI", "Haz de la cámara 1: en el flanco informa formato y pose"),
        ("camara1_dano", "DI", "La cámara 1 ve un daño en la caja que tiene debajo"),
        ("s1", "DI", "Haz a la entrada de la balanza"),
        ("celda_carga", "AI", "Celda de carga de la balanza"),
        ("encoder_balanza", "CNT", "Encoder de la balanza y la salida"),
        ("s2", "DI", "Haz antes del empujador: confirma una caja rechazada"),
        ("empujador", "DO", "Empujador de rechazo afuera")),
    *_s("volteador",
        ("volteador_entrada", "DI", "Haz al comienzo de la cinta del volteador: hay una caja entrando"),
        ("volteador_tope", "DI", "Haz antes de los dedos: hay una caja contra ellos"),
        ("volteador_cinta", "DO", "Motor de la cinta del volteador"),
        ("volteador_girar", "DO", "La L gira hacia adelante; sin la orden, vuelve"),
        ("volteador_de_canto", "DI", "Haz alto después de los dedos: la caja quedó parada")),
    *_s("agrupadora",
        ("grupo_fila", "DI", "Fotocélula sobre el último lugar de la fila: cuenta las cajas que llegan"),
        ("grupo_tope", "DI", "Fotocélula sobre el tope del carril: la primera de la fila está en su lugar"),
        ("carril_cinta", "DO", "Motor del carril"),
        ("grupo_empujar", "DO", "Empujador que pasa la fila a la cinta del grupo"),
        ("grupo_cinta", "DO", "Motor de la cinta del grupo"),
        ("grupo_tope_subir", "DO", "Tope del grupo arriba: puede salir hacia el túnel"),
        ("permiso_grupo", "M", "La agrupadora tiene lugar para otra caja: la compuerta puede liberar")),
    *_s("tunel",
        ("tunel_llega", "DI", "Haz del túnel: el frente del grupo llegó a su lugar"),
        ("tunel_cinta", "DO", "Motor de la cinta del túnel"),
        ("tunel_calor", "DO", "Sellado en curso"),
        ("tunel_listo", "M", "El túnel está vacío: la agrupadora puede entregar")),
    *_s("revision",
        ("camara_packs", "DI", "Haz de la cámara de packs: en el flanco informa formato, cajas, film y pose"),
        ("pack_en_empujador", "DI", "Haz frente al empujador de packs: confirma que llegó el pack y que la cinta quedó libre"),
        ("pack_adelante", "DI", "Haz sobre la primera fila del pack centrado: confirma que tampoco quedó una caja ahí"),
        ("revision_cinta", "DO", "Motor de la cinta de revisión"),
        ("pack_empujar", "DO", "Empujador que saca un pack defectuoso"),
        ("revision_lista", "M", "La revisión está libre: el túnel puede entregar")),
    *_s("c1",
        ("s3", "DI", "Haz justo antes de C1: una caja, o un pack, entra a C1"),
        ("camara2", "DI", "Haz de la cámara 2: en el flanco vuelve a medir la pose"),
        *((f"zona_{k + 1:02d}", "DI", f"Haz al final de la zona {k + 1} de C1") for k in range(ZONAS_C1)),
        *((f"motor_{k + 1:02d}", "DO", f"Motor de la zona {k + 1} de C1") for k in range(ZONAS_C1)),
        ("encoders_c1", "CNT", "Encoder de cada zona de C1"),
        ("motor_retorno", "DO", "Motor de la cinta de retorno"),
        ("desvio", "DO", "Empujador que pasa una caja de C1 al retorno"),
        ("reingreso", "DO", "Empujador que devuelve una caja del retorno a C1"),
        ("permiso_c1", "M", "C1 tiene lugar para otra caja: la compuerta puede liberar")),
    *_s("delta",
        ("camara3", "DI", "Cámara 3: imagen de las cajas quietas en la zona del delta, 20 por segundo"),
        ("delta_vacio", "DO", "Vacío de la ventosa del delta"),
        ("delta_tomada", "DI", "Vacuostato del delta: hay una caja pegada"),
        ("kit_completo", "M", "La bandeja tiene sus tres cajas y el delta está arriba")),
    *_s("puestos", *(fila for k in range(1, PUESTOS + 1) for fila in (
        (f"puesto_{k}_bandeja", "DI", f"Hay una bandeja en los rieles del puesto {k}"),
        (f"puesto_{k}_en_c2", "DI", f"Hay una bandeja en C2 frente al puesto {k}"),
        (f"puesto_{k}_llega", "DI", f"Llegó una bandeja sobre la horquilla baja del puesto {k}"),
        (f"puesto_{k}_completa", "M", f"El kit del puesto {k} está completo y espera pasar a C2"),
        (f"puesto_{k}_empujar", "DO", f"Empujador del puesto {k} hacia C2"),
        (f"puesto_{k}_abrir", "DO", f"Rieles del puesto {k} abiertos")))),
    *_s("torre",
        ("torre_bandeja", "DI", "Hay una bandeja en los rieles de la torre"),
        ("torre_solto", "DI", "Hay una bandeja sobre la cinta de la torre"),
        ("torre_pila", "DI", "Llegó algo a su lugar debajo de la torre"),
        ("torre_abrir", "DO", "Rieles de la torre abiertos"),
        ("torre_lista", "M", "La bandeja que soltó la torre espera al reparto"),
        ("torre_pocas", "M", "Alerta: quedan pocas bandejas en la torre"),
        ("reparto_cinta", "DO", "Motor de la cinta que lleva las bandejas a los puestos"),
        ("torre_cinta", "DO", "Motor de la cinta de abajo de la torre"),
        ("reposicion_cinta", "DO", "Motor de la cinta que trae la pila de vacías")),
    *_s("c2",
        ("c2_quieta", "DI", "Fin de carrera del indexado de C2"),
        ("c2_indexar", "DO", "C2 avanza un puesto"),
        ("tope_baja", "DI", "Bandeja contra el tope del elevador que baja"),
        ("tope_sube", "DI", "Bandeja contra el tope del elevador que sube"),
        ("elevadores_arriba", "DO", "Elevadores arriba"),
        ("elevadores_listos", "M", "Los dos elevadores están arriba y con su bandeja en posición")),
    *_s("scara",
        ("kit_en_descarga", "M", "Hay un kit en la última bandeja y C2 está quieta"),
        ("scara_vacio", "DO", "Vacío de las ventosas del SCARA"),
        ("scara_tomada", "DI", "Vacuostatos del SCARA: todas las ventosas tienen su caja"),
        ("scara_sobre_c2", "M", "El SCARA está abajo, sobre la última bandeja"),
        ("scara_bajar", "DO", "Cilindros de las ventosas afuera"),
        *((f"scara_apoyo_{k + 1}", "DI", f"La ventosa {k + 1} dejó de bajar: su caja apoyó") for k in range(VENTOSAS_SCARA))),
    *_s("apilador",
        ("apilador_llega", "DI", "Hay una bandeja en el último lugar de C2"),
        ("apilador_bandeja", "DI", "Hay una bandeja en los rieles del apilador"),
        ("apilador_empujar", "DO", "Empujador del apilador: saca la vacía de C2"),
        ("apilador_abrir", "DO", "Rieles del apilador abiertos"),
        ("apilador_completa", "M", "La pila de vacías está completa")),
    *_s("formadora",
        ("plancha_vacio", "DO", "Vacío del carro de la formadora"),
        ("plancha_tomada", "DI", "Vacuostato del carro: tiene una plancha"),
        ("carro_al_tunel", "DO", "Carro de la formadora hacia el túnel"),
        ("caja_armada", "M", "Hay una caja de envío armada en el primer puesto de C3")),
    *_s("c3",
        ("c3_quieta", "DI", "Fin de carrera del indexado de C3"),
        ("caja_llena", "M", "La caja del puesto de carga tiene todos sus kits"),
        ("c3_indexar", "DO", "C3 avanza un puesto")),
    *_s("cerradora",
        ("cerradora_marcha", "DO", "Ciclo de cierre en curso")),
    *_s("c4",
        ("c4_libre", "M", "La primera zona de C4, la de la cerradora, está vacía: C3 puede avanzar"),
        *((f"c4_zona_{k + 1}", "DI", f"Haz al final de la zona {k + 1} de C4") for k in range(ZONAS_C4)),
        *((f"c4_motor_{k + 1}", "DO", f"Motor de la zona {k + 1} de C4") for k in range(ZONAS_C4))),
    *_s("paletizador",
        ("caja_en_descarga", "M", "Hay una caja cerrada al final de C4, quieta"),
        ("paletizador_vacio", "DO", "Vacío de la herramienta del paletizador"),
        ("paletizador_tomada", "DI", "Vacuostato del paletizador: tiene una caja"),
        ("palet_completo", "M", "El palet tiene todas sus cajas")),
    *_s("palets",
        ("palets_avanzar", "DO", "El transportador lleva el palet lleno a la salida y trae uno vacío"),
        ("salida_libre", "DI", "No hay un palet lleno en la salida"),
        ("quedan_palets", "DI", "Hay palets vacíos en la pila")),
])
POR_NOMBRE = {s.nombre: s for s in SENALES}
if len(POR_NOMBRE) != len(SENALES):
    raise ValueError("hay señales repetidas en la tabla de E/S")


class Registro:
    """Lee las señales en cada scan y guarda sus flancos. `lectores`: grupos de (señales, función
    sin argumentos que da sus valores en ese orden); se leen juntas porque son muchas y se leen
    en cada paso. Cada universo conecta solo las de sus estaciones."""

    def __init__(self, lectores: list[tuple[list[str], object]]):
        self._nombres = [n for nombres, _ in lectores for n in nombres]
        for n in self._nombres:
            if n not in POR_NOMBRE or POR_NOMBRE[n].clase not in GRABADAS:
                raise ValueError(f"la señal {n!r} no está en la tabla de E/S o no se graba")
        if len(set(self._nombres)) != len(self._nombres):
            raise ValueError("hay señales conectadas dos veces")
        for nombres, f in lectores:
            if len(f()) != len(nombres):
                raise ValueError(f"el lector de {nombres} no da un valor por señal")
        self._leer = [f for _, f in lectores]
        self._previo = [False] * len(self._nombres)
        conectadas = set(self._nombres)
        self.flancos: dict[str, list[float]] = {s.nombre: [] for s in SENALES if s.nombre in conectadas}    # alternados, desde una subida

    def scan(self, t: float) -> None:
        ahora: list[bool] = []
        for f in self._leer:
            ahora += f()
        if ahora != self._previo:
            for n, a, b in zip(self._nombres, ahora, self._previo):
                if a != b:
                    self.flancos[n].append(t)
            self._previo = ahora


def tabla_md() -> str:
    """`docs/tabla-es.md`."""
    clases = {"DI": "entrada digital", "DO": "salida digital", "AI": "entrada analógica", "CNT": "encoder",
              "M": "marca interna"}
    out = ["# Tabla de E/S", "",
           "Generada desde `sim/linea/plc/senales.py` con `scripts/tabla_es.py`. No editar a mano.", "",
           "Clases: " + ", ".join(f"**{c}** {d}" for c, d in clases.items()) + ". "
           "El guion graba los flancos de las digitales y las marcas, salvo `camara3`: es una imagen cada 50 ms."]
    for est, titulo in {"general": "General", **ESTACIONES}.items():
        out += ["", f"## {titulo}", "", "| Señal | Clase | Descripción |", "| --- | --- | --- |"]
        out += [f"| `{s.nombre}` | {s.clase} | {s.descripcion} |" for s in SENALES if s.estacion == est]
    return "\n".join(out) + "\n"
