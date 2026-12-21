import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const PAGINA = new URL('../src/pages/inventarios/resumen.astro', import.meta.url);
const pagina = readFileSync(PAGINA, 'utf8');

const RESULTADOS = [
  { zona: 'Z1', ubicacion: 'ubic-1', ubicacion_codigo: 'U1', producto: 'SKU1', descripcion: 'Jarro',
    a: '5', b: '5', unico: null, contador_a: 'A', contador_b: 'B', contador_unico: null,
    estado: 'coincidente', estado_original: 'coincidente', validado: false },
  { zona: 'Z1', ubicacion: 'ubic-1', ubicacion_codigo: 'U1', producto: 'SKU2', descripcion: 'Taza',
    a: '2', b: '3', unico: null, contador_a: 'A', contador_b: 'B', contador_unico: null,
    estado: 'diferencia', estado_original: 'diferencia', validado: false },
  { zona: 'Z2', ubicacion: 'ubic-2', ubicacion_codigo: 'U2', producto: 'SKU3', descripcion: 'Plato',
    a: null, b: '4', unico: null, contador_a: null, contador_b: 'B', contador_unico: null,
    estado: 'faltante', estado_original: 'faltante', validado: false },
];

async function setup({ zona = 'Z1' } = {}) {
  const elementos = new Map();
  const tablas = [];
  const llamadas = [];
  const element = (selector) => {
    if (!elementos.has(selector)) {
      elementos.set(selector, {
        content: '', textContent: '', value: '', href: '', hidden: false, open: false,
        dataset: {}, listeners: {}, children: [], attributes: {},
        addEventListener(type, callback) { this.listeners[type] = callback; },
        setAttribute(name, value) { this.attributes[name] = value; },
        getAttribute(name) { return this.attributes[name] ?? null; },
        showModal() { this.open = true; },
        close() { this.open = false; },
        replaceChildren(...children) { this.children = children; },
        append(...children) { this.children.push(...children); },
      });
    }
    return elementos.get(selector);
  };
  const response = (data) => ({ ok: true, status: 200,
    headers: { get: () => 'application/json' }, json: async () => data });
  const context = {
    document: {
      readyState: 'complete',
      querySelector: element,
      querySelectorAll: () => [],
      getElementById: id => element(`#${id}`),
      documentElement: { classList: { toggle() {}, contains: () => false } },
      createElement: tag => ({ tag, children: [], listeners: {}, value: '',
        append(...children) { this.children.push(...children); },
        addEventListener(type, handler) { this.listeners[type] = handler; } }),
    },
    localStorage: { getItem: () => null, setItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    matchMedia: () => ({ matches: false }),
    window: { location: { search: `?inventario=inventario-uuid&zona=${zona}`, assign() {} } },
    URL: { createObjectURL: () => 'blob:informe', revokeObjectURL() {} },
    navigator: {},
    URLSearchParams,
    fetch: async (url, options) => {
      llamadas.push({ url, method: options?.method ?? 'GET', body: options?.body });
      if (url.endsWith('/sesion/')) return response({ puede_supervisar_inventario: true, csrf: 'csrf' });
      if (url.includes('/informe.pdf')) {
        return { ok: true, status: 200, headers: { get: () => 'application/pdf' },
          blob: async () => ({ size: 42 }) };
      }
      if (url.endsWith('/validar/')) return response({ validado: true, estado: 'coincidente' });
      if (url.includes('/inventarios/?')) {
        return response({ inventarios: [{ id: 'inventario-uuid', nombre: 'TEST', bodega: '10',
          bodegas: [{ codigo: '10', nombre: 'Principal' }], estado: 'abierto',
          creado_en: '2026-11-17T14:00:00Z' }], hay_mas: false });
      }
      if (url.includes('/inventarios/inventario-uuid/')) {
        return response({ id: 'inventario-uuid', nombre: 'TEST', estado: 'abierto', bodega: '10',
          bodegas: [{ codigo: '10', nombre: 'Principal' }], creado_en: '2026-11-17T14:00:00Z',
          asignaciones: [], resultados: RESULTADOS });
      }
      return response({ inventarios: [], hay_mas: false });
    },
    Tabulator: class {
      constructor(selector, options) {
        this.selector = selector; this.options = options; this.data = []; this.filters = [];
        this.columns = options.columns || [];
        tablas.push(this);
      }
      replaceData(data) { this.data = data; }
      setData(data) { this.data = data; }
      redraw() {}
      setFilter() {}
      on() {}
    },
  };
  context.URL.createObjectURL = () => 'blob:informe';
  vm.createContext(context);
  const codigo = readFileSync(new URL('../src/scripts/inventario-resumen.js', import.meta.url), 'utf8')
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '');
  vm.runInContext(codigo, context);
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
  return { element, tablas, llamadas };
}

function columna(tabla, titulo) {
  return tabla.columns.find((item) => item.title === titulo);
}

