import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const pagina = readFileSync(new URL('../src/pages/index.astro', import.meta.url), 'utf8');
const app = readFileSync(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
const estilos = readFileSync(new URL('../src/styles/main.css', import.meta.url), 'utf8');

test('la sección de stock conserva Consolidado como única pestaña activa', () => {
  assert.match(pagina, /<h2[^>]*>Consolidado de stock<\/h2>/);
  assert.match(pagina, /id="tab-stock-consolidado"[^>]*role="tab"[^>]*aria-selected="true"[^>]*aria-controls="panel-stock-consolidado"/);
  assert.match(pagina, /id="panel-stock-consolidado"[^>]*role="tabpanel"[^>]*aria-labelledby="tab-stock-consolidado"/);
  assert.match(pagina, /id="consolidado-status"[^>]*role="status"/);
  assert.match(pagina, /id="consolidado-table"[^>]*aria-label="Stock consolidado por producto y bodega"/);
  assert.match(pagina, /Consolidado por producto/);
  assert.doesNotMatch(pagina, /id="tab-stock-consulta"/);
  assert.doesNotMatch(pagina, /id="panel-stock-consulta"/);
  assert.doesNotMatch(pagina, /id="stock-filters"/);
  assert.doesNotMatch(pagina, /id="stock-table"/);
  assert.doesNotMatch(pagina, /id="catalogo"/);
  assert.doesNotMatch(pagina, /id="catalogo-filtros"/);
  assert.doesNotMatch(app, /loadCatalogo\(/);
  assert.match(app, /loadConsolidadoStock\(\);/);
  assert.match(app, /\$\('#tab-stock-consolidado'\)\.addEventListener\('click'/);
  assert.doesNotMatch(app, /selectStockTab/);
  assert.doesNotMatch(app, /\/api\/v1\/informat\/stock\/\?/);
});

test('el consolidado incluye filtros de producto y un selector múltiple de bodegas', () => {
  assert.match(pagina, /id="consolidado-filtros"/);
  assert.match(pagina, /<label[^>]*for="consolidado-producto"[^>]*>Producto<\/label>/);
  assert.match(pagina, /id="consolidado-producto"[^>]*name="producto"/);
  assert.match(pagina, /id="consolidado-bodegas-toggle"[^>]*aria-expanded="false"[^>]*aria-controls="consolidado-bodegas-panel"/);
  assert.match(pagina, /id="consolidado-bodegas-resumen"[^>]*>Todas las bodegas<\/span>/);
  assert.match(pagina, /id="consolidado-bodegas-panel"[^>]*hidden/);
  assert.match(pagina, /id="consolidado-bodegas"[^>]*overflow-y-auto/);
  assert.match(pagina, /id="consolidado-bodegas-limpiar"/);
  assert.match(pagina, /id="consolidado-bodegas-cerrar"/);
  assert.match(pagina, /id="consolidado-limpiar"/);
  assert.match(app, /input\.type = 'checkbox'/);
  assert.match(app, /input\.name = 'bodega'/);
  assert.match(app, /actualizarResumenBodegasConsolidado/);
  assert.match(app, /cerrarPanelBodegasConsolidado/);
  assert.match(app, /event\.key === 'Escape'/);
  assert.match(app, /new URLSearchParams\(new FormData\(\$\('#consolidado-filtros'\)\)\)/);
  assert.match(app, /actualizarOpcionesBodegaConsolidado\(data\.bodegas\)/);
  assert.match(app, /\$\('#consolidado-filtros'\)\.addEventListener\('submit'/);
  assert.match(app, /\$\('#consolidado-limpiar'\)\.addEventListener\('click'/);
});

test('el consolidado muestra productos por bodega, usa Tabulator y comunica resultados con toast', () => {
  assert.match(app, /\/api\/v1\/informat\/stock\/consolidado\//);
  assert.match(app, /new Tabulator\('#consolidado-table'/);
  assert.match(app, /data\.productos/);
  assert.match(app, /field: 'producto'/);
  assert.match(app, /field: 'descripcion'/);
  assert.match(app, /field: 'bodega_nombre'/);
  assert.match(app, /field: 'stock_sistema'/);
  assert.match(app, /field: 'stock_virtual'/);
  assert.match(app, /field: 'stock_disponible'/);
  assert.match(app, /toast\(error\.message, 'error'\)/);
  assert.doesNotMatch(app, /alert\(/);
  assert.doesNotMatch(app, /\$\(.*\)\.html\(/);
});

test('la fila de totales usa los colores del tema claro y oscuro', () => {
  assert.match(estilos, /\.tabulator \.tabulator-footer \.tabulator-calcs-holder[\s\S]*?background: var\(--color-surface-muted\) !important;/);
  assert.match(estilos, /\.tabulator \.tabulator-footer \.tabulator-calcs-holder \.tabulator-row[\s\S]*?color: var\(--color-ink\);/);
  assert.match(estilos, /\.tabulator \.tabulator-tableholder \.tabulator-table \.tabulator-row\.tabulator-calcs[\s\S]*?background: var\(--color-surface-muted\) !important;/);
});
