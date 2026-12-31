import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

async function crearEntorno() {
  const elementos = new Map();
  const tablas = [];
  const envios = [];
  const avisos = [];
  const tienda = {
    uuid: 'fce8221d-4552-4382-8fdc-9e475efc5cea', nombre: '<script>Tienda</script>',
    dominio: 'tienda.myshopify.com', namespace_entrega: 'shopify_tienda',
    client_id: 'a'.repeat(32), activa: true, grupos_consulta: ['Perfil: Consulta'],
    grupos_operacion: ['Perfil: Operación'],
  };
  function nodo() {
    return {
      children: [], listeners: {}, value: '', textContent: '', hidden: false,
      append(...hijos) { this.children.push(...hijos); },
      replaceChildren(...hijos) { this.children = hijos; },
      addEventListener(evento, accion) { this.listeners[evento] = accion; },
      setAttribute(nombre, valor) { this[nombre] = valor; },
      reset() { this.wasReset = true; el('config-shopify-credencial').value = ''; },
      focus() { this.focused = true; },
    };
  }
  const el = id => {
    if (!elementos.has(id)) elementos.set(id, nodo());
    return elementos.get(id);
  };
  const codigo = (await readFile(new URL('../src/scripts/configuracion-shopify.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace('export function crearConfiguracionShopify', 'function crearConfiguracionShopify');
  const contexto = {
    document: { getElementById: el, createElement: nodo },
    FormData: class {
      constructor() {
        this.campos = [
          ['nombre', el('config-shopify-nombre').value],
          ['dominio', el('config-shopify-dominio').value],
          ['namespace_entrega', el('config-shopify-namespace').value],
          ['client_id', el('config-shopify-client-id').value],
          ['credencial', el('config-shopify-credencial').value],
          ...['consulta', 'operacion'].flatMap(tipo =>
            el(`config-shopify-grupos-${tipo}`).children
              .filter(etiqueta => etiqueta.children[0].checked)
              .map(etiqueta => [`grupos_${tipo}`, etiqueta.children[0].value])),
        ];
      }
      *entries() { yield* this.campos; }
    },
    Tabulator: class {
      constructor(_destino, opciones) { this.opciones = opciones; tablas.push(this); }
      destroy() { this.destruida = true; }
    },
  };
  vm.runInNewContext(`${codigo}\nglobalThis.crear = crearConfiguracionShopify;`, contexto);
  const panel = contexto.crear({
    request: async ruta => {
      assert.equal(ruta, '/api/v1/shopify/configuracion/tiendas/');
      return { json: async () => ({ tiendas: [tienda], grupos: ['Perfil: Consulta', 'Perfil: Operación'] }) };
    },
    post: async (ruta, datos) => {
      envios.push({ ruta, campos: Array.from(datos.entries()) });
      return { mensaje: 'Tienda Shopify guardada.' };
    },
    toast: (mensaje, tipo) => avisos.push({ mensaje, tipo }),
  });
  return { panel, el, tablas, envios, avisos, tienda };
}

test('Configuración Shopify lista tiendas sin interpretar HTML y edita sin mostrar credencial', async () => {
  const app = await crearEntorno();
  await app.panel.abrir();
  assert.equal(app.el('configuracion-inicio').hidden, true);
  assert.equal(app.el('configuracion-shopify-detalle').hidden, false);
  assert.equal(app.tablas[0].opciones.responsiveLayout, false);
  assert.equal(app.tablas[0].opciones.layout, 'fitData');
  assert.equal(app.tablas[0].opciones.paginationSize, 10);
  const texto = app.tablas[0].opciones.columnDefaults.formatter({ getValue: () => app.tienda.nombre });
  assert.equal(texto.textContent, '<script>Tienda</script>');
  const editar = app.tablas[0].opciones.columns.find(columna => columna.title === 'Acciones')
    .formatter({ getRow: () => ({ getData: () => app.tienda }) });
  editar.listeners.click();
  assert.equal(app.el('config-shopify-namespace').readOnly, true);
  assert.equal(app.el('config-shopify-credencial').required, false);
  assert.equal(app.el('config-shopify-credencial').value, '');
  assert.equal(app.el('config-shopify-grupos-consulta').children[0].children[0].checked, true);
  assert.equal(app.el('config-shopify-grupos-operacion').children[1].children[0].checked, true);
  await app.el('config-shopify-form').listeners.submit({ preventDefault() {},
    currentTarget: app.el('config-shopify-form') });
  assert.equal(app.envios[0].ruta,
    `/api/v1/shopify/configuracion/tiendas/${app.tienda.uuid}/`);
  assert.ok(app.envios[0].campos.some(([nombre, valor]) => nombre === 'credencial' && valor === ''));
  assert.ok(app.envios[0].campos.some(([nombre, valor]) => nombre === 'grupos_consulta' && valor === 'Perfil: Consulta'));
  assert.equal(app.el('config-shopify-form').hidden, true);
  assert.equal(app.avisos.at(-1).tipo, 'success');
  app.el('config-shopify-volver').listeners.click();
  assert.equal(app.el('configuracion-inicio').hidden, false);
  assert.equal(app.el('config-shopify-abrir').focused, true);
});

test('Configuración Shopify permite agregar tienda y exige credencial nueva', async () => {
  const app = await crearEntorno();
  await app.panel.abrir();
  app.el('config-shopify-nueva').listeners.click();
  assert.equal(app.el('config-shopify-credencial').required, true);
  assert.equal(app.el('config-shopify-namespace').readOnly, false);
  app.el('config-shopify-credencial').value = 'secreto-local';
  await app.el('config-shopify-form').listeners.submit({ preventDefault() {},
    currentTarget: app.el('config-shopify-form') });
  assert.equal(app.envios[0].ruta, '/api/v1/shopify/configuracion/tiendas/nueva/');
  assert.equal(app.el('config-shopify-form').hidden, true);
  assert.equal(app.el('config-shopify-credencial').value, '');
});
