// Escena three.js armada desde el encabezado del guion. El mundo es el de MuJoCo:
// z hacia arriba, en metros.

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { Guion } from '../reproductor/guion';
import { piezasActivas, poseEn } from '../reproductor/interpolacion';

const PERIODO_TEXTURA = 0.1; // m: una franja de la cinta cada 10 cm

interface CintaDibujada {
  textura: THREE.Texture;
  velocidad: number;
  largo: number;
}

export class Escena {
  readonly renderer: THREE.WebGLRenderer;
  readonly camara: THREE.PerspectiveCamera;
  private readonly escena = new THREE.Scene();
  private readonly controles: OrbitControls;
  private readonly instancias = new Map<string, THREE.InstancedMesh>();
  private readonly cintas: CintaDibujada[] = [];
  private readonly pos = new Float32Array(3);
  private readonly quat = new Float32Array(4);
  private readonly matriz = new THREE.Matrix4();
  private readonly p = new THREE.Vector3();
  private readonly q = new THREE.Quaternion();
  private readonly uno = new THREE.Vector3(1, 1, 1);
  visibles = 0;

  constructor(contenedor: HTMLElement, private readonly guion: Guion) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    contenedor.appendChild(this.renderer.domElement);

    this.escena.background = new THREE.Color(0x15181c);
    this.camara = new THREE.PerspectiveCamera(40, 1, 0.05, 50);
    this.camara.up.set(0, 0, 1);
    this.camara.position.set(0.4, -2.4, 1.9);
    this.controles = new OrbitControls(this.camara, this.renderer.domElement);
    this.controles.target.set(1.1, 0, 0.7);
    this.controles.update();

    this.escena.add(new THREE.HemisphereLight(0xdfe6ee, 0x2a2d31, 1.6));
    const sol = new THREE.DirectionalLight(0xffffff, 2.0);
    sol.position.set(1.5, -1.5, 3.5);
    sol.target.position.set(1.1, 0, 0.6);
    sol.castShadow = true;
    sol.shadow.mapSize.set(1024, 1024);
    Object.assign(sol.shadow.camera, { left: -2, right: 2, top: 2, bottom: -2, near: 0.5, far: 8 });
    this.escena.add(sol, sol.target);

    this.armarFijos();
    this.armarPiezas();
    this.redimensionar();
    window.addEventListener('resize', () => this.redimensionar());
  }

  private armarFijos(): void {
    const { escena, cintas } = this.guion.encabezado;
    for (const g of escena) {
      const [r, gr, b, a] = g.color;
      const material = new THREE.MeshStandardMaterial({
        color: new THREE.Color(r, gr, b),
        transparent: a < 1,
        opacity: a,
        roughness: 0.8,
      });
      let malla: THREE.Mesh;
      if (g.tipo === 'plano') {
        malla = new THREE.Mesh(new THREE.PlaneGeometry(2 * g.medias[0], 2 * g.medias[1]), material);
        malla.receiveShadow = true;
      } else {
        const geo = new THREE.BoxGeometry(2 * g.medias[0], 2 * g.medias[1], 2 * g.medias[2]);
        const cinta = cintas.find((c) => c.geom === g.nombre);
        if (cinta) {
          const textura = texturaCinta();
          textura.repeat.set((2 * g.medias[0]) / PERIODO_TEXTURA, 1);
          material.map = textura;
          material.color.set(0xffffff);
          this.cintas.push({ textura, velocidad: cinta.velocidad_m_s, largo: 2 * g.medias[0] });
        }
        malla = new THREE.Mesh(geo, material);
        malla.castShadow = true;
        malla.receiveShadow = true;
      }
      malla.position.set(...g.pos);
      malla.quaternion.set(g.quat[1], g.quat[2], g.quat[3], g.quat[0]);
      this.escena.add(malla);
    }
  }

  private armarPiezas(): void {
    const { formas, max_en_escena } = this.guion.encabezado;
    for (const [nombre, f] of Object.entries(formas)) {
      const geo = new THREE.BoxGeometry(2 * f.medias[0], 2 * f.medias[1], 2 * f.medias[2]);
      const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(f.color[0], f.color[1], f.color[2]), roughness: 0.6 });
      const im = new THREE.InstancedMesh(geo, mat, max_en_escena + 4);
      im.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      im.castShadow = true;
      im.receiveShadow = true;
      im.frustumCulled = false;
      im.count = 0;
      this.instancias.set(nombre, im);
      this.escena.add(im);
    }
  }

  /** Pone cada pieza viva en su pose del instante `t` y dibuja. */
  dibujar(t: number): void {
    for (const im of this.instancias.values()) im.count = 0;
    let visibles = 0;
    for (const p of piezasActivas(this.guion, t)) {
      const im = this.instancias.get(p.forma);
      if (!im || im.count >= im.instanceMatrix.count) continue;
      poseEn(this.guion, p, t, this.pos, this.quat);
      this.p.set(this.pos[0], this.pos[1], this.pos[2]);
      this.q.set(this.quat[0], this.quat[1], this.quat[2], this.quat[3]);
      this.matriz.compose(this.p, this.q, this.uno);
      im.setMatrixAt(im.count++, this.matriz);
      visibles++;
    }
    for (const im of this.instancias.values()) im.instanceMatrix.needsUpdate = true;
    for (const c of this.cintas) {
      // la textura se corre con la cinta: avance / periodo, en vueltas de textura
      c.textura.offset.x = -((c.velocidad * t) / PERIODO_TEXTURA) % 1;
    }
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

function texturaCinta(): THREE.Texture {
  const c = document.createElement('canvas');
  c.width = 64;
  c.height = 8;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#26292d';
  ctx.fillRect(0, 0, 64, 8);
  ctx.fillStyle = '#34383d';
  ctx.fillRect(0, 0, 10, 8);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
