import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const pagina = readFileSync(new URL('../src/pages/index.astro', import.meta.url), 'utf8');
const canales = readFileSync(new URL('../src/components/ConfiguracionCanales.astro', import.meta.url), 'utf8');
const detalle = readFileSync(new URL('../src/components/ConfiguracionCanalesDetalle.astro', import.meta.url), 'utf8');

test('configuración ocupa el ancho disponible y distribuye sus tarjetas por tamaño', () => {
  const seccion = pagina.match(/<section id="configuracion" class="([^"]+)"/)?.[1];
  const tarjetas = pagina.match(/<div class="([^"]+)">\s*<ConfiguracionCanales \/>/)?.[1];
  assert.ok(seccion?.includes('w-full min-w-0'));
  assert.ok(!seccion.includes('max-w-'));
  assert.ok(tarjetas?.includes('sm:grid-cols-2 xl:grid-cols-3'));
  assert.ok(!tarjetas.includes('max-w-'));
  assert.match(pagina, /id="configuracion-informat-detalle" class="card min-w-0/);
});

test('tarjetas y editor mantienen sus controles dentro de la pantalla pequeña', () => {
  assert.match(canales, /flex flex-wrap items-center/);
  const resumen = pagina.split('<section id="configuracion"')[1].split('<ConfiguracionCanalesDetalle />')[0];
  assert.equal((resumen.match(/flex flex-wrap items-center justify-between gap-3/g) || []).length, 2);
  assert.match(detalle, /id="canales-editor" class="[^"]*\[grid-template-columns:minmax\(0,1fr\)\][^"]*sm:grid-cols-2[^"]*lg:grid-cols-3/);
  assert.match(detalle, /id="canales-tabla"/);
});
