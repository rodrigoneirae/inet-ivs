import { TabulatorFull as Tabulator } from 'tabulator-tables';

const $ = (selector) => document.querySelector(selector);
const apiBase = $('meta[name="api-base"]').content;

const CLAVE_INVENTARIO_SESION = 'inet-ivs:inventario-seleccionado';
/** Solo acepta inventarios presentes en la lista cargada. */
function inventarioConocido(id) {
  return inventoryRows.some((row) => row.id === id) ? id : '';
}

let csrf = '';
let inventoryRows = [];
let inventoryPage = 1;
let inventoryHasMore = false;
let detalle = null;
let validationTable = null;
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

function botonValidar(fila, origen, texto) {
  const etiqueta = `${texto} para ${fila.producto} en ${fila.ubicacion_codigo}`;
  return `<button type="button" class="btn btn-primary btn-sm whitespace-nowrap" data-accion="validar" data-ubicacion="${escapar(fila.ubicacion)}" data-producto="${escapar(fila.producto)}" data-origen="${escapar(origen)}" aria-label="${escapar(etiqueta)}">${escapar(texto)}</button>`;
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

/**
 * Columna de cantidad real: input numérico para corregir el conteo (por ejemplo
 * se contó 45 pero en realidad son 46). Vacío significa que no hay corrección.
 * En una diferencia muestra el conteo del lado A, que es el primero.
 */
function cantidadEditableHtml(fila) {
  const corregida = fila.cantidad_corregida;
  const base = fila.estado === 'diferencia' ? fila.a : cantidadRegistrada(fila);
  const valor = corregida != null ? corregida : (base ?? '');
  const deshabilitado = fila.validado ? ' disabled' : '';
  return `<input type="number" inputmode="decimal" step="0.001" min="0.001" class="field h-9 w-28 px-2 text-right"
    data-campo="cantidad" data-ubicacion="${escapar(fila.ubicacion)}" data-producto="${escapar(fila.producto)}"
    value="${escapar(valor)}" aria-label="Cantidad real de ${escapar(fila.producto)} en ${escapar(fila.ubicacion_codigo)}"${deshabilitado} />`;
}

function botonesValidacionHtml(fila) {
  if (fila.estado === 'diferencia') {
    return `<div class="flex flex-wrap justify-end gap-1">
      ${botonValidar(fila, 'a', `Usar A (${mostrarCantidad(fila.a)})`)}
      ${botonValidar(fila, 'b', `Usar B (${mostrarCantidad(fila.b)})`)}
    </div>`;
  }
  if (fila.estado === 'faltante') {
    const lado = ladoContado(fila);
    const cantidad = cantidadRegistrada(fila);
    return `<div class="flex flex-wrap justify-end gap-1">${botonValidar(fila, lado, `Confirmar ${nombreLado(lado)} (${mostrarCantidad(cantidad)})`)}</div>`;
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
  const contentType = respuesta.headers.get('content-type') || '';
  if (!contentType.toLowerCase().includes('application/json')) {
    throw new Error('La API respondió con una página en lugar de JSON. Revisa el servidor y las migraciones.');
  }
  const datos = await respuesta.json();
  if (!respuesta.ok) throw new Error(datos.error || `Error HTTP ${respuesta.status}.`);
  return datos;
}

async function cargarSesion() {
  const respuesta = await fetch(`${apiBase}/api/v1/inventarios/sesion/`, { credentials: apiBase ? 'include' : 'same-origin' });
  if (!respuesta.ok) return;
  const datos = await respuesta.json();
  csrf = datos.csrf || '';
}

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
  const anterior = zonaPreferida || select.value;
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

  const porValidar = resultados.filter((fila) => fila.estado !== 'coincidente' || fila.validado);
  if (validationTable) validationTable.setData(porValidar.map((fila) => ({
    ...fila,
    contadores: mostrarContadores(fila),
  })));
  const vacioValidacion = $('#validation-empty');
  if (vacioValidacion) vacioValidacion.hidden = porValidar.length > 0;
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
  validationTable = new Tabulator('#validation-table', {
    layout: 'fitColumns',
    responsiveLayout: 'collapse',
    pagination: true,
    paginationSize: 25,
    placeholder: 'No hay resultados pendientes de validar.',
    columns: [
      { title: 'Ubicación', field: 'ubicacion_codigo' },
      { title: 'Producto', field: 'producto' },
      { title: 'Descripción', field: 'descripcion', minWidth: 180, formatter: 'plaintext' },
      { title: 'A', field: 'a', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'B', field: 'b', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Único', field: 'unico', formatter: (cell) => mostrarCantidad(cell.getValue()) },
      { title: 'Contó', field: 'contadores', minWidth: 180, formatter: 'plaintext' },
      {
        title: 'Cantidad real',
        field: 'cantidad_corregida',
        headerSort: false,
        width: 150,
        formatter: (cell) => cantidadEditableHtml(cell.getData()),
      },
      { title: 'Resultado', field: 'estado', formatter: (cell) => resultadoHtml(cell.getData()) },
      {
        title: 'Validar conteo',
        field: 'validado',
        headerSort: false,
        hozAlign: 'right',
        headerHozAlign: 'right',
        formatter: (cell) => botonesValidacionHtml(cell.getData()),
      },
    ],
  });
}

async function init() {
  initTablas();
  await cargarSesion();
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
      await cargarDetalle(select.value, zonaParam || '');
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
  renderDetalle();
});

$('#summary-report-type').addEventListener('change', (event) => {
  reportType = event.target.value === 'faltante' ? 'faltante' : 'diferencia';
});

$('#validation-table').addEventListener('click', (event) => {
  const boton = event.target?.closest?.('button[data-accion="validar"]');
  if (!boton) return;
  const origen = boton.getAttribute('data-origen');
  const ubicacion = boton.getAttribute('data-ubicacion');
  const producto = boton.getAttribute('data-producto');
  const fila = (detalle?.resultados || []).find((item) => item.ubicacion === ubicacion && item.producto === producto);
  const cantidadFila = fila ? valorCantidadFila(fila) : '';
  abrirConfirmacion({ fila, origen, ubicacion, producto, cantidad: cantidadFila });
});

/** Lee la cantidad corregida escrita en la fila de la tabla, si el supervisor la editó. */
function valorCantidadFila(fila) {
  const inputs = document.querySelectorAll('#validation-table input[data-campo="cantidad"]');
  for (const input of inputs) {
    if (input.getAttribute('data-ubicacion') === fila.ubicacion
      && input.getAttribute('data-producto') === fila.producto) {
      const valor = (input.value || '').trim();
      return valor === '' ? null : valor;
    }
  }
  return null;
}

let confirmacionPendiente = null;

function abrirConfirmacion({ fila, origen, ubicacion, producto, cantidad }) {
  confirmacionPendiente = { origen, ubicacion, producto };
  const lado = origen || (fila ? ladoContado(fila) : 'unico');
  $('#confirm-ubicacion').textContent = fila ? `${fila.ubicacion_codigo} (${fila.zona})` : '';
  $('#confirm-producto').textContent = fila ? `${fila.producto} · ${fila.descripcion || ''}` : producto;
  $('#confirm-origen').textContent = { a: 'Parte A', b: 'Contraparte B', unico: 'Conteo único' }[lado] || lado;
  const registrada = fila ? (lado === 'a' ? fila.a : lado === 'b' ? fila.b : fila.unico) : '';
  $('#confirm-registrada').textContent = mostrarCantidad(registrada);
  const input = $('#confirm-cantidad');
  input.value = cantidad ?? (registrada != null ? String(registrada) : '');
  const dialogo = $('#modal-confirmar');
  if (typeof dialogo.showModal === 'function') dialogo.showModal();
  else dialogo.open = true;
}

$('#confirm-accept').addEventListener('click', async () => {
  if (!confirmacionPendiente) return;
  const cantidad = ($('#confirm-cantidad').value || '').trim();
  const pendiente = confirmacionPendiente;
  confirmacionPendiente = null;
  const dialogo = $('#modal-confirmar');
  if (typeof dialogo.close === 'function') dialogo.close();
  else dialogo.open = false;
  await validarResultado(pendiente.ubicacion, pendiente.producto, pendiente.origen,
    cantidad === '' ? null : cantidad);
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
