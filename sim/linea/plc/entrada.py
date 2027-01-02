"""Lógica mínima de la entrada: balanza, seguimiento por encoder y disparo del empujador.

Es lo que en F3 va a ser una máquina de estados del PLC con su tabla de E/S. Por ahora es
una función de scan que se llama una vez por paso con las entradas del campo y devuelve
la salida (disparar el empujador). No ve el simulador: solo flancos de sensores, la lectura
de la celda de carga, el formato que informa la cámara 1 y la posición del encoder.

Recorrido de una caja:
  1. la cámara 1 informa el formato y si ve la caja dañada (cola FIFO);
  2. S1 sube: la caja entra a la balanza y toma el primer formato de la cola;
  3. S1 baja: la caja está entera sobre la balanza; tras un asentamiento corto se promedia
     la celda durante la ventana;
  4. al cerrar la ventana se decide: aceptada si el peso queda en nominal ± k·σ del formato y la cámara no vio un daño;
  5. una rechazada queda en el registro de seguimiento con la posición del encoder;
     S2 la confirma (flanco de subida donde se la espera) y, cuando el encoder dice que su
     centro llega al empujador, se dispara.
"""

from __future__ import annotations

from dataclasses import dataclass, field

TOL_CONFIRMACION = 0.015     # m: S2 tiene que subir a ± esto de donde se espera el frente


@dataclass(frozen=True)
class Geometria:
    """Distancias a lo largo de la línea, medidas desde el haz de S1 (m)."""

    s2: float
    empujador: float
    asentamiento: float                  # s que se descartan desde que baja S1
    ventana: float                       # s de pesaje después del asentamiento
    adelanto: float                      # m antes del centro del empujador en que se dispara


@dataclass(frozen=True)
class FormatoNominal:
    largo: float                         # m, a lo largo de la cinta
    peso: float                          # kg nominal
    sigma: float                         # kg


@dataclass
class Seguida:
    formato: str
    s_trasero: float                     # encoder cuando el borde trasero liberó S1
    confirmada: bool = False


