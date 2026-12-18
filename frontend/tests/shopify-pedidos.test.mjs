import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

test('Shopify informa una respuesta HTML de la API sin intentar analizarla como JSON', async () => {
  const codigo = (await readFile(new URL('../src/scripts/shopify-pedidos.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace('export function crearPanelShopify', 'function crearPanelShopify');
  const elementos = new Map();
  const avisos = [];
  const contexto = {
    document: {
      querySelector(selector) {
        if (selector === 'meta[name="api-base"]') return { content: '' };
        if (!elementos.has(selector)) elementos.set(selector, {
          hidden: false, textContent: '', addEventListener() {},
        });
        return elementos.get(selector);
      },
    },
    fetch: async () => ({
      status: 200, redirected: false,
      headers: { get: () => 'text/html; charset=utf-8' },
      json: () => { throw new Error('No se debe analizar HTML como JSON'); },
    }),
  };
  vm.runInNewContext(`${codigo}\nglobalThis.panel = crearPanelShopify();`, contexto);
  contexto.panel.abrir('csrf', (mensaje, tipo) => avisos.push({ mensaje, tipo }));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(avisos.length, 1);
  assert.equal(avisos[0].tipo, 'error');
  assert.match(avisos[0].mensaje, /HTTP 200/);
  assert.match(avisos[0].mensaje, /\/api\/v1\/shopify\/tiendas\//);
  assert.match(elementos.get('#shopify-estado-carga').textContent, /frontend y el proxy/);
});
