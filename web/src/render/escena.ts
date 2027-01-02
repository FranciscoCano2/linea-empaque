// Escena three.js armada desde el encabezado del guion. El mundo es el de MuJoCo:
// z hacia arriba, en metros.

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { ConvexGeometry } from 'three/addons/geometries/ConvexGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { carreraVentosa, ejesEn, PIEZAS_ROBOT, posesRobot } from '../reproductor/brazos';
import { angulosEn, PIEZAS_DELTA, posesDelta } from '../reproductor/delta';
import { ID_SOPORTES } from '../reproductor/guion';
import type { CintaGuion, Forma, FormaCompuesta, FormaConvexa, FormaPack, GeomDelta, GeomFijo, Guion, Mecanismo } from '../reproductor/guion';
import { piezasActivas, poseEn } from '../reproductor/interpolacion';
import { carreraEn, posicionCinta } from '../reproductor/movimientos';
import { cajaEnPack, filmEntero, filmRoto, leerPacks, maximoPorForma, type Packs, type Parte } from '../reproductor/packs';
import { tiempoMaquina } from '../reproductor/plc';

const PERIODO_TEXTURA = 0.1; // m: una franja de la cinta cada 10 cm

interface CintaDibujada {
  textura: THREE.Texture;
  cinta: CintaGuion;
}

interface MecanismoDibujado {
  malla: THREE.Mesh;
  mecanismo: Mecanismo;
}

/** Lo que queda entero en la vista de la torre: los puestos, la torre, el apilador y las cintas de abajo. */
const DE_LAS_BANDEJAS = /^(puesto_|apilador_|torre_)|^((bastidor|rodillo|motor|pata)_)?(torre|reposicion|reparto)(_|$)/;
/** Las formas que en esa vista se ven translúcidas: están en C3 y en el palet, delante o detrás de la torre. */
const FORMAS_DE_FONDO = ['caja_envio', 'caja_cerrada', 'cargador', 'plancha', 'palet'];
const TRANSLUCIDO = 0.05;

export class Escena {
  readonly renderer: THREE.WebGLRenderer;
  readonly camara: THREE.PerspectiveCamera;
  private readonly escena = new THREE.Scene();
  private readonly controles: OrbitControls;
  private readonly instancias = new Map<string, THREE.InstancedMesh>();
  // modo pack: las cajas y el film son un cubo de medias 1 que se estira a cada parte
  private readonly packs: Packs;
  private readonly cajasPack = new Map<FormaPack, THREE.InstancedMesh>();
  private film?: THREE.InstancedMesh;
  private readonly parte = new THREE.Matrix4();
  private readonly cintas: CintaDibujada[] = [];
  private readonly mecanismos: MecanismoDibujado[] = [];
  private readonly delta: THREE.Group[] = []; // en el orden de PIEZAS_DELTA
  private readonly robots: THREE.Group[][] = []; // por robot, en el orden de PIEZAS_ROBOT
  private readonly ventosas: THREE.Group[][] = []; // por robot; cuelgan de su herramienta
  private readonly posesRobot = new Float64Array(7 * 8);
  private readonly angulos = new Float64Array(4);
  private readonly posesDelta = new Float64Array(7 * PIEZAS_DELTA.length);
  private readonly pos = new Float32Array(3);
  private readonly quat = new Float32Array(4);
  private readonly matriz = new THREE.Matrix4();
  private readonly p = new THREE.Vector3();
  private readonly q = new THREE.Quaternion();
  private readonly eje = new THREE.Vector3();
  private readonly uno = new THREE.Vector3(1, 1, 1);
  private movida = false; // el visitante ya eligió su vista
  private readonly sol = new THREE.DirectionalLight(0xffffff, 2.0);
  private conTorre = false; // la vista de la torre: de cerca y con lo que la tapa translúcido
  visibles = 0;