@dataclass
class Entrada:
    geometria: Geometria
    formatos: dict[str, FormatoNominal]
    tolerancia_sigma: float
    eventos: list[dict] = field(default_factory=list)
    contadores: dict[str, int] = field(default_factory=lambda: {
        "camara": 0, "pesadas": 0, "aceptadas": 0, "rechazadas": 0, "disparos": 0, "sin_confirmar": 0,
        # anomalías: con los parámetros validados al empezar la corrida tienen que quedar en 0
        "sin_formato": 0, "ventana_invadida": 0,
        # rechazadas porque se estaban pesando durante una parada de emergencia
        "pesaje_interrumpido": 0})
    dano_camara: str = ""                # señal: lo que vio la cámara 1 en la última caja; vacío si está sana
    en_parada: bool = False              # señal: la línea frena, está parada o arranca
    _cola_formatos: list[tuple[str, str]] = field(default_factory=list)      # formato y daño
    _s1: bool = False
    _s2: bool = False
    _sobre: tuple[str, str] | None = None                # formato y daño de la caja que está entrando a la balanza
    _interrumpida: bool = False          # esa caja entró a la balanza durante una parada
    _pesando: dict | None = None
    _seguidas: list[Seguida] = field(default_factory=list)

    def scan(self, t: float, s1: bool, s2: bool, camara: str | None, celda_kg: float, encoder: float, dano: str = "") -> bool:
        """Un scan. `camara` es el formato en el flanco de subida de la cámara 1, si hubo, y `dano`, lo que le vio a esa caja.
        Devuelve True si hay que disparar el empujador en este scan."""
        g = self.geometria
        if camara is not None:
            self._cola_formatos.append((camara, dano))
            self.dano_camara = dano
            self.contadores["camara"] += 1
            self.eventos.append({"t": t, "tipo": "camara", "formato": camara} | ({"dano": dano} if dano else {}))

        # S1
        if s1 and not self._s1:
            self.eventos.append({"t": t, "tipo": "s1", "valor": 1})
            if self._cola_formatos:
                self._sobre = self._cola_formatos.pop(0)
            else:
                # la cámara no informó esta caja: no se puede pesar contra un nominal
                self._sobre = None
                self.contadores["sin_formato"] += 1
                self.eventos.append({"t": t, "tipo": "sin_formato"})
            if self._pesando is not None:
                # entró otra caja antes de cerrar la ventana: la lectura mezcla dos cajas
                self._pesando["invadida"] = True
        if not s1 and self._s1:
            self.eventos.append({"t": t, "tipo": "s1", "valor": 0})
            if self._pesando is not None:
                self._decidir(t)            # no se pisa un pesaje abierto: se cierra antes
            if self._sobre is not None:
                self._pesando = {"formato": self._sobre[0], "dano": self._sobre[1], "desde": t, "suma": 0.0, "n": 0, "s_trasero": encoder,
                                 "invadida": False, "interrumpida": self._interrumpida}
            self._sobre, self._interrumpida = None, False
        self._s1 = s1
        if self.en_parada:
            if self._sobre is not None:
                self._interrumpida = True
            if self._pesando is not None:
                self._pesando["interrumpida"] = True

        # ventana de pesaje
        p = self._pesando
        if p is not None:
            tau = t - p["desde"]
            if tau < g.asentamiento - 1e-9:
                pass
            elif tau < g.asentamiento + g.ventana - 1e-9:
                p["suma"] += celda_kg
                p["n"] += 1
            else:
                self._decidir(t)

        # S2 confirma la primera seguida sin confirmar si su frente llega donde se la espera
        disparar = False
        if s2 and not self._s2:
            self.eventos.append({"t": t, "tipo": "s2", "valor": 1})
            for sg in self._seguidas:
                if sg.confirmada:
                    continue
                frente = encoder - sg.s_trasero + self.formatos[sg.formato].largo
                if abs(frente - g.s2) <= TOL_CONFIRMACION:
                    sg.confirmada = True
                break
        if not s2 and self._s2:
            self.eventos.append({"t": t, "tipo": "s2", "valor": 0})
        self._s2 = s2

        # disparo: el centro de la primera seguida llega al empujador
        if self._seguidas:
            sg = self._seguidas[0]
            centro = encoder - sg.s_trasero + self.formatos[sg.formato].largo / 2
            if centro >= g.empujador - g.adelanto:
                self._seguidas.pop(0)
                if sg.confirmada:
                    disparar = True
                    self.contadores["disparos"] += 1
                    self.eventos.append({"t": t, "tipo": "empujador"})
                else:
                    self.contadores["sin_confirmar"] += 1
                    self.eventos.append({"t": t, "tipo": "sin_confirmar"})
        return disparar

    def _decidir(self, t: float) -> None:
        """Cierra el pesaje abierto. Una ventana invadida, incompleta o interrumpida va a rechazo."""
        p = self._pesando
        f = self.formatos[p["formato"]]
        peso = p["suma"] / max(p["n"], 1)
        completa = p["n"] > 0 and not p["invadida"]
        ok = completa and not p["interrumpida"] and not p["dano"] and abs(peso - f.peso) <= self.tolerancia_sigma * f.sigma
        self.contadores["pesadas"] += 1
        self.contadores["aceptadas" if ok else "rechazadas"] += 1
        ev = {"t": t, "tipo": "pesaje", "formato": p["formato"], "peso_kg": peso, "aceptada": ok}
        if not completa:
            self.contadores["ventana_invadida"] += 1
            ev["invadida"] = True
        if p["interrumpida"]:
            self.contadores["pesaje_interrumpido"] += 1
            ev["interrumpida"] = True
        if p["dano"]:
            ev["dano"] = p["dano"]
        self.eventos.append(ev)
        if not ok:
            self._seguidas.append(Seguida(p["formato"], p["s_trasero"]))
        self._pesando = None
