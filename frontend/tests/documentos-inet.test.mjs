import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const registro = {
  uuid: '11111111-1111-4111-8111-111111111111', tipo: 'Atención', documento: 771,
  referencia: 'PRUEBA-FICTICIA', cliente: '<img src=x onerror=error()>',
  estado: 'R', estado_descripcion: 'Retenido', puede_enviar: true,
};

async function iniciar(opciones = {}) {
  const elementos = new Map();
  const tablas = [];
  const peticiones = [];
  const envios = [];
  const avisos = [];
  const modales = [];
  const filtros = new Map();
  function elemento() {
    return {
      children: [], listeners: {}, attributes: {}, hidden: true,
      append(...hijos) { this.children.push(...hijos); },
      replaceChildren(...hijos) { this.children = hijos; },
      setAttribute(nombre, valor) { this.attributes[nombre] = valor; },
      addEventListener(nombre, accion) { this.listeners[nombre] = accion; },
      focus() { this.focused = true; },
      close() { this.open = false; },
    };
  }
  function el(id) {
    if (!elementos.has(id)) elementos.set(id, elemento());
    return elementos.get(id);
  }
  const resultado = {
    resultados: [{ ...registro }], pagina: 1, paginas: 2, total: 21, cola_habilitada: true,
  };
  const contexto = {
    document: { getElementById: el, createElement: elemento },
    window: { setTimeout, clearTimeout },
    FormData: class { constructor() { return filtros; } },
    URLSearchParams, Intl,
    Tabulator: class {
      constructor(destino, configuracion) { this.destino = destino; this.configuracion = configuracion; tablas.push(this); }
      destroy() { this.destruida = true; }
    },
  };
  const origen = (await readFile(new URL('../src/scripts/documentos-inet.js', import.meta.url), 'utf8'))
    .replace("import { TabulatorFull as Tabulator } from 'tabulator-tables';", '')
    .replace('export function crearPanelDocumentos', 'function crearPanelDocumentos');
  vm.runInNewContext(`${origen}\nglobalThis.crear = crearPanelDocumentos;`, contexto);
  const panel = contexto.crear({
    request: async ruta => {
      peticiones.push(ruta);
      if (opciones.request) return opciones.request(ruta);
      return { json: async () => ruta.includes('?') ? resultado : {
        documento: { ...registro, ...opciones.detalle },
        lineas: [{ nro_linea: 1, producto_ventas: '<script>ficticio</script>' }],
      } };
    },
    post: async (ruta, datos) => {
      envios.push({ ruta, datos });
      if (opciones.post) return opciones.post(ruta, datos);
      return { mensaje: 'Documento creado en I-NET.' };
    },
    toast: (mensaje, tipo) => avisos.push({ mensaje, tipo }),
    openModal: (id, titulo, descripcion, contenido) => {
      el(id).open = true;
      modales.push({ id, titulo, descripcion, contenido });
    },
  });
  return { panel, el, tablas, resultado, filtros, peticiones, envios, avisos, modales };
}

function acciones(tabla, doc = registro) {
  const celda = { getRow: () => ({ getData: () => doc }) };
  const detalle = tabla.configuracion.columns.find(c => c.title === 'Detalle').formatter(celda);
  const estado = tabla.configuracion.columns.find(c => c.title === 'I-NET').formatter(celda);
  return [detalle, ...estado.children.filter(n => n.type === 'button')];
}

function descendientes(nodo) {
  return [nodo, ...(nodo.children || []).flatMap(descendientes)];
}

function buscar(nodo, texto) {
  return descendientes(nodo).find(n => n.textContent === texto);
}

test('documentos muestra tabla desplazable, paginación y texto no interpretable como HTML', async () => {
  const app = await iniciar();
  await app.panel.abrir();
  assert.equal(app.tablas[0].configuracion.responsiveLayout, false);
  assert.equal(app.tablas[0].configuracion.layout, 'fitData');
  assert.equal(app.el('documentos-paginacion').textContent, '21 documentos · Página 1 de 2');
  assert.equal(app.el('documentos-anterior').disabled, true);
  assert.equal(app.el('documentos-siguiente').disabled, false);
  const celda = app.tablas[0].configuracion.columnDefaults.formatter({ getValue: () => registro.cliente });
  assert.equal(celda.textContent, registro.cliente);
  const columnas = Array.from(app.tablas[0].configuracion.columns, c => c.title);
  assert.deepEqual(columnas.slice(0, columnas.indexOf('Atención')),
    ['OC / Referencia', 'Cliente', 'Fecha', 'Ítems', 'Venta', 'Operación', 'Documento solicitado']);
  assert.deepEqual(columnas.slice(columnas.indexOf('Atención'), columnas.indexOf('I-NET')),
    ['Atención', 'Tipo', 'Número I-NET']);
  assert.ok(columnas.indexOf('Log') > columnas.indexOf('I-NET'));
});

