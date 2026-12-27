"""Estados de las estaciones: lo que muestra el semáforo de cada una.

Cada estación está, en cada scan, en uno de cinco estados, con un motivo corto:
  trabajando   algo suyo se está moviendo o procesando
  espera       le falta algo de aguas arriba
  bloqueada    terminó y no puede seguir por lo que hay aguas abajo
  falla        algo no salió como debía
  parada       la emergencia está activa

`Estacion` es común a todas. Lo que cambia es la función que mira la lógica de cada una y dice
en qué está (`entrada`, `c1`, `delta`...): no decide nada, así que no puede cambiar cómo se
mueve la línea. Las cintas de marcha continua giran siempre; para la entrada y C1 lo que cuenta
es si avanzan cajas: la entrada está bloqueada cuando la compuerta retiene y no queda ninguna
caja camino a C1; las que se siguen arrimando a la cola, detrás de la compuerta, no cuentan.

El tablero se refresca cada `REFRESCO`: es lo que ve la HMI, no lo que mueve la línea.
"""

from __future__ import annotations

import math

from .senales import ESTACIONES

TRABAJANDO, ESPERA, BLOQUEADA, FALLA, PARADA = "trabajando", "espera", "bloqueada", "falla", "parada"
ESTADOS = (TRABAJANDO, ESPERA, BLOQUEADA, FALLA, PARADA)
REFRESCO = 0.005         # s
T_FALLA = 3.0            # s que se muestra una falla que no detiene a la estación
T_SIN_CAJAS = 3.0        # s sin que ningún haz de la entrada vea una caja
T_RETENIDA = 0.5         # s con las cajas paradas para darla por bloqueada: menos es el paso normal


class Estacion:
    def __init__(self, nombre: str, mirar, titulo: str | None = None):
        """`mirar(t)` -> (estado, motivo), en tiempo de máquina."""
        self.nombre, self.titulo, self._mirar = nombre, titulo or ESTACIONES[nombre], mirar
        self.actual: tuple[str, str] = ("", "")
        self.cambios: list[tuple[float, str, str]] = []      # s de tiempo real, estado, motivo

    def scan(self, t: float, tm: float, parada: bool) -> None:
        ahora = (PARADA, "emergencia") if parada else self._mirar(tm)
        if ahora != self.actual:
            self.actual = ahora
            self.cambios.append((t, *ahora))


class Vigia:
    """Mira contadores de anomalías: si uno sube, hay falla durante `T_FALLA`."""

    def __init__(self, *cuentas: tuple[str, object]):
        self.cuentas = cuentas                               # (motivo, función que da la cuenta)
        self.previas = [f() for _, f in cuentas]
        self.hasta, self.motivo = -math.inf, ""

    def __call__(self, t: float) -> str | None:
        ahora = [f() for _, f in self.cuentas]
        if ahora != self.previas:
            for (texto, _), a, b in zip(self.cuentas, ahora, self.previas):
                if a > b:
                    self.hasta, self.motivo = t + T_FALLA, texto
            self.previas = ahora
        return self.motivo if t < self.hasta else None


class _Sostenida:
    """Una condición que recién vale después de sostenerse `T_RETENIDA`."""

    def __init__(self):
        self.desde: float | None = None

    def __call__(self, t: float, cumple: bool) -> bool:
        if not cumple:
            self.desde = None
            return False
        if self.desde is None:
            self.desde = t
        return t - self.desde >= T_RETENIDA


def lista(formatos) -> str:
    """"F1", "F1 y F3", "F1, F2 y F3"."""
    f = list(formatos)
    return f[0] if len(f) == 1 else f"{', '.join(f[:-1])} y {f[-1]}"


# --- cómo se mira cada estación ----------------------------------------------------------------