  constructor(contenedor: HTMLElement, private readonly guion: Guion) {
    this.packs = leerPacks(guion.encabezado);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    contenedor.appendChild(this.renderer.domElement);

    this.escena.background = new THREE.Color(0xb9c1c4);
    this.camara = new THREE.PerspectiveCamera(40, 1, 0.05, 50);
    this.camara.up.set(0, 0, 1);
    // medidas de la escena fija, sin el piso
    const caja = new THREE.Box3();
    for (const g of guion.encabezado.escena) {
      if (g.tipo !== 'plano') caja.expandByPoint(new THREE.Vector3(...g.pos));
    }
    const centro = caja.getCenter(new THREE.Vector3());
    const tam = Math.max(caja.max.x - caja.min.x, caja.max.y - caja.min.y, 1);
    this.controles = new OrbitControls(this.camara, this.renderer.domElement);

    this.escena.add(new THREE.HemisphereLight(0xdfe6ee, 0x2a2d31, 1.6));
    const sol = this.sol;
    sol.position.set(centro.x + 0.4, centro.y + (guion.encabezado.robots?.length ? 1.4 : -1.4), 3.5);
    sol.target.position.set(centro.x, centro.y, 0.6);
    sol.castShadow = true;
    sol.shadow.mapSize.set(2048, 2048);
    const r = 0.7 * tam + 0.5;
    Object.assign(sol.shadow.camera, { left: -r, right: r, top: r, bottom: -r, near: 0.5, far: 10 });
    this.escena.add(sol, sol.target);

    this.armarFijos();
    this.armarDelta();
    this.armarRobots();
    this.armarPiezas();
    this.redimensionar();
    this.encuadrar();
    new ResizeObserver(() => {
      this.redimensionar();
      if (!this.movida) this.encuadrar();
    }).observe(contenedor);
    this.controles.addEventListener('start', () => (this.movida = true));
  }

  /** Acerca la cámara a la torre de bandejas y a los puestos, que están entre C1 y C2 y por debajo, y
   * vuelve translúcido lo que los tapa. Con `false`, vuelve a la línea entera. */
  verTorre(si: boolean): void {
    if (si !== this.conTorre) this.sol.position.y = 2 * this.sol.target.position.y - this.sol.position.y; // se la mira desde el otro lado
    this.conTorre = si;
    this.movida = false;
    this.escena.traverse((o) => {
      if (!(o instanceof THREE.Mesh) || !o.userData.fondo) return;
      const m = o.material as THREE.MeshStandardMaterial;
      const antes = (m.userData.antes ??= { transparent: m.transparent, opacity: m.opacity, depthWrite: m.depthWrite });
      o.userData.sombra ??= o.castShadow;
      Object.assign(m, si ? { transparent: true, opacity: Math.min(TRANSLUCIDO, antes.opacity), depthWrite: false } : antes);
      m.needsUpdate = true;
      o.castShadow = !si && o.userData.sombra;
    });
    this.encuadrar();
  }

