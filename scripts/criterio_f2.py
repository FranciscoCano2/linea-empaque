"""Criterio de cierre de F2: corre un universo con el delta y mide cada punto del criterio.

Uso (desde la raíz del repo):
    sim/.venv/Scripts/python scripts/criterio_f2.py universos/f2-suelto.json [--precalculo]

Con --precalculo corre primero scripts/precalcular.py solo, para medir su tiempo (con la PC
libre) y tener el guion de referencia. Sin eso, compara contra el guion que ya esté en
salidas/guiones/. Los observadores solo miran: el guion tiene que salir idéntico.

Imprime una tabla y deja el detalle en salidas/criterio/<universo>-f2.json. No mide lo que va
aparte: el criterio de F1 (scripts/criterio_f1.py) y los fps del reproductor.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import mujoco
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "sim"))
sys.path.insert(0, str(RAIZ / "scripts"))

from criterio_f1 import LIMITE_SOLAPE_MM, V_QUIETA, Penetracion, clasificacion  # noqa: E402
from linea.cinematica.trayectoria import Limites  # noqa: E402
from linea.escena import disposicion as disp_mod  # noqa: E402
from linea.escena.linea import armar_modelo, correr_linea  # noqa: E402
from linea.escena.universo import cargar  # noqa: E402
from linea.guion.formato import armar_linea  # noqa: E402

CADA_DISTANCIA = 4           # pasos entre mediciones de la distancia de la plataforma a lo demás
MARGEN_LIMITES = 1e-3        # fracción: las trayectorias se verifican cada 2 ms y acá se miran cada 1
SOLAPE_PLATAFORMA_MM = 0.5   # la ventosa apoya sobre la caja que toma: más que esto es atravesar
FRENADA = 0.5                # fracción de la velocidad de la entrada: más lenta, la frena la compuerta
ESPERA_TRABA_S = 60.0        # s sin un kit para dar la línea por trabada (también al principio y al final)
KITS_POR_MINUTO = 10.0       # piso de ritmo (decisión 27)


class Solapes(Penetracion):
    """Los solapes de F1, más la caja pegada contra todo y la plataforma (que no choca en el
    simulador) contra las cajas y lo fijo, con la distancia geométrica."""

    def __init__(self, m, disp):
        super().__init__(m, disp)
        plat = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "delta_plataforma")
        self.de_plataforma = [g for g in range(m.ngeom) if m.geom_bodyid[g] == plat]
        # contra qué: todo lo que choca, más las cajas y los soportes (chocan solo si están en la línea)
        self.otros = np.array([g for g in range(m.ngeom) if m.geom_bodyid[g] != plat
                               and not self.nombres[g].startswith("delta_")
                               and (m.geom_contype[g] or self.clase[g] in (2, 3))
                               and m.geom_type[g] != mujoco.mjtGeom.mjGEOM_PLANE])
        self.caja_pegada: dict[str, dict] = {}
        self.plataforma: dict = {"mm": 0.0}
        self.k = 0

    def __call__(self, t, m, d, activas, soportes=()):
        super().__call__(t, m, d, activas)
        pegada = next((a.cuerpo for a in activas if a.estado == "pegada"), None)
        n = d.ncon
        if pegada is not None and n:
            geom, dist = d.contact.geom[:n], d.contact.dist[:n]
            for i in np.nonzero((dist < 0) & np.isin(geom, pegada.geoms).any(axis=1))[0]:
                g1, g2 = geom[i]
                otro = self.NOMBRE[self.clase[g2 if g1 in pegada.geoms else g1]]
                mm = -float(dist[i]) * 1000
                if mm > self.caja_pegada.get(otro, {}).get("mm", 0.0):
                    self.caja_pegada[otro] = {"mm": round(mm, 4), "t_s": round(float(t), 3),
                                              "entre": [self.nombres[g1], self.nombres[g2]]}
        self.k += 1
        if self.k % CADA_DISTANCIA:
            return
        propios = pegada.geoms if pegada is not None else ()
        for g in self.de_plataforma:
            lejos = np.linalg.norm(d.geom_xpos[self.otros] - d.geom_xpos[g], axis=1)
            for o in self.otros[lejos <= m.geom_rbound[self.otros] + m.geom_rbound[g]]:
                if o in propios or (self.clase[o] in (2, 3) and not m.geom_contype[o]):
                    continue
                mm = -mujoco.mj_geomDistance(m, d, g, int(o), 0.01, None) * 1000
                if mm > self.plataforma["mm"]:
                    self.plataforma = {"mm": round(mm, 4), "t_s": round(float(t), 3),
                                       "entre": [self.nombres[g], self.nombres[o]]}


def kits(u, r) -> dict:
    formatos = sorted(f for f, p in u.generador.mezcla.items() if p > 0)
    cajas = [c for k in r.kits for c in k["cajas"]]
    t = [0.0, *(k["t"] for k in r.kits), u.duracion]
    return {
        "bandejas_que_salieron": sum(len(v) for v in r.inicios_indexado.values()),
        "kits": len(r.kits),
        "incompletos": sum(sorted(c["formato"] for c in k["cajas"]) != formatos for k in r.kits),
        "error_max_mm": max((math.hypot(*c["error"]) * 1000 for c in cajas), default=math.nan),
        "giro_max_grados": max((abs(math.degrees(c["giro"])) for c in cajas), default=math.nan),
        "por_minuto": len(r.kits) / (u.duracion / 60),
        "mayor_espera_s": max(b - a for a, b in zip(t, t[1:])),
        "delta_ocioso_s": r.planificador.ocioso,
        "delta_ocioso_fraccion": r.planificador.ocioso / u.duracion,
    }


def destinos(u, r, disp) -> dict:
    """Dónde terminó cada caja; las que siguen en escena, por su altura y su lugar."""
    cuenta: dict[str, int] = {}
    pu = disp.pulmon
    for p in r.piezas:
        fin = p.destino
        if fin == "":
            x, y, z = p.pos[-1]
            if z < disp.z_cinta - 0.02:
                fin = "cayendo_a_la_tolva" if disp.tolva[0] <= x <= disp.tolva[1] else "fuera_de_lugar"
            else:
                fin = "en_el_pulmon" if pu.x[0] <= x <= pu.x[1] and pu.y[0] <= y <= pu.y[1] else "en_la_linea"
        cuenta[fin] = cuenta.get(fin, 0) + 1
    return cuenta


def _rachas(marcas: list[bool]) -> int:
    mejor = actual = 0
    for x in marcas:
        actual = actual + 1 if x else 0
        mejor = max(mejor, actual)
    return mejor


def abasto(u, r, disp) -> dict:
    """Pulmón, cola en C1 y compuerta, sobre las muestras a 100 Hz.

    - Cola: la caja quieta de C1 que está más atrás, contra el borde de la zona del delta (donde
      el círculo de la zona corta el eje de C1).
    - Compuerta: una caja está retenida si pasa 0,05 s o más a menos de la mitad de la velocidad
      de la entrada, contra la paleta o contra otra caja retenida. Se informa la racha más larga
      de cajas seguidas y cuántas hubo retenidas a la vez."""
    c1, entrada, zona = disp.recta("c1"), disp.cintas[u.generador.cinta], disp.zonas["delta"]
    v_in = u.cintas[u.generador.cinta].velocidad
    s_centro = c1.avance(zona.centro)
    lateral = abs(float(np.dot(zona.centro - c1.desde, [-c1.direccion[1], c1.direccion[0]])))
    borde = s_centro - math.sqrt(zona.radio ** 2 - lateral ** 2)
    n = int(round(u.duracion * u.muestreo_hz)) + 1
    mas_atras = np.full(n, np.inf)
    frenadas = np.zeros(n, dtype=int)
    retenidas = []
    # la compuerta puede estar más allá del final de la entrada: se cuenta hasta su cara
    s_cara = max(entrada.largo, float((disp.compuerta.cara - entrada.desde) @ entrada.direccion))
    for p in r.piezas:
        t, pos = np.asarray(p.t), np.asarray(p.pos)
        if len(t) < 2:
            continue
        k = np.round(t * u.muestreo_hz).astype(int)
        v = np.linalg.norm(np.diff(pos[:, :2], axis=0), axis=1) / np.maximum(np.diff(t), 1e-9)
        p0, k0 = pos[1:], k[1:]
        s = (p0[:, :2] - c1.desde) @ c1.direccion
        y = np.abs((p0[:, :2] - c1.desde) @ np.array([-c1.direccion[1], c1.direccion[0]]))
        alto = np.abs(p0[:, 2] - disp.z_cinta) < 0.05
        en_c1 = alto & (y < c1.ancho / 2) & (s >= 0) & (s <= c1.largo) & (v < V_QUIETA)
        np.minimum.at(mas_atras, k0[en_c1], s[en_c1])
        s_in = (p0[:, :2] - entrada.desde) @ entrada.direccion
        lenta = alto & (s_in >= 0) & (s_in <= s_cara) & (v < FRENADA * v_in)
        frenadas[k0[lenta]] += 1
        if (s_in > s_cara).any() or lenta.any():      # llegó a la compuerta o la frenaron
            retenidas.append(bool(lenta.sum() >= 0.05 * u.muestreo_hz))
    pasada = mas_atras < borde
    mov = r.compuerta.movimientos
    cierres = [b[0] - a[0] for a, b in zip(mov, mov[1:]) if a[1] == 0]
    c = r.contadores
    return {
        "pulmon_max": c["delta_pulmon_max"], "pulmon_lugares": len(disp.pulmon.lugares),
        "cola_borde_zona_m": borde,
        "cola_mas_atras_m": float(mas_atras.min()) if np.isfinite(mas_atras).any() else None,
        "cola_pasada_fraccion": float(pasada.mean()),
        "retenidas": sum(retenidas), "llegaron_a_la_compuerta": len(retenidas),
        "retenidas_seguidas_max": _rachas(retenidas),
        "retenidas_a_la_vez_max": int(frenadas.max()),
        "cierre_mas_largo_s": max(cierres, default=0.0),
        "cierres_de_mas_de_2_s": sum(x > 2 for x in cierres), "cierres": len(cierres),
        "altas_demoradas": c["altas_demoradas"], "demora_altas_s": c["demora_alta_s"],
        "liberaciones_dobles": c["compuerta_dobles"],
        "desvios": c["retorno_desvios"], "reingresos": c["retorno_reingresos"],
        "retorno_max": c["retorno_max_en_retorno"],
    }


def golpes(u, r, disp) -> dict:
    """Cierres de la compuerta que empujan una caja hacia atrás: la que está más cerca de la cara,
    sin haber pasado, retrocede más de 1 mm en los 0,4 s que siguen (o hasta que vuelve a abrir)."""
    cp = disp.compuerta
    cp_dir = disp.cintas[cp.cinta].direccion
    lado = np.array([-cp_dir[1], cp_dir[0]])
    piezas = []
    for p in r.piezas:
        if len(p.t) > 1:
            xy = np.asarray(p.pos)[:, :2] - cp.cara
            piezas.append((np.asarray(p.t), xy @ cp_dir, np.abs(xy @ lado), u.formatos[p.caja.formato].medias[0]))
    retrocesos, frentes = [], []
    mov = r.compuerta.movimientos
    for j, (t, abre) in enumerate(mov):
        if abre:
            continue
        fin = min(t + 0.4, mov[j + 1][0] if j + 1 < len(mov) else u.duracion)
        tt = np.arange(t, fin, 0.01)
        cerca = None
        for ts, s, y, h in piezas:
            if not len(tt) or t < ts[0] or tt[-1] > ts[-1] or np.interp(t, ts, y) > 0.15:
                continue
            x = np.interp(tt, ts, s)
            if x[0] - h <= cp.espesor / 2 and (cerca is None or x[0] + h > cerca[0]):
                cerca = (x[0] + h, float((np.maximum.accumulate(x) - x).max()))
        if cerca is not None:
            frentes.append(cerca[0])
            retrocesos.append(cerca[1])
    return {"cierres": len(retrocesos), "golpes": sum(x > 1e-3 for x in retrocesos),
            "retroceso_max_mm": max(retrocesos, default=0.0) * 1000,
            "frente_mas_cercano_mm": max(frentes, default=math.nan) * 1000}


def cinematica(u, r, disp) -> dict:
    """Ida y vuelta, límites articulares y velocidad y aceleración del TCP, en cada paso en que
    se movió el delta."""
    dl, q, k = disp.delta, r.delta_q, r.delta_pasos
    p = dl.fk_lote(q[:, :3])
    vuelta, cono = 0.0, 0.0
    for th, plat in zip(q[::10, :3], p[::10]):
        tcp = dl.tcp_de_plataforma(plat)
        vuelta = max(vuelta, float(np.linalg.norm(dl.fk_plataforma(dl.ik(tcp)) - plat)))
        cono = max(cono, float(dl.conos(th, plat).max()))
    seguidos = np.diff(k) == 1
    v = np.diff(p, axis=0)[seguidos] / u.paso
    tres = seguidos[:-1] & seguidos[1:]
    a = (p[2:] - 2 * p[1:-1] + p[:-2])[tres] / u.paso ** 2
    return {
        "ida_y_vuelta_max_mm": vuelta * 1000,
        "brazo_grados": [math.degrees(q[:, :3].min()), math.degrees(q[:, :3].max())],
        "limites_brazo_grados": [math.degrees(x) for x in dl.limites_brazo],
        "cono_max_grados": math.degrees(cono), "limite_cono_grados": math.degrees(dl.cono_max),
        "v_max_m_s": float(np.linalg.norm(v, axis=1).max()),
        "a_max_m_s2": float(np.linalg.norm(a, axis=1).max()),
    }


def tomas(r) -> dict:
    """Error de la pose en la toma: cuánto quedó el centro de la caja de la punta de la ventosa, y
    su giro respecto del que la ventosa esperaba (la caja es simétrica a 180°)."""
    xy, giro = [], []
    for ev in r.eventos_delta:
        if ev["tipo"] != "toma":
            continue
        xy.append(math.hypot(*ev["relpos"][:2]) * 1000)
        w, _, _, z = ev["relquat"]
        g = 2 * math.atan2(z, w)
        giro.append(abs(math.degrees((g + math.pi / 2) % math.pi - math.pi / 2)))
    return {"tomas": len(xy), "fallidas": r.contadores["delta_tomas_fallidas"],
            "error_max_mm": max(xy, default=math.nan), "error_p99_mm": float(np.percentile(xy, 99)) if xy else math.nan,
            "giro_max_grados": max(giro, default=math.nan)}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")   # redirigida en Windows usa cp1252 y no puede con "≤"
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("universo")
    ap.add_argument("--precalculo", action="store_true", help="correr antes precalcular.py y medir su tiempo")
    args = ap.parse_args()
    u = cargar(args.universo)
    disp = disp_mod.cargar(u.disposicion)
    referencia = RAIZ / "salidas" / "guiones" / f"{u.nombre}.guion"
    reloj_pre = None
    if args.precalculo:
        t0 = time.perf_counter()
        subprocess.run([sys.executable, str(RAIZ / "scripts" / "precalcular.py"), args.universo], check=True)
        reloj_pre = time.perf_counter() - t0
    sol = Solapes(armar_modelo(u).m, disp)
    t0 = time.perf_counter()
    r = correr_linea(u, observador=sol)
    reloj = time.perf_counter() - t0
    datos = armar_linea(r).a_bytes()
    sha = hashlib.sha256(datos).hexdigest()
    sha_ref = hashlib.sha256(referencia.read_bytes()).hexdigest() if referencia.exists() else None
    ki, de, ab, ci, to = kits(u, r), destinos(u, r, disp), abasto(u, r, disp), cinematica(u, r, disp), tomas(r)
    cl, go = clasificacion(u, r), golpes(u, r, disp)
    mb = len(datos) / 1e6 / (u.duracion / 60)
    lim = Limites()
    pegada = max((x["mm"] for x in sol.caja_pegada.values()), default=0.0)
    zonas = {z: x["mm"] for z, x in sol.por_zona.items()}

    def f(x, nd=2):
        return f"{x:.{nd}f}".replace(".", ",")

    filas = [
        ("Kits completos y en su lugar (< 2 mm, < 1°)",
         f"{ki['kits']} kits, {ki['incompletos']} incompletos, {f(ki['error_max_mm'])} mm, {f(ki['giro_max_grados'])}°",
         ki["kits"] > 0 and ki["incompletos"] == 0 and ki["bandejas_que_salieron"] == ki["kits"]
         and ki["error_max_mm"] < 2 and ki["giro_max_grados"] < 1),
        ("Ninguna caja perdida", str(de), not {"perdida", "fuera_de_lugar"} & set(de)),
        (f"Sin trabas: nunca más de {f(ESPERA_TRABA_S, 0)} s sin un kit", f"{f(ki['mayor_espera_s'], 1)} s la mayor espera",
         ki["mayor_espera_s"] <= ESPERA_TRABA_S),
        ("El pulmón nunca se llena", f"{ab['pulmon_max']} de {ab['pulmon_lugares']}",
         ab["pulmon_max"] < ab["pulmon_lugares"]),
        (f"Ritmo: al menos {f(KITS_POR_MINUTO, 0)} kits por minuto", f"{f(ki['por_minuto'], 1)} kits por minuto",
         ki["por_minuto"] >= KITS_POR_MINUTO),
        ("IK y FK de ida y vuelta (< 0,01 mm)", f"{ci['ida_y_vuelta_max_mm']:.1e} mm", ci["ida_y_vuelta_max_mm"] < 0.01),
        ("Límites articulares", f"brazos {f(ci['brazo_grados'][0], 1)}° a {f(ci['brazo_grados'][1], 1)}°, "
         f"rótulas {f(ci['cono_max_grados'], 1)}°",
         ci["limites_brazo_grados"][0] <= ci["brazo_grados"][0] and ci["brazo_grados"][1] <= ci["limites_brazo_grados"][1]
         and ci["cono_max_grados"] <= ci["limite_cono_grados"]),
        ("TCP hasta 3 m/s y 30 m/s²", f"{f(ci['v_max_m_s'], 3)} m/s y {f(ci['a_max_m_s2'], 3)} m/s²",
         ci["v_max_m_s"] <= lim.v_max * (1 + MARGEN_LIMITES) and ci["a_max_m_s2"] <= lim.a_max * (1 + MARGEN_LIMITES)),
        (f"La plataforma no atraviesa nada (≤ {f(SOLAPE_PLATAFORMA_MM, 1)} mm)", f"{f(sol.plataforma['mm'])} mm",
         sol.plataforma["mm"] <= SOLAPE_PLATAFORMA_MM),
        ("La caja pegada no atraviesa nada (≤ 1 mm)", f"{f(pegada)} mm", pegada <= LIMITE_SOLAPE_MM["linea"]),
        ("Solapes de F1 en la línea", ", ".join(f"{z} {f(mm)}" for z, mm in sorted(zonas.items())) + " mm",
         all(mm <= LIMITE_SOLAPE_MM[z] for z, mm in zonas.items())),
        ("Pose en la toma (< 2 mm)", f"{f(to['error_max_mm'])} mm en {to['tomas']} tomas, {to['fallidas']} fallidas",
         to["error_max_mm"] < 2 and to["fallidas"] == 0),
        ("Guion idéntico al repetir", sha[:16], None if sha_ref is None else sha == sha_ref),
        ("Guion < 0,5 MB por minuto", f"{f(mb, 3)} MB", mb < 0.5),
        ("Precálculo < 15 min", "sin medir" if reloj_pre is None else f"{f(reloj_pre / 60, 1)} min",
         None if reloj_pre is None else reloj_pre < 900),
    ]
    informe = {
        "universo": u.nombre, "duracion_s": u.duracion, "mujoco": mujoco.__version__,
        "reloj_precalculo_s": reloj_pre, "reloj_con_observadores_s": reloj,
        "criterio": [{"punto": a, "medido": b, "cumple": None if ok is None else bool(ok)} for a, b, ok in filas],
        "kits": ki, "destinos": de, "abasto": ab, "cinematica": ci, "tomas": to, "clasificacion": cl, "golpes_compuerta": go,
        "solape_plataforma": sol.plataforma, "solape_caja_pegada": sol.caja_pegada,
        "solape_por_zona": sol.por_zona, "solape_limites_mm": LIMITE_SOLAPE_MM, "solape_por_categoria": sol.peor,
        "contadores": r.contadores,
        "guion": {"sha256": sha, "sha256_referencia": sha_ref, "MB_por_min": mb},
    }
    sal = RAIZ / "salidas" / "criterio" / f"{u.nombre}-f2.json"
    sal.parent.mkdir(parents=True, exist_ok=True)
    sal.write_text(json.dumps(informe, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    print("| Criterio | Medido | ¿Cumple? |\n| --- | --- | --- |")
    for a, b, ok in filas:
        print(f"| {a} | {b} | {'sin medir' if ok is None else 'sí' if ok else '**no**'} |")
    print(f"\nDelta ocioso {f(100 * ki['delta_ocioso_fraccion'], 1)} % del tiempo; "
          f"cola pasada del borde el {f(100 * ab['cola_pasada_fraccion'], 1)} % del tiempo; "
          f"compuerta: {ab['retenidas_seguidas_max']} retenidas seguidas, {ab['retenidas_a_la_vez_max']} a la vez, "
          f"cierre más largo {f(ab['cierre_mas_largo_s'], 1)} s; "
          f"mal clasificadas {len(cl['mal_clasificadas'])}; "
          f"golpes de la compuerta {go['golpes']} en {go['cierres']} cierres; {reloj:.0f} s de reloj con observadores. Detalle: {sal}")


if __name__ == "__main__":
    main()
