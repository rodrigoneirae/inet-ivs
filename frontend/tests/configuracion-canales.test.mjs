import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

async function iniciar(opciones = {}) {
  const elementos = new Map();
  const tablas = [];
  const envios = [];
  const peticiones = [];
  const avisos = [];
  function nodo() {
    return {
      children: [], listeners: {}, attributes: {},
      append(...hijos) { this.children.push(...hijos); },
      replaceChildren(...hijos) { this.children = hijos; },
      setAttribute(nombre, valor) { this.attributes[nombre] = valor; },
      addEventListener(nombre, accion) { this.listeners[nombre] = accion; },
      focus() { this.focused = true; },
    };
  }
  const el = id => {
    if (!elementos.has(id)) elementos.set(id, nodo());
    return elementos.get(id);
  };
  const fila = { uuid: '11111111-1111-4111-8111-111111111111', canal: '<script>canal</script>',
    lista_precio: 1, forma_pago: 7, activa: true };
  const datos = { generales: { lista_precio: 1, forma_pago: 0 }, resultados: [fila],
    canales: ['SHOPIFY'], pagina: 1, paginas: 2, total: 51 };
  const contexto = {
    document: { getElementById: el, createElement: nodo },
    Tabulator: class {
      constructor(_destino, configuracion) { this.configuracion = configuracion; tablas.push(this); }
      destroy() { this.destruida = true; }
    },
  };
  const origen = (await readFile(new URL('../src/scripts/configuracion-canales.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace('export function crearConfiguracionCanales', 'function crearConfiguracionCanales');
  vm.runInNewContext(`${origen}\nglobalThis.crear = crearConfiguracionCanales;`, contexto);
  contexto.crear({
    request: async ruta => {
      peticiones.push(ruta);
      if (opciones.request) return opciones.request(ruta);
      return { json: async () => datos };
    },
    post: async (ruta, datos) => {
      envios.push({ ruta, datos });
      if (opciones.post) return opciones.post(ruta, datos);
      return { mensaje: 'Configuración guardada.' };
    },
    toast: (mensaje, tipo) => avisos.push({ mensaje, tipo }),
  });
  return { el, tablas, envios, peticiones, avisos, fila };
}

test('carga por demanda, muestra generales y usa tabla responsiva con texto literal', async () => {
  const app = await iniciar();
  assert.equal(app.peticiones.length, 0);
  await app.el('config-canales-abrir').listeners.click();
  assert.match(app.el('canales-generales').textContent, /lista de precios 1/);
  assert.equal(app.el('canales-lista').value, '1');
  assert.equal(app.el('canales-pago').value, '0');
  assert.equal(app.tablas[0].configuracion.responsiveLayout, 'collapse');
  assert.equal(app.tablas[0].configuracion.columnDefaults.formatter({ getValue: () => app.fila.canal }).textContent,
    '<script>canal</script>');
  await app.el('canales-siguiente').listeners.click();
  assert.match(app.peticiones.at(-1), /pagina=2$/);
  assert.equal(app.envios.length, 0);
});

test('editar usa UUID y desactivar envía valores generales sin llamar a creación de documentos', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  const editar = app.tablas[0].configuracion.columns.find(c => c.title === 'Acciones')
    .formatter({ getRow: () => ({ getData: () => app.fila }) });
  editar.listeners.click();
  assert.equal(app.el('canales-pago').value, '7');
  assert.equal(app.el('canales-canal').focused, true);
  app.el('canales-activa').checked = false;
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios[0].ruta, `/api/v1/configuracion/canales-inet/${app.fila.uuid}/`);
  assert.equal(app.envios[0].datos.activa, '');
  assert.equal(app.envios[0].datos.lista_precio, '1');
  assert.equal(app.avisos[0].tipo, 'success');
});

test('crear configuración y cancelar edición usan formulario y endpoint de colección', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'shopify';
  app.el('canales-pago').value = '4';
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios[0].ruta, '/api/v1/configuracion/canales-inet/');
  assert.equal(app.envios[0].datos.forma_pago, '4');
  assert.equal(app.el('canales-cancelar').hidden, true);
});

test('doble guardado no duplica operaciones y fallo conserva formulario con toast', async () => {
  let rechazar;
  const app = await iniciar({ post: () => new Promise((_r, reject) => { rechazar = reject; }) });
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'shopify';
  const primero = app.el('canales-editor').listeners.submit({ preventDefault() {} });
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios.length, 1);
  rechazar(new Error('Sin permiso para guardar.'));
  await primero;
  assert.equal(app.el('canales-canal').value, 'shopify');
  assert.equal(app.el('canales-guardar').disabled, false);
  assert.equal(app.avisos[0].tipo, 'error');
});

test('error de consulta usa toast y volver devuelve foco a administrar', async () => {
  const app = await iniciar({ request: async () => { throw new Error('Servicio no disponible.'); } });
  await app.el('config-canales-abrir').listeners.click();
  assert.equal(app.avisos[0].tipo, 'error');
  app.el('config-canales-volver').listeners.click();
  assert.equal(app.el('configuracion-canales-detalle').hidden, true);
  assert.equal(app.el('config-canales-abrir').focused, true);
});
