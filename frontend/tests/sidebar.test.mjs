import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const panel = readFileSync(new URL('../src/pages/index.astro', import.meta.url), 'utf8');
const inventarios = readFileSync(new URL('../src/pages/inventarios.astro', import.meta.url), 'utf8');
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
    assert.match(panel, new RegExp(`id="${id}"[^>]*title="${nombre}"[\\s\\S]*?<use href="#${icono}"`));
    assert.match(panel, new RegExp(`<symbol id="${icono}"`));
  }
  assert.equal(new Set(Object.values(secciones).map(([icono]) => icono)).size, 6);
});

test('inventarios y el panel conservan nombres legibles al contraer la barra', () => {
  for (const nombre of ['Panel principal', 'Inventarios', 'Catálogo', 'Usuarios']) {
    assert.ok(inventarios.includes(`title="${nombre}"`));
  }
  assert.match(styles, /\.sidebar\[data-collapsed='true'\] > div:first-child\s*\{[^}]*flex-direction: column/);
  assert.match(styles, /\.sidebar\[data-collapsed='true'\] \.nav-label\s*\{[^}]*clip:/);
});