def entrada(plc, haces: list, sa, empujando, puerta=None, acum=None, perdidos=lambda: 0, volteador=None,
            sin_lugar=lambda: "C1 no tiene lugar"):
    """`plc`: `Entrada`; `haces`: los de la entrada; `sa`: el de la compuerta; `empujando(t)`:
    si el empujador está en su ciclo; `perdidos()`: disparos con el empujador todavía afuera;
    `volteador`: su PLC, si lo hay; `acum`: la estación que recibe las cajas y da el permiso (C1, o la
    agrupadora en modo pack) y `sin_lugar()`, por qué no lo da."""
    c = plc.contadores
    falla = Vigia(("una rechazada no se confirmó y siguió", lambda: c["sin_confirmar"]),
                  ("la cámara 1 no informó el formato", lambda: c["sin_formato"]),
                  ("dos cajas sobre la balanza", lambda: c["ventana_invadida"]),
                  ("el empujador no había vuelto", perdidos),
                  ("la compuerta dejó pasar dos cajas", lambda: puerta.dobles if puerta is not None else 0))
    retenida = _Sostenida()
    visto = -math.inf

    def mirar(t: float) -> tuple[str, str]:
        nonlocal visto
        if (m := falla(t)) is not None:
            return FALLA, m
        if any(h.estado for h in haces):
            visto = t
        trabado = volteador is not None and not volteador.lista
        frena = (puerta is not None and acum is not None and not puerta.abierta and sa.estado and (trabado or not acum.permiso()))
        frena = retenida(t, frena)
        if empujando(t):
            return TRABAJANDO, "rechaza una caja"
        if acum is not None and acum.en_camino > 0 and not trabado:
            return TRABAJANDO, "pesa cajas"
        if frena:
            return BLOQUEADA, ("el volteador está detenido" if trabado else
                               "vuelve una caja del retorno" if acum.reingreso_pendiente else sin_lugar())
        if t - visto < T_SIN_CAJAS:
            return TRABAJANDO, "pesa cajas"
        return ESPERA, "sin cajas"
    return mirar


def c1(acum, rastreo, ret=None):
    c = acum.contadores
    falla = Vigia(("un haz contó una caja de más", lambda: c["cuenta_negativa"] + c["entrada_con_zona_ocupada"]),
                  ("una caja se pasó del final", lambda: c["salida_por_el_final"]),
                  ("se corrigió la cuenta de cajas en camino", lambda: c["en_camino_corregido"]),
                  ("la cámara 2 no reconoció una caja", lambda: rastreo.sin_pista + rastreo.otro_formato))
    quietas = _Sostenida()

    def mirar(t: float) -> tuple[str, str]:
        if (m := falla(t)) is not None:
            return FALLA, m
        e = acum.e
        hay = any(e.cuenta)
        paradas = quietas(t, hay and not any(n and v for n, v in zip(e.cuenta, e.marcha)))
        if ret is not None:
            if ret.zonas_frenadas:
                return TRABAJANDO, "vuelve una caja del retorno"
            if t < ret.t_desvio + ret.ciclo_desvio:
                return TRABAJANDO, "manda una caja al retorno"
            if ret.marcha or ret.vel > 0:
                return TRABAJANDO, "acomoda el retorno"
        if not hay:
            return ESPERA, "sin cajas"
        return (BLOQUEADA, "espera que el delta tome") if paradas else (TRABAJANDO, "acerca cajas al delta")
    return mirar


def delta(plan):
    falla = Vigia(("la ventosa no tomó la caja", lambda: plan.contadores["tomas_fallidas"]))

    def mirar(t: float) -> tuple[str, str]:
        if (m := falla(t)) is not None:
            return FALLA, m
        if (tarea := plan.tarea_en(t)) is not None:
            return TRABAJANDO, tarea
        if plan.aviso:
            return BLOQUEADA, "el kit está listo y C2 no puede avanzar"
        if plan.con_plan(t):
            return ESPERA, "llega otra bandeja"
        faltan = [f for f in plan.formatos_kit if f not in plan.en_kit]
        return ESPERA, f"{'falta' if len(faltan) == 1 else 'faltan'} {lista(faltan)}"
    return mirar


