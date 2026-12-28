import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';
import { esPedidoCancelado } from '../src/scripts/estado-pedidos.js';
import { aplicarRangoInicial } from '../src/scripts/rango-pedidos.js';
import { tipoErrorInet } from '../src/scripts/tipo-error-inet.js';

class ClassList {
  constructor() { this.values = new Set(); }
  add(...names) { for (const name of names) this.values.add(name); }
  remove(...names) { for (const name of names) this.values.delete(name); }
  contains(name) { return this.values.has(name); }
  toggle(name, force) {
    const active = force === undefined ? !this.values.has(name) : Boolean(force);
    if (active) this.values.add(name);
    else this.values.delete(name);
    return active;
  }
}

function createContext(opciones = {}) {
  const elements = new Map();
  const enlaces = [];
  const element = (selector) => {
    if (!elements.has(selector)) {
      elements.set(selector, {
        hidden: true,
        dataset: {},
        attributes: {},
        listeners: {},
        textContent: '',
        children: [],
        classList: new ClassList(),
        addEventListener(type, callback) { this.listeners[type] = callback; },
        setAttribute(name, value) { this.attributes[name] = value; },
        removeAttribute(name) { delete this.attributes[name]; },
        querySelectorAll() { return []; },
        append(...nodes) { this.children.push(...nodes); },
        replaceChildren(...nodes) { this.children = nodes; },
        showModal() { this.open = true; },
        reset() { this.wasReset = true; },
        click() { this.wasClicked = true; },
      });
    }
    return elements.get(selector);
  };
  const storage = new Map();
  const session = { csrf: 'token', usuario: null, puede_ver_pedidos: false };
  const loggedIn = { csrf: 'nuevo', usuario: 'usuario', puede_ver_pedidos: true };
  const context = {
    document: {
      querySelector: element,
      getElementById: id => element(`#${id}`),
      documentElement: { classList: new ClassList() },
      addEventListener() {},
      createElement(tag) {
        const nodo = { tag, attributes: {}, children: [], append(...nodes) { this.children.push(...nodes); }, click() { this.wasClicked = true; } };
        if (tag === 'a') enlaces.push(nodo);
        return nodo;
      },
    },
    window: {
      matchMedia: () => ({ matches: false }),
      location: { hash: '#pedidos' },
      localStorage: {
        getItem: key => (storage.has(key) ? storage.get(key) : null),
        setItem: (key, value) => storage.set(key, value),
      },
      setTimeout: (callback, delay) => {
        const handle = setTimeout(callback, delay);
        handle.unref?.();
        return handle;
      },
      clearTimeout: handle => clearTimeout(handle),
    },
    FormData: class { constructor() { return new Map([['username', 'usuario'], ['password', 'clave']]); } },
    URLSearchParams,
    aplicarRangoInicial,
    esPedidoCancelado,
    crearPanelShopify: () => ({ abrir() {} }),
    crearConfiguracionShopify: () => ({ abrir() {} }),
    URL: { createObjectURL: () => 'blob:mock', revokeObjectURL: () => {} },
    btoa: data => Buffer.from(data, 'binary').toString('base64'),
    fetch: async path => ({ ok: true, json: async () => (path.includes('ingresar') ? loggedIn : session) }),
    ...opciones,
  };
  return { context, element, storage, enlaces };
}

test('el historial muestra intentos en el modal sin interpretar el contenido como HTML', async () => {
  const { context, element } = createContext();
  await run(context);
  vm.runInNewContext(`showInetHistory([{fecha: '2026-10-27T12:00:00Z', resultado: 'error', detalle: '<script>error</script>'}], 'OC-123')`, context);
  assert.equal(element('#inet-modal').open, true);
  assert.equal(element('#inet-modal-title').textContent, 'Historial de envíos');
  assert.match(element('#inet-modal-description').textContent, /OC-123/);
  const item = element('#inet-modal-content').children[0].children[0];
  assert.equal(item.children[0].children[0].textContent, 'Error');
  assert.equal(item.children[1].textContent, '<script>error</script>');
});