  /** Acerca o aleja la cámara hasta que la línea entera, o la torre con sus puestos, entre en el
   * cuadro. En vertical la mira a lo largo, para aprovechar el alto. */
  private encuadrar(): void {
    const puntos: THREE.Vector3[] = [];
    const { escena, mecanismos } = this.guion.encabezado;
    // de cerca, desde las guías de la torre hasta los rieles del último puesto
    const entran = this.conTorre ? [...escena, ...(mecanismos ?? [])].filter((g) => /^(torre_guia|puesto_\d+_riel)_/.test(g.nombre)) : escena;
    for (const g of entran) {
      if (g.tipo === 'plano') continue;
      const q = new THREE.Quaternion(g.quat[1], g.quat[2], g.quat[3], g.quat[0]);
      const m = g.tipo === 'cilindro' ? [g.medias[0], g.medias[0], g.medias[1]] : g.medias;
      for (let k = 0; k < 8; k++)
        puntos.push(new THREE.Vector3(k & 1 ? m[0] : -m[0], k & 2 ? m[1] : -m[1], k & 4 ? m[2] : -m[2]).applyQuaternion(q).add(new THREE.Vector3(...g.pos)));
    }
    const caja = new THREE.Box3().setFromPoints(puntos);
    const objetivo = caja.getCenter(new THREE.Vector3());
    const completa = !!this.guion.encabezado.robots?.length;
    const lado = completa ? 1 : -1;
    const dir = (this.conTorre ? new THREE.Vector3(-0.5, -1, 0.55) : this.camara.aspect < 1 ? new THREE.Vector3(-1, 0.42 * lado, 1.25) : new THREE.Vector3(-0.42, lado, 0.85)).normalize();
    const entra = { x: 0.95, arriba: 0.94, abajo: 0.97 };
    const v = new THREE.Vector3();
    for (let pasada = 0; pasada < 4; pasada++) {
      let d = 1;
      for (; d < 30; d *= 1.02) {
        this.camara.position.copy(objetivo).addScaledVector(dir, d);
        this.camara.lookAt(objetivo);
        this.camara.updateMatrixWorld();
        const r = { x0: 9, x1: -9, y0: 9, y1: -9 };
        for (const p of puntos) {
          v.copy(p).project(this.camara);
          r.x0 = Math.min(r.x0, v.x);
          r.x1 = Math.max(r.x1, v.x);
          r.y0 = Math.min(r.y0, v.y);
          r.y1 = Math.max(r.y1, v.y);
        }
        if (r.x1 - r.x0 <= 2 * entra.x && r.y1 - r.y0 <= entra.arriba + entra.abajo) {
          // centra lo que se ve y vuelve a probar
          const alto = d * Math.tan(THREE.MathUtils.degToRad(this.camara.fov / 2));
          const cx = ((r.x0 + r.x1) / 2) * alto * this.camara.aspect;
          const cy = ((r.y0 + r.y1) / 2 - (entra.arriba - entra.abajo) / 2) * alto;
          objetivo.addScaledVector(v.setFromMatrixColumn(this.camara.matrixWorld, 0), cx);
          objetivo.addScaledVector(v.setFromMatrixColumn(this.camara.matrixWorld, 1), cy);
          break;
        }
      }
      this.camara.position.copy(objetivo).addScaledVector(dir, d);
    }
    this.controles.target.copy(objetivo);
    this.controles.update();
  }

