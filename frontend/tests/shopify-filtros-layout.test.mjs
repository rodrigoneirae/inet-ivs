import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const panel = readFileSync(new URL('../src/components/ShopifyPedidos.astro', import.meta.url), 'utf8');

test('filtros Shopify usan barra horizontal en escritorio y se adaptan a pantallas pequeñas', () => {
  assert.equal(panel.includes('shopify-configurar'), false);
  assert.equal(panel.includes('Administrar tiendas'), false);
  assert.match(panel, /id="shopify-tienda"[^>]*required/);
  assert.match(panel, /id="shopify-filtros" role="search"/);
  assert.match(panel, /id="shopify-rango"[^>]*readonly/);
  assert.match(panel, /id="shopify-desde" type="date" name="desde"/);
  assert.match(panel, /id="shopify-hasta" type="date" name="hasta"/);
  assert.match(panel, /id="shopify-fechas-alternativas"/);
  assert.match(panel, /sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-\[minmax\(14rem,1\.6fr\)_repeat\(4,minmax\(9rem,1fr\)\)_auto\]/);
  assert.match(panel, /placeholder="Buscar por número de pedido"/);
  for (const etiqueta of [
    'Estado de pago: todos', 'Estado de preparación: todos',
    'Estado del pedido: todos', 'Forma de entrega: todos',
  ]) assert.ok(panel.includes(etiqueta));
  for (const id of ['shopify-q', 'shopify-pago', 'shopify-preparacion', 'shopify-estado', 'shopify-entrega']) {
    assert.match(panel, new RegExp(`class="sr-only" for="${id}"`));
  }
});
