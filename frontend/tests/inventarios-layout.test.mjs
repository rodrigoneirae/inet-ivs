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
  assert.match(pagina, /<select id="inventory-select"/);
  assert.match(pagina, /id="inventory-detail" class="[^"]*\bw-full\b/);
  assert.doesNotMatch(pagina, /id="inventory-list"/);
});

test('Capturadores usa la pestaña como título sin repetir encabezado', () => {
  assert.match(pagina, /id="tab-capturadores"[^>]*>Capturadores/);
  assert.match(pagina, /id="tab-capturadores"[^>]*aria-controls="panel-capturadores"/);
  assert.match(pagina, /id="panel-capturadores"[^>]*role="tabpanel"/);
  assert.doesNotMatch(pagina, /id="vista-capturadores"/);
  assert.doesNotMatch(pagina, /id="tab-inventarios"/);
  assert.doesNotMatch(pagina, /<h3[^>]*>Capturadores<\/h3>/);
  assert.match(pagina, /id="open-device-modal"[^>]*>Registrar capturador/);
});

test('Capturadores concentra la configuración sin la pestaña duplicada de conteos', () => {
  assert.doesNotMatch(pagina, /Conteos y configuración/);
  assert.doesNotMatch(pagina, /id="tab-turnos"/);
  assert.doesNotMatch(pagina, /id="panel-turnos"/);
  assert.doesNotMatch(pagina, /id="assignments-list"/);
  assert.doesNotMatch(pagina, /id="assignments-empty"/);
  assert.doesNotMatch(pagina, /Conteos configurados/);
});