test('Log abre directamente el historial del registro, sin enviar nada', async () => {
  const app = await iniciar();
  await app.panel.abrir();
  const columna = app.tablas[0].configuracion.columns.find(c => c.title === 'Log');
  const botonLog = columna.formatter({ getRow: () => ({ getData: () => registro }) });
  assert.equal(botonLog.textContent, 'Ver log');
  await botonLog.listeners.click();
  assert.equal(app.peticiones.at(-1), `/api/v1/documentos-inet/${registro.uuid}/`);
  assert.equal(app.modales.at(-1).id, 'documentos-modal');
  const historial = app.modales.at(-1).contenido.children.find(n => n.attributes.role === 'tabpanel'
    && n.attributes['aria-labelledby']?.endsWith('tab-2'));
  assert.equal(historial.hidden, false);
  assert.equal(app.envios.length, 0);
});

test('sin registros usa el mensaje de la tabla, sin una tarjeta adicional', async () => {
  const app = await iniciar();
  app.resultado.resultados = [];
  app.resultado.total = 0;
  app.resultado.paginas = 1;
  app.resultado.cola_habilitada = false;
  await app.panel.abrir();
  assert.equal(app.el('documentos-cola').textContent, 'Envío automático deshabilitado');
  assert.equal(app.tablas[0].configuracion.placeholder, 'Sin registros recibidos.');
  app.filtros.set('estado', 'E');
  await app.panel.abrir();
  assert.equal(app.tablas.at(-1).configuracion.placeholder, 'No hay documentos que coincidan con los filtros.');
});

test('filtros se consultan en servidor y se conservan al cambiar página', async () => {
  const app = await iniciar();
  await app.panel.abrir();
  const columnas = app.tablas[0].configuracion.columns;
  const operacion = columnas.find(c => c.title === 'Operación').headerFilter();
  const documento = columnas.find(c => c.title === 'Documento solicitado').headerFilter();
  operacion.value = '0';
  operacion.listeners.change();
  documento.value = '771';
  documento.listeners.change();
  await app.panel.abrir();
  assert.equal(app.tablas.at(-1).configuracion.columns.find(c => c.title === 'Operación').headerFilter().value, '0');
  await app.el('documentos-siguiente').listeners.click();
  const consulta = new URLSearchParams(app.peticiones.at(-1).split('?')[1]);
  assert.equal(consulta.get('pagina'), '2');
  assert.equal(consulta.get('documento'), '771');
  assert.equal(consulta.get('origen'), '0');
});

test('abrir y confirmar detalle no envía sin confirmación explícita', async () => {
  const app = await iniciar();
  await app.panel.abrir();
  await acciones(app.tablas[0])[0].listeners.click();
  assert.match(app.modales.at(-1).titulo, /Atención · Tipo 771/);
  assert.equal(app.tablas.length, 1);
  buscar(app.modales.at(-1).contenido, 'Líneas').listeners.click();
  assert.equal(app.tablas.at(-1).configuracion.paginationSize, 10);
  assert.equal(app.envios.length, 0);
  acciones(app.tablas[0])[1].listeners.click();
  assert.equal(app.modales.at(-1).titulo, 'Confirmar envío individual');
  assert.equal(app.modales.at(-1).id, 'documentos-confirm-modal');
  const botones = app.modales.at(-1).contenido.children.at(-1).children;
  assert.equal(botones[0].focused, true);
  assert.equal(app.envios.length, 0);
  await botones[1].listeners.click();
  assert.equal(app.envios.length, 1);
  assert.equal(app.envios[0].ruta, `/api/v1/documentos-inet/${registro.uuid}/enviar/`);
  assert.equal(app.envios[0].datos.confirmar, 'true');
  assert.equal(app.avisos[0].tipo, 'success');
});

test('no ofrece enviar registros bloqueados por el servidor', async () => {
  const app = await iniciar();
  await app.panel.abrir();
  for (const estado of ['E', 'RV', 'PR', 'RS']) {
    const botones = acciones(app.tablas[0], { ...registro, estado, puede_enviar: false });
    assert.equal(botones.length, 1);
    assert.equal(botones[0].textContent, 'Ver detalle');
  }
});

