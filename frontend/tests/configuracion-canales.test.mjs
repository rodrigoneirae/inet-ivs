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
    lista_precio: 1, forma_pago: 7, forma_pago_cupon: 8, condicion_venta: 22, formas_pago: {},
    boleta_si_falta_tipo: true, activa: true };
  const datos = { generales: { lista_precio: 1, forma_pago: 0, condicion_venta: '0', vendedor: 12345678, bodega: 10, sucursal: 1 }, resultados: [fila],
    listas_precio: [{ codigo: 1, nombre: 'General' }, { codigo: 60, nombre: '<b>Web</b>' }],
    formas_pago: [{ codigo: 0, nombre: 'Efectivo' }, { codigo: 7, nombre: 'Transferencia' },
      { codigo: 8, nombre: 'Cupón de prueba' }, { codigo: 53, nombre: 'Mercado Pago' }],
    condiciones_venta: [{ codigo: 0, nombre: 'Contado' }, { codigo: 22, nombre: 'Web Ventipay' }],
    vendedores: [{ codigo: 87654321, nombre: 'Vendedor prueba' }],
    documentos_boleta: [{ codigo: 720, nombre: 'Boleta tienda' }],
    documentos_factura: [{ codigo: 775, nombre: 'Factura ecommerce' }],
    bodegas: [{ codigo: 5, nombre: 'Tienda Huechuraba', sucursal: 2 }],
    canales: ['c52434-09', 'www-wens-cl', 'portomenaje'],
    nombres_canales: { 'c52434-09': 'YAKU', 'www-wens-cl': 'WENS', portomenaje: 'PORTOMENAJE' },
    metodos_pago: { 'c52434-09': ['Mercado Pago Tarjetas', 'Mercado Pago Checkout Pro'],
      'www-wens-cl': ['Checkout Mercado Pago'], portomenaje: ['VentiPay'],
      mercado_livre: ['account_money', 'debvisa'] },
    pagina: 1, paginas: 2, total: 51 };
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

test('carga por demanda, muestra generales y usa tabla desplazable con texto literal', async () => {
  const app = await iniciar();
  assert.equal(app.peticiones.length, 0);
  await app.el('config-canales-abrir').listeners.click();
  assert.match(app.el('canales-generales').textContent, /lista de precios 1/);
  assert.equal(app.el('canales-lista').value, '1');
  assert.equal(app.el('canales-condicion').value, '');
  assert.equal(app.el('canales-condicion').children[1].textContent, '0 · Contado');
  assert.equal(app.tablas.length, 1);
  assert.equal(app.tablas[0].configuracion.columns.some(c => c.title === 'Forma de pago'), false);
  assert.equal(app.el('canales-cupon').value, '');
  assert.equal(app.el('canales-canal').children[1].textContent, 'YAKU · c52434-09');
  assert.equal(app.tablas[0].configuracion.responsiveLayout, false);
  assert.equal(app.tablas[0].configuracion.layout, 'fitData');
  assert.equal(app.tablas[0].configuracion.columnDefaults.formatter({ getValue: () => app.fila.canal }).textContent,
    '<script>canal</script>');
  await app.el('canales-siguiente').listeners.click();
  assert.match(app.peticiones.at(-1), /pagina=2$/);
  assert.equal(app.envios.length, 0);
});

test('muestra configuraciones aunque los maestros queden pendientes', async () => {
  const app = await iniciar({ request: async ruta => {
    if (ruta.includes('solo_opciones=1')) return new Promise(() => {});
    return { json: async () => ({
      generales: { lista_precio: 1, forma_pago: 0, vendedor: 12345678, bodega: 10, sucursal: 1 },
      resultados: [{ uuid: '11111111-1111-4111-8111-111111111111', canal: 'shopify', lista_precio: 60 }],
      pagina: 1, paginas: 1, total: 1,
    }) };
  } });
  app.el('config-canales-abrir').listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(app.tablas.length, 1);
  assert.equal(app.tablas[0].configuracion.data[0].canal, 'shopify');
  assert.match(app.el('canales-paginacion').textContent, /1 configuraciones/);
  assert.equal(app.el('canales-guardar').disabled, true);
});

