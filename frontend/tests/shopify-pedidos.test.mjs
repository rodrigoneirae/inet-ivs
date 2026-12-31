import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';
import { aplicarRangoInicial } from '../src/scripts/rango-pedidos.js';

async function codigoPanel() {
  return (await readFile(new URL('../src/scripts/shopify-pedidos.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace("import { aplicarRangoInicial } from './rango-pedidos.js';", '')
    .replace('export function crearPanelShopify', 'function crearPanelShopify');
}

test('Shopify informa una respuesta HTML de la API sin intentar analizarla como JSON', async () => {
  const codigo = await codigoPanel();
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
    window: {},
    aplicarRangoInicial,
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

test('detalle muestra estados, productos, entrega, pago y cliente sin interpretar HTML', async () => {
  const codigo = await codigoPanel();
  const elementos = new Map();
  const tablas = [];
  function elemento() {
    return {
      children: [], listeners: {}, textContent: '', hidden: false,
      append(...hijos) { this.children.push(...hijos); },
      replaceChildren(...hijos) { this.children = hijos; },
      addEventListener(nombre, accion) { this.listeners[nombre] = accion; },
      setAttribute() {},
    };
  }
  const consultar = selector => {
    if (selector === 'meta[name="api-base"]') return { content: '' };
    if (!elementos.has(selector)) elementos.set(selector, elemento());
    return elementos.get(selector);
  };
  const tienda = consultar('#shopify-tienda');
  tienda.replaceChildren = (...opciones) => { tienda.children = opciones; tienda.value = opciones[0]?.value || ''; };
  tienda.append = (...opciones) => {
    tienda.children.push(...opciones);
    tienda.value ||= opciones[0]?.value || '';
  };
  Object.defineProperty(tienda, 'selectedOptions', { get: () => tienda.children.slice(0, 1) });
  const pedido = {
    name: '#123', createdAt: '2026-12-18T12:00:00Z', displayFinancialStatus: 'PAID',
    displayFulfillmentStatus: 'UNFULFILLED', note: '<script>nota</script>',
    shippingAddress: { name: 'Persona', address1: 'Calle sin número', city: 'Santiago' },
    billingAddress: { name: 'Comprador' }, tags: ['VIP'],
    currentTotalPriceSet: { shopMoney: { amount: '1000', currencyCode: 'CLP' } },
    shippingLines: { nodes: [{ title: 'Retiro en tienda' }] },
  };
  const respuesta = (datos) => ({
    ok: true, status: 200, redirected: false,
    headers: { get: () => 'application/json' }, json: async () => datos,
  });
  const contexto = {
    document: { querySelector: consultar, createElement: () => elemento() },
    window: { location: { search: '' } },
    URLSearchParams, FormData: class { *[Symbol.iterator]() {} },
    aplicarRangoInicial,
    Tabulator: class {
      constructor(destino, configuracion) {
        this.destino = destino;
        this.configuracion = configuracion;
        tablas.push(this);
      }
      replaceData() {}
      destroy() { this.destruida = true; }
    },
    fetch: async url => {
      if (url.endsWith('/tiendas/')) return respuesta({ tiendas: [{ uuid: 'tienda-uuid', nombre: 'Yaku' }] });
      if (url.includes('/pedido-uuid/')) return respuesta({
        pedido, aviso: '', aviso_entregas: '', puede_operar: true,
        metacampos: [
          { nombre: 'Line2Orden', valor: '<script>metacampo</script>' },
          { nombre: 'custom.medio_pago', valor: 'Tarjeta' },
        ],
        entregas: [{ tipo: 'Retiro', estado: 'Listo para retirar', ubicacion: 'Tienda',
          accion: 'retiro_completado', destino: 'firma', completa: false }],
        productos: [{ title: '<script>producto</script>', sku: 'SKU-1', quantity: 2,
          image: { url: 'https://cdn.shopify.com/imagen.jpg' },
          originalUnitPriceSet: pedido.currentTotalPriceSet, discountedTotalSet: pedido.currentTotalPriceSet }],
      });
      return respuesta({ pedidos: [{ uuid: 'pedido-uuid', ...pedido }],
        paginacion: { hasNextPage: false, hasPreviousPage: false } });
    },
  };
  vm.runInNewContext(`${codigo}\nglobalThis.panel = crearPanelShopify();`, contexto);
  contexto.panel.abrir('csrf', () => {});
  await new Promise(resolve => setImmediate(resolve));
  const columnaPedido = tablas[0].configuracion.columns[0];
  const boton = columnaPedido.formatter({
    getValue: () => '#123',
    getRow: () => ({ getData: () => ({ uuid: 'pedido-uuid' }) }),
  });
  await boton.listeners.click();
  const arbol = consultar('#shopify-detalle-contenido');
  const textos = [];
  const recorrer = nodo => { textos.push(nodo.textContent); for (const hijo of nodo.children || []) recorrer(hijo); };
  recorrer(consultar('#shopify-detalle-cabecera'));
  recorrer(arbol);
  for (const esperado of ['#123', 'Pagado', 'No preparado', 'Retiro y entrega',
    'Registrar retiro', 'Comprador', 'Dirección de envío', 'Revisión de despacho', '<script>nota</script>',
    'Metacampos', 'Line2Orden', '<script>metacampo</script>', 'custom.medio_pago']) {
    assert.ok(textos.some(valor => valor.includes(esperado)), `Falta ${esperado}`);
  }
  const productoTabla = tablas[1].configuracion;
  assert.equal(productoTabla.responsiveLayout, false);
  assert.equal(productoTabla.layout, 'fitData');
  assert.deepEqual(Array.from(productoTabla.columns, columna => columna.title),
    ['Producto', 'Precio unitario', 'Cantidad', 'Total']);
  const producto = productoTabla.columns[0].formatter({
    getRow: () => ({ getData: () => productoTabla.data[0] }),
  });
  assert.equal(producto.children[1].children[0].textContent, '<script>producto</script>');
  assert.equal(producto.children[1].children[1].textContent, 'SKU-1');
  assert.equal(producto.children[0].referrerPolicy, 'no-referrer');
});

test('Shopify inicia con siete días y conserva el rango aplicado al paginar', async () => {
  const codigo = await codigoPanel();
  const elementos = new Map();
  const peticiones = [];
  const elemento = selector => {
    if (!elementos.has(selector)) elementos.set(selector, {
      value: '', hidden: false, listeners: {}, children: [],
      addEventListener(evento, callback) { this.listeners[evento] = callback; },
      replaceChildren(...hijos) { this.children = hijos; this.value = hijos[0]?.value || ''; },
      append(...hijos) { this.children.push(...hijos); this.value ||= hijos[0]?.value || ''; },
    });
    return elementos.get(selector);
  };
  const respuesta = datos => ({
    ok: true, headers: { get: () => 'application/json' }, json: async () => datos,
  });
  const contexto = {
    document: {
      querySelector: selector => selector === 'meta[name="api-base"]' ? { content: '' } : elemento(selector),
      createElement: () => ({ textContent: '', value: '' }),
    },
    window: { location: { search: '' } },
    aplicarRangoInicial, URLSearchParams,
    FormData: class {
      *[Symbol.iterator]() {
        yield ['desde', elemento('#shopify-desde').value];
        yield ['hasta', elemento('#shopify-hasta').value];
        yield ['pago', elemento('#shopify-pago').value];
      }
    },
    Tabulator: class { replaceData() {} },
    fetch: async url => {
      if (url.endsWith('/tiendas/')) return respuesta({ tiendas: [{ uuid: 'tienda-uuid', nombre: 'Yaku' }] });
      peticiones.push(url);
      return respuesta({ pedidos: [], paginacion: {
        hasNextPage: true, hasPreviousPage: false, endCursor: 'cursor',
      } });
    },
  };
  vm.runInNewContext(`${codigo}\nglobalThis.panel = crearPanelShopify();`, contexto);
  contexto.panel.abrir('csrf', () => {});
  await new Promise(resolve => setImmediate(resolve));
  const desde = elemento('#shopify-desde').value;
  const hasta = elemento('#shopify-hasta').value;
  assert.match(desde, /^\d{4}-\d{2}-\d{2}$/);
  assert.equal((new Date(`${hasta}T12:00:00`) - new Date(`${desde}T12:00:00`)) / 86400000, 6);
  const primera = new URL(peticiones[0], 'http://localhost').searchParams;
  assert.equal(primera.get('desde'), desde);
  assert.equal(primera.get('hasta'), hasta);
  elemento('#shopify-desde').value = '2026-11-01';
  elemento('#shopify-hasta').value = '2026-11-30';
  elemento('#shopify-pago').value = 'paid';
  elemento('#shopify-filtros').listeners.submit({ preventDefault() {} });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(new URL(peticiones.at(-1), 'http://localhost').searchParams.get('refrescar'), '1');
  elemento('#shopify-desde').value = '2026-11-05';
  elemento('#shopify-siguiente').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  const siguiente = new URL(peticiones.at(-1), 'http://localhost').searchParams;
  assert.equal(siguiente.get('desde'), '2026-11-01');
  assert.equal(siguiente.get('hasta'), '2026-11-30');
  assert.equal(siguiente.get('pago'), 'paid');
  assert.equal(siguiente.get('after'), 'cursor');
  assert.equal(siguiente.has('refrescar'), false);
});
