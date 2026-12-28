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

test('tipo 724 ofrece solo PDF DTE por folio', async () => {
  const llamadas = [];
  const contexto = {
    document: {
      createTextNode: texto => ({ textContent: texto }),
      createElement: () => ({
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
  const accion = botonPdf(celda({
    tipo: 724, tipo_sii: 39, folio_sii: 46, atencion: 1646, public_id: 'uuid-atencion',
  }));
  assert.equal(accion.textContent, 'PDF DTE');
  await accion.click();
  assert.deepEqual(llamadas, ['/api/v1/dte-pdf/nc/?tipo_doc=39&folio=46', 'DTE_39_46.pdf']);
  llamadas.length = 0;
  const dte = botonPdf(celda({ tipo_sii: 33, folio_sii: 501 }));
  assert.equal(dte.textContent, 'PDF DTE');
  await dte.click();
  assert.deepEqual(llamadas, ['/api/v1/dte-pdf/nc/?tipo_doc=33&folio=501', 'DTE_33_501.pdf']);
  const sinFolio = botonPdf(celda({ tipo: 724, atencion: 1647, public_id: 'uuid-atencion' }));
  assert.equal(sinFolio.textContent, '—');
});
