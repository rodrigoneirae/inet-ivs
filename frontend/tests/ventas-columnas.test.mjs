import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const ventas = readFileSync(new URL('../src/scripts/ventas.js', import.meta.url), 'utf8');

test('el listado distingue pedido, número de documento y atención generada', () => {
  assert.match(ventas, /title: 'Pedido', field: 'pedido'/);
  assert.match(ventas, /title: 'N.º documento', field: 'numero_documento'/);
  assert.match(ventas, /title: 'Atención', field: 'atencion'[^]*formatter: enlaceAtencion/);
  assert.match(ventas, /if \(!venta\.public_id\) return document\.createTextNode\(String\(venta\.atencion \?\? '—'\)\)/);
});
