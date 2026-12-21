import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const pagina = readFileSync(new URL('../src/pages/inventarios.astro', import.meta.url), 'utf8');

test('el contenido de inventario ocupa todo el ancho disponible', () => {
  const contenedor = pagina.match(/<main id="contenido"[^>]*>\s*<div class="([^"]+)"/)?.[1];
  assert.ok(contenedor);
  assert.ok(contenedor.split(' ').includes('w-full'));
  assert.ok(!contenedor.includes('max-w-'));
  assert.ok(!contenedor.includes('mx-auto'));
});
