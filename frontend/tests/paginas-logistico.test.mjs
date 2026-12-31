import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { paginasVisibles } from '../src/scripts/paginas-logistico.js';

test('muestra hasta cinco páginas alrededor de la actual', () => {
  assert.deepEqual(paginasVisibles(1, 10), [1, 2, 3, 4, 5]);
  assert.deepEqual(paginasVisibles(6, 10), [4, 5, 6, 7, 8]);
  assert.deepEqual(paginasVisibles(10, 10), [6, 7, 8, 9, 10]);
  assert.deepEqual(paginasVisibles(1, 3), [1, 2, 3]);
  assert.deepEqual(paginasVisibles(1, 0), [1]);
});

test('tabla logística presenta atención, folio SII y tipo de documento en ese orden', () => {
  const codigo = readFileSync(new URL('../src/scripts/resumen-logistico.js', import.meta.url), 'utf8');
  assert.match(codigo, /title: 'Atención'[^\n]*\n\s*\{ title: 'Folio SII'[^\n]*\n\s*\{ title: 'Tipo doc\.'/);
});
