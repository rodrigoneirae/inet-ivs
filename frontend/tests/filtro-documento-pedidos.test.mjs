import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

test('filtro de documento solicitado se conserva y viaja al listado', async () => {
  const origen = await readFile(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
  const extraer = (inicio, fin) => origen.slice(origen.indexOf(inicio), origen.indexOf(fin, origen.indexOf(inicio)));
  const codigo = `${extraer('function params() {', 'function filterHeader(')}
    ${extraer('function filtroDocumentoSolicitado() {', 'function renderTable(')}
    globalThis.params = params;
    globalThis.filtroDocumentoSolicitado = filtroDocumentoSolicitado;`;
  const cargas = [];
  const contexto = {
    URLSearchParams, FormData: class { [Symbol.iterator]() { return [][Symbol.iterator](); } },
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    document: { createElement: () => ({
      opciones: [], eventos: {},
      setAttribute(nombre, valor) { this[nombre] = valor; },
      add(opcion) { this.opciones.push(opcion); },
      addEventListener(nombre, accion) { this.eventos[nombre] = accion; },
    }) },
    form: {}, canal: '', estado: '', order: 'fecha', direction: 'desc',
    documentoSolicitado: '',
    loadOrders: () => cargas.push(true),
  };
  vm.runInNewContext(codigo, contexto);
  const filtroDocumentoSolicitado = vm.runInNewContext('filtroDocumentoSolicitado', contexto);
  const select = filtroDocumentoSolicitado()();
  assert.deepEqual(select.opciones.map(opcion => opcion.value),
    ['', 'factura', 'boleta', 'por_confirmar', 'no_aplica']);
  assert.equal(select['aria-label'], 'Filtrar por documento solicitado');
  select.value = 'factura';
  select.eventos.change();
  assert.equal(cargas.length, 1);
  assert.equal(contexto.params().get('documento_solicitado'), 'factura');
  assert.equal(filtroDocumentoSolicitado()().value, 'factura');
});