def delta_puestos(plan):
    """El delta que llena varios puestos."""
    falla = Vigia(("la ventosa no tomó la caja", lambda: plan.contadores["tomas_fallidas"]))

    def mirar(t: float) -> tuple[str, str]:
        if (m := falla(t)) is not None:
            return FALLA, m
        if (tarea := plan.tarea_en(t)) is not None:
            return TRABAJANDO, tarea
        faltan = plan.esperados()
        if not faltan:
            return BLOQUEADA, "ningún puesto tiene una bandeja vacía"
        if len(faltan) == len(plan.celda.altos):
            return ESPERA, "faltan cajas"
        return ESPERA, f"falta {' o '.join(faltan)}"
    return mirar


def de_bandejas(ci, perfil_c2, scara) -> dict[str, object]:
    """Los puestos de armado, C2, la torre con sus cintas y el apilador."""
    pu, torre, ap, rep, repo = ci.recibidores, ci.torre, ci.apilador, ci.reparto, ci.reposicion

    def puestos(t: float) -> tuple[str, str]:
        if (m := next((p.motivo_falla for p in pu if p.motivo_falla), "")):
            return FALLA, m
        if any(p.estado in ("pasando", "volviendo") for p in pu):
            return TRABAJANDO, "pasa un kit a C2"
        if any(p.estado == "cambiando" for p in pu):
            return TRABAJANDO, "pone una bandeja vacía"
        if any(p.horquilla.en(p.t)[1] for p in pu):
            return TRABAJANDO, "busca una bandeja vacía"
        if any(p.estado == "llenando" for p in pu):
            return ESPERA, "los kits no están completos"
        if any(p.estado == "espera_bandeja" for p in pu):
            return ESPERA, "faltan bandejas vacías"
        return BLOQUEADA, "C2 no tiene lugar"

    def c2(t: float) -> tuple[str, str]:
        if perfil_c2.en_movimiento(t):
            return TRABAJANDO, "avanza un puesto"
        if ci.ocupan:
            return TRABAJANDO, "recibe o entrega una bandeja"
        if ci.puestos[-2] == "kit":
            return BLOQUEADA, "queda un kit sin tomar al final"
        if ci.puestos[-1]:
            return BLOQUEADA, "el apilador no sacó la bandeja vacía"
        return ESPERA, "faltan kits"

    def de_torre(t: float) -> tuple[str, str]:
        if (m := torre.motivo_falla or rep.motivo_falla or repo.motivo_falla):
            return FALLA, m
        if rep.estado == "llevando":
            return TRABAJANDO, "lleva una bandeja a un puesto"
        if torre.estado == "recibiendo":
            return TRABAJANDO, "entra una pila de vacías"
        if torre.estado == "soltando":
            return TRABAJANDO, "suelta una bandeja"
        if repo.estado in ("llevando", "entrando"):
            return TRABAJANDO, "trae una pila de vacías"
        if torre.estado == "sin_bandejas":
            return ESPERA, "no quedan bandejas vacías"
        return (ESPERA, "quedan pocas bandejas") if torre.alerta else (ESPERA, "los puestos tienen sus bandejas")

    def apilador(t: float) -> tuple[str, str]:
        if ap.motivo_falla:
            return FALLA, ap.motivo_falla
        if ap.estado == "apilando":
            return TRABAJANDO, "apila una bandeja vacía"
        if ap.estado == "entregando":
            return TRABAJANDO, "manda la pila a la torre"
        return (BLOQUEADA, "la pila está completa") if ap.n >= ap.tope else (ESPERA, "falta una bandeja vacía")
    return {"puestos": puestos, "c2": c2, "torre": de_torre, "apilador": apilador}