test('muestra los métodos OC y sus códigos sin contar el cupón ni interpretar HTML', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  const columna = app.tablas[0].configuracion.columns.find(c => c.title === 'Métodos OC');
  const mostrar = (canal, formas_pago) => columna.formatter({
    getValue: () => formas_pago,
    getRow: () => ({ getData: () => ({ canal, forma_pago: 53, forma_pago_cupon: 900 }) }),
  });
  assert.deepEqual(mostrar('falabella', { ecommpay: 54 }).children[0].children
    .map(item => item.textContent), ['ecommpay', '54']);
  assert.deepEqual(mostrar('falabella', { ecommpay: 54, otro: 55 }).children
    .map(fila => fila.children.map(item => item.textContent)),
  [['ecommpay', '54'], ['otro', '55']]);
  assert.deepEqual(mostrar('portomenaje', {
    manual: 19, ventipay: 60, 'checkout mercado pago': 53, 'mercado pago tarjetas': 53,
  }).children.map(fila => fila.children.map(item => item.textContent)),
  [['manual', '19'], ['ventipay', '60'], ['Mercado Pago (checkout / tarjetas)', '53']]);
  assert.deepEqual(mostrar('c52434-09', {
    'mercado pago tarjetas': 22, 'mercado pago checkout pro': 53,
  }).children.map(fila => fila.children.map(item => item.textContent)),
  [['mercado pago tarjetas', '22'], ['mercadopago', '53']]);
  assert.equal(mostrar('c52434-09', { 'mercado pago checkout pro': 53 })
    .children[0].children[0].title, 'mercado pago checkout pro');
  assert.equal(mostrar('falabella', {}).textContent, 'Sin configurar');
  assert.equal(mostrar('mercado_livre', {}).textContent, 'Sin configurar');
  assert.deepEqual(mostrar('mercado_livre', { account_money: 53 }).children[0].children
    .map(item => item.textContent), ['account_money', '53']);
  assert.equal(mostrar('c52434-09', { '<b>tarjeta</b>': 53 }).children[0].children[0].textContent,
    '<b>tarjeta</b>');
  assert.equal(columna.variableHeight, true);
});

test('editar usa UUID y desactivar envía valores generales sin llamar a creación de documentos', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  const editar = app.tablas[0].configuracion.columns.find(c => c.title === 'Acciones')
    .formatter({ getRow: () => ({ getData: () => app.fila }) });
  editar.listeners.click();
  assert.equal(app.el('canales-lista').value, '1');
  assert.equal(app.el('canales-cupon').value, '8');
  assert.equal(app.el('canales-condicion').value, '22');
  assert.equal(app.el('canales-boleta-si-falta-tipo').checked, true);
  assert.equal(app.el('canales-canal').focused, true);
  app.el('canales-activa').checked = false;
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios[0].ruta, `/api/v1/configuracion/canales-inet/${app.fila.uuid}/`);
  assert.equal(app.envios[0].datos.activa, '');
  assert.equal(app.envios[0].datos.lista_precio, '1');
  assert.equal(app.envios[0].datos.forma_pago_cupon, '8');
  assert.equal(app.envios[0].datos.condicion_venta, '22');
  assert.equal(app.envios[0].datos.boleta_si_falta_tipo, 'true');
  assert.equal(app.avisos[0].tipo, 'success');
});

test('crear configuración y cancelar edición usan formulario y endpoint de colección', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = '__manual__';
  app.el('canales-canal').listeners.change();
  assert.equal(app.el('canales-canal-manual').hidden, false);
  app.el('canales-canal-manual').value = 'shopify';
  app.el('canales-canal-manual').listeners.input();
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios[0].ruta, '/api/v1/configuracion/canales-inet/');
  assert.equal(app.envios[0].datos.canal, 'shopify');
  assert.equal(Object.hasOwn(app.envios[0].datos, 'forma_pago'), false);
  assert.equal(app.el('canales-cancelar').hidden, true);
});

