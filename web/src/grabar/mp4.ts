// Arma un MP4 con los cuadros H.264 que da VideoEncoder. Solo lo que hace falta acá: una pista de
// video, cuadros a intervalo fijo y en orden (sin cuadros B).

export interface CuadroH264 {
  datos: Uint8Array;
  clave: boolean;
}

const u16 = (n: number) => [(n >> 8) & 255, n & 255];
const u32 = (n: number) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
const texto = (s: string) => [...s].map((c) => c.charCodeAt(0));

type Parte = number[] | Uint8Array;

function caja(tipo: string, ...partes: Parte[]): Uint8Array {
  const largo = 8 + partes.reduce((n, p) => n + p.length, 0);
  const r = new Uint8Array(largo);
  r.set([...u32(largo), ...texto(tipo)]);
  let i = 8;
  for (const p of partes) {
    r.set(p, i);
    i += p.length;
  }
  return r;
}

const MATRIZ = [0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000].flatMap(u32);

/** `avcC` es la descripción que manda VideoEncoder con el primer cuadro. */
export function armarMp4(cuadros: CuadroH264[], avcC: Uint8Array, ancho: number, alto: number, fps: number): Uint8Array {
  const n = cuadros.length;
  const ftyp = caja('ftyp', texto('isom'), u32(0x200), texto('isomiso2avc1mp41'));
  const claves = cuadros.flatMap((c, k) => (c.clave ? [k + 1] : []));

  const indice = (inicio: number) => {
    const avc1 = caja('avc1', [0, 0, 0, 0, 0, 0], u16(1), new Uint8Array(16), u16(ancho), u16(alto), u32(0x480000), u32(0x480000),
      u32(0), u16(1), new Uint8Array(32), u16(24), u16(0xffff), caja('avcC', avcC));
    const stbl = caja('stbl',
      caja('stsd', u32(0), u32(1), avc1),
      caja('stts', u32(0), u32(1), u32(n), u32(1)),
      caja('stss', u32(0), u32(claves.length), claves.flatMap(u32)),
      caja('stsc', u32(0), u32(1), u32(1), u32(n), u32(1)), // un solo tramo con todos los cuadros
      caja('stsz', u32(0), u32(0), u32(n), cuadros.flatMap((c) => u32(c.datos.length))),
      caja('stco', u32(0), u32(1), u32(inicio)));
    const minf = caja('minf', caja('vmhd', u32(1), new Uint8Array(8)), caja('dinf', caja('dref', u32(0), u32(1), caja('url ', u32(1)))), stbl);
    const mdia = caja('mdia',
      caja('mdhd', u32(0), u32(0), u32(0), u32(fps), u32(n), u16(0x55c4), u16(0)),
      caja('hdlr', u32(0), u32(0), texto('vide'), new Uint8Array(12), texto('Video\0')), minf);
    const tkhd = caja('tkhd', u32(3), u32(0), u32(0), u32(1), u32(0), u32(n), new Uint8Array(16), MATRIZ, u32(ancho * 65536), u32(alto * 65536));
    const mvhd = caja('mvhd', u32(0), u32(0), u32(0), u32(fps), u32(n), u32(0x10000), u16(0x100), new Uint8Array(10), MATRIZ, new Uint8Array(24), u32(2));
    return caja('moov', mvhd, caja('trak', tkhd, mdia));
  };

  // el índice va adelante, para que se vea mientras baja; su largo no depende de `inicio`
  const inicio = ftyp.length + indice(0).length + 8;
  const partes = [ftyp, indice(inicio), caja('mdat', ...cuadros.map((c) => c.datos))];
  const r = new Uint8Array(partes.reduce((s, p) => s + p.length, 0));
  let i = 0;
  for (const p of partes) {
    r.set(p, i);
    i += p.length;
  }
  return r;
}