def por_reloj(perfil):
    """Las indexadas de F1: avanzan cada un período fijo."""
    def mirar(t: float) -> tuple[str, str]:
        return (TRABAJANDO, "avanza") if perfil.en_movimiento(t) else (ESPERA, "avanza por reloj")
    return mirar


class IndexadoC2:
    """PLC de C2: con el aviso de kit completo, avanza cuando se cumplen todas sus condiciones."""

    def __init__(self, perfil, condiciones: list[tuple[str, object]] = ()):
        """`condiciones`: (qué falta, función que dice si se cumple)."""
        self.perfil = perfil
        self.condiciones = [("C2 todavía se mueve", lambda t: perfil.lista(t)),
                            *((texto, lambda t, f=f: f()) for texto, f in condiciones)]
        self.kit = False                                     # señal: aviso de kit completo; si nada la frena, dura un scan
        self.falta = ""                                      # la primera condición que no se cumple

    def scan(self, t: float, kit: bool) -> bool:
        """Devuelve si C2 arranca en este scan."""
        self.kit, self.falta = kit, ""
        if not kit:
            return False
        for texto, ok in self.condiciones:
            if not ok(t):
                self.falta = texto
                return False
        return self.perfil.arrancar(t)


_ELEVADORES = {"cambiando_en_c2": "avanza un puesto", "bajando": "baja una bandeja vacía",
               "cambiando_en_la_vuelta": "la cinta de vuelta avanza", "subiendo": "sube una bandeja vacía"}


def c2(plc: IndexadoC2, elevadores=None):
    def mirar(t: float) -> tuple[str, str]:
        if elevadores is not None and elevadores.motivo_falla:
            return FALLA, elevadores.motivo_falla
        if plc.perfil.en_movimiento(t):
            return TRABAJANDO, "avanza un puesto"
        if elevadores is not None and elevadores.estado in _ELEVADORES:
            return TRABAJANDO, _ELEVADORES[elevadores.estado]
        if plc.kit and plc.falta:
            return BLOQUEADA, plc.falta
        return ESPERA, "el kit no está completo"
    return mirar


def secuencia(sec, pasos: dict[str, tuple[str, str]]):
    """Una estación escrita como corrutina (`Secuencia`): cada paso tiene su estado y su motivo."""
    def mirar(t: float) -> tuple[str, str]:
        return (FALLA, sec.motivo_falla) if sec.motivo_falla else pasos[sec.estado]
    return mirar


PASOS_VOLTEADOR = {
    "espera": (ESPERA, "falta una caja"),
    "girando": (TRABAJANDO, "pone una caja de canto"),
    "entregando": (TRABAJANDO, "entrega la caja a C1"),
    "volviendo": (TRABAJANDO, "vuelve a buscar otra caja"),
}
PASOS_AGRUPADORA = {
    "espera": (ESPERA, "faltan cajas para la fila"),
    "juntando": (TRABAJANDO, "pasa una fila al grupo"),
    "arrimando": (TRABAJANDO, "arrima el grupo contra el tope"),
    "espera_tunel": (BLOQUEADA, "el túnel está ocupado"),
    "entregando": (TRABAJANDO, "entrega el grupo al túnel"),
}


def agrupadora(ag):
    """Como `secuencia`, pero mientras espera el carril puede estar trayendo cajas."""
    mirar = secuencia(ag, PASOS_AGRUPADORA)
    return lambda t: (TRABAJANDO, "acerca cajas a la fila") if ag.estado in ("espera", "espera_tunel") and ag.acercando else mirar(t)


PASOS_TUNEL = {
    "espera": (ESPERA, "falta un grupo"),
    "recibiendo": (TRABAJANDO, "entra un grupo"),
    "sellando": (TRABAJANDO, "envuelve el pack"),
    "espera_c1": (BLOQUEADA, "adelante no hay lugar"),
    "entregando": (TRABAJANDO, "sale el pack"),
}
PASOS_REVISION = {
    "espera": (ESPERA, "falta un pack"),
    "revisando": (TRABAJANDO, "la cámara mira un pack"),
    "pasando": (TRABAJANDO, "el pack está bien y sigue"),
}


