import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const ventas = readFileSync(new URL('../src/scripts/ventas.js', import.meta.url), 'utf8');

test('el listado distingue pedido, número de documento y atención generada', () => {
  assert.match(ventas, /title: 'Pedido', field: 'pedido'/);
  assert.match(ventas, /title: 'N.º documento', field: 'numero_documento'/);
  assert.match(ventas, /title: 'Atención', field: 'atencion'[^]*formatter: enlaceAtencion/);
  assert.match(ventas, /if \(!venta\.public_id\) return document\.createTextNode\(String\(venta\.atencion \?\? '—'\)\)/);
});

test('tipo 724 ofrece PDF DTE por folio y copia de atención por separado', async () => {
  const llamadas = [];
  const contexto = {
    document: {
      createTextNode: texto => ({ textContent: texto }),
      createElement: () => ({
        childNodes: [],
        append(elemento) { this.childNodes.push(elemento); },
        setAttribute(nombre, valor) { this[nombre] = valor; },
        addEventListener(_evento, accion) { this.click = accion; },
      }),
    },
    URLSearchParams, encodeURIComponent,
    request: async ruta => {
      llamadas.push(ruta);
      return { blob: async () => new Blob(['%PDF']) };
    },
    guardarArchivo: async nombre => {
      llamadas.push(nombre);
      return { cancelado: false };
    },
    toast: () => {},
  };
  const codigo = ventas.slice(ventas.indexOf('  function botonPdf(cell) {'),
    ventas.indexOf('  function enlaceAtencion(cell) {'));
  const botonPdf = vm.runInNewContext(`${codigo}\nbotonPdf`, contexto);
  const celda = venta => ({ getRow: () => ({ getData: () => venta }) });
  const acciones = botonPdf(celda({
    tipo: 724, tipo_sii: 39, folio_sii: 46, atencion: 1646, public_id: 'uuid-atencion',
  }));
  assert.deepEqual(acciones.childNodes.map(boton => boton.textContent), ['PDF DTE', 'Copia PDF']);
  await acciones.childNodes[0].click();
  assert.deepEqual(llamadas, ['/api/v1/dte-pdf/nc/?tipo_doc=39&folio=46', 'DTE_39_46.pdf']);
  llamadas.length = 0;
  await acciones.childNodes[1].click();
  assert.deepEqual(llamadas, [
    '/api/v1/informat/ventas/uuid-atencion/pedido/pdf/', 'Atencion_1646_724.pdf',
  ]);
  llamadas.length = 0;
  const dte = botonPdf(celda({ tipo_sii: 33, folio_sii: 501 }));
  assert.deepEqual(dte.childNodes.map(boton => boton.textContent), ['PDF DTE']);
  await dte.childNodes[0].click();
  assert.deepEqual(llamadas, ['/api/v1/dte-pdf/nc/?tipo_doc=33&folio=501', 'DTE_33_501.pdf']);
  const sinFolio = botonPdf(celda({ tipo: 724, atencion: 1647, public_id: 'uuid-atencion' }));
  assert.deepEqual(sinFolio.childNodes.map(boton => boton.textContent), ['Copia PDF']);
});