test('tiendas Shopify muestran sus métodos y guardan códigos distintos por OC', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'c52434-09';
  app.el('canales-canal').listeners.change();
  const filas = app.el('canales-metodos').children;
  assert.equal(filas.length, 2);
  assert.equal(filas[0].children[0].children[0].value, 'Mercado Pago Tarjetas');
  filas[0].children[1].children[0].value = '7';
  filas[1].children[1].children[0].value = '8';
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(app.envios[0].datos.formas_pago),
    { 'mercado pago tarjetas': 7, 'mercado pago checkout pro': 8 });
});

test('Mercado Libre configura cada método observado y el cupón aparte', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'MERCADO_LIVRE';
  app.el('canales-canal').listeners.change();
  assert.notEqual(app.el('canales-metodos-seccion').hidden, true);
  assert.equal(app.el('canales-pago-comun-contenedor').hidden, false);
  assert.equal(app.el('canales-metodos').children.length, 2);
  assert.equal(app.el('canales-metodos').children[0].children[1].hidden, true);
  app.el('canales-cupon').value = '9';
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios.length, 0);
  assert.equal(app.el('canales-pago-comun').focused, true);
  app.el('canales-pago-comun').value = '7';
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(Object.hasOwn(app.envios[0].datos, 'forma_pago'), false);
  assert.equal(app.envios[0].datos.forma_pago_cupon, '9');
  assert.deepEqual(JSON.parse(app.envios[0].datos.formas_pago), { account_money: 7, debvisa: 7 });
});

test('Mercado Libre exige elegir código común cuando la configuración anterior está incompleta', async () => {
  const app = await iniciar();
  app.fila.canal = 'mercado_livre';
  app.fila.formas_pago = { account_money: 53 };
  await app.el('config-canales-abrir').listeners.click();
  app.tablas[0].configuracion.columns.find(c => c.title === 'Acciones')
    .formatter({ getRow: () => ({ getData: () => app.fila }) }).listeners.click();
  assert.equal(app.el('canales-pago-comun').value, '');
  app.el('canales-pago-comun').value = '53';
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(app.envios[0].datos.formas_pago), { account_money: 53, debvisa: 53 });
});

test('Shopify presenta TR como transferencia y los demás métodos como TC', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'c52434-09';
  app.el('canales-canal').listeners.change();
  assert.match(app.el('canales-metodos-ayuda').textContent, /solo TR es transferencia/);
  assert.equal(app.el('canales-pago-comun-contenedor').hidden, true);
  assert.notEqual(app.el('canales-metodos-seccion').hidden, true);
});

test('envía despacho y modalidad de cliente elegidos por canal', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'c52434-09';
  app.el('canales-producto-despacho').value = '8030001';
  app.el('canales-modo-cliente').value = 'api';
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios[0].datos.producto_despacho, '8030001');
  assert.equal(app.envios[0].datos.modo_cliente, 'api');
});

