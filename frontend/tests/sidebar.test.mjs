import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const panel = readFileSync(new URL('../src/pages/index.astro', import.meta.url), 'utf8');
const inventarios = readFileSync(new URL('../src/pages/inventarios.astro', import.meta.url), 'utf8');
const resumen = readFileSync(new URL('../src/pages/inventarios/resumen.astro', import.meta.url), 'utf8');
const menu = readFileSync(new URL('../src/components/GlobalSidebar.astro', import.meta.url), 'utf8');
const topbar = readFileSync(new URL('../src/components/GlobalTopbar.astro', import.meta.url), 'utf8');
const inventariosJs = readFileSync(new URL('../src/scripts/inventarios.js', import.meta.url), 'utf8');
const appJs = readFileSync(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
const styles = readFileSync(new URL('../src/styles/main.css', import.meta.url), 'utf8');

test('cada sección del panel muestra un icono propio y un nombre en el menú compacto', () => {
  const secciones = {
    'nav-home': ['icon-inicio', 'Inicio'],
    'nav-orders': ['icon-pedidos', 'Pedidos AnyMarket'],
    'nav-stock': ['icon-stock', 'Stock Informat'],
    'nav-documentos-inet': ['icon-documentos', 'Pedidos y atenciones'],
    'nav-inventarios': ['icon-inventario', 'Inventarios'],
    'nav-catalogo': ['icon-catalogo', 'Catálogo'],
  };

  for (const [id, [icono, nombre]] of Object.entries(secciones)) {
    assert.match(menu, new RegExp(`id="${id}"[^>]*title="${nombre}"[\\s\\S]*?<use href="#${icono}"`));
    assert.match(panel, new RegExp(`<symbol id="${icono}"`));
    assert.match(inventarios, new RegExp(`<symbol id="${icono}"`));
  }
  assert.equal(new Set(Object.values(secciones).map(([icono]) => icono)).size, 6);
  assert.equal(menu.includes('id="nav-users"'), false);
});

test('inventarios y el panel comparten navegación y controles compactos', () => {
  assert.match(panel, /<GlobalSidebar \/>/);
  assert.match(inventarios, /<GlobalSidebar inventarios \/>/);
  assert.match(menu, /id="nav-inventarios"[^>]*aria-current=\{inventarios && !resumen \? 'page'/);
  assert.match(inventariosJs, /\$\('#nav-orders'\)\.hidden = !session\.puede_ver_pedidos/);
  assert.match(inventariosJs, /\$\('#nav-stock'\)\.hidden = !session\.puede_ver_stock/);
  assert.match(inventariosJs, /\$\('#nav-documentos-inet'\)\.hidden = !session\.puede_ver_documentos_inet/);
  assert.equal(inventariosJs.includes('#nav-users'), false);
  assert.match(inventariosJs, /\$\('#nav-catalogo'\)\.hidden = !session\.puede_ver_catalogo_web/);
  assert.match(topbar, /id="nav-configuracion"[^>]*hidden/);
  assert.match(topbar, /id="logout"/);
  assert.match(inventariosJs, /localStorage\.getItem\('inet-ivs:menu'\)/);
  assert.match(inventariosJs, /localStorage\.setItem\('inet-ivs:menu'/);
  assert.match(styles, /\.sidebar\[data-collapsed='true'\] > div:first-child\s*\{[^}]*flex-direction: column/);
  assert.match(styles, /\.sidebar\[data-collapsed='true'\] \.nav-label\s*\{[^}]*clip:/);
});

test('Ecommerce agrupa ambos pedidos con desplegable accesible incluso en menú compacto', () => {
  const grupo = menu.split('<details id="nav-ecommerce"')[1].split('</details>')[0];
  assert.match(grupo, /<summary[^>]*title="Ecommerce"/);
  assert.match(grupo, /role="group" aria-label="Pedidos de ecommerce"/);
  assert.match(grupo, /id="nav-orders"/);
  assert.match(grupo, /id="nav-shopify"/);
  assert.ok(grupo.indexOf('id="nav-orders"') < grupo.indexOf('id="nav-shopify"'));
  assert.match(styles, /\.sidebar\[data-collapsed='true'\] \.ecommerce-submenu/);
  assert.match(inventariosJs, /\$\('#nav-shopify'\)\.hidden = !session\.puede_ver_shopify/);
  assert.match(inventariosJs, /\$\('#nav-ecommerce'\)\.hidden = !\(session\.puede_ver_pedidos \|\| session\.puede_ver_shopify\)/);
});

test('Inventarios agrupa listado y resumen en un submenú accesible y protegido', () => {
  const grupo = menu.split('<details id="nav-inventario-group"')[1].split('</details>')[0];
  assert.match(grupo, /open=\{inventarios\} hidden=\{!inventarios\}/);
  assert.match(grupo, /<summary[^>]*title="Inventarios"/);
  assert.match(grupo, /role="group" aria-label="Vistas de inventario"/);
  assert.match(grupo, /id="nav-inventarios"[^>]*href="\/inventarios\/"[^>]*aria-current=\{inventarios && !resumen \? 'page'/);
  assert.match(grupo, /id="nav-inventario-resumen"[^>]*href="\/inventarios\/resumen\/"[^>]*aria-current=\{resumen \? 'page'/);
  assert.ok(grupo.indexOf('id="nav-inventarios"') < grupo.indexOf('id="nav-inventario-resumen"'));
  assert.match(resumen, /<GlobalSidebar inventarios resumen \/>/);
  assert.match(appJs, /\$\('#nav-inventario-group'\)\.hidden = !data\.puede_supervisar_inventario/);
  assert.doesNotMatch(appJs, /\$\('#nav-inventarios'\)\.hidden/);
});
