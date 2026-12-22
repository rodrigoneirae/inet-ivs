import { TabulatorFull as Tabulator } from 'tabulator-tables';

const $ = (selector) => document.querySelector(selector);
const apiBase = $('meta[name="api-base"]').content;

const CLAVE_INVENTARIO_SESION = 'inet-ivs:inventario-seleccionado';
const CLAVE_ZONA_SESION = 'inet-ivs:inventario-zona-seleccionada';
/** Solo acepta inventarios presentes en la lista cargada. */
function inventarioConocido(id) {
  return inventoryRows.some((row) => row.id === id) ? id : '';
}

function fijarSidebar(abierto) {
  $('#sidebar').dataset.state = abierto ? 'open' : 'closed';
  $('#sidebar-backdrop').hidden = !abierto;
  $('#menu-toggle').setAttribute('aria-expanded', String(abierto));
}

$('#menu-toggle').addEventListener('click', () => fijarSidebar($('#sidebar').dataset.state !== 'open'));
$('#sidebar-backdrop').addEventListener('click', () => fijarSidebar(false));
$('#sidebar-collapse').addEventListener('click', () => {
  const contraido = $('#sidebar').dataset.collapsed !== 'true';
  $('#sidebar').dataset.collapsed = String(contraido);
  $('#sidebar-collapse').setAttribute('aria-expanded', String(!contraido));
  $('#sidebar-collapse').setAttribute('aria-label', contraido ? 'Expandir el menú' : 'Contraer el menú');
  try { localStorage.setItem('inet-ivs:menu', contraido ? 'collapsed' : 'expanded'); } catch { /* Almacenamiento no disponible. */ }
});
try {
  const contraido = localStorage.getItem('inet-ivs:menu') === 'collapsed';
  $('#sidebar').dataset.collapsed = String(contraido);
  $('#sidebar-collapse').setAttribute('aria-expanded', String(!contraido));
  $('#sidebar-collapse').setAttribute('aria-label', contraido ? 'Expandir el menú' : 'Contraer el menú');
} catch { /* Almacenamiento no disponible. */ }

try {
  const tema = localStorage.getItem('inet-ivs:tema');
  document.documentElement.classList.toggle('dark', tema === 'dark'
    || (!tema && window.matchMedia?.('(prefers-color-scheme: dark)').matches));
} catch { /* Almacenamiento no disponible. */ }
$('#theme-toggle').addEventListener('click', () => {
  document.documentElement.classList.toggle('dark');
  try { localStorage.setItem('inet-ivs:tema', document.documentElement.classList.contains('dark') ? 'dark' : 'light'); }
  catch { /* Almacenamiento no disponible. */ }
});

let csrf = '';
let inventoryRows = [];
let inventoryPage = 1;
let inventoryHasMore = false;
let detalle = null;
let validationTable = null;
let faltantesTable = null;
let coincidentesTable = null;
let reportType = 'diferencia';
let toastTimer = null;

function toast(message, variant = 'info') {
  const element = $('#toast');
  if (!element) return;
  const text = $('#toast-message');
  if (text) text.textContent = message;
  const icon = $('#toast-icon');
  if (icon) icon.setAttribute('href', { success: '#icon-check', error: '#icon-alerta', info: '#icon-info' }[variant] || '#icon-info');
  element.dataset.variant = variant;
  element.hidden = false;
  if (window.clearTimeout) window.clearTimeout(toastTimer);
  if (window.setTimeout) toastTimer = window.setTimeout(() => { element.hidden = true; }, 6000);
}

