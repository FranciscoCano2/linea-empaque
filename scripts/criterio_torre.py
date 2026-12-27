"""Criterio de la línea con la torre de bandejas y los puestos de armado (F7), sobre la simulación.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/criterio_torre.py universos/linea-torre.json [--duracion 60] [--semilla 1] [--paradas 40 95.5] [--valores entrada_m_s=0.24]

Una sola corrida, mirada en cada paso, mide lo que piden F3 (estados y paradas), F4 (SCARA) y F5 (palet), y lo propio
de los puestos. `--semilla N` suma N a las semillas de las cajas y `--paradas` agrega una parada de emergencia en cada
instante, con el reinicio 4 s después. `--valores` mide un candidato de la búsqueda de parámetros. Sin opciones compara con el guion de salidas/guiones/.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "scripts"))

from criterio_f1 import clasificacion  # noqa: E402
from criterio_f3 import DE_LOS_PUESTOS, Movimiento, Quietud, filas_parada  # noqa: E402
from criterio_f4 import LUZ_MIN, NO_VA, Mirada, coma, filas_scara  # noqa: E402
from criterio_f5 import MiradaPalet, filas_paletizador  # noqa: E402
from criterio_f6 import PAUSA_KITS, pausa  # noqa: E402
from linea.escena import disposicion  # noqa: E402
from linea.escena.linea import correr_linea  # noqa: E402
from linea.escena.puestos import EMPUJADOR  # noqa: E402
from linea.escena.universo import desde_config  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402
from linea.optimizador.parametros import aplicar  # noqa: E402
from linea.optimizador.rompecabezas import Planificado  # noqa: E402
from linea.plc.emergencia import Parada  # noqa: E402
from linea.plc.estaciones import BLOQUEADA  # noqa: E402

RITMO_MIN = 10.0                     # kits por minuto, el de F4
CAJAS_MIN = 30.0                     # cajas por minuto con el rompecabezas: las de esos 10 kits de tres
KIT_MAX, KIT_GIRO_MAX = 2.0, 1.0     # mm y grados
C2_MAX = 1.5                         # mm, una bandeja respecto de su lugar en C2
LUZ_SUBIDA = 0.0005                  # m


class MiradaDelta(Mirada):
    """A cuánto pasa el delta de los mecanismos de los puestos, de la torre y de sus columnas y guías."""

    ROBOT = "delta"
    CADA_LUZ = 4

    def _preparar(self, m, activas, soportes) -> None:
        super()._preparar(m, activas, soportes)
        cuerpos = {m.body(n).id for n in DE_LOS_PUESTOS if n != "torre_empujador"}
        self.ajenos = np.array([g for g in range(m.ngeom) if m.geom_bodyid[g] in cuerpos or self.nombre[g].endswith("_columna")
                                or self.nombre[g].startswith("torre_guia_")])

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        if self.scara is None:
            self._preparar(m, activas, soportes)
        self.k += 1
        if self.k % self.CADA_LUZ == 0:
            self._luces("delta", self.propios, self.ajenos, t, m, d)


class MiradaSubida:
    """Cuánta luz tiene cada bandeja de repuesto al subir a los rieles: contra el empujador y contra los dos rieles
    abiertos. Si roza alguno desde abajo, sale despedida."""

    ANTES = 0.004                    # m por debajo de los rieles donde se mide

    def __init__(self, u, disp):
        self.largo, self.ancho, self.alto = u.soportes["bandeja"].medidas
        self.pb, self.z = disp.bandejas, disp.z_cinta + disp.bandejas.escalon - disp.bandejas.alto_ala - disp.bandejas.riel[1] + self.alto / 2 - self.ANTES
        self.previa: dict[int, float] = {}
        self.luces: list[tuple[float, str, float]] = []      # m, contra qué y s

    def __call__(self, t, m, d, activas, soportes=()) -> None:
        for a in soportes:
            if a.pieza.forma != "bandeja":
                continue
            b = a.cuerpo.body
            x, y, z = d.xpos[b]
            antes, self.previa[b] = self.previa.get(b, z), z
            if not antes < self.z <= z or abs(y - self.pb.y) > 0.02:
                continue
            k = int(np.argmin(np.abs(np.array(self.pb.centros) - x)))
            if abs(self.pb.centros[k] - x) > 0.05:
                continue
            n, s = f"puesto_{k + 1}", abs(float(d.xmat[b][3]))        # s: el seno del giro, que acerca las esquinas
            self.luces.append((y - self.ancho / 2 - (d.body(f"{n}_empujador").xpos[1] + EMPUJADOR[1]) - s * EMPUJADOR[0], "el empujador", t))
            for q in (0, 1):
                self.luces.append((abs(d.body(f"{n}_riel_{q}").xpos[0] - x) - (self.pb.riel[0] + self.largo + s * self.ancho) / 2, "un riel", t))


def fila_kits(u, r) -> tuple:
    """Qué lleva cada bandeja que salió de los puestos."""
    if (rc := u.rompecabezas) is not None:
        modulos = {n: a * b for n, a, b in rc.tablero.formatos}
        total, (menos, mas) = rc.tablero.modulos[0] * rc.tablero.modulos[1], rc.tablero.cajas
        llena = [sum(modulos[c["formato"]] for c in k["cajas"]) == total for k in r.kits]
        cuantas = sorted(len(k["cajas"]) for k in r.kits)
        dibujos = {tuple(sorted((c["formato"], *(round(1000 * v) for v in c["lugar"][:2])) for c in k["cajas"])) for k in r.kits}
        texto = f"{len(r.kits)} bandejas, {sum(llena)} llenas; {len(dibujos)} dibujos distintos"
        if rc.regla != Planificado.nombre:
            return "Ninguna bandeja lleva cajas de más", f"{texto}; hasta {max(cuantas, default=0)} cajas", cuantas[-1] <= mas if cuantas else None
        return (f"Cada bandeja sale llena, con {menos} a {mas} cajas", f"{texto}; de {cuantas[0] if cuantas else 0} a {cuantas[-1] if cuantas else 0} cajas",
                all(llena) and menos <= cuantas[0] and cuantas[-1] <= mas if cuantas else None)
    lugares = [set(l) for l in u.lugares]
    malos = [k for k in r.kits if len(k["cajas"]) != len(lugares) or not all(sum(c["formato"] in l for c in k["cajas"]) == 1 for l in lugares)]
    recetas = {tuple(sorted(c["formato"] for c in k["cajas"])) for k in r.kits}
    return ("Cada kit lleva una caja chica, una mediana y una grande", f"{len(r.kits)} kits, {len(malos)} mal; {len(recetas)} de {len(u.recetas)} recetas",
            not malos if r.kits else None)


def filas_puestos(u, disp, delta: MiradaDelta, subida: MiradaSubida, r) -> list[tuple]:
    f, cont, circuito = coma, r.contadores, r.final
    cajas = [c for k in r.kits for c in k["cajas"]]
    errores = [1000 * math.hypot(*c["error"]) for c in cajas]            # sin número: una caja que no iba en esa bandeja
    err = math.nan if any(map(math.isnan, errores)) else max(errores, default=math.nan)
    giro = max((abs(math.degrees(c["giro"])) for c in cajas), default=math.nan)
    por_puesto = [sum(k["puesto"] == p for k in r.kits) for p in range(len(disp.bandejas.centros))]
    quieto = pausa([k["t"] for k in r.kits], u.duracion)
    bandejas = [p for p in r.soportes if p.forma == "bandeja"]
    total = u.soportes["bandeja"].grupo
    quedan = [p for p in bandejas if p.desaparece == u.duracion]
    torre = next(e for e in r.estaciones if e.nombre == "torre").cambios
    vacia = sum(b - a for (a, _, m), b in zip(torre, [*(c[0] for c in torre[1:]), u.duracion]) if m == "no quedan bandejas vacías")
    minimo = min(n for _, n in circuito.en_torre)
    c2 = max((1000 * abs(x) for _, x in r.errores_indexado), default=math.nan)
    luz = delta.luz["delta"]
    roce = min(subida.luces, default=(math.nan, "", math.nan))
    pesos = clasificacion(u, r)
    return [
        fila_kits(u, r),
        ("Kits en su lugar (< 2 mm, < 1°)", f"{f(err)} mm, {f(giro)}°", err < KIT_MAX and giro < KIT_GIRO_MAX if cajas else None),
        ("Los cuatro puestos trabajan", " / ".join(map(str, por_puesto)) + " kits", min(por_puesto) > 0 if len(r.kits) > 20 else None),
        ("Un kit sin terminar no frena la línea", f"lo más que pasó sin que saliera uno, {f(quieto, 1)} s", quieto < PAUSA_KITS if r.kits else None),
        ("Ninguna bandeja se pierde", f"{len(quedan)} de {total} al terminar", len(quedan) == len(bandejas) == total),
        ("La torre se repone sola y no se vacía", f"{cont['final_reposiciones']} reposiciones, {cont['final_alertas_bandejas']} alertas; mínimo {minimo} bandejas; {f(vacia, 1)} s vacía",
         vacia == 0 if cont["final_reposiciones"] else None),
        ("Bandejas y cajas de envío en su lugar en C2 y C3 (< 1,5 mm)", f"{f(c2)} mm", c2 < C2_MAX),
        ("Cada bandeja sube a los rieles con 0,5 mm de luz o más", f"{f(1000 * roce[0])} mm contra {roce[1]} ({f(roce[2])} s) en {len(subida.luces) // 3} subidas",
         roce[0] >= LUZ_SUBIDA if subida.luces else None),
        ("El delta pasa a 10 mm o más de los puestos y la torre", f"{f(1000 * luz[0], 1)} mm ({luz[1]} y {luz[2]}, {f(luz[3])} s)", luz[0] >= LUZ_MIN),
        ("Todas las cajas fuera de peso van a rechazo, y solo ellas", f"{pesos['pesadas']} pesadas, {pesos['fuera_en_tolva']} de {pesos['fuera_de_tolerancia']} fuera de peso en la tolva, "
         f"{pesos['dentro_en_tolva']} buenas rechazadas, {pesos['cerca_del_limite']} en el límite", not pesos["mal_clasificadas"] if pesos["fuera_de_tolerancia"] else None),
    ]


def filas_c4(u, r) -> list[tuple]:
    """Lo que tarda una caja de envío desde que C3 la suelta hasta que la toma el paletizador."""
    salidas = [r.reloj.real(t) for t in r.inicios_indexado["c3"]]
    tomas = {i: t for t, tipo, i in r.final.robots[1].eventos if tipo == "toma"}
    demoras = sorted(tomas[cerrada] - max(s for s in salidas if s < t) for t, _, cerrada in r.final.cierres if cerrada in tomas)
    c3 = next(e for e in r.estaciones if e.nombre == "c3").cambios
    frenada = sum(b - a for (a, estado, _), b in zip(c3, [*(c[0] for c in c3[1:]), u.duracion]) if estado == BLOQUEADA)
    medio, error = demoras[len(demoras) // 2] if demoras else math.nan, r.contadores["final_c4_error_mm"]
    return [
        ("Una caja llena llega al robot en menos de 10 s", f"{coma(medio, 1)} s la del medio, {coma(demoras[-1] if demoras else math.nan, 1)} s la que más; {len(demoras)} cajas",
         medio < 10 if demoras else None),
        ("Nada de C4 en adelante frena a C3", f"{coma(frenada, 1)} s frenada", frenada == 0 if demoras else None),
        ("Cada caja de envío para en su lugar en C4 (< 1,5 mm)", f"{coma(error)} mm", error < C2_MAX if demoras else None),
    ]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--duracion", type=float)
    ap.add_argument("--semilla", type=int, default=0)
    ap.add_argument("--paradas", type=float, nargs="*", default=[])
    ap.add_argument("--valores", nargs="*", default=[], metavar="CLAVE=VALOR")
    args = ap.parse_args()
    valores = {k: float(v) for k, v in (x.split("=") for x in args.valores)}
    u = desde_config(aplicar(json.loads(Path(args.universo).read_text(encoding="utf-8")), valores))
    if not u.lugares and u.rompecabezas is None:
        ap.error("el universo no tiene puestos de armado")
    otra = args.duracion is not None or args.semilla or args.paradas or valores
    u = dataclasses.replace(u, duracion=args.duracion or u.duracion, generador=dataclasses.replace(u.generador, semilla=u.generador.semilla + args.semilla),
                            paradas=tuple(Parada(t, t + 2, t + 3, t + 4) for t in args.paradas) or u.paradas)
    disp = disposicion.cargar(u.disposicion)
    scara, palet, delta, quietud, mov = Mirada(u), MiradaPalet(u, disp), MiradaDelta(u), Quietud(u.paradas), Movimiento(u)
    subida = MiradaSubida(u, disp)

    def mirar(*x):
        for ojo in (scara, palet, delta, subida, quietud, mov):
            ojo(*x)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=mirar)
    reloj = time.perf_counter() - t0
    datos = armar_linea(r).a_bytes()
    sha = hashlib.sha256(datos).hexdigest()
    ref = RAIZ / "salidas" / "guiones" / f"{u.nombre}.guion"
    igual = NO_VA if otra else None if not ref.exists() else hashlib.sha256(ref.read_bytes()).hexdigest() == sha
    mal, minutos = mov.sin_trabajar(r), u.duracion / 60
    ritmo, mb = len(r.kits) / minutos, len(datos) / 1e6 / minutos
    cajas = sum(len(k["cajas"]) for k in r.kits) / minutos
    filas = [
        *(("Puestos", *x) for x in filas_puestos(u, disp, delta, subida, r)),
        ("Puestos", "Al menos 10 kits por minuto", coma(ritmo, 1), ritmo >= RITMO_MIN) if u.rompecabezas is None else
        ("Puestos", "Al menos 30 cajas por minuto", f"{coma(cajas, 1)}, en {coma(ritmo, 1)} bandejas", cajas >= CAJAS_MIN),
        ("Estados", "Nada se mueve sin estar trabajando", ", ".join(f"{n}: {len(v)} (desde {coma(v[0], 3)} s)" for n, v in mal.items())
         or f"nada; las cajas se asientan {coma(mov.asentadas * 1000)} mm", not mal),
        *(("SCARA", *x) for x in filas_scara(u, disp, scara, r)),
        *(("C4", *x) for x in filas_c4(u, r)),
        *(("Palet", *x) for x in filas_paletizador(u, palet, r, frozenset(i for i, c in scara.cajas.items() if c.get("arriba")))),
        *(("Parada", a.removeprefix("Parada: ").capitalize(), b, c) for a, b, c in (filas_parada(u, quietud, r) if u.paradas else ())),
        ("Guion", "Menos de 0,5 MB por minuto", f"{coma(mb, 3)} MB", mb < 0.5),
        ("Guion", "Idéntico al repetir", sha[:16], igual),
    ]
    nombre = f"{u.nombre}-s{args.semilla}{'-paradas' if args.paradas else ''}{f'-{u.duracion:.0f}s' if args.duracion else ''}{''.join(f'-{v}' for v in args.valores)}"
    print(f"{nombre}: {coma(u.duracion, 0)} s, {reloj:.0f} s de reloj\n\n| | Criterio | Medido | ¿Cumple? |\n| --- | --- | --- | --- |")
    for z, a, b, ok in filas:
        print(f"| {z} | {a} | {b} | {ok if ok == NO_VA else '**sin medir**' if ok is None else 'sí' if ok else '**no**'} |")
    print(f"\n{len(r.kits)} kits, {r.contadores['final_kits']} encajonados, {len(r.final.cierres)} cajas de envío cerradas; "
          f"quedan {r.contadores['final_planchas_quedan']} planchas.")
    sal = RAIZ / "salidas" / "criterio" / f"{nombre}-torre.json"
    sal.write_text(json.dumps({"criterio": filas, "sin_trabajar": mal, "contadores": r.contadores}, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return 0 if all(ok for *_, ok in filas) else 1           # lo que no se midió no está cumplido


if __name__ == "__main__":
    sys.exit(main())