  private armarFijos(): void {
    const { escena, cintas } = this.guion.encabezado;
    for (const g of escena) {
      const [r, gr, b, a] = g.color;
      const material = new THREE.MeshStandardMaterial({
        color: new THREE.Color(r, gr, b),
        transparent: a < 1,
        opacity: a,
        depthWrite: a >= 1,
        roughness: 0.8,
      });
      let malla: THREE.Mesh;
      if (g.tipo === 'plano') {
        malla = new THREE.Mesh(new THREE.PlaneGeometry(2 * g.medias[0], 2 * g.medias[1]), material);
        malla.receiveShadow = true;
      } else if (g.tipo === 'cilindro') {
        material.roughness = 0.35;
        material.metalness = 0.6;
        malla = new THREE.Mesh(geometriaRedonda(g), material);
        malla.castShadow = true;
      } else {
        const geo = new THREE.BoxGeometry(2 * g.medias[0], 2 * g.medias[1], 2 * g.medias[2]);
        const cinta = cintas.find((c) => c.geom === g.nombre);
        if (cinta) {
          // la textura da las franjas y el color de la banda viene de la escena (los tramos
          // rápidos de la controladora tienen otro color)
          const textura = texturaCinta();
          textura.repeat.set((2 * g.medias[0]) / PERIODO_TEXTURA, 1);
          material.map = textura;
          material.color.setRGB(r, gr, b, THREE.SRGBColorSpace); // el gris oscuro de antes
          this.cintas.push({ textura, cinta });
        }
        malla = new THREE.Mesh(geo, material);
        // las marcas finas (los lugares del pulmón) se harían sombra a sí mismas
        malla.castShadow = a >= 1 && Math.min(...g.medias) > 0.001;
        malla.receiveShadow = true;
      }
      malla.position.set(...g.pos);
      malla.quaternion.set(g.quat[1], g.quat[2], g.quat[3], g.quat[0]);
      malla.userData.fondo = g.tipo !== 'plano' && !DE_LAS_BANDEJAS.test(g.nombre);
      this.escena.add(malla);
    }
    for (const m of this.guion.encabezado.mecanismos ?? []) {
      const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(m.color[0], m.color[1], m.color[2]), roughness: 0.5 });
      const malla = new THREE.Mesh(m.tipo === 'cilindro' ? geometriaRedonda(m) : new THREE.BoxGeometry(2 * m.medias[0], 2 * m.medias[1], 2 * m.medias[2]), mat);
      malla.quaternion.set(m.quat[1], m.quat[2], m.quat[3], m.quat[0]);
      malla.castShadow = true;
      malla.userData.fondo = !DE_LAS_BANDEJAS.test(m.nombre);
      this.escena.add(malla);
      this.mecanismos.push({ malla, mecanismo: m });
    }
  }

  /** Brazos, barras y plataforma: un grupo por pieza, que `dibujar` ubica con la FK. */
  private armarDelta(): void {
    const d = this.guion.encabezado.delta;
    if (d) this.delta.push(...this.armarMoviles('delta', d.piezas, PIEZAS_DELTA));
  }

  private armarRobots(): void {
    for (const r of this.guion.encabezado.robots ?? []) {
      const cilindros = r.ventosas?.cilindros ?? [];
      const grupos = this.armarMoviles(r.nombre, r.piezas, [...PIEZAS_ROBOT[r.tipo], ...cilindros.map((c) => c.pieza)]);
      const ventosas = grupos.splice(PIEZAS_ROBOT[r.tipo].length);
      ventosas.forEach((g, k) => g.position.set(...cilindros[k].pos));
      if (ventosas.length) grupos[0].add(...ventosas);
      this.robots.push(grupos);
      this.ventosas.push(ventosas);
    }
  }

  private armarMoviles(robot: string, piezas: Record<string, GeomDelta[]>, orden: readonly string[]): THREE.Group[] {
    const mallas = new Map<string, () => THREE.Mesh[]>();
    for (const [pieza, geoms] of Object.entries(piezas)) {
      // las piezas repetidas comparten geometría y material
      const { sueltas, series } = agrupar(geoms);
      const partes = sueltas.map((g) => ({
        g,
        geo: g.tipo === 'caja' ? new THREE.BoxGeometry(2 * g.medias[0], 2 * g.medias[1], 2 * g.medias[2]) : geometriaRedonda(g),
        mat: new THREE.MeshStandardMaterial({ color: new THREE.Color(g.color[0], g.color[1], g.color[2]), roughness: 0.45, metalness: 0.2 }),
      }));
      mallas.set(pieza, () => [
        ...series.map(mallaEnSerie),
        ...partes.map(({ g, geo, mat }) => {
          const malla = new THREE.Mesh(geo, mat);
          malla.position.set(...g.pos);
          malla.quaternion.set(g.quat[1], g.quat[2], g.quat[3], g.quat[0]);
          malla.castShadow = true;
          malla.receiveShadow = true;
          malla.userData.fondo = true;
          return malla;
        }),
      ]);
    }
    return orden.map((pieza) => {
      const grupo = new THREE.Group();
      grupo.name = `${robot}_${pieza}`;
      grupo.add(...mallas.get(pieza)!());
      this.escena.add(grupo);
      return grupo;
    });
  }

  private armarPiezas(): void {
    const { formas, max_en_escena } = this.guion.encabezado;
    const maximo = maximoPorForma(this.guion.piezas);
    const instanciar = (geo: THREE.BufferGeometry, mat: THREE.Material, cuantas: number): THREE.InstancedMesh => {
      const im = new THREE.InstancedMesh(geo, mat, cuantas);
      im.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      im.castShadow = im.receiveShadow = true;
      im.frustumCulled = false;
      im.count = 0;
      this.escena.add(im);
      return im;
    };
    if (this.guion.encabezado.packs) {
      const mat = new THREE.MeshStandardMaterial({ color: 0xe8f4ff, roughness: 0.12, metalness: 0.1, transparent: true, opacity: 0.3, depthWrite: false });
      // un film por pack o, si se rompió, un pedazo por caja: nunca más que piezas
      this.film = instanciar(new THREE.BoxGeometry(2, 2, 2), mat, max_en_escena + 4);
      this.film.castShadow = false; // la sombra ya la hacen las cajas
    }
    for (const [nombre, f] of Object.entries(formas)) {
      if (f.tipo === 'pack') {
        const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(f.color[0], f.color[1], f.color[2]), roughness: 0.6 });
        this.cajasPack.set(f, instanciar(new THREE.BoxGeometry(2, 2, 2), mat, ((maximo.get(nombre) ?? 0) + 1) * f.fila * f.filas));
        continue;
      }
      const geo = geometriaForma(f);
      // la cinta de la caja cerrada va en el color de los vértices
      const color = f.tipo === 'compuesta' ? new THREE.Color(1, 1, 1) : new THREE.Color(f.color[0], f.color[1], f.color[2]);
      const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.6, vertexColors: f.tipo === 'caja_cerrada' || f.tipo === 'compuesta' });
      const im = instanciar(geo, mat, max_en_escena + 4);
      im.userData.fondo = FORMAS_DE_FONDO.includes(nombre);
      this.instancias.set(nombre, im);
    }
  }

  /** Agrega una parte de la pieza que está en `matriz`. */
  private ponerParte(im: THREE.InstancedMesh, { centro, medias }: Parte): void {
    if (im.count >= im.instanceMatrix.count) return;
    this.parte.makeScale(...medias).setPosition(...centro).premultiply(this.matriz);
    im.setMatrixAt(im.count++, this.parte);
  }

  /** Pone cada pieza viva en su pose del instante `t` y dibuja. */
  dibujar(t: number): void {
    const dibujos = [...this.instancias.values(), ...this.cajasPack.values(), ...(this.film ? [this.film] : [])];
    for (const im of dibujos) im.count = 0;
    let visibles = 0;
    const tm = tiempoMaquina(this.guion.encabezado.plc, t);
    for (const p of piezasActivas(this.guion, t)) {
      const f = this.guion.encabezado.formas[p.forma];
      const im = this.instancias.get(p.forma);
      if (f?.tipo !== 'pack' && (!im || im.count >= im.instanceMatrix.count)) continue;
      poseEn(this.guion, p, t, this.pos, this.quat);
      this.p.set(this.pos[0], this.pos[1], this.pos[2]);
      this.q.set(this.quat[0], this.quat[1], this.quat[2], this.quat[3]);
      this.matriz.compose(this.p, this.q, this.uno);
      if (f?.tipo === 'pack') {
        const lugares = this.packs.lugares.get(p.id) ?? [];
        for (const n of lugares) this.ponerParte(this.cajasPack.get(f)!, cajaEnPack(f, n));
        this.ponerParte(this.film!, filmEntero(f));
        visibles += lugares.length;
        continue;
      }
      im!.setMatrixAt(im!.count++, this.matriz);
      const suelta = this.packs.sueltas.get(p.id);
      if (suelta && t >= suelta.desde) this.ponerParte(this.film!, filmRoto(suelta.forma, suelta.lugar));
      if (p.id < ID_SOPORTES) visibles++; // cajas de producto, sin bandejas, cartones ni palets
    }
    for (const im of dibujos) im.instanceMatrix.needsUpdate = true;
    for (const c of this.cintas) {
      // la textura se corre con la cinta: avance / periodo, en vueltas de textura
      c.textura.offset.x = -(posicionCinta(c.cinta, tm) / PERIODO_TEXTURA) % 1;
    }
    for (const { malla, mecanismo: m } of this.mecanismos) {
      const x = carreraEn(m, tm);
      if (m.pivote) {
        // gira alrededor del eje que pasa por el pivote
        this.p.fromArray(m.pivote);
        this.q.setFromAxisAngle(this.eje.fromArray(m.eje), x);
        malla.position.fromArray(m.pos).sub(this.p).applyQuaternion(this.q).add(this.p);
        malla.quaternion.set(m.quat[1], m.quat[2], m.quat[3], m.quat[0]).premultiply(this.q);
        continue;
      }
      malla.position.set(m.pos[0] + x * m.eje[0], m.pos[1] + x * m.eje[1], m.pos[2] + x * m.eje[2]);
    }
    if (this.delta.length) {
      angulosEn(this.guion, t, this.angulos);
      posesDelta(this.guion.encabezado.delta!, this.angulos, this.posesDelta);
      this.delta.forEach((grupo, k) => {
        grupo.position.fromArray(this.posesDelta, 7 * k);
        grupo.quaternion.fromArray(this.posesDelta, 7 * k + 3);
      });
    }
    this.robots.forEach((grupos, k) => {
      ejesEn(this.guion, k, t, this.angulos);
      posesRobot(this.guion.encabezado.robots![k], this.angulos, this.posesRobot);
      grupos.forEach((grupo, i) => {
        grupo.position.fromArray(this.posesRobot, 7 * i);
        grupo.quaternion.fromArray(this.posesRobot, 7 * i + 3);
      });
      const v = this.guion.encabezado.robots![k].ventosas;
      this.ventosas[k].forEach((g, i) => {
        g.position.z = v!.cilindros[i].pos[2] - carreraVentosa(v!, i, tm);
      });
    });
    this.visibles = visibles;
    this.renderer.render(this.escena, this.camara);
  }

  private redimensionar(): void {
    const el = this.renderer.domElement.parentElement!;
    const w = el.clientWidth;
    const h = el.clientHeight;
    this.renderer.setSize(w, h);
    this.camara.aspect = w / h;
    this.camara.updateProjectionMatrix();
  }
}

