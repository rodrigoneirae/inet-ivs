import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

import { esPedidoCancelado } from '../src/scripts/estado-pedidos.js';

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
    esPedidoCancelado,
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
  const contenido = opciones.columns.at(-1).formatter(celda);
  assert.equal(contenido.children.length, 2); // Estado e historial; sin botón «Crear».
});