def revision(rev):
    """Como `secuencia`, pero al rechazar dice qué tenía el pack, y no espera mientras el anterior sigue en la cinta."""
    mirar = secuencia(rev, PASOS_REVISION)

    def estado(t: float) -> tuple[str, str]:
        if rev.estado == "rechazando":
            return TRABAJANDO, f"saca un pack {rev.decisiones[-1][1]}"
        if rev.estado == "espera" and rev.saliendo:
            return TRABAJANDO, "lleva el pack a C1"
        return mirar(t)
    return estado


PASOS_SCARA = {
    "espera": (ESPERA, "falta un kit"),
    "tomando": (TRABAJANDO, "toma el kit"),
    "espera_caja": (BLOQUEADA, "falta una caja de envío vacía"),
    "encajonando": (TRABAJANDO, "lleva el kit a la caja"),
    "apoyando": (TRABAJANDO, "apoya las cajas en la caja de envío"),
    "volviendo": (TRABAJANDO, "vuelve a buscar otro kit"),
}
PASOS_FORMADORA = {
    "espera": (BLOQUEADA, "la caja armada espera que C3 avance"),
    "sin_planchas": (ESPERA, "no quedan planchas"),
    "tomando": (TRABAJANDO, "toma una plancha"),
    "llevando": (TRABAJANDO, "lleva la plancha al túnel"),
    "formando": (TRABAJANDO, "arma la caja"),
}
PASOS_PALETIZADOR = {
    "espera": (ESPERA, "falta una caja cerrada"),
    "tomando": (TRABAJANDO, "toma una caja"),
    "paletizando": (TRABAJANDO, "la apila en el palet"),
    "volviendo": (TRABAJANDO, "vuelve a buscar otra caja"),
    "sin_palets": (ESPERA, "no quedan palets vacíos"),
    "salida_ocupada": (BLOQUEADA, "la salida de palets está ocupada"),
    "cambio_palet": (ESPERA, "cambia el palet"),
}


def c3(final, perfil, scara, cierre):
    def mirar(t: float) -> tuple[str, str]:
        if perfil.en_movimiento(t):
            return TRABAJANDO, "avanza un puesto"
        if not scara.llena and final.c3[final.puesto_carga]:
            return ESPERA, "la caja no está llena"
        if not cierre.libre:
            return BLOQUEADA, "la cerradora está ocupada"
        return ESPERA, "falta una caja armada"
    return mirar


PASOS_CERRADORA = {
    "libre": (ESPERA, "falta una caja llena"),
    "recibiendo": (TRABAJANDO, "entra una caja"),
    "cerrando": (TRABAJANDO, "cierra una caja"),
    "espera_lugar": (BLOQUEADA, "C4 no tiene lugar"),
    "entregando": (TRABAJANDO, "sale la caja cerrada"),
}


def c4(cinta):
    """Las zonas que siguen a la cerradora."""
    zonas = cinta.zonas[1:]

    def mirar(t: float) -> tuple[str, str]:
        for z in zonas:
            if z.motivo_falla:
                return FALLA, z.motivo_falla
        if any(z.vel > 0.0 for z in zonas):
            return TRABAJANDO, "lleva una caja al paletizador"
        if any(z.carga for z in zonas):
            return BLOQUEADA, "espera al paletizador"
        return ESPERA, "falta una caja cerrada"
    return mirar


def palets(transportador, paletizado):
    def mirar(t: float) -> tuple[str, str]:
        if transportador.en_marcha:
            return TRABAJANDO, "saca el palet lleno y trae uno vacío"
        if paletizado.estado == "salida_ocupada":
            return BLOQUEADA, "la salida está ocupada"
        if paletizado.estado == "sin_palets":
            return ESPERA, "no quedan palets vacíos"
        return ESPERA, "el palet no está completo"
    return mirar