test('doble confirmación solo inicia una petición y los errores son toast', async () => {
  let rechazar;
  const app = await iniciar({ post: () => new Promise((_resolver, reject) => { rechazar = reject; }) });
  await app.panel.abrir();
  acciones(app.tablas[0])[1].listeners.click();
  const confirmar = app.modales.at(-1).contenido.children.at(-1).children[1];
  const primerEnvio = confirmar.listeners.click();
  await confirmar.listeners.click();
  assert.equal(app.envios.length, 1);
  assert.equal(confirmar.disabled, true);
  rechazar(new Error('Resultado incierto. Revisar en I-NET.'));
  await primerEnvio;
  assert.equal(app.avisos[0].tipo, 'error');
  assert.match(app.avisos[0].mensaje, /Resultado incierto/);
  assert.ok(app.peticiones.includes(`/api/v1/documentos-inet/${registro.uuid}/`));
});

test('respuesta vieja no reemplaza el resultado de una consulta nueva', async () => {
  let terminar;
  let numero = 0;
  const app = await iniciar({ request: async () => {
    numero++;
    if (numero === 1) return new Promise(resolve => { terminar = resolve; });
    return { json: async () => ({ resultados: [], pagina: 1, paginas: 1, total: 0 }) };
  } });
  const primera = app.panel.abrir();
  await app.panel.abrir();
  terminar({ json: async () => ({ resultados: [registro], pagina: 1, paginas: 1, total: 1 }) });
  await primera;
  assert.equal(app.el('documentos-paginacion').textContent, '0 documentos · Página 1 de 1');
  assert.equal(app.tablas.length, 1);
});

test('reintento exige verificar referencia y envía la revisión del rechazo', async () => {
  const revision = 'a'.repeat(64);
  const rechazado = { ...registro, estado: 'ER', puede_enviar: false,
    puede_reintentar: true, revision_reintento: revision };
  const app = await iniciar();
  app.resultado.resultados[0] = rechazado;
  await app.panel.abrir();
  const botones = acciones(app.tablas[0], rechazado);
  assert.equal(botones[1].textContent, 'Reintentar…');
  botones[1].listeners.click();
  const modal = app.modales.at(-1);
  assert.equal(modal.titulo, 'Confirmar reintento');
  const confirmar = modal.contenido.children.at(-1).children[1];
  assert.equal(confirmar.disabled, true);
  await confirmar.listeners.click();
  assert.equal(app.envios.length, 0);
  const etiqueta = modal.contenido.children.find(n => n.children?.some(c => c.type === 'checkbox'));
  const checkbox = etiqueta.children.find(n => n.type === 'checkbox');
  checkbox.checked = true;
  checkbox.listeners.change();
  assert.equal(confirmar.disabled, false);
  await confirmar.listeners.click();
  assert.equal(app.envios[0].ruta, `/api/v1/documentos-inet/${registro.uuid}/reintentar/`);
  assert.equal(app.envios[0].datos.verificado_en_inet, 'true');
  assert.equal(app.envios[0].datos.revision, revision);
});

test('detalle usa numeración I-NET y muestra respuesta e historial como texto', async () => {
  const app = await iniciar({ request: async ruta => ({ json: async () => ruta.includes('?') ? {
    resultados: [registro], pagina: 1, paginas: 1, total: 1,
  } : {
    documento: { ...registro, puede_enviar: false, puede_reintentar: true },
    lineas: [{ nro_linea: 5, nro_linea_envio: 4 }],
    errores_inet: [{ codigo: 1, descripcion: '<script>rechazo ficticio</script>' }],
    historial: [{ numero: 1, estado: 'ER', historico: true, fecha: '2026-11-27T00:00:00Z',
      errores: [{ descripcion: '<img src=x onerror=error()>' }] }],
  } }) });
  await app.panel.abrir();
  await acciones(app.tablas[0])[0].listeners.click();
  const contenido = app.modales.at(-1).contenido;
  function textos(nodo) {
    return [nodo.textContent || '', ...(nodo.children || []).flatMap(textos)];
  }
  const texto = textos(contenido).join('\n');
  assert.match(texto, /Respuesta de I-NET/);
  assert.match(texto, /Código 1: <script>rechazo ficticio<\/script>/);
  assert.match(texto, /Histórico preservado/);
  assert.match(texto, /<img src=x onerror=error\(\)>/);
  buscar(contenido, 'Líneas').listeners.click();
  assert.ok(app.tablas.at(-1).configuracion.columns.some(c => c.field === 'nro_linea_envio'));
});

