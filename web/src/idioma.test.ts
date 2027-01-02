import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { resumen, resumenIngles } from './hmi/bandejas';
import { alIngles } from './hmi/del-guion';
import { elegir, enlace } from './idioma';
import { abrirGuion } from './reproductor/guion';

describe('idioma', () => {
  it('es inglés, salvo que se haya elegido español', () => {
    expect(elegir('', null)).toBe('en');
    expect(elegir('?guion=linea-pack', 'es')).toBe('es');
    expect(elegir('?lang=es', null)).toBe('es');
    expect(elegir('?lang=en', 'es')).toBe('en'); // la dirección manda
    expect(elegir('?lang=pt', 'es')).toBe('en');
  });

  it('el enlace a una corrida conserva el español', () => {
    expect(enlace('linea-pack', 'en')).toBe('?guion=linea-pack');
    expect(enlace('linea-pack', 'es')).toBe('?guion=linea-pack&lang=es');
  });
});

describe('textos del guion en inglés', () => {
  it('conserva los formatos, los puestos y las zonas', () => {
    expect(alIngles('falta F1')).toBe('needs F1');
    expect(alIngles('faltan F1, F2 y F3')).toBe('needs F1, F2 and F3');
    expect(alIngles('falta R1 o R2 o R6')).toBe('needs R1 or R2 or R6');
    expect(alIngles('lleva F2 del pulmón al kit')).toBe('moving F2 from the buffer to the kit');
    expect(alIngles('Motor de la zona 12 de C1')).toBe('Motor of zone 12 of C1');
    expect(alIngles('algo nuevo')).toBeNull();
  });

  // los guiones no están en el repo: se controlan los que haya calculados
  const carpeta = new URL('../../salidas/guiones/', import.meta.url);
  const guiones = existsSync(carpeta) ? readdirSync(carpeta).filter((n) => n.endsWith('.guion')) : [];
  it.skipIf(!guiones.length)('están todos los de los guiones calculados', async () => {
    const faltan = new Set<string>();
    for (const n of guiones) {
      const b = readFileSync(new URL(n, carpeta));
      const { plc, packs } = (await abrirGuion(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer)).encabezado;
      const textos = [
        ...(plc?.estaciones ?? []).flatMap((e) => [e.titulo, ...e.cambios.map((c) => c[2])]),
        ...(plc?.senales ?? []).map((s) => s.descripcion),
        ...(packs ?? []).map((p) => p.revision?.[1] ?? ''),
      ];
      for (const t of textos) if (alIngles(t) === null) faltan.add(t);
    }
    expect([...faltan]).toEqual([]);
  });

  // los motivos de falla casi no aparecen en los guiones: se leen del PLC
  it('están los motivos de falla de cada máquina', () => {
    const plc = new URL('../../sim/linea/plc/', import.meta.url);
    const motivos = readdirSync(plc).filter((n) => n.endsWith('.py')).flatMap((n) =>
      [...readFileSync(new URL(n, plc), 'utf8').matchAll(/yield from (?:self\.)?_(?:fallar|en_falla|revisar|hasta|arrimar)\([^"]*?"([^"]+ [^"]+)"\)/g)].map((m) =>
        m[1].replace('{cual}', 'baja').replace(/\{(self|p)\.nombre\}/, 'puesto 1')));
    expect(motivos.length).toBeGreaterThan(20);
    expect(motivos.filter((m) => alIngles(m) === null)).toEqual([]);
  });

  it('están los motivos fijos de las estaciones', () => {
    const py = readFileSync(new URL('../../sim/linea/plc/estaciones.py', import.meta.url), 'utf8');
    const motivos = [
      ...py.matchAll(/(?:TRABAJANDO|ESPERA|BLOQUEADA|FALLA|PARADA)\)?, \(?"([^"]+)"/g),
      ...py.matchAll(/\("([^"]+)", (?:lambda|perdidos)/g),
    ].map((m) => m[1]);
    expect(motivos.length).toBeGreaterThan(80);
    expect(motivos.filter((m) => alIngles(m) === null)).toEqual([]);
  });
});

describe('resumen de las bandejas', () => {
  it('dice cuántas salieron llenas, en los dos idiomas', () => {
    const casos = [[0, 0], [1, 1], [5, 5], [5, 1], [5, 0], [5, 3]] as const;
    expect(casos.map(([n, ll]) => resumenIngles(n, ll, '90%'))).toEqual([
      'None finished yet.',
      'One finished, and it was full.',
      '5 finished, all of them full.',
      '5 finished, 1 of them full; 90% of the space used.',
      '5 finished, none of them full; 90% of the space used.',
      '5 finished, 3 of them full; 90% of the space used.',
    ]);
    expect(casos.map(([n, ll]) => resumen(n, ll, '90 %'))).toEqual([
      'Todavía no salió ninguna.',
      'La que salió, llena.',
      'Las 5 que salieron, llenas.',
      'Salieron 5 y una llena; ocupan el 90 %.',
      'Salieron 5 y ninguna llena; ocupan el 90 %.',
      'Salieron 5 y 3 llenas; ocupan el 90 %.',
    ]);
  });
});