test('la página es una ruta propia de resumen y validación por zona', () => {
  assert.match(pagina, /Resumen y validación por zona/);
  assert.match(pagina, /id="summary-zone"/);
  assert.match(pagina, /id="summary-inventory"/);
  assert.match(pagina, /id="validation-table"/);
  assert.match(pagina, /GlobalSidebar inventarios resumen/);
  assert.doesNotMatch(pagina, /id="summary-table"/);
  assert.doesNotMatch(pagina, /Resumen por ubicación/);
});

test('solo se muestra la zona elegida en la tabla de validación', async () => {
  const { element, tablas } = await setup({ zona: 'Z1' });
  assert.equal(element('#summary-zone').value, 'Z1');
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  assert.equal(validacion.data.length, 1);
  assert.equal(validacion.data[0].producto, 'SKU2');
  assert.equal(validacion.data[0].ubicacion_codigo, 'U1');
});

test('la tabla de validación permite elegir qué conteo corresponde', async () => {
  const { tablas } = await setup({ zona: 'Z1' });
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  const accion = columna(validacion, 'Validar conteo').formatter;
  const diferencia = accion({ getData: () => RESULTADOS[1] });
  assert.match(diferencia, /data-accion="validar"[^>]*data-origen="a"/);
  assert.match(diferencia, /data-accion="validar"[^>]*data-origen="b"/);
  assert.match(diferencia, /Usar A \(2\)/);
  assert.match(diferencia, /Usar B \(3\)/);
});

test('validar un resultado pide confirmación y envía el conteo elegido', async () => {
  const { element, llamadas } = await setup({ zona: 'Z1' });
  const boton = { getAttribute: (nombre) => ({
    'data-ubicacion': 'ubic-1', 'data-producto': 'SKU2', 'data-origen': 'b',
  }[nombre]) };
  element('#validation-table').listeners.click({ target: { closest: () => boton } });
  await new Promise((resolve) => setImmediate(resolve));
  // Se abre la confirmación con el lado y la cantidad registrada.
  assert.equal(element('#modal-confirmar').open, true);
  assert.match(element('#confirm-origen').textContent, /Contraparte B/);
  assert.equal(element('#confirm-cantidad').value, '3');
  assert.equal(element('#confirm-registrada').textContent, '3');
  element('#confirm-accept').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  const peticion = llamadas.find((item) => item.url.endsWith('/inventarios/inventario-uuid/validar/'));
  assert.ok(peticion);
  assert.equal(peticion.method, 'POST');
  assert.deepEqual(JSON.parse(peticion.body),
    { ubicacion: 'ubic-1', producto: 'SKU2', origen: 'b', cantidad: '3' });
  assert.match(element('#toast-message').textContent, /coincidente/);
});

test('la cantidad real se puede corregir antes de confirmar', async () => {
  const { element, llamadas } = await setup({ zona: 'Z1' });
  const boton = { getAttribute: (nombre) => ({
    'data-ubicacion': 'ubic-1', 'data-producto': 'SKU2', 'data-origen': 'b',
  }[nombre]) };
  element('#validation-table').listeners.click({ target: { closest: () => boton } });
  await new Promise((resolve) => setImmediate(resolve));
  element('#confirm-cantidad').value = '46';
  element('#confirm-accept').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  const peticion = llamadas.find((item) => item.url.endsWith('/inventarios/inventario-uuid/validar/'));
  assert.deepEqual(JSON.parse(peticion.body),
    { ubicacion: 'ubic-1', producto: 'SKU2', origen: 'b', cantidad: '46' });
});

test('la columna de cantidad real ofrece un input numérico editable', async () => {
  const { tablas } = await setup({ zona: 'Z1' });
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  const cantidad = columna(validacion, 'Cantidad real').formatter;
  const html = cantidad({ getData: () => RESULTADOS[1] });
  assert.match(html, /type="number"/);
  assert.match(html, /data-campo="cantidad"/);
  assert.match(html, /value="2"/);
  const yaValidado = cantidad({ getData: () => ({ ...RESULTADOS[1], validado: true }) });
  assert.match(yaValidado, /disabled/);
});

test('cancelar la confirmación no valida el resultado', async () => {
  const { element, llamadas } = await setup({ zona: 'Z1' });
  const boton = { getAttribute: (nombre) => ({
    'data-ubicacion': 'ubic-1', 'data-producto': 'SKU2', 'data-origen': 'b',
  }[nombre]) };
  element('#validation-table').listeners.click({ target: { closest: () => boton } });
  await new Promise((resolve) => setImmediate(resolve));
  element('#close-confirm').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(llamadas.some((item) => item.url.endsWith('/validar/')), false);
});

test('el informe PDF se descarga solo de la zona elegida', async () => {
  const { element, llamadas } = await setup({ zona: 'Z1' });
  element('#download-report-summary').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  const informe = llamadas.find((item) => item.url.includes('/informe.pdf'));
  assert.ok(informe);
  assert.match(informe.url, /estado=diferencia&zona=Z1/);
  assert.match(element('#toast-message').textContent, /Informe PDF descargado/);
});
