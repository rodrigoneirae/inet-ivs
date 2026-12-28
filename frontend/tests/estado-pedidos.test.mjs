import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

import { esPedidoCancelado } from '../src/scripts/estado-pedidos.js';
import { tipoErrorInet } from '../src/scripts/tipo-error-inet.js';

test('destaca cancelados sin confundir otros estados del marketplace', () => {
  assert.equal(esPedidoCancelado('CANCELED'), true);
  assert.equal(esPedidoCancelado('CANCELLED'), true);
  assert.equal(esPedidoCancelado('PAID_WAITING_SHIP'), false);
  assert.equal(esPedidoCancelado(undefined), false);
});

test('tabla destaca fila cancelada y no ofrece crear documento', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function renderTable(data) {'),
    origen.indexOf('function openModal('));
  let opciones;
  const contexto = {
    Tabulator: class { constructor(_selector, config) { opciones = config; } },
    esPedidoCancelado, tipoErrorInet,
    channel: valor => valor,
    filterHeader: () => () => {},
    filtroDocumentoSolicitado: () => () => {},
    document: { createElement: () => ({
      textContent: '', children: [], append(elemento) { this.children.push(elemento); },
      addEventListener() {},
    }) },
    puedeCrearInet: true, order: 'fecha', direction: 'desc', table: null,
    canal: '', estado: '',
  };
  vm.runInNewContext(`${codigo}\nrenderTable({
    resultados: [{uuid: 'prueba', numero: 'OC-1', estado_anymarket: 'CANCELED',
      estado: 'En espera', inet_estado: 'pendiente'}], canales: [], estados: [],
  });`, contexto);
  assert.equal(opciones.data[0].estado, 'Cancelado');
  const clases = [];
  opciones.rowFormatter({
    getData: () => opciones.data[0],
    getElement: () => ({ classList: { toggle: (...args) => clases.push(args) } }),
  });
  assert.deepEqual(clases, [['pedido-cancelado', true]]);
  const celda = { getRow: () => ({ getData: () => opciones.data[0] }) };
  const contenido = opciones.columns.find(columna => columna.title === 'I-NET').formatter(celda);
  assert.deepEqual(contenido.children.map(hijo => hijo.textContent), ['Pendiente']);
});

test('fulfillment no ofrece log, creación ni conciliación', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function renderTable(data) {'),
    origen.indexOf('function openModal('));
  let opciones;
  const contexto = {
    Tabulator: class { constructor(_selector, config) { opciones = config; } },
    esPedidoCancelado, tipoErrorInet, channel: valor => valor,
    filterHeader: () => () => {}, filtroDocumentoSolicitado: () => () => {},
    document: { createElement: () => ({
      textContent: '', children: [], append(elemento) { this.children.push(elemento); },
      setAttribute() {}, addEventListener(_evento, callback) { this.click = callback; },
    }) },
    puedeCrearInet: true, order: 'fecha', direction: 'desc', table: null,
    canal: '', estado: '',
  };
  vm.runInNewContext(`${codigo}\nrenderTable({
    resultados: [{uuid: 'prueba', numero: 'OC-1', fulfillment: true, documento_solicitado: 'no_aplica',
      inet_estado: 'error', inet_error: 'Producto no existe'}], canales: [], estados: [],
  });`, contexto);
  const contenido = opciones.columns.find(columna => columna.title === 'I-NET').formatter({
    getRow: () => ({ getData: () => opciones.data[0] }),
  });
  assert.deepEqual(contenido.children.map(hijo => hijo.textContent), ['Fulfillment']);
  const columnaLog = opciones.columns.find(columna => columna.title === 'Log');
  assert.equal(columnaLog.formatter({
    getRow: () => ({ getData: () => opciones.data[0] }),
  }).textContent, '');
  contexto.puedeCrearInet = false;
  assert.deepEqual(opciones.columns.find(columna => columna.title === 'I-NET').formatter({
    getRow: () => ({ getData: () => opciones.data[0] }),
  }).children.map(hijo => hijo.textContent), ['Fulfillment']);
  assert.equal(opciones.data[0].documento_solicitado, 'Fulfillment');
  assert.equal(opciones.data[0].tipo, '—');
  assert.equal(opciones.data[0].atencion, '—');
  assert.equal(opciones.data[0].folio_sii, '0');
  assert.equal(opciones.columns.some(columna => columna.title === 'Estado'), false);
});

