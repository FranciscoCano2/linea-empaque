import { describe, expect, it } from 'vitest';
import { cuenta, perfil } from './acomodo';

describe('panel de acomodo', () => {
  it('dibuja la caja de costado en cada orientación', () => {
    const caja = [90, 140, 32] as const;
    expect(perfil(caja, 'acostada')).toEqual([90, 32]);
    expect(perfil(caja, 'canto')).toEqual([32, 90]);
    expect(perfil(caja, 'parada')).toEqual([32, 140]);
  });

  it('dice cómo se llega a la cantidad de kits', () => {
    expect(cuenta({ orientacion: 'acostada', kits: 4, filas: 2, intercalados: 1, capas: 2 })).toBe('2 capas de 2');
    expect(cuenta({ orientacion: 'canto', kits: 6, filas: 2, intercalados: 3, capas: 1 })).toBe('1 capa de 6');
    expect(cuenta({ orientacion: 'parada', kits: 0, filas: 0, intercalados: 0, capas: 0 })).toBe('no entra ninguno');
  });
});