/** Cilindro o cápsula con el eje en z local, como en MuJoCo (three.js lo pone en y). */
function geometriaRedonda(g: Pick<GeomFijo | GeomDelta | Mecanismo, 'tipo' | 'medias'>): THREE.BufferGeometry {
  const [radio, medio] = g.medias;
  const geo = g.tipo === 'capsula' ? new THREE.CapsuleGeometry(radio, 2 * medio, 4, 12) : new THREE.CylinderGeometry(radio, radio, 2 * medio, 24);
  return geo.rotateX(Math.PI / 2);
}

/** Caja maciza, o abierta arriba (fondo y cuatro paredes) como las cajas de envío. */
function geometriaForma(f: Forma | FormaCompuesta | FormaConvexa): THREE.BufferGeometry {
  if (f.tipo === 'convexa') return new ConvexGeometry(f.vertices.map((v) => new THREE.Vector3(...v)));
  if (f.tipo === 'compuesta') {
    return mergeGeometries(
      f.partes.map(({ medias: m, pos, quat: q = [1, 0, 0, 0], color }) => {
        const geo = new THREE.BoxGeometry(2 * m[0], 2 * m[1], 2 * m[2]).applyQuaternion(new THREE.Quaternion(q[1], q[2], q[3], q[0])).translate(...pos);
        const c = new Float32Array(3 * geo.getAttribute('position').count).map((_, i) => color[i % 3]);
        return geo.setAttribute('color', new THREE.BufferAttribute(c, 3));
      }),
    )!;
  }
  const [lx, ly, lz] = f.medias;
  if (f.tipo === 'caja_cerrada') {
    // la cinta de embalar, a lo largo de la tapa y doblada sobre los extremos
    const cinta = new THREE.BoxGeometry(2 * lx + 0.001, 0.048, 0.03).translate(0, 0, lz - 0.0145);
    return mergeGeometries([tenir(new THREE.BoxGeometry(2 * lx, 2 * ly, 2 * lz), 1), tenir(cinta, 0.72)])!;
  }
  if (f.tipo !== 'caja_abierta') return new THREE.BoxGeometry(2 * lx, 2 * ly, 2 * lz);
  const e = (f.pared ?? 0.004) / 2;
  const partes: [number, number, number, number, number, number][] = [
    [0, 0, -lz + e, lx, ly, e],
    [-lx + e, 0, e, e, ly, lz - e],
    [lx - e, 0, e, e, ly, lz - e],
    [0, -ly + e, e, lx - 2 * e, e, lz - e],
    [0, ly - e, e, lx - 2 * e, e, lz - e],
  ];
  const geos = partes.map(([x, y, z, hx, hy, hz]) => new THREE.BoxGeometry(2 * hx, 2 * hy, 2 * hz).translate(x, y, z));
  return mergeGeometries(geos)!;
}