test('JSON de último envío e intento se carga solo al pulsar y se muestra como texto', async () => {
  const uuidIntento = '44444444-4444-4444-8444-444444444444';
  const app = await iniciar({ request: async ruta => ({ json: async () => {
    if (ruta.endsWith('/mensajes/')) return {
      solicitud: { DocumentoComercial: { texto: '<script>ficticio</script>' } },
      respuesta: null, envoltura_reconstruida: true,
    };
    if (ruta.includes('?')) return { resultados: [registro], pagina: 1, paginas: 1, total: 1 };
    return {
      documento: registro, lineas: [], puede_ver_mensajes: true, mensajes_disponibles: true,
      historial: [{ uuid: uuidIntento, numero: 1, estado: 'ER', fecha: '2026-11-27T00:00:00Z', errores: [] }],
    };
  } }) });
  await app.panel.abrir();
  await acciones(app.tablas[0])[0].listeners.click();
  assert.equal(app.peticiones.filter(ruta => ruta.endsWith('/mensajes/')).length, 0);
  const contenido = app.modales.at(-1).contenido;
  const ultimo = buscar(contenido, 'Ver JSON del último envío / respuesta');
  assert.equal(ultimo.attributes['aria-haspopup'], 'dialog');
  await ultimo.listeners.click();
  assert.equal(app.peticiones.at(-1), `/api/v1/documentos-inet/${registro.uuid}/mensajes/`);
  assert.equal(app.modales.at(-1).id, 'documentos-json-modal');
  const visor = app.modales.at(-1).contenido;
  const paneles = visor.children.filter(n => n.attributes.role === 'tabpanel');
  assert.equal(paneles[0].hidden, false);
  assert.equal(paneles[1].hidden, true);
  assert.match(paneles[0].children[0].textContent, /<script>ficticio<\/script>/);
  assert.equal(paneles[0].children[0].tabIndex, 0);
  buscar(visor, 'Respuesta').listeners.click();
  assert.equal(paneles[0].hidden, true);
  assert.equal(paneles[1].hidden, false);
  assert.match(paneles[1].children[0].textContent, /No disponible/);
  const ajuste = descendientes(visor).find(n => n.type === 'checkbox');
  ajuste.checked = false;
  ajuste.listeners.change();
  assert.equal(paneles[0].children[0].className, 'documentos-json');
  const verHistorico = buscar(contenido, 'Ver JSON enviado / respuesta');
  await verHistorico.listeners.click();
  assert.equal(app.peticiones.at(-1), `/api/v1/documentos-inet/${registro.uuid}/intentos/${uuidIntento}/mensajes/`);
  assert.equal(app.envios.length, 0);
});

test('sin permiso no ofrece mensajes completos y errores de lectura usan toast', async () => {
  const app = await iniciar({ request: async ruta => {
    if (ruta.endsWith('/mensajes/')) throw new Error('No fue posible leer el JSON guardado.');
    return { json: async () => ruta.includes('?') ? {
      resultados: [registro], pagina: 1, paginas: 1, total: 1,
    } : { documento: registro, lineas: [], puede_ver_mensajes: true, mensajes_disponibles: true } };
  } });
  await app.panel.abrir();
  await acciones(app.tablas[0])[0].listeners.click();
  const boton = buscar(app.modales.at(-1).contenido, 'Ver JSON del último envío / respuesta');
  await boton.listeners.click();
  assert.equal(app.avisos.at(-1).tipo, 'error');
  assert.match(app.avisos.at(-1).mensaje, /JSON guardado/);
  assert.equal(boton.disabled, false);
  const consulta = await iniciar();
  await consulta.panel.abrir();
  await acciones(consulta.tablas[0])[0].listeners.click();
  assert.equal(descendientes(consulta.modales.at(-1).contenido).some(n => n.textContent?.startsWith('Ver JSON')), false);
});

test('pestañas accesibles con teclado y líneas inicializadas una sola vez', async () => {
  const app = await iniciar();
  await app.panel.abrir();
  await acciones(app.tablas[0])[0].listeners.click();
  const contenido = app.modales.at(-1).contenido;
  const resumen = buscar(contenido, 'Resumen');
  const lineas = buscar(contenido, 'Líneas');
  const historial = buscar(contenido, 'Historial');
  assert.equal(resumen.attributes['aria-selected'], 'true');
  let prevenido = false;
  resumen.listeners.keydown({ key: 'ArrowRight', preventDefault() { prevenido = true; } });
  assert.equal(prevenido, true);
  assert.equal(lineas.focused, true);
  assert.equal(lineas.tabIndex, 0);
  assert.equal(resumen.tabIndex, -1);
  assert.equal(app.tablas.length, 2);
  lineas.listeners.keydown({ key: 'End', preventDefault() {} });
  assert.equal(historial.attributes['aria-selected'], 'true');
  lineas.listeners.click();
  assert.equal(app.tablas.length, 2);
  assert.equal(app.envios.length, 0);
});