test('doble guardado no duplica operaciones y fallo conserva formulario con toast', async () => {
  let rechazar;
  const app = await iniciar({ post: () => new Promise((_r, reject) => { rechazar = reject; }) });
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'c52434-09';
  const primero = app.el('canales-editor').listeners.submit({ preventDefault() {} });
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios.length, 1);
  rechazar(new Error('Sin permiso para guardar.'));
  await primero;
  assert.equal(app.el('canales-canal').value, 'c52434-09');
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

test('selectores muestran código y nombre literal y permiten elegir ambos maestros', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  assert.equal(app.el('canales-lista').children[1].textContent, '60 · <b>Web</b>');
  assert.equal(app.el('canales-cupon').children[3].textContent, '8 · Cupón de prueba');
  assert.equal(app.el('canales-vendedor').value, '');
  assert.match(app.el('canales-vendedor').children[0].textContent, /Usar vendedor general \(12345678\)/);
  assert.equal(app.el('canales-vendedor').children[1].textContent, '87654321 · Vendedor prueba');
  assert.equal(app.el('canales-documento-boleta').children[1].textContent, '720 · Boleta tienda');
  assert.equal(app.el('canales-documento-factura').children[1].textContent, '775 · Factura ecommerce');
  app.el('canales-canal').value = 'shopify';
  app.el('canales-lista').value = '60';
  app.el('canales-cupon').value = '8';
  app.el('canales-boleta-si-falta-tipo').checked = true;
  app.el('canales-vendedor').value = '87654321';
  app.el('canales-documento-boleta').value = '720';
  app.el('canales-documento-factura').value = '775';
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios[0].datos.lista_precio, '60');
  assert.equal(Object.hasOwn(app.envios[0].datos, 'forma_pago'), false);
  assert.equal(app.envios[0].datos.forma_pago_cupon, '8');
  assert.equal(app.envios[0].datos.boleta_si_falta_tipo, 'true');
  assert.equal(app.envios[0].datos.vendedor, '87654321');
  assert.equal(app.envios[0].datos.documento_boleta, '720');
  assert.equal(app.envios[0].datos.documento_factura, '775');
});

test('edición conserva vendedor fuera de catálogo y cancelar vuelve al general', async () => {
  const app = await iniciar();
  app.fila.vendedor = 22222222;
  app.fila.documento_boleta = 722;
  app.fila.documento_factura = 771;
  await app.el('config-canales-abrir').listeners.click();
  const editar = app.tablas[0].configuracion.columns.find(c => c.title === 'Acciones')
    .formatter({ getRow: () => ({ getData: () => app.fila }) });
  editar.listeners.click();
  assert.equal(app.el('canales-vendedor').value, '22222222');
  assert.match(app.el('canales-vendedor').children.at(-1).textContent, /no disponible/);
  assert.equal(app.el('canales-documento-boleta').value, '722');
  assert.equal(app.el('canales-documento-factura').value, '771');
  app.el('canales-cancelar').listeners.click();
  assert.equal(app.el('canales-vendedor').value, '');
  assert.equal(app.el('canales-documento-boleta').value, '');
  assert.equal(app.el('canales-documento-factura').value, '');
});

test('elegir bodega muestra su sucursal y envía solo el código de bodega', async () => {
  const app = await iniciar();
  await app.el('config-canales-abrir').listeners.click();
  app.el('canales-canal').value = 'c52434-09';
  assert.match(app.el('canales-bodega-sucursal').textContent, /atención: 1/);
  assert.match(app.el('canales-bodega').children[1].textContent, /5 · Tienda Huechuraba · Sucursal 2/);
  app.el('canales-bodega').value = '5';
  app.el('canales-bodega').listeners.change();
  assert.match(app.el('canales-bodega-sucursal').textContent, /atención: 2/);
  await app.el('canales-editor').listeners.submit({ preventDefault() {} });
  assert.equal(app.envios[0].datos.bodega, '5');
  assert.equal(Object.hasOwn(app.envios[0].datos, 'sucursal'), false);
});

test('fallo de maestros informa y conserva códigos generales y de edición ausentes', async () => {
  const app = await iniciar({ request: async () => ({ json: async () => ({
    generales: { lista_precio: 1, forma_pago: 0 }, listas_precio: [], formas_pago: [],
    aviso_catalogos: 'Maestros no disponibles.', canales: [], resultados: [],
    pagina: 1, paginas: 1, total: 0,
  }) }) });
  await app.el('config-canales-abrir').listeners.click();
  assert.equal(app.el('canales-catalogos-aviso').textContent, 'Maestros no disponibles.');
  assert.match(app.el('canales-lista').children[0].textContent, /no disponible/);
  const editar = app.tablas[0].configuracion.columns.find(c => c.title === 'Acciones')
    .formatter({ getRow: () => ({ getData: () => app.fila }) });
  editar.listeners.click();
  assert.equal(app.el('canales-lista').value, '1');
});
