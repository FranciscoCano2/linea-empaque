"""Búsqueda de parámetros de la línea (F7): qué velocidades y qué separación dan más kits (o cajas) por minuto sin ninguna falla.

Uso (desde la raíz del repo):
    # mover uno solo, con los demás como están
    sim/.venv/Scripts/python scripts/buscar_parametros.py universos/linea-torre.json --barrido entrada_m_s 0.2 0.24 0.28
    # probar candidatos sueltos
    sim/.venv/Scripts/python scripts/buscar_parametros.py universos/linea-torre.json --candidatos c2_m_s=0.7 c2_m_s=0.7,c3_m_s=0.65
    # buscar con Optuna entre varios
    sim/.venv/Scripts/python scripts/buscar_parametros.py universos/linea-torre.json --mover entrada_m_s hueco_mm c1_m_s --pruebas 30

`--fijo clave=valor` cambia de antemano uno que no se mueve. Los candidatos se evalúan de a tandas, varias corridas a la
vez, y Optuna recibe los resultados siempre en el mismo orden: repetir el comando da la misma búsqueda. Cada corrida queda
en salidas/busqueda/, con una clave que incluye el código y la planta: si se corta, retoma donde estaba.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))

from linea.optimizador.parametros import ARRANQUE, PARAMETROS, VERSION, actuales, aplicar, evaluar  # noqa: E402

GUARDA = RAIZ / "salidas" / "busqueda"
CASTIGO = 100.0          # kits o cajas por minuto que pierde un candidato con fallas: ninguno le gana a uno sin fallas


def huella(cfg: dict) -> str:
    """Del código que simula y de la planta. El de la búsqueda no cuenta: no cambia lo que hace la línea."""
    h, ruta = hashlib.sha256(), RAIZ / cfg["disposicion"]
    while ruta is not None:                              # con todas las disposiciones de las que parte
        datos = ruta.read_bytes()
        h.update(datos.replace(b"\r\n", b"\n"))
        base = json.loads(datos).get("base")
        ruta = ruta.parent / base if base else None
    for p in sorted((RAIZ / "sim" / "linea").rglob("*.py")):
        if p.name != "parametros.py":
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def correr(args: tuple) -> dict:
    """Una corrida, de la carpeta de resultados si ya se hizo."""
    cfg, valores, semilla, duracion, codigo = args
    sin_textos = {k: v for k, v in aplicar(cfg, valores).items() if k not in ("nombre", "descripcion", "duracion_s")}
    clave = json.dumps([sin_textos, semilla, duracion, codigo, VERSION], sort_keys=True)
    archivo = GUARDA / f"{hashlib.sha256(clave.encode()).hexdigest()[:24]}.json"
    if archivo.exists():
        return json.loads(archivo.read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    r = evaluar(cfg, valores, semilla, duracion) | {"valores": valores, "semilla": semilla, "duracion_s": duracion}
    r["reloj_s"] = round(time.perf_counter() - t0, 1)
    tmp = archivo.with_suffix(f".{os.getpid()}")
    tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    tmp.replace(archivo)
    return r


def junta(corridas: list[dict]) -> dict:
    """El resultado de un candidato: el promedio de sus corridas y todas sus fallas."""
    f = [f"s{c['semilla']}: {x}" for c in corridas for x in c["fallas"]]
    ritmo = sum(c["ritmo"] for c in corridas) / len(corridas)
    return {"valores": corridas[0]["valores"], "ritmo": round(ritmo, 3), "fallas": f, "puntaje": ritmo - CASTIGO * bool(f), "corridas": corridas}


def renglon(c: dict) -> str:
    def media(k):
        v = [x[k] for x in c["corridas"] if k in x]
        return sum(v) / len(v) if v else float("nan")

    def trabaja(n):
        v = [x["uso"].get(n, {}).get("trabajando", 0.0) for x in c["corridas"] if "uso" in x]
        return f"{100 * sum(v) / len(v):.0f}" if v else "—"
    return (f"| {' '.join(f'{k}={v:g}' for k, v in c['valores'].items()) or 'actual'} | {c['ritmo']:.2f} | {media('delta'):.2f} | {media('scara'):.2f} | "
            f"{trabaja('delta')} / {trabaja('scara')} | {media('demora_alta_s'):.0f} | {media('al_retorno'):.0f} | "
            f"{max((x.get('caja_mm', 0) for x in c['corridas'])):.2f} | {max((x.get('inclina', 0) for x in c['corridas'])):.1f} | {'; '.join(c['fallas']) or 'ninguna'} |")


CABEZA = ("| Candidato | Ritmo por min | Delta | SCARA | % trabajando delta / SCARA | Entrada demorada, s | Al retorno | Caja más corrida, mm | Más inclinada, ° | Fallas |\n"
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--barrido", nargs="+", metavar=("CLAVE", "VALOR"))
    ap.add_argument("--candidatos", nargs="+", metavar="CLAVE=VALOR[,CLAVE=VALOR]")
    ap.add_argument("--mover", nargs="+", choices=list(PARAMETROS))
    ap.add_argument("--fijo", nargs="*", default=[], metavar="CLAVE=VALOR")
    ap.add_argument("--pruebas", type=int, default=24)
    ap.add_argument("--semillas", type=int, default=2, help="cuántas secuencias de cajas por candidato")
    ap.add_argument("--duracion", type=float, default=180.0)
    ap.add_argument("--procesos", type=int, default=6)
    args = ap.parse_args()
    if args.duracion <= ARRANQUE + 20:
        ap.error(f"los primeros {ARRANQUE:.0f} s no cuentan: la corrida tiene que ser más larga")
    cfg = json.loads((RAIZ / args.universo).read_text(encoding="utf-8"))
    leer = lambda xs: {k: float(v) for k, v in (x.split("=") for x in xs)}      # noqa: E731
    cfg = aplicar(cfg, leer(args.fijo))
    codigo, semillas = huella(cfg), range(args.semillas)
    GUARDA.mkdir(parents=True, exist_ok=True)
    os.environ["OMP_NUM_THREADS"] = os.environ["OPENBLAS_NUM_THREADS"] = "1"
    t0, hechos = time.perf_counter(), []
    print(CABEZA, flush=True)
    with ProcessPoolExecutor(args.procesos) as pool:
        def probar(candidatos: list[dict]) -> list[dict]:
            trabajos = [(cfg, v, s, args.duracion, codigo) for v in candidatos for s in semillas]
            rs = list(pool.map(correr, trabajos))
            juntos = [junta(rs[k * len(semillas):(k + 1) * len(semillas)]) for k in range(len(candidatos))]
            hechos.extend(juntos)
            print("\n".join(map(renglon, juntos)), flush=True)
            return juntos

        por_tanda = max(1, args.procesos // len(semillas))
        if args.barrido or args.candidatos:
            sueltos = [{args.barrido[0]: float(x)} for x in args.barrido[1:]] if args.barrido else [leer(x.split(",")) for x in args.candidatos]
            for k in range(0, len(sueltos), por_tanda):
                probar(sueltos[k:k + por_tanda])
        else:
            import optuna
            optuna.logging.set_verbosity(optuna.logging.WARNING)
            mover = args.mover or ["entrada_m_s", "hueco_mm", "c1_m_s", "compuerta_s"]
            muestreo = optuna.samplers.TPESampler(seed=7, multivariate=True, constant_liar=True, n_startup_trials=8)
            estudio = optuna.create_study(direction="maximize", sampler=muestreo)
            hoy = actuales(cfg)
            estudio.enqueue_trial({n: hoy[n] for n in mover})            # la configuración de hoy, para comparar
            while len(estudio.trials) < args.pruebas:
                tanda = [estudio.ask() for _ in range(min(por_tanda, args.pruebas - len(estudio.trials)))]
                valores = [{n: round(p.suggest_float(n, PARAMETROS[n].desde, PARAMETROS[n].hasta, step=PARAMETROS[n].paso), 4) for n in mover} for p in tanda]
                for p, c in zip(tanda, probar(valores)):
                    estudio.tell(p, c["puntaje"])
    orden = sorted(hechos, key=lambda c: -c["puntaje"])
    print(f"\n{len(hechos)} candidatos en {(time.perf_counter() - t0) / 60:.1f} min. Los mejores:\n\n{CABEZA}")
    print("\n".join(map(renglon, orden[:6])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
