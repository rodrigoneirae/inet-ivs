import assert from 'node:assert/strict';
import test from 'node:test';

import { aplicarRangoInicial, rangoUltimosSieteDias } from '../src/scripts/rango-pedidos.js';

test('el rango inicial cubre hoy y los seis días anteriores, incluso entre meses y años', () => {
  assert.deepEqual(rangoUltimosSieteDias(new Date(2027, 0, 3, 1)),
    { desde: '2026-12-28', hasta: '2027-01-03' });
  assert.deepEqual(rangoUltimosSieteDias(new Date(2026, 8, 8, 23)),
    { desde: '2026-09-02', hasta: '2026-09-08' });
});

test('el rango inicial se muestra en el formulario y respeta fechas restauradas', () => {
  const desde = { value: '' };
  const hasta = { value: '' };
  assert.equal(aplicarRangoInicial(desde, hasta, new Date(2026, 11, 15, 12)), true);
  assert.deepEqual([desde.value, hasta.value], ['2026-12-09', '2026-12-15']);
  desde.value = '2026-10-01';
  hasta.value = '';
  assert.equal(aplicarRangoInicial(desde, hasta, new Date(2026, 11, 15, 12)), false);
  assert.deepEqual([desde.value, hasta.value], ['2026-10-01', '']);
});