async function run(context) {
  const canales = (await readFile(new URL('../src/scripts/configuracion-canales.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace('export function crearConfiguracionCanales', 'function crearConfiguracionCanales');
  const documentos = (await readFile(new URL('../src/scripts/documentos-inet.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace('export function crearPanelDocumentos', 'function crearPanelDocumentos');
  const script = (await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace("import { crearPanelDocumentos } from './documentos-inet.js';", '')
    .replace("import { crearConfiguracionCanales } from './configuracion-canales.js';", '')
    .replace("import { crearConfiguracionShopify } from './configuracion-shopify.js';", '')
    .replace("import { aplicarRangoInicial } from './rango-pedidos.js';", '')
    .replace("import { esPedidoCancelado } from './estado-pedidos.js';", '');
  const codigo = script.replace("import { tipoErrorInet } from './tipo-error-inet.js';", '')
    .replace("import { crearPanelShopify } from './shopify-pedidos.js';", '');
  context.tipoErrorInet = tipoErrorInet;
  vm.runInNewContext(`${canales}\n${documentos}\n${codigo}`, context);
  await new Promise(resolve => setImmediate(resolve));
}

test('el rango de fechas actualiza y limpia los filtros enviados al servidor', async () => {
  const { context, element } = createContext();
  let selected;
  let cleared = false;
  context.window.Litepicker = class {
    constructor(options) {
      if (options.singleMode) {
        assert.equal(options.element, element('#orders-importar-desde'));
        return;
      }
      assert.equal(options.singleMode, false);
      options.setup({ on(event, callback) { if (event === 'selected') selected = callback; } });
    }
    clearSelection() { cleared = true; }
    setDateRange(desde, hasta) {
      assert.equal(Number.isFinite(desde.getTime()), true);
      assert.equal(Number.isFinite(hasta.getTime()), true);
    }
  };
  await run(context);
  selected({ format: () => '2026-10-14' }, { format: () => '2026-10-29' });
  assert.equal(element('#filtro-desde').value, '2026-10-14');
  assert.equal(element('#filtro-hasta').value, '2026-10-29');
  element('#limpiar-rango').listeners.click();
  assert.equal(cleared, true);
  assert.equal(element('#filtro-desde').value, '');
  assert.equal(element('#filtro-hasta').value, '');
});

test('la selección del rango y la búsqueda solicitan pedidos automáticamente', async () => {
  const paths = [];
  const { context, element } = createContext({
    fetch: async path => {
      paths.push(path);
      return { ok: true, json: async () => ({ csrf: 'token', usuario: null }) };
    },
  });
  let selected;
  let searchCallback;
  context.window.setTimeout = callback => { searchCallback = callback; return 1; };
  context.window.clearTimeout = () => {};
  context.window.Litepicker = class {
    constructor(options) {
      if (!options.singleMode) {
        options.setup({ on(event, callback) { if (event === 'selected') selected = callback; } });
      }
    }
    clearSelection() {}
    setDateRange() {}
  };
  await run(context);
  selected({ format: () => '2026-10-14' }, { format: () => '2026-10-29' });
  assert.equal(paths.filter(path => path.startsWith('/api/v1/pedidos/?')).length, 1);
  element('#filtro-busqueda').listeners.input();
  searchCallback();
  assert.equal(paths.filter(path => path.startsWith('/api/v1/pedidos/?')).length, 2);
});

test('filtro I-NET consulta al servidor y se conserva al cambiar de página', async () => {
  const paths = [];
  const { context, element } = createContext({
    FormData: class {
      constructor() { return new Map([['inet_estado', element('#filtro-inet-estado').value]]); }
    },
    fetch: async path => {
      paths.push(path);
      return { ok: true, json: async () => ({
        resultados: [], pagina: path.includes('page=2') ? 2 : 1, paginas: 2,
        total: 21, canales: [], estados: [], sincronizaciones: {},
      }) };
    },
  });
  context.Tabulator = class { constructor() {} };
  await run(context);
  element('#filtro-inet-estado').value = 'error';
  await element('#filtro-inet-estado').listeners.change();
  assert.ok(paths.at(-1).includes('inet_estado=error'));
  await element('#next').listeners.click();
  assert.ok(paths.at(-1).includes('inet_estado=error'));
  assert.ok(paths.at(-1).includes('page=2'));
});

test('el formulario muestra la sesión tras una respuesta asíncrona', async () => {
  const { context, element } = createContext();
  await run(context);
  const form = element('#login-form');
  const event = { currentTarget: form, preventDefault() {} };
  const result = form.listeners.submit(event);
  event.currentTarget = null;
  await result;
  assert.equal(form.wasReset, true);
  assert.equal(element('#app').hidden, false);
  assert.equal(element('#username').textContent, 'usuario');
  assert.equal(element('#user-initials').textContent, 'U');
  assert.equal(element('#nav-orders').wasClicked, true);
});

test('stock carga Consolidado sin los antiguos paneles de token y catálogo', async () => {
  const paths = [];
  const { context, element } = createContext({
    fetch: async path => {
      paths.push(path);
      return {
        ok: true,
        json: async () => path.includes('/stock/consolidado/')
          ? { periodo: null, bodegas: [], productos: [] }
          : { csrf: 'token', usuario: 'operador', puede_ver_stock: true, puede_ver_catalogo: false },
      };
    },
  });
  const querySelector = context.document.querySelector;
  context.document.querySelector = selector => ['#token-informat', '#catalogo'].includes(selector)
    ? null : querySelector(selector);
  context.window.location.pathname = '/stock/';
  context.Tabulator = class { constructor() {} };
  await run(context);
  assert.equal(element('#stock').hidden, false);
  assert.equal(element('#consolidado-status').textContent, 'Sin período de stock · No hay productos para los filtros indicados.');
  assert.ok(paths.some(path => path.startsWith('/api/v1/informat/stock/consolidado/')));
  assert.ok(paths.every(path => !path.startsWith('/api/v1/informat/productos/')));
});

test('Ecommerce muestra solo pedidos permitidos y abre el grupo en Shopify', async () => {
  const { context, element } = createContext({
    fetch: async () => ({
      ok: true,
      json: async () => ({
        csrf: 'token', usuario: 'operador', puede_ver_shopify: true, puede_ver_pedidos: false,
      }),
    }),
  });
  context.window.location = { pathname: '/shopify/pedidos/', hash: '' };
  await run(context);
  assert.equal(element('#nav-ecommerce').hidden, false);
  assert.equal(element('#nav-shopify').hidden, false);
  assert.equal(element('#nav-orders').hidden, true);
  assert.equal(element('#nav-ecommerce').open, true);
  assert.equal(element('#nav-shopify').attributes['aria-current'], 'page');
});

test('Ecommerce permanece oculto sin permisos de pedidos', async () => {
  const { context, element } = createContext({
    fetch: async () => ({
      ok: true,
      json: async () => ({ csrf: 'token', usuario: 'operador', puede_ver_shopify: false, puede_ver_pedidos: false }),
    }),
  });
  context.window.location = { pathname: '/', hash: '' };
  await run(context);
  assert.equal(element('#nav-ecommerce').hidden, true);
});

test('un superusuario abre Tiendas Shopify desde Configuración', async () => {
  let aperturas = 0;
  const { context, element } = createContext({
    crearConfiguracionShopify: () => ({ abrir: () => { aperturas += 1; } }),
    fetch: async () => ({
      ok: true,
      json: async () => ({
        csrf: 'token', usuario: 'admin', puede_configurar_usuarios: true,
        puede_ver_shopify: true,
      }),
    }),
  });
  context.window.location = { pathname: '/configuracion/', search: '?seccion=shopify', hash: '' };
  await run(context);
  assert.equal(element('#config-shopify').hidden, false);
  assert.equal(element('#nav-configuracion').hidden, false);
  assert.equal(aperturas, 1);
});

test('el control AnyMarket solo se abre desde Configuración con permiso', async () => {
  const rutas = [];
  const { context, element } = createContext({
    fetch: async path => {
      rutas.push(path);
      return {
        ok: true,
        json: async () => path === '/api/v1/pedidos/control-tareas/'
          ? {
            importacion_pausada: true, emision_pausada: false,
            importar_desde: '2026-11-01', importacion_disponible: true,
            emision_disponible: true, carga_inicial_terminada: false,
          }
          : { csrf: 'token', usuario: 'admin', puede_configurar_usuarios: true,
              puede_controlar_tareas_anymarket: true },
      };
    },
  });
  const form = element('#orders-task-form');
  form.elements = {
    importacion_pausada: {}, emision_pausada: {}, importar_desde: {},
  };
  element('#config-anymarket-tareas-volver').focus = () => {};
  element('#config-anymarket-tareas-abrir').focus = () => {};
  context.window.location = { pathname: '/configuracion/', search: '', hash: '' };
  await run(context);
  assert.equal(element('#config-anymarket-tareas').hidden, false);
  assert.equal(element('#orders-task-controls').hidden, true);
  assert.equal(rutas.includes('/api/v1/pedidos/control-tareas/'), false);
  element('#config-anymarket-tareas-abrir').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(element('#configuracion-inicio').hidden, true);
  assert.equal(element('#orders-task-controls').hidden, false);
  assert.equal(form.elements.importar_desde.value, '2026-11-01');
  assert.equal(form.elements.importacion_pausada.checked, true);
  element('#config-anymarket-tareas-volver').listeners.click();
  assert.equal(element('#orders-task-controls').hidden, true);
  assert.equal(element('#configuracion-inicio').hidden, false);
});

test('el tema se alterna y queda guardado en el navegador', async () => {
  const { context, element, storage } = createContext();
  await run(context);
  assert.equal(context.document.documentElement.classList.contains('dark'), false);
  element('#theme-toggle').listeners.click({ currentTarget: element('#theme-toggle') });
  assert.equal(context.document.documentElement.classList.contains('dark'), true);
  assert.equal(storage.get('inet-ivs:tema'), 'dark');
  element('#theme-toggle').listeners.click({ currentTarget: element('#theme-toggle') });
  assert.equal(context.document.documentElement.classList.contains('dark'), false);
  assert.equal(storage.get('inet-ivs:tema'), 'light');
});

test('el menú lateral se contrae en escritorio y se guarda el estado', async () => {
  const { context, element, storage } = createContext();
  await run(context);
  assert.equal(element('#sidebar').dataset.collapsed, 'false');
  element('#sidebar-collapse').listeners.click({ currentTarget: element('#sidebar-collapse') });
  assert.equal(element('#sidebar').dataset.collapsed, 'true');
  assert.equal(storage.get('inet-ivs:menu'), 'collapsed');
});

test('el menú lateral se abre y se cierra en pantallas pequeñas', async () => {
  const { context, element } = createContext();
  await run(context);
  const toggle = element('#menu-toggle');
  toggle.listeners.click({ currentTarget: toggle });
  assert.equal(element('#sidebar').dataset.state, 'open');
  assert.equal(element('#sidebar-backdrop').hidden, false);
  assert.equal(toggle.attributes['aria-expanded'], 'true');
  element('#sidebar-backdrop').listeners.click({ currentTarget: element('#sidebar-backdrop') });
  assert.equal(element('#sidebar').dataset.state, 'closed');
  assert.equal(element('#sidebar-backdrop').hidden, true);
});

test('en el navegador la exportación se descarga con un enlace', async () => {
  const { context, element, enlaces } = createContext({
    fetch: async () => ({
      ok: true,
      json: async () => ({}),
      blob: async () => ({ arrayBuffer: async () => new Uint8Array([80, 75, 3, 4]).buffer }),
    }),
  });
  await run(context);
  element('#export').listeners.click({ currentTarget: element('#export') });
  await new Promise(resolve => setTimeout(resolve, 50));
  assert.equal(enlaces.length, 1);
  assert.equal(enlaces[0].download, 'pedidos.xlsx');
});

test('en la aplicación de escritorio la exportación se guarda con el comando nativo', async () => {
  const invocaciones = [];
  const { context, element } = createContext({
    fetch: async () => ({
      ok: true,
      json: async () => ({}),
      blob: async () => ({ arrayBuffer: async () => new Uint8Array([80, 75, 3, 4]).buffer }),
    }),
  });
  context.window.__TAURI__ = {
    core: {
      invoke: async (comando, argumentos) => {
        invocaciones.push([comando, argumentos]);
        return '/tmp/pedidos.xlsx';
      },
    },
  };
  await run(context);
  element('#export').listeners.click({ currentTarget: element('#export') });
  await new Promise(resolve => setTimeout(resolve, 50));
  assert.equal(invocaciones.length, 1);
  assert.equal(invocaciones[0][0], 'guardar-archivo');
  assert.equal(invocaciones[0][1].nombre, 'pedidos.xlsx');
  assert.equal(invocaciones[0][1].contenido, btoa('PK'));
});