test('el tipo y la atención creada tienen columnas separadas', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function renderTable(data) {'),
    origen.indexOf('function openModal('));
  let opciones;
  const contexto = {
    Tabulator: class {
      constructor(_selector, config) { opciones = config; }
      destroy() {}
    },
    esPedidoCancelado, tipoErrorInet, channel: valor => valor,
    filterHeader: () => () => {}, filtroDocumentoSolicitado: () => () => {},
    document: { createElement: () => ({ textContent: '' }) },
    puedeCrearInet: true, order: 'fecha', direction: 'desc', table: null,
    canal: '', estado: '',
  };
  vm.runInNewContext(`${codigo}\nrenderTable({
    resultados: [{uuid: 'prueba', numero: 'OC-1', inet_estado: 'creado',
      inet_tipo_documento: '756', inet_numero: '272', folio_sii: 12}],
    canales: [], estados: [],
  });`, contexto);
  assert.ok(opciones.columns.some(columna => columna.title === 'Tipo'));
  assert.ok(opciones.columns.some(columna => columna.title === 'Atención'));
  assert.ok(opciones.columns.some(columna => columna.title === 'Folio SII'));
  assert.deepEqual(Array.from(opciones.columns, columna => columna.title).filter(
    titulo => ['Atención', 'Tipo', 'Folio SII'].includes(titulo),
  ), ['Atención', 'Tipo', 'Folio SII']);
  assert.equal(opciones.data[0].tipo, '756');
  assert.equal(opciones.data[0].atencion, '272');
  assert.equal(opciones.data[0].folio_sii, '12');
  vm.runInNewContext(`renderTable({
    resultados: [{uuid: 'prueba', numero: 'OC-1', inet_estado: 'creado', folio_sii: null}],
    canales: [], estados: [],
  });`, contexto);
  assert.equal(opciones.data[0].folio_sii, 'No disponible');
  vm.runInNewContext(`renderTable({
    resultados: [{uuid: 'prueba', numero: 'OC-1', inet_estado: 'creado', folio_sii: 0}],
    canales: [], estados: [],
  });`, contexto);
  assert.equal(opciones.data[0].folio_sii, '0');
});