/** Color de vértices parejo, que multiplica al del material. */
function tenir(geo: THREE.BufferGeometry, k: number): THREE.BufferGeometry {
  const n = geo.getAttribute('position').count;
  return geo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(3 * n).fill(k), 3));
}

function texturaCinta(): THREE.Texture {
  const c = document.createElement('canvas');
  c.width = 64;
  c.height = 8;
  const ctx = c.getContext('2d')!;
  // multiplica el color de la banda: el fondo lo deja casi igual y la franja lo aclara (en
  // espacio lineal, sin colorSpace sRGB)
  ctx.fillStyle = '#e0e0e0';
  ctx.fillRect(0, 0, 64, 8);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, 10, 8);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = THREE.RepeatWrapping;
  return t;
}

const SERIE = 8; // desde cuántas piezas iguales conviene dibujarlas juntas

/** Separa las piezas iguales que se repiten mucho, como las ventosas de la placa del SCARA. */
function agrupar(geoms: GeomDelta[]): { sueltas: GeomDelta[]; series: GeomDelta[][] } {
  const iguales = new Map<string, GeomDelta[]>();
  for (const g of geoms) {
    const clave = JSON.stringify([g.tipo, g.medias, g.quat, g.color]);
    iguales.set(clave, [...(iguales.get(clave) ?? []), g]);
  }
  const series = [...iguales.values()].filter((v) => v.length >= SERIE);
  const juntas = new Set(series.flat());
  return { sueltas: geoms.filter((g) => !juntas.has(g)), series };
}

function mallaEnSerie(serie: GeomDelta[]): THREE.Mesh {
  const [g] = serie;
  const geo = g.tipo === 'caja' ? new THREE.BoxGeometry(2 * g.medias[0], 2 * g.medias[1], 2 * g.medias[2]) : geometriaRedonda(g);
  const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(g.color[0], g.color[1], g.color[2]), roughness: 0.45, metalness: 0.2 });
  const im = new THREE.InstancedMesh(geo, mat, serie.length);
  const giro = new THREE.Quaternion(g.quat[1], g.quat[2], g.quat[3], g.quat[0]);
  serie.forEach((s, k) => im.setMatrixAt(k, new THREE.Matrix4().compose(new THREE.Vector3(...s.pos), giro, new THREE.Vector3(1, 1, 1))));
  im.castShadow = im.receiveShadow = true;
  im.userData.fondo = true;
  return im;
}
