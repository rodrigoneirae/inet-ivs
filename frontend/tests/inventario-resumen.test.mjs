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

async function setup({ zona = 'Z1', resultados = RESULTADOS, storage = {}, search = null,
  sesion = {} } = {}) {
  const elementos = new Map();
  const tablas = [];
  const llamadas = [];
  const store = { ...storage };
  const sessionStorage = {
    getItem: (key) => (key in store ? store[key] : null),
    setItem(key, value) { store[key] = String(value); },
    removeItem(key) { delete store[key]; },
  };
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
    localStorage: { getItem: key => store[key] ?? null, setItem(key, value) { store[key] = value; } },
    sessionStorage,
    matchMedia: () => ({ matches: false }),
    window: { location: { search: search ?? `?inventario=inventario-uuid&zona=${zona}`, assign() {} } },
    URL: { createObjectURL: () => 'blob:informe', revokeObjectURL() {} },
    navigator: {},
    URLSearchParams,
    fetch: async (url, options) => {
      llamadas.push({ url, method: options?.method ?? 'GET', body: options?.body });
      if (url.endsWith('/sesion/')) return response({ puede_supervisar_inventario: true, csrf: 'csrf',
        usuario: 'Supervisor', ...sesion });
      if (url.includes('/informe.pdf')) {
        return { ok: true, status: 200, headers: { get: () => 'application/pdf' },
          blob: async () => ({ size: 42 }) };
      }
      if (url.endsWith('/validar/')) return response({ validado: true, estado: 'coincidente' });
      if (url.endsWith('/validaciones/limpiar/')) return response({ zona: 'Z1', eliminadas: 2 });
      if (url.includes('/inventarios/?')) {
        return response({ inventarios: [{ id: 'inventario-uuid', nombre: 'TEST', bodega: '10',
          bodegas: [{ codigo: '10', nombre: 'Principal' }], estado: 'abierto',
          creado_en: '2026-11-17T14:00:00Z' }], hay_mas: false });
      }
      if (url.includes('/inventarios/inventario-uuid/')) {
        return response({ id: 'inventario-uuid', nombre: 'TEST', estado: 'abierto', bodega: '10',
          bodegas: [{ codigo: '10', nombre: 'Principal' }], creado_en: '2026-11-17T14:00:00Z',
          asignaciones: [], resultados });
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
  return { element, tablas, llamadas, store };
}

function columna(tabla, titulo) {
  return tabla.columns.find((item) => item.title === titulo);
}

test('la página es una ruta propia de resumen y validación por zona', () => {
  assert.match(pagina, /Resumen y validación por zona/);
  assert.match(pagina, /id="summary-zone"/);
  assert.match(pagina, /id="summary-inventory"/);
  assert.match(pagina, /id="coincidentes-table"/);
  assert.match(pagina, /id="validation-table"/);
  assert.match(pagina, /id="faltantes-table"/);
  assert.match(pagina, /id="tab-coincidentes"/);
  assert.match(pagina, /id="tab-no-coincidentes"/);
  assert.match(pagina, /id="tab-faltantes"/);
  assert.match(pagina, /GlobalSidebar inventarios resumen/);
  assert.doesNotMatch(pagina, /id="summary-table"/);
  assert.doesNotMatch(pagina, /Resumen por ubicación/);
});

test('resumen muestra todo el menú permitido y sus iconos', async () => {
  const { element } = await setup({ sesion: {
    puede_ver_pedidos: true, puede_ver_shopify: true, puede_ver_stock: true,
    puede_ver_documentos_inet: true, puede_ver_catalogo_web: true, puede_configurar_usuarios: true,
  } });
  for (const id of ['nav-ecommerce', 'nav-orders', 'nav-shopify', 'nav-stock',
    'nav-documentos-inet', 'nav-catalogo', 'nav-configuracion']) {
    assert.equal(element(`#${id}`).hidden, false, id);
  }
  assert.equal(element('#username').textContent, 'Supervisor');
  for (const icono of ['pedidos', 'stock', 'inventario', 'catalogo', 'candado']) {
    assert.match(pagina, new RegExp(`<symbol id="icon-${icono}"`));
  }
  element('#menu-toggle').listeners.click();
  assert.equal(element('#sidebar').dataset.state, 'open');
  assert.equal(element('#menu-toggle').attributes['aria-expanded'], 'true');
  element('#sidebar-collapse').listeners.click();
  assert.equal(element('#sidebar').dataset.collapsed, 'true');
});

test('resumen oculta secciones sin permiso y no carga inventarios sin supervisión', async () => {
  const { element } = await setup();
  for (const id of ['nav-ecommerce', 'nav-orders', 'nav-shopify', 'nav-stock',
    'nav-documentos-inet', 'nav-catalogo', 'nav-configuracion']) {
    assert.equal(element(`#${id}`).hidden, true, id);
  }
  const sinPermiso = await setup({ sesion: { puede_supervisar_inventario: false } });
  assert.equal(sinPermiso.llamadas.some(({ url }) => url.includes('/inventarios/?')), false);
});

test('los resultados se separan en pestañas de coincidentes, no coincidentes y faltantes', async () => {
  const { element, tablas } = await setup({ zona: 'Z1' });
  assert.equal(element('#summary-zone').value, 'Z1');
  const coincidentes = tablas.find((item) => item.selector === '#coincidentes-table');
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  const faltantes = tablas.find((item) => item.selector === '#faltantes-table');
  // La zona Z1 tiene un coincidente natural (SKU1) y un no coincidente (SKU2).
  // La pestaña Coincidentes muestra solo validados.
  assert.equal(coincidentes.data.length, 0);
  assert.equal(validacion.data.length, 1);
  assert.equal(validacion.data[0].producto, 'SKU2');
  assert.equal(faltantes.data.length, 0);
  assert.equal(element('#tab-coincidentes-count').textContent, '0');
  assert.equal(element('#tab-no-coincidentes-count').textContent, '1');
  assert.equal(element('#tab-faltantes-count').textContent, '0');
});

test('los faltantes de la zona van a su propia pestaña', async () => {
  const { element, tablas } = await setup({ zona: 'Z2' });
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  const faltantes = tablas.find((item) => item.selector === '#faltantes-table');
  assert.equal(validacion.data.length, 0);
  assert.equal(faltantes.data.length, 1);
  assert.equal(faltantes.data[0].producto, 'SKU3');
  assert.equal(element('#tab-faltantes-count').textContent, '1');
});

test('las pestañas cambian el panel visible', async () => {
  const { element } = await setup({ zona: 'Z1' });
  const pestanas = ['tab-coincidentes', 'tab-no-coincidentes', 'tab-faltantes'].map((id) => {
    const tab = element(`#${id}`);
    tab.id = id;
    tab.getAttribute = (nombre) => (nombre === 'aria-controls' ? `panel-${id.replace('tab-', '')}` : null);
    tab.classList = { toggle() {} };
    return tab;
  });
  const grupo = { querySelectorAll: () => pestanas };
  for (const tab of pestanas) tab.closest = () => grupo;
  element('#tab-no-coincidentes').listeners.click();
  assert.equal(element('#panel-no-coincidentes').hidden, false);
  assert.equal(element('#panel-coincidentes').hidden, true);
});

test('la pestaña coincidentes muestra solo validados con columnas bodega/zona/ubicación/producto/descripción/conteo', async () => {
  const resultados = [
    { zona: 'Z1', ubicacion: 'ubic-1', ubicacion_codigo: 'U1', producto: 'SKU1', descripcion: 'Jarro',
      a: '5', b: '5', unico: null, contador_a: 'A', contador_b: 'B', contador_unico: null,
      estado: 'coincidente', estado_original: 'coincidente', validado: false },
    { zona: 'Z1', ubicacion: 'ubic-1', ubicacion_codigo: 'U1', producto: 'SKU2', descripcion: 'Taza',
      a: '2', b: '3', unico: null, contador_a: 'A', contador_b: 'B', contador_unico: null,
      estado: 'coincidente', estado_original: 'diferencia', validado: true,
      cantidad_validada: '3', cantidad_corregida: '4' },
  ];
  const { element, tablas } = await setup({ zona: 'Z1', resultados });
  const coincidentes = tablas.find((item) => item.selector === '#coincidentes-table');
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  assert.equal(
    JSON.stringify(coincidentes.columns.map((c) => c.title)),
    JSON.stringify(['Bodega', 'Zona', 'Ubicación', 'Producto', 'Descripción', 'Conteo']),
  );
  assert.equal(coincidentes.data.length, 1);
  assert.equal(coincidentes.data[0].producto, 'SKU2');
  assert.equal(coincidentes.data[0].bodega_nombre, '10');
  assert.equal(coincidentes.data[0].conteo_validado, '4');
  assert.equal(validacion.data.length, 0);
  assert.equal(element('#tab-coincidentes-count').textContent, '1');
  assert.equal(element('#tab-no-coincidentes-count').textContent, '0');
});

test('el filtro de zona se guarda y se restaura', async () => {
  const { store } = await setup({ zona: 'Z1' });
  assert.equal(store['inet-ivs:inventario-zona-seleccionada'], 'Z1');
  const { element } = await setup({
    search: '?inventario=inventario-uuid',
    storage: { 'inet-ivs:inventario-zona-seleccionada': 'Z1' },
  });
  assert.equal(element('#summary-zone').value, 'Z1');
});

test('la tabla de no coincidentes permite elegir A, B u Otro', async () => {
  const { tablas } = await setup({ zona: 'Z1' });
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  const accion = columna(validacion, 'Validar conteo').formatter;
  const diferencia = accion({ getData: () => RESULTADOS[1] });
  assert.match(diferencia, /data-accion="validar"[^>]*data-origen="a"[^>]*data-modo="conteo"/);
  assert.match(diferencia, /data-accion="validar"[^>]*data-origen="b"[^>]*data-modo="conteo"/);
  assert.match(diferencia, /data-modo="otro"/);
  assert.match(diferencia, />A \(2\)</);
  assert.match(diferencia, />B \(3\)</);
  assert.match(diferencia, />Otro</);
});

test('validar un resultado pide confirmación y envía el conteo elegido', async () => {
  const { element, llamadas } = await setup({ zona: 'Z1' });
  const boton = { getAttribute: (nombre) => ({
    'data-ubicacion': 'ubic-1', 'data-producto': 'SKU2', 'data-origen': 'b', 'data-modo': 'conteo',
  }[nombre]) };
  element('#validation-table').listeners.click({ target: { closest: () => boton } });
  await new Promise((resolve) => setImmediate(resolve));
  // Se abre la confirmación con el lado; sin input de cantidad real.
  assert.equal(element('#modal-confirmar').open, true);
  assert.match(element('#confirm-origen').textContent, /Contraparte B/);
  assert.equal(element('#confirm-registrada').textContent, '3');
  assert.equal(element('#confirm-cantidad-wrap').hidden, true);
  element('#confirm-accept').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  const peticion = llamadas.find((item) => item.url.endsWith('/inventarios/inventario-uuid/validar/'));
  assert.ok(peticion);
  assert.equal(peticion.method, 'POST');
  assert.deepEqual(JSON.parse(peticion.body),
    { ubicacion: 'ubic-1', producto: 'SKU2', origen: 'b' });
  assert.match(element('#toast-message').textContent, /coincidente/);
});

test('el botón Otro permite ingresar una cantidad real entera (puede ser 0)', async () => {
  const { element, llamadas } = await setup({ zona: 'Z1' });
  const boton = { getAttribute: (nombre) => ({
    'data-ubicacion': 'ubic-1', 'data-producto': 'SKU2', 'data-origen': 'a', 'data-modo': 'otro',
  }[nombre]) };
  element('#validation-table').listeners.click({ target: { closest: () => boton } });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(element('#modal-confirmar').open, true);
  assert.equal(element('#confirm-cantidad-wrap').hidden, false);
  assert.equal(element('#confirm-origen-wrap').hidden, false);
  element('#confirm-cantidad').value = '0';
  element('#confirm-origen-select').value = 'b';
  element('#confirm-accept').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  const peticion = llamadas.find((item) => item.url.endsWith('/inventarios/inventario-uuid/validar/'));
  assert.deepEqual(JSON.parse(peticion.body),
    { ubicacion: 'ubic-1', producto: 'SKU2', origen: 'b', cantidad: '0' });
});

test('no coincidentes no muestra columna cantidad real; usa botones A/B/Otro', async () => {
  const { tablas } = await setup({ zona: 'Z1' });
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  assert.equal(columna(validacion, 'Cantidad real'), undefined);
  const titulos = validacion.columns.map((c) => c.title);
  assert.equal(JSON.stringify(titulos), JSON.stringify(['Ubicación', 'Producto', 'Descripción', 'A', 'B', 'Contó', 'Resultado', 'Validar conteo']));
});

test('un faltante se valida desde su propia tabla', async () => {
  const { element, llamadas } = await setup({ zona: 'Z2' });
  const boton = { getAttribute: (nombre) => ({
    'data-ubicacion': 'ubic-2', 'data-producto': 'SKU3', 'data-origen': 'b', 'data-modo': 'conteo',
  }[nombre]) };
  element('#faltantes-table').listeners.click({ target: { closest: () => boton } });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(element('#modal-confirmar').open, true);
  assert.match(element('#confirm-origen').textContent, /Contraparte B/);
  assert.equal(element('#confirm-cantidad-wrap').hidden, true);
  element('#confirm-accept').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  const peticion = llamadas.find((item) => item.url.endsWith('/inventarios/inventario-uuid/validar/'));
  assert.ok(peticion);
  assert.deepEqual(JSON.parse(peticion.body),
    { ubicacion: 'ubic-2', producto: 'SKU3', origen: 'b' });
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

test('el conteo original del capturador se conserva en columnas A/B', async () => {
  const { tablas } = await setup({ zona: 'Z1' });
  const validacion = tablas.find((item) => item.selector === '#validation-table');
  const conteoA = columna(validacion, 'A').formatter;
  const conteoB = columna(validacion, 'B').formatter;
  assert.equal(conteoA({ getValue: () => '2' }), '2');
  assert.equal(conteoB({ getValue: () => '3' }), '3');
});

test('la página pide la sesión en la ruta real de la API', async () => {
  const { llamadas } = await setup({ zona: 'Z1' });
  const sesion = llamadas.find((item) => item.url.endsWith('/sesion/'));
  assert.ok(sesion);
  assert.equal(sesion.url.includes('/api/v1/sesion/'), true);
  assert.equal(llamadas.some((item) => item.url.includes('/inventarios/sesion/')), false);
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

test('borra validaciones de la zona tras confirmar', async () => {
  const { element, llamadas } = await setup({ zona: 'Z1' });
  element('#clear-validations').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(element('#modal-limpiar').open, true);
  assert.equal(element('#clear-zone-label').textContent, 'Z1');
  element('#confirm-clear').listeners.click();
  await new Promise((resolve) => setImmediate(resolve));
  const peticion = llamadas.find((item) => item.url.endsWith('/inventarios/inventario-uuid/validaciones/limpiar/'));
  assert.ok(peticion);
  assert.equal(peticion.method, 'POST');
  assert.deepEqual(JSON.parse(peticion.body), { zona: 'Z1' });
  assert.match(element('#toast-message').textContent, /validaci/);
});