test('descarga PDF DTE para factura o boleta con folio SII y permiso', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function renderTable(data) {'),
    origen.indexOf('function openModal('));
  let opciones;
  const llamadas = [];
  const contexto = {
    Tabulator: class { constructor(_selector, config) { opciones = config; } destroy() {} },
    esPedidoCancelado, tipoErrorInet, channel: valor => valor,
    filterHeader: () => () => {}, filtroDocumentoSolicitado: () => () => {},
    document: { createElement: () => ({
      textContent: '', children: [], append(elemento) { this.children.push(elemento); },
      setAttribute() {}, addEventListener(_evento, callback) { this.click = callback; },
    }) },
    puedeCrearInet: false, puedeDescargarFacturas: true, order: 'fecha', direction: 'desc',
    table: null, canal: '', estado: '',
    request: async ruta => {
      llamadas.push(ruta);
      return { blob: async () => new Blob(['%PDF']) };
    },
    guardarArchivo: async nombre => { llamadas.push(nombre); return { cancelado: false }; },
    toast: () => {},
  };
  const datos = [
    { uuid: 'uuid-uno', numero: 'OC-1', inet_estado: 'creado',
      documento_solicitado: 'factura', folio_sii: 501 },
    { uuid: 'uuid-dos', numero: 'OC-2', inet_estado: 'creado',
      documento_solicitado: 'factura', folio_sii: 0 },
    { uuid: 'uuid-tres', numero: 'OC-3', inet_estado: 'creado',
      documento_solicitado: 'boleta', folio_sii: 502 },
  ];
  contexto.datos = datos;
  vm.runInNewContext(`${codigo}\nrenderTable({ resultados: datos, canales: [], estados: [] });`, contexto);
  const columna = opciones.columns.find(item => item.title === 'Folio SII');
  const mostrar = indice => columna.formatter({
    getRow: () => ({ getData: () => opciones.data[indice] }),
  });
  assert.deepEqual(mostrar(0).children.map(item => item.textContent), ['501', 'PDF DTE']);
  assert.equal(mostrar(1).children.length, 1);
  assert.deepEqual(mostrar(2).children.map(item => item.textContent), ['502', 'PDF DTE']);
  await mostrar(0).children[1].click({ stopPropagation() {} });
  await mostrar(2).children[1].click({ stopPropagation() {} });
  assert.deepEqual(llamadas, [
    '/api/v1/pedidos/uuid-uno/dte/', 'DTE_501_NC.pdf',
    '/api/v1/pedidos/uuid-tres/dte/', 'DTE_502_NC.pdf',
  ]);
  contexto.puedeDescargarFacturas = false;
  assert.equal(mostrar(0).children.length, 1);
});

test('pedido en revisión ofrece conciliación sin llamar al envío comercial', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function renderTable(data) {'),
    origen.indexOf('function openModal('));
  let opciones;
  const llamadas = [];
  const contexto = {
    Tabulator: class { constructor(_selector, config) { opciones = config; } },
    esPedidoCancelado, tipoErrorInet,
    channel: valor => valor,
    filterHeader: () => () => {},
    filtroDocumentoSolicitado: () => () => {},
    document: { createElement: () => ({
      textContent: '', children: [], append(elemento) { this.children.push(elemento); },
      setAttribute() {}, addEventListener(_evento, callback) { this.click = callback; },
    }) },
    puedeCrearInet: true, order: 'fecha', direction: 'desc', table: null,
    canal: '', estado: '', page: 1,
    post: async ruta => {
      llamadas.push(ruta);
      return { mensaje: 'Confirmado', numero: '272', tipo_documento: '722' };
    },
    toast: () => {},
    loadOrders: async () => {},
  };
  vm.runInNewContext(`${codigo}\nrenderTable({
    resultados: [{uuid: 'uuid-prueba', numero: '32027', estado_anymarket: 'PAID_WAITING_SHIP',
      inet_estado: 'revision'}], canales: [], estados: [],
  });`, contexto);
  const celda = { getRow: () => ({ getData: () => opciones.data[0] }) };
  const contenido = opciones.columns.find(columna => columna.title === 'I-NET').formatter(celda);
  assert.deepEqual(contenido.children.map(hijo => hijo.textContent), ['En revisión', 'Conciliar']);
  await contenido.children[1].click({ stopPropagation() {} });
  assert.deepEqual(llamadas, ['/api/v1/pedidos/uuid-prueba/inet/conciliar/']);
});

