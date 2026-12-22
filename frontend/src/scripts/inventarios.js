import { TabulatorFull as Tabulator } from 'tabulator-tables';
import QRCode from 'qrcode';

const $ = (selector) => document.querySelector(selector);
const apiBase = $('meta[name="api-base"]').content;

const TIPOS = [
  { valor: 'a', etiqueta: 'Parte A' },
  { valor: 'b', etiqueta: 'Contraparte B' },
  { valor: 'unico', etiqueta: 'Conteo único' },
];

const CLAVE_INVENTARIO_SESION = 'inet-ivs:inventario-seleccionado';
const PATRON_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

let csrf = '';
let inventoryRows = [];
let inventoryPage = 1;
let inventoryHasMore = false;
let selected = null;
let devices = [];
let analysisTable = null;
let corteTable = null;
let cortePage = 0;
let corteRequestVersion = 0;
let corteLoadedFor = '';
let corteLinea = '';
let corteLineas = [];
let corteLineaSelect = null;
let corteBuscar = '';
let corteSearchTimer = null;
let deviceTable = null;
let analysisFilter = 'todos';
let analysisZone = '';
let reportType = 'diferencia';
let toastTimer = null;
let detailRequestVersion = 0;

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

function abrirDialogo(id) {
  const dialogo = $(`#${id}`);
  if (!dialogo) return;
  if (typeof dialogo.showModal === 'function') dialogo.showModal();
  else dialogo.open = true;
}

function cerrarDialogo(id) {
  const dialogo = $(`#${id}`);
  if (!dialogo) return;
  if (typeof dialogo.close === 'function') dialogo.close();
  else dialogo.open = false;
}

function nodo(tag, clase = '', texto = '') {
  const elemento = document.createElement(tag);
  if (clase) elemento.className = clase;
  if (texto) elemento.textContent = texto;
  return elemento;
}

function chip(texto, variante) {
  return nodo('span', `chip chip-${variante}`, texto);
}

