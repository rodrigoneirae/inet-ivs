import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const rutas = [
  'app', 'ventas', 'documentos-inet', 'detalle-venta', 'shopify-pedidos',
  'configuracion-canales', 'configuracion-shopify', 'inventarios',
  'inventario-resumen', 'resumen-logistico',
];

test('todos los listados Tabulator conservan columnas con desplazamiento horizontal', () => {
  for (const ruta of rutas) {
    const codigo = readFileSync(new URL(`../src/scripts/${ruta}.js`, import.meta.url), 'utf8');
    assert.doesNotMatch(codigo, /responsiveLayout:\s*['"]collapse['"]|formatter:\s*['"]responsiveCollapse['"]|layout:\s*['"]fitColumns['"]/, ruta);
    const tablas = codigo.match(/new Tabulator\(/g) ?? [];
    const opciones = codigo.match(/responsiveLayout:\s*false/g) ?? [];
    assert.equal(opciones.length, tablas.length, `${ruta}: cada tabla desactiva el colapso`);
  }
  const css = readFileSync(new URL('../src/styles/main.css', import.meta.url), 'utf8');
  assert.match(css, /\.tabulator \.tabulator-tableholder\s*\{[^}]*overflow-x:\s*auto/);
});