test('columna Log abre el historial con permiso y no muestra botón sin permiso', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function renderTable(data) {'),
    origen.indexOf('function openModal('));
  let opciones;
  const llamadas = [];
  const contexto = {
    Tabulator: class { constructor(_selector, config) { opciones = config; } },
    esPedidoCancelado, tipoErrorInet, channel: valor => valor,
    filterHeader: () => () => {}, filtroDocumentoSolicitado: () => () => {},
    document: { createElement: () => ({
      textContent: '', children: [], append() {},
      setAttribute() {}, addEventListener(_evento, callback) { this.click = callback; },
    }) },
    puedeCrearInet: true, order: 'fecha', direction: 'desc', table: null,
    canal: '', estado: '',
    request: async ruta => {
      llamadas.push(ruta);
      return { json: async () => ({ intentos: [] }) };
    },
    showInetHistory: () => { llamadas.push('modal'); },
  };
  vm.runInNewContext(`${codigo}\nrenderTable({
    resultados: [{uuid: 'uuid-prueba', numero: 'OC-1', inet_estado: 'error'}],
    canales: [], estados: [],
  });`, contexto);
  const celda = { getRow: () => ({ getData: () => opciones.data[0] }) };
  const columna = opciones.columns.find(col => col.title === 'Log');
  assert.ok(columna);
  const boton = columna.formatter(celda);
  assert.equal(boton.textContent, 'Ver log');
  await boton.click({ stopPropagation() {} });
  assert.deepEqual(llamadas, ['/api/v1/pedidos/uuid-prueba/inet/errores/', 'modal']);
  contexto.puedeCrearInet = false;
  assert.equal(columna.formatter(celda).textContent, '');
});

test('el error se presenta como botón y el modal conserva texto sin interpretar HTML', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function renderTable(data) {'),
    origen.indexOf('function openModal('));
  let opciones;
  const contexto = {
    Tabulator: class { constructor(_selector, config) { opciones = config; } },
    esPedidoCancelado, tipoErrorInet, channel: valor => valor,
    filterHeader: () => () => {}, filtroDocumentoSolicitado: () => () => {},
    document: { createElement: () => ({
      textContent: '', children: [], append(elemento) { this.children.push(elemento); },
      setAttribute() {}, addEventListener(_evento, callback) { this.click = callback; },
    }) },
    puedeCrearInet: true, order: 'fecha', direction: 'desc', table: null,
    canal: '', estado: '',
    showInetError: (mensaje, pedido, tipo) => { contexto.modal = { mensaje, pedido, tipo }; },
  };
  vm.runInNewContext(`${codigo}\nrenderTable({
    resultados: [{uuid: 'prueba', numero: 'OC-1', inet_estado: 'error',
      inet_error: 'Linea Nro.(2) Producto:32100099. <script>Rechazo</script>', estado_anymarket: 'PAID_WAITING_SHIP'}],
    canales: [], estados: [],
  });`, contexto);
  const contenido = opciones.columns.find(columna => columna.title === 'I-NET').formatter({
    getRow: () => ({ getData: () => opciones.data[0] }),
  });
  assert.equal(contenido.children[0].textContent, 'Producto');
  assert.equal(contenido.children[0].className, 'btn btn-danger btn-sm');
  assert.equal(contenido.children.length, 2); // Categoría y reintento; historial en Log.
  contenido.children[0].click({ stopPropagation() {} });
  assert.deepEqual(contexto.modal, {
    mensaje: 'Linea Nro.(2) Producto:32100099. <script>Rechazo</script>',
    pedido: 'OC-1', tipo: 'Producto',
  });
  contexto.puedeCrearInet = false;
  const sinPermiso = opciones.columns.find(columna => columna.title === 'I-NET').formatter({
    getRow: () => ({ getData: () => opciones.data[0] }),
  });
  assert.deepEqual(sinPermiso.children.map(hijo => hijo.textContent), ['Con error']);
});

test('el modal muestra el detalle completo como texto literal', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const codigo = origen.slice(origen.indexOf('function showInetError('),
    origen.indexOf('function showInetHistory('));
  let modal;
  const contexto = {
    document: { createElement: () => ({}) },
    openModal: (...args) => { modal = args; },
  };
  vm.runInNewContext(`${codigo}\nshowInetError('Producto <script>error</script>', '2619', 'Producto');`, contexto);
  assert.equal(modal[0], 'inet-modal');
  assert.equal(modal[1], 'Error de producto');
  assert.match(modal[2], /2619/);
  assert.equal(modal[3].textContent, 'Producto <script>error</script>');
});