function escapar(valor) {
  return String(valor ?? '').replace(/[&<>"']/g, (caracter) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[caracter]));
}

function chip(texto, variante) {
  const elemento = document.createElement('span');
  elemento.className = `chip chip-${variante}`;
  elemento.textContent = texto;
  return elemento;
}

function fechaCorta(iso) {
  if (!iso) return '';
  const fecha = new Date(iso);
  return Number.isNaN(fecha.getTime()) ? '' : fecha.toLocaleDateString('es-CL', { day: '2-digit', month: 'short', year: 'numeric' });
}

function resumenBodegas(inventario) {
  const bodegas = inventario.bodegas || [];
  return bodegas.length ? bodegas.map((bodega) => bodega.codigo).join(', ') : inventario.bodega;
}

function mostrarCantidad(valor) {
  if (valor === null || valor === undefined || valor === '') return '—';
  const texto = String(valor);
  return texto.includes('.') ? texto.replace(/0+$/, '').replace(/\.$/, '') : texto;
}

function mostrarContadores(fila) {
  const partes = [['A', fila.contador_a], ['B', fila.contador_b], ['Único', fila.contador_unico]]
    .filter(([, contador]) => contador)
    .map(([etiqueta, contador]) => `${etiqueta}: ${contador}`);
  return partes.join(' · ') || '—';
}

function resultadoHtml(fila) {
  const etiquetas = {
    coincidente: ['Coincidente', 'chip-success'],
    diferencia: ['No coincidente', 'chip-warning'],
    faltante: ['Faltante', 'chip-danger'],
    pendiente: ['Pendiente', 'chip-neutral'],
  };
  const [texto, variante] = etiquetas[fila.estado] || [fila.estado, 'chip-neutral'];
  const chipResultado = chip(texto, variante);
  if (fila.validado) {
    const marca = chip('validado', 'chip-primary');
    const contenedor = document.createElement('span');
    contenedor.className = 'inline-flex flex-wrap gap-1';
    contenedor.append(chipResultado, marca);
    return contenedor.outerHTML;
  }
  return chipResultado.outerHTML;
}

function botonValidar(fila, origen, texto, modo = 'conteo') {
  const etiqueta = `${texto} para ${fila.producto} en ${fila.ubicacion_codigo}`;
  const clase = modo === 'otro' ? 'btn-secondary' : 'btn-primary';
  return `<button type="button" class="btn ${clase} btn-sm whitespace-nowrap" data-accion="validar" data-ubicacion="${escapar(fila.ubicacion)}" data-producto="${escapar(fila.producto)}" data-origen="${escapar(origen)}" data-modo="${escapar(modo)}" aria-label="${escapar(etiqueta)}">${escapar(texto)}</button>`;
}

/** Lado contado de la fila: 'a', 'b' o 'unico'. */
function ladoContado(fila) {
  if (fila.a !== null && fila.a !== undefined) return 'a';
  if (fila.b !== null && fila.b !== undefined) return 'b';
  return 'unico';
}

/** Cantidad registrada en el lado contado. */
function cantidadRegistrada(fila) {
  const lado = ladoContado(fila);
  return lado === 'a' ? fila.a : lado === 'b' ? fila.b : fila.unico;
}

function nombreLado(lado) {
  if (lado === 'unico') return 'conteo único';
  return `parte ${lado.toUpperCase()}`;
}

function botonesValidacionHtml(fila) {
  if (fila.estado === 'diferencia') {
    return `<div class="flex flex-wrap justify-end gap-1">
      ${botonValidar(fila, 'a', `A (${mostrarCantidad(fila.a)})`)}
      ${botonValidar(fila, 'b', `B (${mostrarCantidad(fila.b)})`)}
      ${botonValidar(fila, 'a', 'Otro', 'otro')}
    </div>`;
  }
  if (fila.estado === 'faltante') {
    const lado = ladoContado(fila);
    const cantidad = cantidadRegistrada(fila);
    return `<div class="flex flex-wrap justify-end gap-1">
      ${botonValidar(fila, lado, `Confirmar (${mostrarCantidad(cantidad)})`)}
      ${botonValidar(fila, lado, 'Otro', 'otro')}
    </div>`;
  }
  if (fila.validado) {
    const origen = { a: 'Parte A', b: 'Contraparte B', unico: 'Conteo único' }[fila.origen_validado] || 'Conteo';
    const corregida = fila.cantidad_corregida != null ? ` · real ${mostrarCantidad(fila.cantidad_corregida)}` : '';
    const cantidad = fila.cantidad_validada != null ? ` · ${mostrarCantidad(fila.cantidad_validada)}` : '';
    return `<span class="chip chip-primary whitespace-nowrap">Validado: ${escapar(origen)}${escapar(cantidad)}${escapar(corregida)}</span>`;
  }
  return '<span class="text-xs text-ink-subtle">—</span>';
}

async function api(ruta, cuerpo) {
  const respuesta = await fetch(`${apiBase}/api/v1/inventarios/${ruta}`, {
    credentials: apiBase ? 'include' : 'same-origin',
    method: cuerpo === undefined ? 'GET' : 'POST',
    headers: cuerpo === undefined ? {} : { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
    body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
  });
  const contentType = (respuesta.headers.get('content-type') || '').toLowerCase();
  if (!contentType.includes('application/json')) {
    const texto = await respuesta.text().catch(() => '');
    const detalle = texto.includes('csrf') ? ' Posible token CSRF vencido: recarga la página.'
      : texto.includes('Exception') || texto.includes('Traceback') ? ' Hay un error del servidor: revisa el log de Django.'
        : '';
    throw new Error(`La API respondió con una página en lugar de JSON (${respuesta.status}, ${ruta}).${detalle}`);
  }
  const datos = await respuesta.json();
  if (!respuesta.ok) throw new Error(datos.error || `Error HTTP ${respuesta.status}.`);
  return datos;
}

async function cargarSesion() {
  const respuesta = await fetch(`${apiBase}/api/v1/sesion/`, { credentials: apiBase ? 'include' : 'same-origin' });
  if (!respuesta.ok) throw new Error('No se pudo consultar la sesión.');
  const datos = await respuesta.json();
  if (!datos.puede_supervisar_inventario) { window.location.assign('/'); return false; }
  csrf = datos.csrf || '';
  $('#username').textContent = datos.usuario || '';
  $('#user-initials').textContent = (datos.usuario || '?').slice(0, 2).toUpperCase();
  $('#nav-orders').hidden = !datos.puede_ver_pedidos;
  $('#nav-shopify').hidden = !datos.puede_ver_shopify;
  $('#nav-ecommerce').hidden = !(datos.puede_ver_pedidos || datos.puede_ver_shopify);
  $('#nav-stock').hidden = !datos.puede_ver_stock;
  $('#nav-documentos-inet').hidden = !datos.puede_ver_documentos_inet;
  $('#nav-catalogo').hidden = !datos.puede_ver_catalogo_web;
  $('#nav-configuracion').hidden = !(datos.puede_configurar_usuarios
    || datos.puede_administrar_token || datos.puede_configurar_canales_inet);
  return true;
}

$('#logout').addEventListener('click', async () => {
  try {
    const respuesta = await fetch(`${apiBase}/api/v1/salir/`, {
      method: 'POST', credentials: apiBase ? 'include' : 'same-origin',
      headers: { 'X-CSRFToken': csrf },
    });
    if (!respuesta.ok) throw new Error('No se pudo cerrar la sesión.');
    window.location.assign('/');
  } catch (error) { toast(error.message, 'error'); }
});

async function cargarInventarios() {
  inventoryRows = [];
  inventoryPage = 1;
  do {
    const datos = await api(`?pagina=${inventoryPage}&tamano=25`);
    inventoryRows.push(...datos.inventarios);
    inventoryHasMore = !!datos.hay_mas;
    inventoryPage += 1;
  } while (inventoryHasMore);
  renderInventarios();
}

function renderInventarios() {
  const select = $('#summary-inventory');
  if (!select) return;
  const zonaActual = select.value;
  select.replaceChildren();
  const vacia = document.createElement('option');
  vacia.value = '';
  vacia.textContent = 'Selecciona un inventario';
  select.append(vacia);
  for (const row of inventoryRows) {
    const option = document.createElement('option');
    option.value = row.id;
    option.textContent = `${row.nombre} · Stock: ${resumenBodegas(row)} · ${row.estado === 'abierto' ? 'Abierto' : 'Cerrado'} · ${fechaCorta(row.creado_en)}`;
    select.append(option);
  }
  select.value = zonaActual;
}

function zonasDisponibles() {
  if (!detalle) return [];
  return [...new Set((detalle.resultados || []).map((fila) => fila.zona).filter(Boolean))].sort();
}

function renderZonas(zonaPreferida = '') {
  const select = $('#summary-zone');
  if (!select) return;
  const anterior = zonaPreferida || select.value || zonaGuardada();
  select.replaceChildren();
  const vacia = document.createElement('option');
  vacia.value = '';
  vacia.textContent = 'Selecciona una zona';
  select.append(vacia);
  for (const zona of zonasDisponibles()) {
    const option = document.createElement('option');
    option.value = zona;
    option.textContent = zona;
    select.append(option);
  }
  select.disabled = zonasDisponibles().length === 0;
  select.value = zonasDisponibles().includes(anterior) ? anterior : '';
  if (select.value) guardarZona(select.value);
}

function zonaElegida() {
  return $('#summary-zone')?.value || '';
}

function resultadosDeLaZona() {
  const zona = zonaElegida();
  if (!detalle || !zona) return [];
  return (detalle.resultados || []).filter((fila) => fila.zona === zona);
}

function renderDetalle() {
  const vacio = $('#summary-empty');
  const contenido = $('#summary-content');
  const zona = zonaElegida();
  if (!detalle || !zona) {
    vacio.hidden = false;
    contenido.hidden = true;
    return;
  }
  vacio.hidden = true;
  contenido.hidden = false;
  $('#summary-title').textContent = detalle.nombre;
  const estado = $('#summary-state');
  estado.textContent = detalle.estado === 'abierto' ? 'Abierto' : 'Cerrado';
  estado.className = `chip ${detalle.estado === 'abierto' ? 'chip-success' : 'chip-neutral'}`;
  $('#summary-meta').textContent = `Zona ${zona} · Bodegas para stock: ${resumenBodegas(detalle)} · creado el ${fechaCorta(detalle.creado_en)}`;

  const resultados = resultadosDeLaZona();
  const resumenChips = $('#summary-chips');
  resumenChips.replaceChildren();
  const conteos = { coincidente: 0, diferencia: 0, faltante: 0, pendiente: 0 };
  for (const fila of resultados) conteos[fila.estado] = (conteos[fila.estado] ?? 0) + 1;
  if (conteos.coincidente) resumenChips.append(chip(`${conteos.coincidente} coincidentes`, 'chip-success'));
  if (conteos.diferencia) resumenChips.append(chip(`${conteos.diferencia} no coincidentes`, 'chip-warning'));
  if (conteos.faltante) resumenChips.append(chip(`${conteos.faltante} faltantes`, 'chip-danger'));
  if (conteos.pendiente) resumenChips.append(chip(`${conteos.pendiente} pendientes`, 'chip-neutral'));
  const validados = resultados.filter((fila) => fila.validado).length;
  if (validados) resumenChips.append(chip(`${validados} validados`, 'chip-primary'));

  // Cada resultado va a su propia pestaña. Una fila validada pasa a coincidentes.
  const esFaltante = (fila) => fila.estado === 'faltante' && !fila.validado;
  const esNoCoincidente = (fila) => fila.estado === 'diferencia' && !fila.validado;
  const coincidentes = resultados.filter((fila) => fila.validado);
  const noCoincidentes = resultados.filter(esNoCoincidente);
  const faltantes = resultados.filter(esFaltante);
  const bodegaNombre = resumenBodegas(detalle);
  const preparar = (fila) => ({ ...fila, contadores: mostrarContadores(fila), bodega_nombre: bodegaNombre });
  const prepararCoincidente = (fila) => ({
    ...preparar(fila),
    conteo_validado: fila.cantidad_corregida ?? fila.cantidad_validada ?? fila.a ?? fila.b ?? fila.unico ?? '',
  });
  if (coincidentesTable) coincidentesTable.setData(coincidentes.map(prepararCoincidente));
  if (validationTable) validationTable.setData(noCoincidentes.map(preparar));
  if (faltantesTable) faltantesTable.setData(faltantes.map(preparar));
  const contadorCoincidentes = $('#tab-coincidentes-count');
  if (contadorCoincidentes) contadorCoincidentes.textContent = String(coincidentes.length);
  const contadorNoCoincidentes = $('#tab-no-coincidentes-count');
  if (contadorNoCoincidentes) contadorNoCoincidentes.textContent = String(noCoincidentes.length);
  const contadorFaltantes = $('#tab-faltantes-count');
  if (contadorFaltantes) contadorFaltantes.textContent = String(faltantes.length);
}

async function cargarDetalle(inventarioId, zonaPreferida = '') {
  detalle = await api(`${inventarioId}/`);
  renderZonas(zonaPreferida);
  renderDetalle();
}

async function validarResultado(ubicacion, producto, origen, cantidad = null) {
  if (!detalle) return;
  const cuerpo = { ubicacion, producto, origen };
  if (cantidad !== null && cantidad !== '') cuerpo.cantidad = cantidad;
  try {
    await api(`${detalle.id}/validar/`, cuerpo);
    await cargarDetalle(detalle.id, zonaElegida());
    toast('Resultado validado: queda como coincidente.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function descargarInforme() {
  if (!detalle || !zonaElegida()) {
    toast('Selecciona primero un inventario y una zona.', 'error');
    return;
  }
  const parametros = [`estado=${encodeURIComponent(reportType)}`, `zona=${encodeURIComponent(zonaElegida())}`];
  const url = `${apiBase}/api/v1/inventarios/${detalle.id}/informe.pdf?${parametros.join('&')}`;
  try {
    const respuesta = await fetch(url, { credentials: apiBase ? 'include' : 'same-origin' });
    if (!respuesta.ok) {
      let mensaje = `Error HTTP ${respuesta.status} al generar el informe.`;
      try {
        const datos = await respuesta.json();
        if (datos?.error) mensaje = datos.error;
      } catch { /* La respuesta de error no trae JSON. */ }
      throw new Error(mensaje);
    }
    const blob = await respuesta.blob();
    if (typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') {
      toast('El navegador no permite descargar el informe.', 'error');
      return;
    }
    const enlace = document.createElement('a');
    const enlaceUrl = URL.createObjectURL(blob);
    enlace.href = enlaceUrl;
    enlace.download = `informe-${reportType}-${zonaElegida()}-${detalle.id}.pdf`;
    document.body?.append?.(enlace);
    enlace.click?.();
    enlace.remove?.();
    URL.revokeObjectURL?.(enlaceUrl);
    toast('Informe PDF descargado.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

function initTablas() {
  coincidentesTable = new Tabulator('#coincidentes-table', {
    layout: 'fitColumns',
    responsiveLayout: 'collapse',
    pagination: true,
    paginationSize: 25,
    placeholder: 'No hay conteos validados en esta zona.',
    columns: [
      { title: 'Bodega', field: 'bodega_nombre', formatter: 'plaintext' },
      { title: 'Zona', field: 'zona', formatter: 'plaintext' },
      { title: 'Ubicación', field: 'ubicacion_codigo', formatter: 'plaintext' },
      { title: 'Producto', field: 'producto', formatter: 'plaintext' },
      { title: 'Descripción', field: 'descripcion', minWidth: 180, formatter: 'plaintext' },
      { title: 'Conteo', field: 'conteo_validado', formatter: (cell) => mostrarCantidad(cell.getValue()) },
    ],
  });

  validationTable = new Tabulator('#validation-table', {
    layout: 'fitColumns',
    responsiveLayout: 'collapse',
    pagination: true,
    paginationSize: 25,
    placeholder: 'No hay no coincidentes en esta zona.',
    columns: [
      { title: 'Ubicación', field: 'ubicacion_codigo' },
      { title: 'Producto', field: 'producto' },
      { title: 'Descripción', field: 'descripcion', minWidth: 180, formatter: 'plaintext' },
      { title: 'A', field: 'a', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'B', field: 'b', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Contó', field: 'contadores', minWidth: 180, formatter: 'plaintext' },
      { title: 'Resultado', field: 'estado', formatter: (cell) => resultadoHtml(cell.getData()) },
      {
        title: 'Validar conteo',
        field: 'validado',
        headerSort: false,
        hozAlign: 'right',
        headerHozAlign: 'right',
        minWidth: 220,
        formatter: (cell) => botonesValidacionHtml(cell.getData()),
      },
    ],
  });

  faltantesTable = new Tabulator('#faltantes-table', {
    layout: 'fitColumns',
    responsiveLayout: 'collapse',
    pagination: true,
    paginationSize: 25,
    placeholder: 'No hay faltantes en esta zona.',
    columns: [
      { title: 'Ubicación', field: 'ubicacion_codigo' },
      { title: 'Producto', field: 'producto' },
      { title: 'Descripción', field: 'descripcion', minWidth: 180, formatter: 'plaintext' },
      { title: 'A', field: 'a', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'B', field: 'b', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Contó', field: 'contadores', minWidth: 180, formatter: 'plaintext' },
      { title: 'Resultado', field: 'estado', formatter: (cell) => resultadoHtml(cell.getData()) },
      {
        title: 'Validar conteo',
        field: 'validado',
        headerSort: false,
        hozAlign: 'right',
        headerHozAlign: 'right',
        minWidth: 220,
        formatter: (cell) => botonesValidacionHtml(cell.getData()),
      },
    ],
  });
}

/** Activa la pestaña indicada y muestra su panel. */
function activarPestana(tabActivo, panelActivo) {
  const grupo = $('#tab-coincidentes')?.closest?.('[role="tablist"]');
  if (!grupo) return;
  for (const tab of grupo.querySelectorAll('[role="tab"]')) {
    const activo = tab.id === tabActivo;
    tab.classList.toggle('is-active', activo);
    tab.setAttribute('aria-selected', String(activo));
    tab.tabIndex = activo ? 0 : -1;
    const panel = document.getElementById(tab.getAttribute('aria-controls'));
    if (panel) panel.hidden = tab.getAttribute('aria-controls') !== panelActivo;
  }
  if (coincidentesTable) coincidentesTable.redraw(true);
  if (validationTable) validationTable.redraw(true);
  if (faltantesTable) faltantesTable.redraw(true);
}

const PESTANAS = {
  'tab-coincidentes': 'panel-coincidentes',
  'tab-no-coincidentes': 'panel-no-coincidentes',
  'tab-faltantes': 'panel-faltantes',
};

/** Recuerda la zona elegida para la próxima visita. */
function guardarZona(zona) {
  try {
    if (zona) sessionStorage.setItem(CLAVE_ZONA_SESION, zona);
    else sessionStorage.removeItem(CLAVE_ZONA_SESION);
  } catch { /* El almacenamiento puede estar bloqueado. */ }
}

function zonaGuardada() {
  try {
    return sessionStorage.getItem(CLAVE_ZONA_SESION) || '';
  } catch {
    return '';
  }
}

async function init() {
  initTablas();
  if (!await cargarSesion()) return;
  await cargarInventarios();
  const params = new URLSearchParams(window.location.search);
  const inventarioParam = params.get('inventario');
  const zonaParam = params.get('zona');
  const select = $('#summary-inventory');
  if (inventarioParam) {
    select.value = inventarioConocido(inventarioParam);
  } else {
    try {
      const guardado = sessionStorage.getItem(CLAVE_INVENTARIO_SESION) || '';
      if (guardado) select.value = inventarioConocido(guardado);
    } catch { /* El almacenamiento puede estar bloqueado. */ }
  }
  if (select.value) {
    try {
      await cargarDetalle(select.value, zonaParam || zonaGuardada());
      sessionStorage.setItem(CLAVE_INVENTARIO_SESION, select.value);
    } catch (error) {
      toast(error.message, 'error');
    }
  }
}

$('#summary-inventory').addEventListener('change', async (event) => {
  const id = event.target.value;
  detalle = null;
  if (!id) {
    renderZonas();
    renderDetalle();
    return;
  }
  try {
    await cargarDetalle(id);
    sessionStorage.setItem(CLAVE_INVENTARIO_SESION, id);
  } catch (error) {
    toast(error.message, 'error');
  }
});

$('#summary-zone').addEventListener('change', () => {
  guardarZona(zonaElegida());
  renderDetalle();
});

$('#summary-report-type').addEventListener('change', (event) => {
  reportType = event.target.value === 'faltante' ? 'faltante' : 'diferencia';
});

async function limpiarValidacionesZona() {
  if (!detalle || !zonaElegida()) {
    toast('Selecciona primero un inventario y una zona.', 'error');
    return;
  }
  try {
    const resultado = await api(`${detalle.id}/validaciones/limpiar/`, { zona: zonaElegida() });
    await cargarDetalle(detalle.id, zonaElegida());
    const n = Number(resultado.eliminadas || 0);
    toast(n ? `Se borraron ${n} validación(es) de la zona ${resultado.zona}.` : `No había validaciones en la zona ${resultado.zona}.`, 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

$('#clear-validations').addEventListener('click', () => {
  if (!detalle || !zonaElegida()) {
    toast('Selecciona primero un inventario y una zona.', 'error');
    return;
  }
  $('#clear-zone-label').textContent = zonaElegida();
  const dialogo = $('#modal-limpiar');
  if (typeof dialogo.showModal === 'function') dialogo.showModal();
  else dialogo.open = true;
});

$('#close-clear').addEventListener('click', () => {
  const dialogo = $('#modal-limpiar');
  if (typeof dialogo.close === 'function') dialogo.close();
  else dialogo.open = false;
});

$('#confirm-clear').addEventListener('click', async () => {
  const dialogo = $('#modal-limpiar');
  if (typeof dialogo.close === 'function') dialogo.close();
  else dialogo.open = false;
  await limpiarValidacionesZona();
});

for (const [tab, panel] of Object.entries(PESTANAS)) {
  $(`#${tab}`)?.addEventListener('click', () => {
    activarPestana(tab, panel);
  });
}

/** Abre la confirmación al pulsar un botón de validar en cualquiera de las tablas. */
function alPulsarValidar(event) {
  const boton = event.target?.closest?.('button[data-accion="validar"]');
  if (!boton) return;
  const origen = boton.getAttribute('data-origen');
  const modo = boton.getAttribute('data-modo') || 'conteo';
  const ubicacion = boton.getAttribute('data-ubicacion');
  const producto = boton.getAttribute('data-producto');
  const fila = (detalle?.resultados || []).find((item) => item.ubicacion === ubicacion && item.producto === producto);
  abrirConfirmacion({ fila, origen, ubicacion, producto, modo });
}

$('#validation-table').addEventListener('click', alPulsarValidar);
$('#faltantes-table').addEventListener('click', alPulsarValidar);


let confirmacionPendiente = null;

function abrirConfirmacion({ fila, origen, ubicacion, producto, modo = 'conteo' }) {
  confirmacionPendiente = { origen, ubicacion, producto, modo, fila };
  const lado = origen || (fila ? ladoContado(fila) : 'unico');
  $('#confirm-ubicacion').textContent = fila ? `${fila.ubicacion_codigo} (${fila.zona})` : '';
  $('#confirm-producto').textContent = fila ? `${fila.producto} · ${fila.descripcion || ''}` : producto;
  $('#confirm-origen').textContent = { a: 'Parte A', b: 'Contraparte B', unico: 'Conteo único' }[lado] || lado;
  const registrada = fila ? (lado === 'a' ? fila.a : lado === 'b' ? fila.b : fila.unico) : '';
  $('#confirm-registrada').textContent = mostrarCantidad(registrada);

  const esOtro = modo === 'otro';
  const wrapCantidad = $('#confirm-cantidad-wrap');
  if (wrapCantidad) wrapCantidad.hidden = !esOtro;
  const wrapOrigen = $('#confirm-origen-wrap');
  const mostrarOrigen = esOtro && fila?.estado === 'diferencia';
  if (wrapOrigen) wrapOrigen.hidden = !mostrarOrigen;
  const selectOrigen = $('#confirm-origen-select');
  if (selectOrigen) selectOrigen.value = lado === 'b' ? 'b' : 'a';

  const input = $('#confirm-cantidad');
  input.value = ''; // Otro: vacío para obligar a escribir valor real.
  const dialogo = $('#modal-confirmar');
  if (typeof dialogo.showModal === 'function') dialogo.showModal();
  else dialogo.open = true;
}

$('#confirm-accept').addEventListener('click', async () => {
  if (!confirmacionPendiente) return;
  const pendiente = confirmacionPendiente;
  const esOtro = pendiente.modo === 'otro';
  const cantidad = ($('#confirm-cantidad').value || '').trim();
  if (esOtro && cantidad === '') {
    toast('Escribe la cantidad real (puede ser 0).', 'error');
    return;
  }
  const origen = (esOtro && pendiente.fila?.estado === 'diferencia')
    ? ($('#confirm-origen-select').value || pendiente.origen)
    : pendiente.origen;
  confirmacionPendiente = null;
  const dialogo = $('#modal-confirmar');
  if (typeof dialogo.close === 'function') dialogo.close();
  else dialogo.open = false;
  await validarResultado(pendiente.ubicacion, pendiente.producto, origen,
    esOtro ? cantidad : null);
});

$('#confirm-origen-select').addEventListener('change', () => {
  if (!confirmacionPendiente?.fila) return;
  const lado = $('#confirm-origen-select').value || 'a';
  const fila = confirmacionPendiente.fila;
  $('#confirm-origen').textContent = { a: 'Parte A', b: 'Contraparte B', unico: 'Conteo único' }[lado] || lado;
  const registrada = lado === 'a' ? fila.a : lado === 'b' ? fila.b : fila.unico;
  $('#confirm-registrada').textContent = mostrarCantidad(registrada);
});

$('#close-confirm').addEventListener('click', () => {
  confirmacionPendiente = null;
  const dialogo = $('#modal-confirmar');
  if (typeof dialogo.close === 'function') dialogo.close();
  else dialogo.open = false;
});

$('#download-report-summary').addEventListener('click', () => {
  descargarInforme();
});

$('#toast-close').addEventListener('click', () => { $('#toast').hidden = true; });

function arrancar() {
  init().catch((error) => toast(error.message, 'error'));
}
if (document.readyState === 'loading') document.addEventListener?.('DOMContentLoaded', arrancar);
else arrancar();
