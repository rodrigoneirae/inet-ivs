import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const CONFIGURACION = {
  inventario: 'inventario-uuid',
  inventario_nombre: 'TEST',
  bodega: '10',
  bodega_nombre: 'Principal',
  zona: 'Z1',
  zona_nombre: 'Zona norte',
  operador: 'Equipo',
  usuario: 'Equipo',
  tipo: 'a',
  tipo_nombre: 'Parte A',
  turno: 'turno-uuid',
};

function textoDe(elemento) {
  let texto = elemento.textContent || '';
  for (const hijo of elemento.children || []) texto += ` ${textoDe(hijo)}`;
  return texto;
}

async function setup({ seleccionar = true, finalizado = false, estado = 'abierto', sesion = '', resultados = null,
  asignaciones = null, corteTomado = true, confirmar = true } = {}) {
  const elementos = new Map();
  const tablas = [];
  const almacenSesion = new Map();
  if (sesion) almacenSesion.set('inet-ivs:inventario-seleccionado', sesion);
  const element = selector => {
    if (!elementos.has(selector)) {
      elementos.set(selector, {
        content: '', textContent: '', value: '', href: '', hidden: false, dataset: {}, listeners: {}, children: [],
        addEventListener(type, callback) { this.listeners[type] = callback; },
        setAttribute() {},
        replaceChildren(...children) { this.children = children; },
        append(...children) { this.children.push(...children); },
        reset() { this.resetCalled = true; },
      });
    }
    return elementos.get(selector);
  };
  for (const pares of [
    [['tab-analisis', 'panel-analisis'], ['tab-corte', 'panel-corte'], ['tab-resumen', 'panel-resumen'],
      ['tab-capturadores', 'panel-capturadores']],
  ]) {
    const tabs = pares.map(([id, panel]) => {
      const tab = element(`#${id}`);
      tab.id = id;
      tab.getAttribute = () => panel;
      tab.classList = { toggle() {} };
      return tab;
    });
    const grupo = { querySelectorAll: () => tabs };
    for (const tab of tabs) tab.closest = () => grupo;
  }
  element('#panel-capturadores').hidden = true;
  element('#panel-analisis').hidden = true;
  element('#panel-corte').hidden = true;
  element('#panel-resumen').hidden = true;
  const response = data => ({ ok: true, status: 200,
    headers: { get: () => 'application/json' }, json: async () => data });
  const llamadas = [];
  let tomado = corteTomado;
  const context = {
    document: {
      readyState: 'complete',
      querySelector: element,
      querySelectorAll: () => [],
      getElementById: id => element(`#${id}`),
      documentElement: { classList: { toggle() {}, contains: () => false } },
      createElement: tag => ({ tag, children: [], listeners: {}, value: '',
        append(...children) { this.children.push(...children); },
        replaceChildren(...children) { this.children = children; },
        setAttribute(name, value) { this[name] = value; },
        addEventListener(type, handler) { this.listeners[type] = handler; } }),
    },
    localStorage: { getItem: () => null, setItem() {} },
    sessionStorage: {
      getItem: (key) => almacenSesion.get(key) ?? null,
      setItem: (key, value) => almacenSesion.set(key, String(value)),
      removeItem: (key) => almacenSesion.delete(key),
    },
    matchMedia: () => ({ matches: false }),
    window: { location: { assign() {} } },
    URL: { createObjectURL: () => 'blob:informe', revokeObjectURL() {} },
    URLSearchParams,
    navigator: {},
    confirm: () => confirmar,
    FormData: class { constructor() { return new Map([['nombre', 'TEST'], ['bodega', '10']]); } },
    Tabulator: class {
      constructor(selector, options) {
        this.selector = selector; this.options = options; this.data = []; this.filters = [];
        this.headerFilters = []; this.listeners = {}; tablas.push(this);
      }
      replaceData(data) { this.data = data; }
      setData(data) { this.data = data; }
      addData(data) { this.data.push(...data); }
      redraw(force) { this.redraws = this.redraws || []; this.redraws.push(force); }
      getData(tipo) { return tipo === 'active' && this.filters.length ? this.data.filter(this.filters[0]) : this.data; }
      setFilter(campo, _tipo, valor) {
        this.filters = [typeof campo === 'function' ? campo : (row) => row[campo] === valor];
      }
      clearFilter() { this.filters = []; }
      getHeaderFilters() { return this.headerFilters; }
      clearHeaderFilter() { this.headerFilters = []; this.listeners.dataFiltered?.(); }
      on(name, listener) { this.listeners[name] = listener; }
    },
    QRCode: { async toCanvas(canvas, content) { canvas.scannedContent = content; } },
    fetch: async (url, options) => {
      llamadas.push({ url, method: options?.method ?? 'GET', body: options?.body });
      if (url.endsWith('/sesion/')) return response({ puede_supervisar_inventario: true, csrf: 'csrf', usuario: 'sup' });
      if (url.includes('/informat/bodegas/')) return response({ bodegas: [{ codigo: '10', nombre: 'Principal' }], hay_mas: false });
      if (url.includes('/capturadores/') && url.endsWith('/qr/')) {
        return response({ contenido_qr: JSON.stringify({ v: 1, codigo: 'codigo-de-prueba', ...CONFIGURACION }),
          configuracion: CONFIGURACION, vence_en: '2026-01-01T00:00:00Z' });
      }
      if (url.includes('/capturadores/') && url.endsWith('/eliminar/')) return response({ eliminado: true });
      if (url.includes('/capturadores/crear/')) return response({ id: 'device-uuid', nombre: 'Equipo' });
      if (url.includes('/capturadores/')) {
        return response({ capturadores: [
          {
            id: 'device-uuid', nombre: 'Equipo', inventario: 'inventario-uuid', activo: true, vinculado: false,
            turnos: [{ ...CONFIGURACION, finalizado, inventario_estado: estado }],
          },
          { id: 'otro-device', nombre: 'Ajeno', inventario: 'otro-inventario', activo: true,
            vinculado: false, turnos: [] },
        ] });
      }
      if (url.includes('/asignaciones/') && url.endsWith('/turno/')) {
        return response({ id: 'turno-uuid', zona: 'Z2', tipo: 'a', turnos_movidos: 1 });
      }
      if (url.includes('/asignaciones/') && url.endsWith('/reabrir/')) {
        return response({ reabierto: true, finalizado: false });
      }
      if (url.includes('/informe.pdf')) {
        return { ok: true, status: 200, headers: { get: () => 'application/pdf' },
          blob: async () => ({ size: 42 }) };
      }
      if (url.endsWith('/validar/')) return response({ validado: true, estado: 'coincidente' });
      if (url.endsWith('/corte/tomar/')) {
        tomado = true;
        return response({ tomado_en: '2026-12-22T12:00:00Z' });
      }
      if (url.includes('/corte/?pagina=1')) {
        const filtros = new URL(url, 'http://localhost').searchParams;
        const coincide = (!filtros.has('linea') || filtros.get('linea') === 'ALLEGRA HERMETICOS')
          && (!filtros.has('buscar') || ['Jarro', 'SKU1'].some((texto) => texto.toLowerCase().includes(filtros.get('buscar').toLowerCase())));
        return response({ tomado_en: tomado ? '2026-12-22T12:00:00Z' : null,
          lineas_disponibles: tomado ? ['', 'ALLEGRA HERMETICOS', 'CASA'] : [],
          periodo: { anio: 2026, mes: 12 }, hay_mas: tomado && !filtros.has('linea') && !filtros.has('buscar'),
        lineas: tomado && coincide ? [{ bodega_nombre: 'Principal', linea: 'ALLEGRA HERMETICOS', producto: 'SKU1',
          descripcion: 'Jarro', precio_costo: '681.1550', stock: '-1.000', conteo: '10.000',
          diferencia: '11.000', costo_corte: '-681.1550000', costo_conteo: '6811.5500000',
          dif_costo: '7492.7050000' }] : [] });
      }
      if (url.includes('/corte/?pagina=2')) return response({ tomado_en: '2026-12-22T12:00:00Z',
        periodo: { anio: 2026, mes: 12 }, hay_mas: false,
        lineas: [{ bodega_nombre: 'Principal', linea: 'CASA', producto: 'SKU2',
          descripcion: 'Vaso', precio_costo: null, stock: '0.000', conteo: '0' }] });
      if (url.includes('/inventarios/123e4567-e89b-12d3-a456-426614174000/')) {
        return response({ id: '123e4567-e89b-12d3-a456-426614174000', nombre: 'Recordado',
          estado: 'abierto', bodega: '10', bodega_nombre: 'Principal',
          creado_en: '2026-11-17T14:00:00Z', asignaciones: [], resultados: [] });
      }
      if (url.includes('/inventarios/crear/')) return response({ id: 'inventario-uuid' });
      if (url.includes('/inventarios/inventario-uuid/')) {
        return response({ id: 'inventario-uuid', nombre: 'TEST', estado, bodega: '10',
          bodega_nombre: 'Principal', creado_en: '2026-11-17T14:00:00Z',
          asignaciones: asignaciones ?? [{ id: 'turno-uuid', zona: 'Z1', tipo: 'a', usuario: 'Equipo',
            capturador: 'device-uuid', finalizado }],
          resultados: resultados ?? [{ zona: 'Z1', ubicacion_codigo: 'U1', producto: 'SKU1',
            descripcion: 'Jarro cervecero', a: '55.000', b: null, unico: null,
            contador_a: 'Equipo', contador_b: null, contador_unico: null, estado: 'pendiente' }] });
      }
      if (url.includes('/inventarios/?')) {
        return response({ inventarios: [{ id: 'inventario-uuid', nombre: 'TEST', bodega: '10',
          bodega_nombre: 'Principal', estado: 'abierto', creado_en: '2026-11-17T14:00:00Z' }], hay_mas: false });
      }
      return response({ inventarios: [], hay_mas: false });
    },
  };
  context.window.requestAnimationFrame = (callback) => { callback(); return 1; };
  context.window.addEventListener = () => {};
  context.window.ResizeObserver = class {
    constructor(callback) { this.callback = callback; context.window.__resizeObserver = this; }
    observe() {}
  };
  const script = (await readFile(new URL('../src/scripts/inventarios.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace("import QRCode from 'qrcode';", '');
  vm.runInNewContext(script, context);
  await new Promise(resolve => setImmediate(resolve));
  if (seleccionar) {
    element('#inventory-select').listeners.change({ target: { value: 'inventario-uuid' } });
    await new Promise(resolve => setImmediate(resolve));
  }
  return { element, llamadas, tablas, almacenSesion, ventana: context.window };
}

function columna(tabla, titulo) {
  return tabla.options.columns.find((item) => item.title === titulo);
}

test('Corte carga foto paginada, conserva negativos y permite repetir la toma', async () => {
  const { element, llamadas, tablas } = await setup();
  element('#tab-corte').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  const tabla = tablas.find(item => item.selector === '#corte-table');
  assert.equal(tabla.data[0].stock, '-1.000');
  assert.equal(tabla.data[0].conteo, '10.000');
  assert.ok(columna(tabla, 'Precio costo'));
  assert.ok(columna(tabla, 'Conteo'));
  for (const titulo of ['Diferencia', 'Costo corte', 'Costo conteo', 'Dif. costo']) {
    assert.ok(columna(tabla, titulo));
  }
  assert.equal(tabla.data[0].dif_costo, '7492.7050000');
  assert.match(columna(tabla, 'Diferencia').formatter({ getValue: () => '-2.000' }), /text-red-600/);
  assert.equal(columna(tabla, 'Dif. costo').formatter({ getValue: () => '0.0000000' }), '0');
  assert.equal(element('#take-cut').hidden, false);
  assert.equal(element('#take-cut').disabled, false);
  element('#more-cut').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(tabla.data.length, 2);
  assert.equal(element('#more-cut').hidden, true);
  element('#tab-analisis').listeners.click();
  element('#tab-corte').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(llamadas.filter(item => item.url.includes('/corte/?pagina=1')).length, 2);
  assert.equal(llamadas.filter(item => item.url.includes('/corte/tomar/')).length, 0);
});

test('Tomar corte guarda mediante POST y mantiene el botón disponible', async () => {
  const { element, llamadas, tablas } = await setup({ corteTomado: false });
  element('#tab-corte').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(element('#take-cut').hidden, false);
  await element('#take-cut').listeners.click();
  assert.equal(llamadas.filter(item => item.url.endsWith('/corte/tomar/') && item.method === 'POST').length, 1);
  assert.equal(element('#take-cut').hidden, false);
  assert.equal(element('#take-cut').disabled, false);
  assert.equal(tablas.find(item => item.selector === '#corte-table').data[0].producto, 'SKU1');
});

test('repetir corte exige confirmación y envía la intención explícita', async () => {
  const { element, llamadas } = await setup();
  element('#tab-corte').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  await element('#take-cut').listeners.click();
  assert.equal(llamadas.filter(item => item.url.endsWith('/corte/tomar/')).length, 1);
  assert.deepEqual(JSON.parse(llamadas.find(item => item.url.endsWith('/corte/tomar/')).body),
    { confirmar_reemplazo: true });
  assert.equal(element('#take-cut').disabled, false);
  const cancelado = await setup({ confirmar: false });
  cancelado.element('#tab-corte').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  await cancelado.element('#take-cut').listeners.click();
  assert.equal(cancelado.llamadas.filter(item => item.url.endsWith('/corte/tomar/')).length, 0);
});

test('corte cerrado muestra el botón deshabilitado', async () => {
  const { element, llamadas } = await setup({ estado: 'cerrado' });
  element('#tab-corte').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(element('#take-cut').hidden, false);
  assert.equal(element('#take-cut').disabled, true);
  await element('#take-cut').listeners.click();
  assert.equal(llamadas.filter(item => item.url.endsWith('/corte/tomar/')).length, 0);
});

test('línea de Tabulator y búsqueda general filtran en servidor y reinician página', async () => {
  const { element, llamadas, tablas } = await setup();
  const tabla = tablas.find(item => item.selector === '#corte-table');
  const select = columna(tabla, 'Línea').headerFilter(null, null, (value) => {
    tabla.headerFilters = value ? [{ field: 'linea', value }] : [];
    tabla.listeners.dataFiltered();
  });
  assert.equal(select.tag, 'select');
  assert.equal(select['aria-label'], 'Filtrar línea del corte');
  element('#tab-corte').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(select.children.map(item => item.textContent),
    ['Todas las líneas', 'Sin línea', 'ALLEGRA HERMETICOS', 'CASA']);
  select.value = 'ALLEGRA HERMETICOS';
  select.listeners.change();
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(llamadas.some(item => item.url.includes('linea=ALLEGRA+HERMETICOS')));
  assert.equal(tabla.data.length, 1);
  element('#corte-search').listeners.input({ target: { value: ' SKU1 ' } });
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(llamadas.some(item => item.url.includes('linea=ALLEGRA+HERMETICOS') && item.url.includes('buscar=SKU1')));
  assert.equal(tabla.data[0].producto, 'SKU1');
  assert.equal(element('#more-cut').hidden, true);
  element('#corte-search').listeners.input({ target: { value: 'inexistente' } });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(tabla.data.length, 0);
  select.value = '';
  select.listeners.change();
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(llamadas.some(item => item.url.includes('buscar=inexistente') && !item.url.includes('linea=')));
});

function accionar(element, atributos) {
  const boton = { getAttribute: (nombre) => atributos[nombre] };
  element('#device-table').listeners.click({ target: { closest: () => boton } });
}

async function esperar() {
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
}

test('el selector muestra inventarios y carga sus conteos en toda la vista', async () => {
  const { element, tablas, llamadas } = await setup({ seleccionar: false });
  assert.equal(element('#inventory-count').textContent, '1');
  assert.match(textoDe(element('#inventory-select')), /TEST/);
  assert.match(textoDe(element('#inventory-select')), /Stock: 10/);
  assert.equal(element('#detail-empty').hidden, false);
  element('#inventory-select').listeners.change({ target: { value: 'inventario-uuid' } });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(element('#inventory-select').value, 'inventario-uuid');
  assert.equal(element('#detail-content').hidden, false);
  assert.equal(element('#tab-capturadores').disabled, false);
  assert.equal(element('#panel-capturadores').hidden, true);
  assert.equal(element('#panel-analisis').hidden, false);
  assert.equal(element('#vista-inventarios').hidden, false);
  assert.ok(llamadas.some(item => item.url.endsWith('/inventarios/inventario-uuid/')));
  const analisis = tablas.find(item => item.selector === '#analysis-table');
  assert.equal(analisis.data[0].descripcion, 'Jarro cervecero');
  assert.equal(columna(analisis, 'Descripción').field, 'descripcion');
  assert.equal(analisis.data[0].contadores, 'A: Equipo');
  assert.equal(columna(analisis, 'Contó').formatter, 'plaintext');
});

test('nuevo inventario envía todas las bodegas elegidas para stock', async () => {
  const { element, llamadas } = await setup();
  element('#inventory-name').value = 'Ciclo';
  element('#inventory-warehouse').selectedOptions = [{ value: '10' }, { value: '20' }];
  await element('#create-inventory').listeners.submit({ preventDefault() {} });
  const creacion = llamadas.find((item) => item.url.endsWith('/inventarios/crear/'));
  assert.deepEqual(JSON.parse(creacion.body), {
    nombre: 'Ciclo', bodegas: ['10', '20'],
  });
});

test('Capturadores y Análisis A/B son las pestañas internas del inventario', async () => {
  const { element } = await setup();
  element('#vista-inventarios').hidden = false;
  assert.equal(element('#panel-analisis').hidden, false);
  assert.equal(element('#panel-capturadores').hidden, true);
  element('#tab-capturadores').listeners.click();
  assert.equal(element('#vista-inventarios').hidden, false);
  assert.equal(element('#panel-capturadores').hidden, false);
  assert.equal(element('#panel-analisis').hidden, true);
  element('#tab-analisis').listeners.click();
  assert.equal(element('#panel-capturadores').hidden, true);
  assert.equal(element('#panel-analisis').hidden, false);
});

test('recargar un inventario no cambia una pestaña elegida manualmente', async () => {
  const { element } = await setup({ seleccionar: false });
  element('#inventory-select').listeners.change({ target: { value: 'inventario-uuid' } });
  await new Promise(resolve => setImmediate(resolve));
  element('#tab-capturadores').listeners.click();
  assert.equal(element('#panel-capturadores').hidden, false);
  element('#detail-close').listeners.click();
  await esperar();
  assert.equal(element('#panel-capturadores').hidden, false);
  assert.equal(element('#panel-analisis').hidden, true);
});

test('el análisis muestra enteros sin ceros decimales y conserva fracciones', async () => {
  const { tablas } = await setup();
  const tabla = tablas.find((item) => item.selector === '#analysis-table');
  for (const titulo of ['A', 'B', 'Único']) {
    const formato = columna(tabla, titulo).formatter;
    assert.equal(formato({ getValue: () => '55.000' }), '55');
    assert.equal(formato({ getValue: () => '12.500' }), '12.5');
    assert.equal(formato({ getValue: () => null }), '—');
  }
});

test('los capturadores se listan con zona, tipo y estado separados', async () => {
  const { tablas, element } = await setup();
  const tabla = tablas.find((item) => item.selector === '#device-table');
  assert.ok(tabla);
  assert.equal(tabla.data.length, 1);
  assert.equal(element('#tab-capturadores-count').textContent, '1');
  const fila = tabla.data[0];
  assert.equal(fila.nombre, 'Equipo');
  assert.equal(fila.turnos[0].zona, 'Z1');
  assert.equal(fila.turnos[0].tipo, 'a');
  const zonas = columna(tabla, 'Zona').formatter({ getValue: () => fila.zonas });
  const tipos = columna(tabla, 'Tipo').formatter({ getValue: () => fila.tipos });
  const estados = columna(tabla, 'Estado del conteo').formatter({ getValue: () => fila.estadosConteo });
  assert.match(zonas, /Z1/);
  assert.match(tipos, /Parte A/);
  assert.match(estados, /En curso/);
});

test('el operador reúne su estado y la vinculación sin columnas extra', async () => {
  const { tablas } = await setup();
  const tabla = tablas.find((item) => item.selector === '#device-table');
  assert.equal(columna(tabla, 'Estado'), undefined);
  assert.equal(columna(tabla, 'Vinculación'), undefined);
  const operador = columna(tabla, 'Operador');
  const fila = tabla.data[0];
  const html = operador.formatter({ getRow: () => ({ getData: () => ({ ...fila, vinculado: true }) }) });
  assert.match(html, /Equipo/);
  assert.match(html, /Activo/);
  assert.match(html, /Vinculación emitida/);
  const sinVincular = operador.formatter({ getRow: () => ({ getData: () => ({ ...fila, vinculado: false, activo: false }) }) });
  assert.match(sinVincular, /Revocado/);
  assert.match(sinVincular, /Sin vincular/);
  assert.doesNotMatch(sinVincular, /data-accion="qr"/);
});

test('la tabla de capturadores usa iconos accesibles y cabe sin colapsar a 1333 px', async () => {
  const { tablas } = await setup({ finalizado: true });
  const tabla = tablas.find((item) => item.selector === '#device-table');
  assert.equal(tabla.options.layout, 'fitColumns');
  assert.equal(tabla.options.responsiveLayout, 'collapse');
  assert.equal(tabla.options.responsiveLayoutCollapseStartOpen, false);
  const colapso = tabla.options.columns.find((item) => item.formatter === 'responsiveCollapse');
  assert.ok(colapso);
  assert.equal(colapso.responsive, 0);
  assert.equal(columna(tabla, 'Operador').responsive, 0);
  assert.equal(columna(tabla, 'Acciones').responsive, 1);
  const base = tabla.options.columns
    .filter((item) => item.field)
    .reduce((total, item) => total + (item.width ?? item.minWidth ?? 0), 0);
  assert.ok(base <= 720, `ancho base ${base}px debe dejar margen a 1333×768`);
  const acciones = columna(tabla, 'Acciones').formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  for (const [accion, icono] of [['reabrir', 'icon-reabrir'], ['editar', 'icon-editar'],
    ['revocar', 'icon-revocar'], ['eliminar', 'icon-eliminar']]) {
    assert.match(acciones, new RegExp(`data-accion="${accion}"[^>]*aria-label="[^"]+"`));
    assert.match(acciones, new RegExp(`data-accion="${accion}"[^>]*title="[^"]+"`));
    assert.match(acciones, new RegExp(`href="#${icono}"`));
  }
  assert.match(acciones, /class="table-action is-primary"[^>]*data-accion="reabrir"/);
  assert.match(acciones, /class="table-action is-warning"[^>]*data-accion="revocar"/);
  assert.match(acciones, /class="table-action is-danger"[^>]*data-accion="eliminar"/);
  const operador = columna(tabla, 'Operador').formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  assert.match(operador, /data-accion="qr"[^>]*aria-label="Generar QR de Equipo"/);
  assert.match(operador, /class="table-action is-primary"[^>]*data-accion="qr"/);
});

test('la tabla de capturadores se redibuja cuando cambia su ancho disponible', async () => {
  const { tablas, ventana } = await setup();
  const tabla = tablas.find((item) => item.selector === '#device-table');
  const observador = ventana.__resizeObserver;
  assert.ok(observador);
  observador.callback([{ contentRect: { width: 320 } }]);
  assert.deepEqual(tabla.redraws, [true]);
  observador.callback([{ contentRect: { width: 320 } }]);
  assert.deepEqual(tabla.redraws, [true]);
});

test('el QR queda junto al operador para seguir visible en pantallas pequeñas', async () => {
  const { tablas } = await setup();
  const tabla = tablas.find((item) => item.selector === '#device-table');
  const operador = columna(tabla, 'Operador');
  const qr = operador.formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  assert.equal(operador.responsive, 0);
  assert.match(qr, /Equipo/);
  const acciones = columna(tabla, 'Acciones').formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  assert.match(qr, /data-accion="qr"/);
  assert.doesNotMatch(acciones, /data-accion="qr"/);
  assert.match(acciones, /data-accion="editar"/);
  assert.match(acciones, /data-accion="revocar"/);
  assert.match(acciones, /data-accion="eliminar"/);
});

test('un capturador revocado no ofrece QR ni edición de turnos', async () => {
  const { tablas } = await setup();
  const tabla = tablas.find((item) => item.selector === '#device-table');
  const revocado = { ...tabla.data[0], activo: false };
  const qr = columna(tabla, 'Operador').formatter({ getRow: () => ({ getData: () => revocado }) });
  const html = columna(tabla, 'Acciones').formatter({ getRow: () => ({ getData: () => revocado }) });
  assert.doesNotMatch(qr, /data-accion="qr"/);
  assert.doesNotMatch(html, /data-accion="editar"/);
  assert.doesNotMatch(html, /data-accion="revocar"/);
  assert.match(html, /data-accion="eliminar"/);
});

test('el buscador filtra por operador, bodega, zona o inventario', async () => {
  const { element, tablas } = await setup();
  const tabla = tablas.find((item) => item.selector === '#device-table');
  const buscador = element('#device-search');
  buscador.listeners.input({ target: { value: 'Z1' } });
  assert.equal(tabla.getData('active').length, 1);
  buscador.listeners.input({ target: { value: 'Z9' } });
  assert.equal(tabla.getData('active').length, 0);
  buscador.listeners.input({ target: { value: '' } });
  assert.equal(tabla.getData('active').length, 1);
});

test('la tabla ofrece revocar y eliminar el capturador', async () => {
  const { tablas } = await setup();
  const tabla = tablas.find((item) => item.selector === '#device-table');
  const html = columna(tabla, 'Acciones').formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  assert.match(html, /data-accion="revocar"/);
  assert.match(html, /data-accion="eliminar"/);
});

test('registrar un capturador envía inventario, zona y tipo', async () => {
  const { element, llamadas } = await setup();
  element('#device-name').value = 'Nuevo';
  element('#device-inventory').value = 'inventario-uuid';
  element('#device-zone').value = 'Z1';
  element('#device-type').value = 'b';
  await element('#create-device').listeners.submit({ preventDefault() {} });
  await new Promise(resolve => setImmediate(resolve));
  const llamada = llamadas.find(item => item.url.includes('/capturadores/crear/'));
  assert.deepEqual(JSON.parse(llamada.body),
    { nombre: 'Nuevo', inventario: 'inventario-uuid', zona: 'Z1', tipo: 'b' });
});

test('el modal de alta propone la zona y el tipo que faltan en el inventario', async () => {
  const { element } = await setup();
  element('#open-device-modal').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(element('#device-inventory').value, 'inventario-uuid');
  assert.equal(element('#device-zone').value, 'Z1');
  assert.equal(element('#device-type').value, 'b');
  assert.match(element('#device-hint').textContent, /Contraparte B/);
});

test('el modal de alta permite elegir otra zona aunque la actual ya tenga A y B', async () => {
  const asignaciones = [
    { id: 'turno-a', zona: 'Z1', tipo: 'a', usuario: 'Rodrigo', capturador: 'device-uuid', finalizado: true },
    { id: 'turno-b', zona: 'Z1', tipo: 'b', usuario: 'Victor', capturador: 'device-2', finalizado: true },
  ];
  const { element } = await setup({ asignaciones });
  element('#open-device-modal').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  // La zona con A y B queda completa, pero el botón sigue disponible.
  assert.match(element('#device-hint').textContent, /La contraprova de la zona Z1 está completa/);
  assert.match(element('#device-hint').textContent, /Elige otra zona/);
  assert.equal(element('#create-device button[type="submit"]').disabled, false);
  // Al elegir otra zona se propone el tipo disponible en ella.
  element('#device-zone').value = 'Z2';
  element('#device-zone').listeners.change({ target: { value: 'Z2' } });
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(element('#device-type').value, 'a');
  assert.match(element('#device-hint').textContent, /zona Z2 y el tipo Parte A/);
  assert.equal(element('#create-device button[type="submit"]').disabled, false);
});

test('eliminar un capturador llama a la API y recarga la tabla', async () => {
  const { element, llamadas } = await setup();
  accionar(element, { 'data-accion': 'eliminar', 'data-id': 'device-uuid' });
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  const peticion = llamadas.find((llamada) => llamada.url.endsWith('/eliminar/'));
  assert.ok(peticion);
  assert.equal(peticion.method, 'POST');
});

test('generar el QR por turno pide el turno exacto y muestra la configuración', async () => {
  const { element, llamadas } = await setup();
  accionar(element, { 'data-accion': 'qr', 'data-capturador': 'device-uuid',
    'data-turno': 'turno-uuid', 'data-inventario': 'inventario-uuid' });
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  const peticion = llamadas.find((llamada) => llamada.url.endsWith('/qr/'));
  assert.ok(peticion);
  assert.equal(peticion.method, 'POST');
  const cuerpo = JSON.parse(peticion.body);
  assert.equal(cuerpo.inventario, 'inventario-uuid');
  assert.equal(cuerpo.asignacion, 'turno-uuid');
  assert.equal(element('#qr-operador').textContent, 'Equipo');
  assert.equal(element('#qr-bodega').textContent, '10 · Principal');
  assert.equal(element('#qr-zona').textContent, 'Z1 · Zona norte');
  assert.equal(element('#qr-tipo').textContent, 'Parte A');
  assert.match(element('#pairing-content').value, /codigo-de-prueba/);
});

test('editar un turno abre el modal con la zona y el tipo actuales', async () => {
  const { element } = await setup();
  accionar(element, { 'data-accion': 'editar', 'data-turno': 'turno-uuid',
    'data-zona': 'Z1', 'data-tipo': 'a', 'data-inventario': 'inventario-uuid' });
  assert.equal(element('#turn-id').value, 'turno-uuid');
  assert.equal(element('#turn-zone').value, 'Z1');
  assert.equal(element('#turn-type').value, 'a');
});

test('el modal de turno guarda la zona y el tipo nuevos', async () => {
  const { element, llamadas } = await setup();
  element('#turn-id').value = 'turno-uuid';
  element('#turn-zone').value = 'Z2';
  element('#turn-type').value = 'b';
  await element('#turn-form').listeners.submit({ preventDefault() {} });
  await new Promise(resolve => setImmediate(resolve));
  const peticion = llamadas.find((llamada) => llamada.url.endsWith('/turno/'));
  assert.ok(peticion);
  const cuerpo = JSON.parse(peticion.body);
  assert.equal(cuerpo.zona, 'Z2');
  assert.equal(cuerpo.tipo, 'b');
});

test('registrar un capturador mantiene la referencia del formulario', async () => {
  const { element } = await setup();
  const form = element('#create-device');
  await form.listeners.submit({ preventDefault() {} });
  assert.equal(form.resetCalled, true);
  assert.match(element('#toast-message').textContent, /registrado/);
});

test('un turno en curso o en inventario cerrado no ofrece Reabrir', async () => {
  const enCurso = await setup();
  let tabla = enCurso.tablas.find((item) => item.selector === '#device-table');
  let html = columna(tabla, 'Acciones').formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  assert.doesNotMatch(html, /data-accion="reabrir"/);
  const cerrado = await setup({ finalizado: true, estado: 'cerrado' });
  tabla = cerrado.tablas.find((item) => item.selector === '#device-table');
  html = columna(tabla, 'Acciones').formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  assert.doesNotMatch(html, /data-accion="reabrir"/);
});

test('la tabla de capturadores permite reabrir un turno finalizado y recarga el inventario', async () => {
  const { element, tablas, llamadas } = await setup({ finalizado: true });
  const tabla = tablas.find((item) => item.selector === '#device-table');
  const html = columna(tabla, 'Acciones').formatter({ getRow: () => ({ getData: () => tabla.data[0] }) });
  assert.match(html, /data-accion="reabrir"/);
  const antes = llamadas.filter((item) => item.url.endsWith('/inventarios/inventario-uuid/')).length;
  accionar(element, { 'data-accion': 'reabrir', 'data-turno': 'turno-uuid', 'data-inventario': 'inventario-uuid' });
  await esperar();
  const peticion = llamadas.find((item) => item.url.endsWith('/asignaciones/turno-uuid/reabrir/'));
  assert.ok(peticion);
  assert.equal(peticion.method, 'POST');
  assert.match(element('#toast-message').textContent, /Conteo reabierto/);
  assert.match(element('#toast-message').textContent, /Actualizar conteos/);
  assert.ok(llamadas.filter((item) => item.url.endsWith('/inventarios/inventario-uuid/')).length > antes);
});

test('la web guarda en la sesión el último inventario seleccionado', async () => {
  const { element, almacenSesion } = await setup({ seleccionar: false });
  element('#inventory-select').listeners.change({ target: { value: 'inventario-uuid' } });
  await esperar();
  assert.equal(almacenSesion.get('inet-ivs:inventario-seleccionado'), 'inventario-uuid');
  element('#inventory-select').listeners.change({ target: { value: '' } });
  assert.equal(almacenSesion.has('inet-ivs:inventario-seleccionado'), false);
});

test('al recargar recupera el inventario guardado en la sesión', async () => {
  const recordado = '123e4567-e89b-12d3-a456-426614174000';
  const { element, llamadas } = await setup({ seleccionar: false, sesion: recordado });
  await esperar();
  assert.equal(element('#inventory-select').value, recordado);
  assert.equal(element('#detail-content').hidden, false);
  assert.equal(element('#panel-analisis').hidden, false);
  assert.ok(llamadas.some((item) => item.url.endsWith(`/inventarios/${recordado}/`)));
});

test('ignora un inventario guardado en sesión que no sea UUID', async () => {
  const { element, llamadas } = await setup({ seleccionar: false, sesion: '../capturadores' });
  await esperar();
  assert.equal(element('#inventory-select').value, '');
  assert.equal(llamadas.some((item) => item.url.includes('..')), false);
  assert.equal(llamadas.some((item) => item.url.endsWith('/inventarios/inventario-uuid/')), false);
});

const RESULTADOS_INFORME = [
  { zona: 'Z1', ubicacion: 'ubic-uuid', ubicacion_codigo: 'U1', producto: 'SKU1',
    descripcion: 'Jarro', a: '5', b: '5', unico: null, contador_a: 'A', contador_b: 'B',
    contador_unico: null, estado: 'coincidente', estado_original: 'coincidente', validado: false },
  { zona: 'Z1', ubicacion: 'ubic-uuid', ubicacion_codigo: 'U1', producto: 'SKU2',
    descripcion: 'Taza', a: '2', b: '3', unico: null, contador_a: 'A', contador_b: 'B',
    contador_unico: null, estado: 'diferencia', estado_original: 'diferencia', validado: false },
  { zona: 'Z1', ubicacion: 'ubic-2', ubicacion_codigo: 'U2', producto: 'SKU3',
    descripcion: 'Plato', a: null, b: '4', unico: null, contador_a: null, contador_b: 'B',
    contador_unico: null, estado: 'faltante', estado_original: 'faltante', validado: false },
];

test('el filtro del análisis separa coincidentes, no coincidentes y faltantes', async () => {
  const { element, tablas } = await setup({ resultados: RESULTADOS_INFORME });
  const tabla = tablas.find((item) => item.selector === '#analysis-table');
  assert.equal(tabla.filters.length, 0);
  element('#analysis-filter').listeners.change({ target: { value: 'diferencia' } });
  assert.equal(tabla.data.filter(tabla.filters[0]).length, 1);
  assert.equal(tabla.data.filter(tabla.filters[0])[0].producto, 'SKU2');
  element('#analysis-filter').listeners.change({ target: { value: 'faltante' } });
  assert.equal(tabla.data.filter(tabla.filters[0])[0].producto, 'SKU3');
  element('#analysis-filter').listeners.change({ target: { value: 'todos' } });
  assert.equal(tabla.filters.length, 0);
});

test('el enlace de resumen lleva el inventario y la zona elegida', async () => {
  const { element } = await setup({ resultados: RESULTADOS_INFORME });
  assert.match(element('#open-summary').href, /\/inventarios\/resumen\/\?inventario=inventario-uuid/);
  element('#analysis-zone').listeners.change({ target: { value: 'Z1' } });
  assert.match(element('#open-summary').href, /inventario=inventario-uuid&zona=Z1/);
});

test('el informe PDF se descarga desde el inventario seleccionado', async () => {
  const { element, llamadas } = await setup();
  element('#download-report').listeners.click();
  await esperar();
  const informe = llamadas.find((item) => item.url.includes('/inventarios/inventario-uuid/informe.pdf'));
  assert.ok(informe);
  assert.match(informe.url, /informe\.pdf\?estado=diferencia$/);
  assert.match(element('#toast-message').textContent, /Informe PDF descargado/);
});

test('se elige entre informe de no coincidentes o de faltantes', async () => {
  const { element, llamadas } = await setup();
  element('#analysis-report-type').listeners.change({ target: { value: 'faltante' } });
  assert.equal(element('#summary-report-type').value, 'faltante');
  element('#download-report').listeners.click();
  await esperar();
  const informe = llamadas.find((item) => item.url.includes('/informe.pdf'));
  assert.ok(informe);
  assert.match(informe.url, /informe\.pdf\?estado=faltante$/);
  element('#summary-report-type').listeners.change({ target: { value: 'diferencia' } });
  assert.equal(element('#analysis-report-type').value, 'diferencia');
});

test('el filtro de zona filtra el análisis y el informe PDF de esa zona', async () => {
  const resultados = [
    { zona: 'Z1', ubicacion: 'u1', ubicacion_codigo: 'U1', producto: 'SKU1', descripcion: 'Uno',
      a: '1', b: '1', unico: null, contador_a: 'A', contador_b: 'B', contador_unico: null,
      estado: 'coincidente', estado_original: 'coincidente', validado: false },
    { zona: 'Z2', ubicacion: 'u2', ubicacion_codigo: 'U2', producto: 'SKU2', descripcion: 'Dos',
      a: '1', b: '2', unico: null, contador_a: 'A', contador_b: 'B', contador_unico: null,
      estado: 'diferencia', estado_original: 'diferencia', validado: false },
  ];
  const { element, tablas, llamadas } = await setup({ resultados });
  const tabla = tablas.find((item) => item.selector === '#analysis-table');
  assert.equal(element('#analysis-zone').children.length, 3);
  element('#analysis-zone').listeners.change({ target: { value: 'Z2' } });
  const visibles = tabla.data.filter(tabla.filters[0]);
  assert.equal(visibles.length, 1);
  assert.equal(visibles[0].producto, 'SKU2');
  element('#analysis-filter').listeners.change({ target: { value: 'coincidente' } });
  assert.equal(tabla.data.filter(tabla.filters[0]).length, 0);
  element('#download-report').listeners.click();
  await esperar();
  const informe = llamadas.find((item) => item.url.includes('/informe.pdf'));
  assert.ok(informe);
  assert.match(informe.url, /informe\.pdf\?estado=diferencia&zona=Z2$/);
});