function escapar(valor) {
  return String(valor ?? '').replace(/[&<>"']/g, (caracter) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[caracter]));
}

function etiquetaTipo(tipo) {
  return TIPOS.find((item) => item.valor === tipo)?.etiqueta ?? tipo;
}

function fechaCorta(iso) {
  if (!iso) return '';
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) return '';
  return fecha.toLocaleDateString('es-CL', { day: '2-digit', month: 'short', year: 'numeric' });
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

function mostrarDiferencia(valor) {
  const texto = escapar(mostrarCantidad(valor));
  return Number(valor) < 0
    ? `<span class="font-semibold text-red-600 dark:text-red-400">${texto}</span>`
    : texto;
}

function mostrarContadores(fila) {
  const partes = [
    ['A', fila.contador_a],
    ['B', fila.contador_b],
    ['Único', fila.contador_unico],
  ];
  return partes.filter(([, nombre]) => nombre).map(([tipo, nombre]) => `${tipo}: ${nombre}`).join(' · ') || '—';
}

async function readJson(response, route) {
  const contentType = (response.headers.get('content-type') || '').toLowerCase();
  if (!contentType.includes('application/json')) {
    const texto = await response.text().catch(() => '');
    const detalle = texto.includes('csrf') ? ' Posible token CSRF vencido: recarga la página.'
      : texto.includes('Exception') || texto.includes('Traceback') ? ' Hay un error del servidor: revisa el log de Django.'
        : '';
    throw new Error(`La API respondió con una página en lugar de JSON (${response.status}, ${route}).${detalle}`);
  }
  try {
    return await response.json();
  } catch {
    throw new Error(`La API devolvió JSON incompleto (${response.status}, ${route}).`);
  }
}

async function api(path, data) {
  const response = await fetch(`${apiBase}/api/v1/inventarios/${path}`, {
    credentials: apiBase ? 'include' : 'same-origin',
    method: data === undefined ? 'GET' : 'POST',
    headers: data === undefined ? {} : { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const result = await readJson(response, `/api/v1/inventarios/${path}`);
  if (!response.ok) throw new Error(result.error || `Error HTTP ${response.status} al consultar inventarios.`);
  return result;
}

/* ---------------------------------------------------------------- datos --- */

function inventarioEnSesion() {
  try {
    const id = sessionStorage.getItem(CLAVE_INVENTARIO_SESION) || '';
    return PATRON_UUID.test(id) ? id : '';
  } catch {
    return '';
  }
}

function guardarInventarioEnSesion(id) {
  try {
    if (id) sessionStorage.setItem(CLAVE_INVENTARIO_SESION, id);
    else sessionStorage.removeItem(CLAVE_INVENTARIO_SESION);
  } catch { /* El navegador puede bloquear el almacenamiento de sesión. */ }
}

async function cargarBodegas() {
  const bodegas = [];
  let pagina = 1;
  while (true) {
    const response = await fetch(`${apiBase}/api/v1/informat/bodegas/?pagina=${pagina}`, {
      credentials: apiBase ? 'include' : 'same-origin',
    });
    const data = await readJson(response, '/api/v1/informat/bodegas/');
    if (!response.ok) throw new Error(data.error || `Error HTTP ${response.status} al consultar bodegas.`);
    bodegas.push(...data.bodegas);
    if (!data.hay_mas) break;
    pagina += 1;
  }
  const select = $('#inventory-warehouse');
  select.replaceChildren();
  if (bodegas.length === 0) {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = 'No hay bodegas disponibles';
    select.append(option);
    return;
  }
  for (const bodega of bodegas) {
    const option = document.createElement('option');
    option.value = bodega.codigo;
    option.textContent = `${bodega.codigo} · ${bodega.nombre}`;
    select.append(option);
  }
}

async function cargarInventarios(reiniciar = false) {
  if (reiniciar) {
    inventoryPage = 1;
    inventoryRows = [];
  }
  const data = await api(`?pagina=${inventoryPage}&tamano=25`);
  inventoryRows.push(...data.inventarios);
  inventoryHasMore = Boolean(data.hay_mas);
  inventoryPage += 1;
  renderInventarios();
}

async function cargarDetalle(id, { abrirAnalisis = false } = {}) {
  const version = ++detailRequestVersion;
  const detail = await api(`${id}/`);
  if (version !== detailRequestVersion) return;
  selected = detail;
  if (corteLoadedFor !== id) {
    corteRequestVersion += 1;
    corteLoadedFor = '';
    cortePage = 0;
    corteLinea = '';
    corteLineas = [];
    corteBuscar = '';
    window.clearTimeout?.(corteSearchTimer);
    $('#corte-search').value = '';
    corteTable?.clearHeaderFilter();
    $('#take-cut').dataset.tomado = '';
    corteTable?.setData([]);
    $('#corte-meta').textContent = 'Aún no se ha tomado el corte.';
    $('#more-cut').hidden = true;
  }
  renderDetalle();
  renderInventarios();
  await cargarCapturadores();
  if (abrirAnalisis) mostrarAnalisis();
  else if (!$('#panel-corte').hidden && corteLoadedFor !== id) {
    await cargarCorte(true);
  }
}

async function cargarCapturadores() {
  const inventario = selected?.id;
  if (!inventario) {
    devices = [];
    renderCapturadores();
    return;
  }
  const data = await api(`capturadores/?inventario=${encodeURIComponent(inventario)}`);
  if (selected?.id !== inventario) return;
  devices = data.capturadores;
  renderCapturadores();
}

/* ------------------------------------------------------------- renders --- */

function renderInventarios() {
  const select = $('#inventory-select');
  select.replaceChildren();
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Selecciona un inventario';
  select.append(placeholder);
  if (selected && !inventoryRows.some((row) => row.id === selected.id)) {
    const actual = document.createElement('option');
    actual.value = selected.id;
    actual.textContent = `${selected.nombre} · Stock: ${resumenBodegas(selected)}`;
    select.append(actual);
  }
  for (const row of inventoryRows) {
    const option = document.createElement('option');
    option.value = row.id;
    option.textContent = `${row.nombre} · Stock: ${resumenBodegas(row)} · ${row.estado === 'abierto' ? 'Abierto' : 'Cerrado'} · ${fechaCorta(row.creado_en)}`;
    select.append(option);
  }
  select.value = selected?.id ?? '';
  $('#inventory-count').textContent = String(inventoryRows.length);
  $('#inventory-empty').hidden = inventoryRows.length > 0;
  $('#more-inventories').hidden = !inventoryHasMore;
}

function renderDetalle() {
  const vacio = $('#detail-empty');
  const contenido = $('#detail-content');
  $('#tab-capturadores').disabled = !selected;
  renderCapturadores();
  if (!selected) {
    vacio.hidden = false;
    contenido.hidden = true;
    actualizarEnlaceResumen();
    return;
  }
  vacio.hidden = true;
  contenido.hidden = false;
  $('#detail-name').textContent = selected.nombre;
  const estado = $('#detail-state');
  estado.textContent = selected.estado === 'abierto' ? 'Abierto' : 'Cerrado';
  estado.className = `chip ${selected.estado === 'abierto' ? 'chip-success' : 'chip-neutral'}`;
  $('#detail-meta').textContent = `Bodegas para stock: ${resumenBodegas(selected)} · creado el ${fechaCorta(selected.creado_en)}`;
  $('#detail-close').hidden = selected.estado !== 'abierto';
  $('#take-cut').disabled = selected.estado !== 'abierto';
  $('#take-cut').title = selected.estado === 'abierto' ? '' : 'No se puede tomar corte de un inventario cerrado.';
  renderAnalisis();
  actualizarEnlaceResumen();
}

/**
 * Cada zona del inventario admite su propio par A/B. La web propone la
 * combinación legal dentro de la zona elegida para que el supervisor no choque
 * con la regla; el backend la valida igualmente.
 */
function sugerirTurno(turnos, zonaElegida = '') {
  const zona = (zonaElegida || turnos[0]?.zona || '').trim();
  const de_la_zona = turnos.filter((turno) => (turno.zona || '') === zona);
  const detalleGeneral = turnos.map((turno) => `${turno.usuario} · ${turno.zona} · ${etiquetaTipo(turno.tipo)}`).join(' · ');
  if (turnos.length === 0) {
    return { zona: '', tipo: 'a', disponible: true,
      pista: 'Sin conteos todavía. Define la zona de conteo: el capturador la recibe configurada y no la escribe.' };
  }
  if (!zona) {
    return { zona: '', tipo: '', disponible: false,
      pista: `Define la zona de conteo. Conteos actuales: ${detalleGeneral}.` };
  }
  const usados = new Set(de_la_zona.map((turno) => turno.tipo));
  const detalle = de_la_zona.map((turno) => `${turno.usuario} · ${turno.zona} · ${etiquetaTipo(turno.tipo)}`).join(' · ');
  if (usados.has('unico')) {
    return { zona, tipo: 'unico', disponible: false,
      pista: `La zona ${zona} ya tiene un conteo único (${detalle}): no admite un segundo turno.` };
  }
  const libre = !usados.has('a') ? 'a' : !usados.has('b') ? 'b' : null;
  if (!libre) {
    return { zona, tipo: '', disponible: false,
      pista: `La contraprova de la zona ${zona} está completa (${detalle}). Elige otra zona para sumar capturadores.` };
  }
  return { zona, tipo: libre, disponible: true,
    pista: `Conteos actuales: ${detalleGeneral}. El siguiente conteo usa la zona ${zona} y el tipo ${etiquetaTipo(libre)}: los conteos se comparan dentro de la misma zona.` };
}

function aplicarSugerenciaTurno(turnos, campos, zonaElegida = '') {
  const sugerencia = sugerirTurno(turnos, zonaElegida);
  if (!zonaElegida && sugerencia.zona) campos.zona.value = sugerencia.zona;
  campos.zona.readOnly = false;
  campos.tipo.disabled = false;
  if (sugerencia.tipo) campos.tipo.value = sugerencia.tipo;
  campos.pista.textContent = sugerencia.pista;
  if (campos.boton) campos.boton.disabled = false;
}

function renderAnalisis() {
  const resultados = selected ? selected.resultados : [];
  const resumen = $('#analysis-summary');
  resumen.replaceChildren();
  const conteos = { coincidente: 0, diferencia: 0, faltante: 0, pendiente: 0 };
  for (const fila of resultados) {
    conteos[fila.estado] = (conteos[fila.estado] ?? 0) + 1;
  }
  if (resultados.length > 0) {
    const validados = resultados.filter((fila) => fila.validado).length;
    if (conteos.coincidente) resumen.append(chip(`${conteos.coincidente} coincidentes`, 'chip-success'));
    if (conteos.diferencia) resumen.append(chip(`${conteos.diferencia} no coincidentes`, 'chip-warning'));
    if (conteos.faltante) resumen.append(chip(`${conteos.faltante} faltantes`, 'chip-danger'));
    if (conteos.pendiente) resumen.append(chip(`${conteos.pendiente} pendientes`, 'chip-neutral'));
    if (validados) resumen.append(chip(`${validados} validados`, 'chip-primary'));
  }
  $('#analysis-empty').hidden = resultados.length > 0;
  renderZonasAnalisis(resultados);
  if (analysisTable) {
    analysisTable.setData(resultados.map((fila) => ({
      ...fila,
      contadores: mostrarContadores(fila),
    })));
    aplicarFiltroAnalisis();
  }
}

function actualizarEnlaceResumen() {
  const enlace = $('#open-summary');
  if (!enlace) return;
  if (!selected) {
    enlace.href = '/inventarios/resumen/';
    return;
  }
  const parametros = [`inventario=${encodeURIComponent(selected.id)}`];
  if (analysisZone) parametros.push(`zona=${encodeURIComponent(analysisZone)}`);
  enlace.href = `/inventarios/resumen/?${parametros.join('&')}`;
}

function renderZonasAnalisis(resultados) {
  const select = $('#analysis-zone');
  if (!select) return;
  const zonas = [...new Set(resultados.map((fila) => fila.zona).filter(Boolean))].sort();
  if (!zonas.includes(analysisZone)) analysisZone = '';
  select.replaceChildren();
  const todas = document.createElement('option');
  todas.value = '';
  todas.textContent = 'Todas las zonas';
  select.append(todas);
  for (const zona of zonas) {
    const option = document.createElement('option');
    option.value = zona;
    option.textContent = zona;
    select.append(option);
  }
  select.value = analysisZone;
  actualizarEnlaceResumen();
}

function aplicarFiltroAnalisis() {
  if (!analysisTable) return;
  if (analysisFilter === 'todos' && !analysisZone) {
    analysisTable.clearFilter();
    return;
  }
  analysisTable.setFilter((fila) => (
    (analysisFilter === 'todos' || fila.estado === analysisFilter)
    && (!analysisZone || fila.zona === analysisZone)
  ));
}

function resultadoHtml(fila) {
  const estado = fila.estado;
  const variantes = { coincidente: 'chip-success', diferencia: 'chip-warning', faltante: 'chip-danger', pendiente: 'chip-neutral' };
  const textos = { coincidente: 'Coincidente', diferencia: 'No coincidente', faltante: 'Faltante', pendiente: 'Pendiente' };
  if (estado === 'coincidente' && fila.validado) {
    return `<span class="chip chip-success" title="Validado por ${escapar(fila.validado_por || 'supervisor')}">Coincidente · validado</span>`;
  }
  return `<span class="chip ${variantes[estado] ?? 'chip-neutral'}">${textos[estado] ?? estado}</span>`;
}

async function descargarInforme() {
  if (!selected) {
    toast('Selecciona primero un inventario.', 'error');
    return;
  }
  const parametros = [`estado=${encodeURIComponent(reportType)}`];
  if (analysisZone) parametros.push(`zona=${encodeURIComponent(analysisZone)}`);
  const url = `${apiBase}/api/v1/inventarios/${selected.id}/informe.pdf?${parametros.join('&')}`;
  try {
    const response = await fetch(url, { credentials: apiBase ? 'include' : 'same-origin' });
    if (!response.ok) {
      let mensaje = `Error HTTP ${response.status} al generar el informe.`;
      try {
        const data = await response.json();
        if (data?.error) mensaje = data.error;
      } catch { /* La respuesta de error no trae JSON. */ }
      throw new Error(mensaje);
    }
    const blob = await response.blob();
    if (typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') {
      toast('El navegador no permite descargar el informe.', 'error');
      return;
    }
    const enlace = document.createElement('a');
    const enlaceUrl = URL.createObjectURL(blob);
    enlace.href = enlaceUrl;
    enlace.download = `informe-${reportType}${analysisZone ? `-${analysisZone}` : ''}-${selected.id}.pdf`;
    document.body?.append?.(enlace);
    enlace.click?.();
    enlace.remove?.();
    URL.revokeObjectURL?.(enlaceUrl);
    toast('Informe PDF descargado.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

function renderCapturadores() {
  if (!deviceTable) return;
  deviceTable.setData(devices.filter((device) => selected && device.inventario === selected.id).map((device) => {
    const turnos = (device.turnos || []).map((turno) => ({ ...turno, capturador_id: device.id }));
    return {
      ...device,
      busqueda: textoBusqueda(device),
      turnos,
      zonas: turnos.map((turno) => turno.zona || '—'),
      tipos: turnos.map((turno) => turno.tipo_nombre || etiquetaTipo(turno.tipo)),
      estadosConteo: turnos.map((turno) => ({ finalizado: turno.finalizado })),
    };
  }));
  actualizarContadorCapturadores();
}

function textoBusqueda(device) {
  const partes = [device.nombre, device.activo ? 'activo' : 'revocado', device.vinculado ? 'vinculación emitida' : 'sin vincular'];
  for (const turno of device.turnos || []) {
    partes.push(turno.inventario_nombre, turno.bodega, turno.bodega_nombre, turno.zona,
      turno.zona_nombre, turno.tipo, turno.tipo_nombre);
  }
  return partes.filter(Boolean).join(' ').toLowerCase();
}

function actualizarContadorCapturadores() {
  const visibles = deviceTable ? deviceTable.getData('active').length : 0;
  $('#device-count').textContent = String(visibles);
  $('#tab-capturadores-count').textContent = String(visibles);
}

function observarAnchoCapturadores() {
  const contenedor = $('#device-table');
  if (!contenedor) return;
  let ancho = Math.round(contenedor.getBoundingClientRect?.().width ?? 0);
  let frame = null;
  const actualizar = () => {
    frame = null;
    if (deviceTable) deviceTable.redraw(true);
  };
  const programar = () => {
    if (typeof window.requestAnimationFrame !== 'function') {
      actualizar();
      return;
    }
    if (frame !== null) return;
    frame = window.requestAnimationFrame(actualizar);
  };
  if (typeof window.ResizeObserver === 'function') {
    const observador = new window.ResizeObserver((entradas) => {
      const nuevo = Math.round(entradas[0]?.contentRect.width ?? 0);
      if (nuevo === ancho) return;
      ancho = nuevo;
      if (nuevo > 0) programar();
    });
    observador.observe(contenedor);
    return;
  }
  window.addEventListener?.('resize', programar);
}

function mejorarColapsoCapturadores() {
  for (const toggle of document.querySelectorAll('#device-table .tabulator-responsive-collapse-toggle')) {
    if (toggle.dataset.colapsado === 'listo') continue;
    toggle.dataset.colapsado = 'listo';
    toggle.setAttribute('role', 'button');
    toggle.setAttribute('tabindex', '0');
    toggle.setAttribute('aria-label', 'Mostrar u ocultar detalles del capturador');
    const sincronizar = () => toggle.setAttribute('aria-expanded', String(toggle.classList.contains('open')));
    sincronizar();
    toggle.addEventListener('click', sincronizar);
    toggle.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      toggle.click();
      sincronizar();
    });
  }
}

function ejecutarAccionCapturador(boton) {
  const accion = boton.getAttribute('data-accion');
  if (accion === 'qr') {
    generarQr(boton.getAttribute('data-capturador'), boton.getAttribute('data-turno'),
      boton.getAttribute('data-inventario'));
  } else if (accion === 'editar') {
    abrirModalTurno({
      id: boton.getAttribute('data-turno'),
      zona: boton.getAttribute('data-zona'),
      tipo: boton.getAttribute('data-tipo'),
      inventarioId: boton.getAttribute('data-inventario'),
    });
  } else if (accion === 'reabrir') {
    reabrirTurno(boton.getAttribute('data-turno'), boton.getAttribute('data-inventario'));
  } else if (accion === 'revocar') {
    revocarCapturador(boton.getAttribute('data-id'));
  } else if (accion === 'eliminar') {
    eliminarCapturador(boton.getAttribute('data-id'));
  }
}

function zonasHtml(zonas) {
  if (!zonas || zonas.length === 0) return '<span class="text-sm text-ink-subtle">Sin zonas</span>';
  return `<div class="flex flex-wrap gap-1">${zonas.map((zona) => `<span class="chip chip-neutral">${escapar(zona)}</span>`).join('')}</div>`;
}

function tiposHtml(tipos) {
  if (!tipos || tipos.length === 0) return '<span class="text-sm text-ink-subtle">Sin tipos</span>';
  return `<div class="flex flex-wrap gap-1">${tipos.map((tipo) => `<span class="chip chip-primary">${escapar(tipo)}</span>`).join('')}</div>`;
}

function estadosConteoHtml(estados) {
  if (!estados || estados.length === 0) return '<span class="text-sm text-ink-subtle">Sin conteos</span>';
  return `<div class="flex flex-wrap gap-1">${estados.map((estado) => `<span class="chip ${estado.finalizado ? 'chip-success' : 'chip-warning'}">${estado.finalizado ? 'Finalizado' : 'En curso'}</span>`).join('')}</div>`;
}

function botonTabla({ accion, icono, etiqueta, datos = {}, variante = '' }) {
  const atributos = Object.entries({ 'data-accion': accion, ...datos })
    .map(([clave, valor]) => `${clave}="${escapar(valor)}"`)
    .join(' ');
  const clases = ['table-action', variante ? `is-${variante}` : ''].filter(Boolean).join(' ');
  return `<button type="button" class="${clases}" ${atributos} aria-label="${escapar(etiqueta)}" title="${escapar(etiqueta)}"><svg class="size-4" viewBox="0 0 24 24" aria-hidden="true"><use href="#${icono}"></use></svg></button>`;
}

function qrHtml(device) {
  if (device.activo === false) return '';
  const turnos = device.turnos || [];
  if (turnos.length === 0) return '<span class="text-xs text-ink-subtle">Sin conteo</span>';
  const turno = turnos[0];
  return botonTabla({
    accion: 'qr',
    icono: 'icon-qr',
    etiqueta: `Generar QR de ${device.nombre}`,
    variante: 'primary',
    datos: {
      'data-capturador': device.id,
      'data-turno': turno.turno,
      'data-inventario': turno.inventario,
    },
  });
}

function estadoCapturadorHtml(device) {
  const estado = device.activo
    ? '<span class="chip chip-success whitespace-nowrap">Activo</span>'
    : '<span class="chip chip-danger whitespace-nowrap">Revocado</span>';
  const vinculacion = device.vinculado
    ? '<span class="chip chip-primary whitespace-nowrap" title="Se emitió una vinculación; el equipo puede haberse desvinculado localmente">Vinculación emitida</span>'
    : '<span class="chip chip-neutral whitespace-nowrap">Sin vincular</span>';
  return `<div class="mt-1 flex flex-wrap items-center gap-1">${estado}${vinculacion}</div>`;
}

function operadorHtml(device) {
  return `<div class="flex items-start justify-between gap-2">
    <div class="min-w-0">
      <p class="truncate font-semibold text-ink" title="${escapar(device.nombre)}">${escapar(device.nombre)}</p>
      ${estadoCapturadorHtml(device)}
    </div>
    ${qrHtml(device)}
  </div>`;
}

function accionesHtml(device) {
  const partes = [];
  const nombre = device.nombre || 'este capturador';
  for (const turno of device.turnos || []) {
    if (device.activo === false) continue;
    if (turno.finalizado && turno.inventario_estado === 'abierto') {
      partes.push(botonTabla({
        accion: 'reabrir',
        icono: 'icon-reabrir',
        etiqueta: `Reabrir conteo de ${nombre}`,
        variante: 'primary',
        datos: { 'data-turno': turno.turno, 'data-inventario': turno.inventario },
      }));
    }
    partes.push(botonTabla({
      accion: 'editar',
      icono: 'icon-editar',
      etiqueta: `Editar conteo de ${nombre}`,
      datos: {
        'data-turno': turno.turno,
        'data-zona': turno.zona,
        'data-tipo': turno.tipo,
        'data-inventario': turno.inventario,
      },
    }));
  }
  if (device.activo) {
    partes.push(botonTabla({
      accion: 'revocar',
      icono: 'icon-revocar',
      etiqueta: `Revocar capturador ${nombre}`,
      variante: 'warning',
      datos: { 'data-id': device.id },
    }));
  }
  partes.push(botonTabla({
    accion: 'eliminar',
    icono: 'icon-eliminar',
    etiqueta: `Eliminar capturador ${nombre}`,
    variante: 'danger',
    datos: { 'data-id': device.id },
  }));
  return `<div class="flex items-center justify-end gap-0.5">${partes.join('')}</div>`;
}

function abrirModalTurno({ id, zona, tipo, inventarioId }) {
  $('#turn-id').value = id;
  $('#turn-zone').value = zona === 'Todas' ? '' : zona || '';
  $('#turn-type').value = tipo;
  $('#turn-form').dataset.inventario = inventarioId;
  abrirDialogo('modal-turno');
}

async function guardarTurno() {
  const id = $('#turn-id').value;
  const zona = $('#turn-zone').value.trim();
  const tipo = $('#turn-type').value;
  const inventarioId = $('#turn-form').dataset.inventario;
  try {
    const resultado = await api(`asignaciones/${id}/turno/`, { zona, tipo });
    cerrarDialogo('modal-turno');
    toast(`Conteo actualizado: zona ${resultado.zona} · ${etiquetaTipo(resultado.tipo)}.`, 'success');
    await cargarCapturadores();
    if (selected && (!inventarioId || selected.id === inventarioId)) await cargarDetalle(selected.id);
  } catch (error) {
    toast(error.message, 'error');
  }
}

function reabrirTurno(asignacionId, inventarioId) {
  if (!confirm('¿Reabrir este conteo para que el capturador siga registrando?')) return;
  api(`asignaciones/${asignacionId}/reabrir/`, {})
    .then(async () => {
      if (selected && (!inventarioId || selected.id === inventarioId)) {
        await cargarDetalle(inventarioId || selected.id);
      } else {
        await cargarCapturadores();
      }
      toast('Conteo reabierto. En el capturador pulsa «Actualizar conteos» para continuar.', 'success');
    })
    .catch((error) => toast(error.message, 'error'));
}

function revocarCapturador(id) {
  if (!confirm('¿Revocar este capturador? Sincroniza primero sus conteos pendientes.')) return;
  api(`capturadores/${id}/revocar/`, {})
    .then(async () => {
      await cargarCapturadores();
      toast('Capturador revocado.', 'success');
    })
    .catch((error) => toast(error.message, 'error'));
}

function eliminarCapturador(id) {
  const device = devices.find((item) => item.id === id);
  const nombre = device ? device.nombre : 'el capturador';
  if (!confirm(`¿Eliminar a ${nombre}? Se borran sus conteos y su cuenta interna.`)) return;
  api(`capturadores/${id}/eliminar/`, {})
    .then(async () => {
      await cargarCapturadores();
      if (selected) await cargarDetalle(selected.id);
      toast('Capturador eliminado.', 'success');
    })
    .catch((error) => toast(error.message, 'error'));
}

/* ------------------------------------------------------------ acciones --- */

async function generarQr(capturadorId, asignacionId, inventarioId) {
  try {
    const resultado = await api(`capturadores/${capturadorId}/qr/`, {
      inventario: inventarioId,
      asignacion: asignacionId,
    });
    await mostrarQr(resultado);
    toast('QR generado. Escanea el código en el equipo antes de que venza.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function mostrarQr(resultado) {
  const contenido = resultado.contenido_qr;
  let configuracion = resultado.configuracion;
  if (!configuracion) {
    try {
      configuracion = JSON.parse(contenido);
    } catch {
      configuracion = {};
    }
  }
  $('#qr-operador').textContent = configuracion.operador || configuracion.usuario || '';
  $('#qr-bodega').textContent = configuracion.bodega_nombre && configuracion.bodega_nombre !== configuracion.bodega
    ? `${configuracion.bodega} · ${configuracion.bodega_nombre}`
    : configuracion.bodega || '';
  $('#qr-zona').textContent = configuracion.zona_nombre && configuracion.zona_nombre !== configuracion.zona
    ? `${configuracion.zona} · ${configuracion.zona_nombre}`
    : configuracion.zona || '';
  $('#qr-tipo').textContent = configuracion.tipo_nombre || etiquetaTipo(configuracion.tipo);
  $('#qr-inventario').textContent = configuracion.inventario_nombre || configuracion.inventario || '';
  const area = $('#pairing-content');
  area.value = contenido;
  await QRCode.toCanvas($('#pairing-canvas'), contenido, { width: 260, margin: 2 });
  abrirDialogo('modal-qr');
}

function activarPestana(tabActivo, panelActivo) {
  const grupo = document.getElementById(tabActivo).closest('[role="tablist"]');
  for (const tab of grupo.querySelectorAll('[role="tab"]')) {
    const activo = tab.id === tabActivo;
    tab.classList.toggle('is-active', activo);
    tab.setAttribute('aria-selected', String(activo));
    tab.tabIndex = activo ? 0 : -1;
    const panel = document.getElementById(tab.getAttribute('aria-controls'));
    panel.hidden = tab.getAttribute('aria-controls') !== panelActivo;
  }
}

function mostrarAnalisis() {
  activarPestana('tab-analisis', 'panel-analisis');
  if (analysisTable) analysisTable.redraw(true);
}

function actualizarOpcionesLinea() {
  if (!corteLineaSelect) return;
  corteLineaSelect.replaceChildren();
  for (const [valor, texto] of [
    ['', 'Todas las líneas'],
    ...corteLineas.map((linea) => [linea || '__sin_linea__', linea || 'Sin línea']),
  ]) {
    const opcion = document.createElement('option');
    opcion.value = valor;
    opcion.textContent = texto;
    corteLineaSelect.append(opcion);
  }
  corteLineaSelect.value = corteLinea;
}

function filtroLineaCorte(_cell, _onRendered, success) {
  const select = document.createElement('select');
  select.className = 'field w-full';
  select.setAttribute('aria-label', 'Filtrar línea del corte');
  select.addEventListener('change', () => success(select.value));
  corteLineaSelect = select;
  actualizarOpcionesLinea();
  return select;
}

async function cargarCorte(reiniciar = false) {
  if (!selected) return;
  const id = selected.id;
  const version = ++corteRequestVersion;
  const pagina = reiniciar ? 1 : cortePage + 1;
  const parametros = new URLSearchParams({ pagina: String(pagina), tamano: '100' });
  if (corteLinea) parametros.set('linea', corteLinea);
  if (corteBuscar) parametros.set('buscar', corteBuscar);
  const data = await api(`${id}/corte/?${parametros}`);
  if (selected?.id !== id || version !== corteRequestVersion) return;
  corteLoadedFor = id;
  cortePage = pagina;
  if (pagina === 1) {
    corteLineas = data.lineas_disponibles || [];
    actualizarOpcionesLinea();
  }
  $('#take-cut').dataset.tomado = data.tomado_en ? 'true' : '';
  $('#take-cut').disabled = selected.estado !== 'abierto';
  $('#corte-meta').textContent = data.tomado_en
    ? `Tomado el ${new Date(data.tomado_en).toLocaleString('es-CL')} · período ${data.periodo.anio}/${String(data.periodo.mes).padStart(2, '0')}`
    : 'Aún no se ha tomado el corte.';
  $('#more-cut').hidden = !data.hay_mas;
  if (reiniciar) corteTable.setData(data.lineas);
  else corteTable.addData(data.lineas);
  corteTable.redraw(true);
}

/* ---------------------------------------------------------------- init --- */

async function init() {
  const sessionResponse = await fetch(`${apiBase}/api/v1/sesion/`, { credentials: apiBase ? 'include' : 'same-origin' });
  const session = await readJson(sessionResponse, '/api/v1/sesion/');
  if (!sessionResponse.ok) throw new Error(session.error || `Error HTTP ${sessionResponse.status} al consultar la sesión.`);
  if (!session.puede_supervisar_inventario) { window.location.assign('/'); return; }
  csrf = session.csrf;
  $('#username').textContent = session.usuario || '';
  $('#user-initials').textContent = (session.usuario || '?').slice(0, 2).toUpperCase();
  $('#nav-orders').hidden = !session.puede_ver_pedidos;
  $('#nav-shopify').hidden = !session.puede_ver_shopify;
  $('#nav-ecommerce').hidden = !(session.puede_ver_pedidos || session.puede_ver_shopify);
  $('#nav-stock').hidden = !session.puede_ver_stock;
  $('#nav-documentos-inet').hidden = !session.puede_ver_documentos_inet;
  $('#nav-catalogo').hidden = !session.puede_ver_catalogo_web;
  $('#nav-configuracion').hidden = !(session.puede_configurar_usuarios
    || session.puede_administrar_token || session.puede_configurar_canales_inet);

  analysisTable = new Tabulator('#analysis-table', {
    layout: 'fitColumns',
    responsiveLayout: 'collapse',
    pagination: true,
    paginationSize: 25,
    columns: [
      { title: 'Zona', field: 'zona' },
      { title: 'Ubicación', field: 'ubicacion_codigo' },
      { title: 'Producto', field: 'producto' },
      { title: 'Descripción', field: 'descripcion', minWidth: 220, formatter: 'plaintext' },
      { title: 'Contó', field: 'contadores', minWidth: 220, formatter: 'plaintext' },
      { title: 'A', field: 'a', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'B', field: 'b', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Único', field: 'unico', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      {
        title: 'Resultado',
        field: 'estado',
        formatter: (cell) => resultadoHtml(cell.getData()),
      },
    ],
  });

  corteTable = new Tabulator('#corte-table', {
    layout: 'fitColumns',
    responsiveLayout: 'collapse',
    pagination: true,
    paginationSize: 25,
    placeholder: 'No hay productos en el corte.',
    columns: [
      { title: 'Inventario', field: 'bodega_nombre', minWidth: 135, formatter: 'plaintext' },
      { title: 'Línea', field: 'linea', minWidth: 140, formatter: 'plaintext',
        headerFilter: filtroLineaCorte, headerFilterFunc: () => true },
      { title: 'Producto', field: 'producto', minWidth: 120, formatter: 'plaintext' },
      { title: 'Descripción', field: 'descripcion', minWidth: 240, formatter: 'plaintext' },
      { title: 'Precio costo', field: 'precio_costo', hozAlign: 'right',
        formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Stock (corte)', field: 'stock', hozAlign: 'right',
        formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Conteo', field: 'conteo', hozAlign: 'right',
        formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Diferencia', field: 'diferencia', hozAlign: 'right',
        formatter: (cell) => mostrarDiferencia(cell.getValue()) },
      { title: 'Costo corte', field: 'costo_corte', hozAlign: 'right',
        formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Costo conteo', field: 'costo_conteo', hozAlign: 'right',
        formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Dif. costo', field: 'dif_costo', hozAlign: 'right',
        formatter: (cell) => mostrarDiferencia(cell.getValue()) },
    ],
  });
  corteTable.on('dataFiltered', () => {
    const linea = String(corteTable.getHeaderFilters().find((filtro) => filtro.field === 'linea')?.value ?? '').trim();
    if (linea === corteLinea) return;
    corteLinea = linea;
    if (selected && !$('#panel-corte').hidden) cargarCorte(true).catch((error) => toast(error.message, 'error'));
  });

  deviceTable = new Tabulator('#device-table', {
    layout: 'fitColumns',
    responsiveLayout: 'collapse',
    responsiveLayoutCollapseStartOpen: false,
    pagination: true,
    paginationSize: 25,
    placeholder: () => (devices.length > 0
      ? 'Ningún capturador coincide con la búsqueda.'
      : 'No hay capturadores registrados. Usa «Registrar capturador» para dar de alta un equipo.'),
    columns: [
      {
        title: '',
        formatter: 'responsiveCollapse',
        cssClass: 'device-collapse-handle',
        headerSort: false,
        resizable: false,
        hozAlign: 'center',
        width: 34,
        minWidth: 34,
        responsive: 0,
      },
      {
        title: 'Operador',
        field: 'nombre',
        headerSort: true,
        minWidth: 160,
        responsive: 0,
        formatter: (cell) => operadorHtml(cell.getRow().getData()),
      },
      {
        title: 'Zona',
        field: 'zonas',
        width: 100,
        headerSort: false,
        responsive: 3,
        formatter: (cell) => zonasHtml(cell.getValue()),
      },
      {
        title: 'Tipo',
        field: 'tipos',
        width: 136,
        headerSort: false,
        responsive: 4,
        formatter: (cell) => tiposHtml(cell.getValue()),
      },
      {
        title: 'Estado del conteo',
        field: 'estadosConteo',
        width: 144,
        headerSort: false,
        responsive: 2,
        formatter: (cell) => estadosConteoHtml(cell.getValue()),
      },
      {
        title: 'Acciones',
        field: 'acciones',
        width: 144,
        headerSort: false,
        hozAlign: 'right',
        headerHozAlign: 'right',
        responsive: 1,
        formatter: (cell) => accionesHtml(cell.getRow().getData()),
      },
    ],
  });
  deviceTable.on('dataFiltered', actualizarContadorCapturadores);
  deviceTable.on('renderComplete', mejorarColapsoCapturadores);
  observarAnchoCapturadores();

  await Promise.all([cargarBodegas(), cargarInventarios(true), cargarCapturadores()]);
  const recordado = inventarioEnSesion();
  if (recordado) {
    try {
      await cargarDetalle(recordado, { abrirAnalisis: true });
    } catch (error) {
      guardarInventarioEnSesion('');
      toast(error.message, 'error');
    }
  }
}

document.addEventListener?.('DOMContentLoaded', () => {});
function arrancar() {
  init().catch((error) => toast(error.message, 'error'));
}
if (document.readyState === 'loading') document.addEventListener?.('DOMContentLoaded', arrancar);
else arrancar();

$('#open-inventory-modal').addEventListener('click', () => abrirDialogo('modal-inventario'));
// El alta del capturador fija el inventario seleccionado y puede incluir su turno.
// Si el turno choca con las reglas, la API rechaza
// la operación completa y el equipo no queda creado.
let deviceTurnoToken = 0;

async function prepararNuevoCapturador() {
  if (!selected || selected.estado !== 'abierto') {
    toast('Selecciona primero un inventario abierto.', 'error');
    return;
  }
  const select = $('#device-inventory');
  select.replaceChildren();
  const option = document.createElement('option');
  option.value = selected.id;
  option.textContent = `${selected.nombre} · bodega ${selected.bodega}`;
  select.append(option);
  select.value = selected.id;
  await actualizarTurnoNuevo();
}

async function actualizarTurnoNuevo() {
  const id = $('#device-inventory').value;
  const zona = $('#device-zone');
  const tipo = $('#device-type');
  const pista = $('#device-hint');
  const boton = $('#create-device button[type="submit"]');
  const token = (deviceTurnoToken += 1);
  zona.readOnly = false;
  zona.required = true;
  tipo.disabled = false;
  boton.disabled = true;
  pista.textContent = 'Leyendo los conteos del inventario…';
  try {
    const detalle = await api(`${id}/`);
    if (token !== deviceTurnoToken) return;
    aplicarSugerenciaTurno(detalle.asignaciones || [], { zona, tipo, pista, boton }, zona.value.trim());
  } catch (error) {
    if (token !== deviceTurnoToken) return;
    toast(error.message, 'error');
    boton.disabled = true;
    pista.textContent = 'No se pudo leer la configuración del inventario.';
  }
}

$('#open-device-modal').addEventListener('click', () => {
  if (!selected || selected.estado !== 'abierto') {
    toast('Selecciona primero un inventario abierto.', 'error');
    return;
  }
  prepararNuevoCapturador().catch((error) => toast(error.message, 'error'));
  abrirDialogo('modal-device');
});
$('#device-inventory').addEventListener('change', () => {
  actualizarTurnoNuevo().catch((error) => toast(error.message, 'error'));
});
// La zona elegida manda: al cambiarla se recalcula el tipo de conteo disponible.
$('#device-zone').addEventListener('change', () => {
  actualizarTurnoNuevo().catch((error) => toast(error.message, 'error'));
});
$('#device-zone').addEventListener('input', () => {
  const pista = $('#device-hint');
  const zona = $('#device-zone').value.trim();
  if (!zona) {
    pista.textContent = 'Define la zona de conteo: el capturador la recibe configurada y no la escribe.';
    return;
  }
  pista.textContent = `Zona ${zona}: cada zona admite su propio par Parte A / Contraparte B.`;
});
$('#close-inventory-modal').addEventListener('click', () => cerrarDialogo('modal-inventario'));
$('#close-device-modal').addEventListener('click', () => cerrarDialogo('modal-device'));
$('#close-qr-modal').addEventListener('click', () => cerrarDialogo('modal-qr'));
$('#close-turn-modal').addEventListener('click', () => cerrarDialogo('modal-turno'));
$('#device-search').addEventListener('input', (event) => {
  const termino = event.target.value.trim().toLowerCase();
  if (!deviceTable) return;
  deviceTable.setFilter((row) => !termino || row.busqueda.includes(termino));
  // `dataFiltered` se emite antes de que el filtro surta efecto; contar aquí ya es fiable.
  actualizarContadorCapturadores();
});
$('#toast-close').addEventListener('click', () => { $('#toast').hidden = true; });
$('#more-inventories').addEventListener('click', () => {
  cargarInventarios().catch((error) => toast(error.message, 'error'));
});
$('#inventory-select').addEventListener('change', (event) => {
  const id = event.target.value;
  if (!id) {
    detailRequestVersion += 1;
    corteRequestVersion += 1;
    corteLoadedFor = '';
    corteLinea = '';
    corteLineas = [];
    corteBuscar = '';
    window.clearTimeout?.(corteSearchTimer);
    $('#corte-search').value = '';
    corteTable?.clearHeaderFilter();
    $('#take-cut').dataset.tomado = '';
    corteTable?.setData([]);
    selected = null;
    guardarInventarioEnSesion('');
    renderDetalle();
    return;
  }
  cargarDetalle(id, { abrirAnalisis: true })
    .then(() => {
      if (selected?.id === id) guardarInventarioEnSesion(id);
    })
    .catch((error) => {
      renderInventarios();
      toast(error.message, 'error');
    });
});

$('#tab-capturadores').addEventListener('click', () => {
  if (!selected) return;
  activarPestana('tab-capturadores', 'panel-capturadores');
  if (deviceTable) deviceTable.redraw(true);
});
$('#tab-analisis').addEventListener('click', mostrarAnalisis);
$('#tab-corte').addEventListener('click', () => {
  if (!selected) return;
  activarPestana('tab-corte', 'panel-corte');
  cargarCorte(true).catch((error) => toast(error.message, 'error'));
});
$('#more-cut').addEventListener('click', () => {
  cargarCorte().catch((error) => toast(error.message, 'error'));
});
$('#corte-search').addEventListener('input', (event) => {
  corteBuscar = event.target.value.trim();
  corteRequestVersion += 1;
  window.clearTimeout?.(corteSearchTimer);
  if (window.setTimeout) {
    corteSearchTimer = window.setTimeout(() => {
      cargarCorte(true).catch((error) => toast(error.message, 'error'));
    }, 300);
  } else {
    cargarCorte(true).catch((error) => toast(error.message, 'error'));
  }
});
$('#take-cut').addEventListener('click', async () => {
  if (!selected) return;
  const id = selected.id;
  const boton = $('#take-cut');
  if (selected.estado !== 'abierto') return;
  const reemplazar = boton.dataset.tomado === 'true';
  if (reemplazar && !confirm('¿Reemplazar el corte guardado? Se perderán la foto anterior del stock, sus costos y su fecha. Los conteos no cambian.')) return;
  boton.disabled = true;
  try {
    await api(`${id}/corte/tomar/`, reemplazar ? { confirmar_reemplazo: true } : {});
    if (selected?.id === id) {
      await cargarCorte(true);
      toast(reemplazar ? 'Corte anterior reemplazado.' : 'Corte guardado.', 'success');
    }
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    boton.disabled = selected?.estado !== 'abierto';
  }
});

// Delegación pensada para la tabla y su fila expandida en pantallas estrechas.
$('#device-table').addEventListener('click', (event) => {
  const boton = event.target?.closest?.('button[data-accion]');
  if (boton) ejecutarAccionCapturador(boton);
});

$('#analysis-filter').addEventListener('change', (event) => {
  analysisFilter = event.target.value || 'todos';
  aplicarFiltroAnalisis();
});
$('#analysis-zone').addEventListener('change', (event) => {
  analysisZone = event.target.value || '';
  aplicarFiltroAnalisis();
  actualizarEnlaceResumen();
});
$('#download-report').addEventListener('click', () => {
  descargarInforme();
});
$('#analysis-report-type').addEventListener('change', (event) => {
  reportType = event.target.value === 'faltante' ? 'faltante' : 'diferencia';
  $('#summary-report-type').value = reportType;
});
$('#summary-report-type').addEventListener('change', (event) => {
  reportType = event.target.value === 'faltante' ? 'faltante' : 'diferencia';
  $('#analysis-report-type').value = reportType;
});

$('#create-inventory').addEventListener('submit', async (event) => {
  event.preventDefault();
  const nombre = $('#inventory-name').value.trim();
  const bodegas = Array.from($('#inventory-warehouse').selectedOptions || [], (option) => option.value);
  if (!bodegas.length) {
    toast('Selecciona al menos una bodega para consultar el stock.', 'error');
    return;
  }
  try {
    const creado = await api('crear/', { nombre, bodegas });
    cerrarDialogo('modal-inventario');
    $('#create-inventory').reset();
    await cargarInventarios(true);
    await cargarDetalle(creado.id, { abrirAnalisis: true });
    toast(`Inventario «${nombre}» creado. Registra capturadores con su zona y tipo para empezar.`, 'success');
  } catch (error) {
    toast(error.message, 'error');
  }
});

$('#create-device').addEventListener('submit', async (event) => {
  event.preventDefault();
  const nombre = $('#device-name').value.trim();
  if (!selected || selected.estado !== 'abierto') {
    toast('Selecciona primero un inventario abierto.', 'error');
    return;
  }
  const inventario = selected.id;
  const datos = { nombre, inventario, zona: $('#device-zone').value.trim(), tipo: $('#device-type').value };
  try {
    const creado = await api('capturadores/crear/', datos);
    cerrarDialogo('modal-device');
    $('#create-device').reset();
    await cargarCapturadores();
    if (creado.turno) {
      toast(`Capturador «${creado.nombre}» registrado con su conteo: zona ${creado.turno.zona} · ${etiquetaTipo(creado.turno.tipo)}. Genera su QR para vincular el equipo.`, 'success');
      if (selected && selected.id === inventario) await cargarDetalle(selected.id);
    } else {
      toast(`Capturador «${creado.nombre}» registrado en este inventario sin conteo. Asígnale zona y tipo cuando lo necesites.`, 'success');
    }
  } catch (error) {
    toast(error.message, 'error');
  }
});

$('#turn-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  await guardarTurno();
});

$('#detail-close').addEventListener('click', () => {
  if (!selected) return;
  if (!confirm('¿Cerrar este inventario? No se admitirán nuevos conteos.')) return;
  api(`${selected.id}/cerrar/`, {})
    .then(async () => {
      await Promise.all([cargarDetalle(selected.id), cargarInventarios(true), cargarCapturadores()]);
      toast('Inventario cerrado.', 'success');
    })
    .catch((error) => toast(error.message, 'error'));
});

$('#copy-pairing').addEventListener('click', () => {
  const area = $('#pairing-content');
  if (!navigator.clipboard) {
    toast('El navegador no permite copiar. Selecciona el texto manualmente.', 'error');
    return;
  }
  navigator.clipboard.writeText(area.value)
    .then(() => toast('Contenido del QR copiado.', 'success'))
    .catch(() => toast('No se pudo copiar el contenido del QR.', 'error'));
});

/* Navegación lateral y tema, en línea con el resto del portal. */
function esEscritorio() {
  const media = window.matchMedia ? window.matchMedia('(min-width: 768px)') : null;
  return Boolean(media && media.matches);
}

function fijarSidebar(abierto) {
  const sidebar = $('#sidebar');
  if (!sidebar) return;
  sidebar.dataset.state = abierto ? 'open' : 'closed';
  const backdrop = $('#sidebar-backdrop');
  if (backdrop) backdrop.hidden = !abierto;
  const toggle = $('#menu-toggle');
  if (toggle) toggle.setAttribute('aria-expanded', String(abierto));
}

$('#menu-toggle').addEventListener('click', () => {
  const sidebar = $('#sidebar');
  fijarSidebar(sidebar.dataset.state !== 'open');
});
$('#sidebar-backdrop').addEventListener('click', () => fijarSidebar(false));
$('#sidebar-collapse').addEventListener('click', () => {
  const sidebar = $('#sidebar');
  const contraido = sidebar.dataset.collapsed !== 'true';
  sidebar.dataset.collapsed = String(contraido);
  try { localStorage.setItem('inet-ivs:menu', contraido ? 'collapsed' : 'expanded'); } catch { /* Almacenamiento no disponible. */ }
  const botonColapsar = $('#sidebar-collapse');
  botonColapsar.setAttribute('aria-expanded', String(!contraido));
  botonColapsar.setAttribute('aria-label', contraido ? 'Expandir el menú' : 'Contraer el menú');
});
try {
  const contraido = localStorage.getItem('inet-ivs:menu') === 'collapsed';
  $('#sidebar').dataset.collapsed = String(contraido);
  $('#sidebar-collapse').setAttribute('aria-expanded', String(!contraido));
  $('#sidebar-collapse').setAttribute('aria-label', contraido ? 'Expandir el menú' : 'Contraer el menú');
} catch { /* Almacenamiento no disponible. */ }

const temaGuardado = localStorage.getItem('inet-ivs:tema');
document.documentElement.classList.toggle('dark', temaGuardado === 'dark'
  || (!temaGuardado && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches));

$('#theme-toggle').addEventListener('click', () => {
  document.documentElement.classList.toggle('dark');
  localStorage.setItem('inet-ivs:tema', document.documentElement.classList.contains('dark') ? 'dark' : 'light');
});

$('#logout').addEventListener('click', async () => {
  try {
    const response = await fetch(`${apiBase}/api/v1/salir/`, {
      method: 'POST', credentials: apiBase ? 'include' : 'same-origin',
      headers: { 'X-CSRFToken': csrf },
    });
    if (!response.ok) throw new Error('No se pudo cerrar la sesión.');
    window.location.assign('/');
  } catch (error) { toast(error.message, 'error'); }
});

if (esEscritorio()) fijarSidebar(false);
