import { TabulatorFull as Tabulator } from 'tabulator-tables';
import { crearPanelDocumentos } from './documentos-inet.js';
import { crearPanelVentas } from './ventas.js';
import { crearDetalleVenta } from './detalle-venta.js';
import { crearConfiguracionCanales } from './configuracion-canales.js';
import { crearConfiguracionShopify } from './configuracion-shopify.js';
import { aplicarRangoInicial } from './rango-pedidos.js';
import { esPedidoCancelado } from './estado-pedidos.js';
import { tipoErrorInet } from './tipo-error-inet.js';
import { crearPanelShopify } from './shopify-pedidos.js';
import { crearResumenLogistico } from './resumen-logistico.js';

const $ = (selector) => document.querySelector(selector);
const form = $('#filters');
const THEME_KEY = 'inet-ivs:tema';
const SIDEBAR_KEY = 'inet-ivs:menu';
const apiMeta = document.querySelector('meta[name="api-base"]');
const API_BASE = (apiMeta && apiMeta.content ? String(apiMeta.content) : '').replace(/\/$/, '');
const CREDENTIALS = API_BASE ? 'include' : 'same-origin';
let csrf = '';
let page = 1;
let pages = 1;
let order = 'fecha';
let direction = 'desc';
let canal = '';
let estado = '';
let documentoSolicitado = '';
let table;
let applied = new URLSearchParams();
let ordersRequest = 0;
let searchTimer;
let puedeCrearInet = false;
let puedeDescargarCatalogo = false;
let puedeDescargarFacturas = false;
let perfilesPagina = 1;
let perfilesBusqueda = '';
let perfilesRequest = 0;
let perfilesDisponibles = [];
let permisosDisponibles = [];
const shopifyPanel = crearPanelShopify();
const resumenLogistico = crearResumenLogistico({ request, toast, guardarArchivo, apiUrl });

function readStorage(key) {
  try {
    return window.localStorage ? window.localStorage.getItem(key) : null;
  } catch {
    return null;
  }
}

function writeStorage(key, value) {
  try {
    if (window.localStorage) window.localStorage.setItem(key, value);
  } catch {
    /* El navegador puede bloquear el almacenamiento local. */
  }
}

function toast(message, variant = 'info') {
  const element = $('#toast');
  if (!element) return;
  const text = $('#toast-message');
  if (text) text.textContent = message;
  const icon = $('#toast-icon');
  if (icon) icon.setAttribute('href', { success: '#icon-check', error: '#icon-alerta', info: '#icon-info' }[variant] || '#icon-info');
  element.dataset.variant = variant;
  element.hidden = false;
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => { element.hidden = true; }, 6000);
}

function prefersDark() {
  const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  return Boolean(media && media.matches);
}

function applyTheme(theme) {
  document.documentElement.classList.toggle('dark', theme === 'dark');
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', theme === 'dark' ? '#19202f' : '#003a70');
}

function currentTheme() {
  const stored = readStorage(THEME_KEY);
  if (stored === 'light' || stored === 'dark') return stored;
  return prefersDark() ? 'dark' : 'light';
}

function isDesktop() {
  const media = window.matchMedia ? window.matchMedia('(min-width: 768px)') : null;
  return Boolean(media && media.matches);
}

function syncBodyScroll() {
  if (!document.body) return;
  const sidebar = $('#sidebar');
  const drawerOpen = Boolean(sidebar) && sidebar.dataset.state === 'open' && !isDesktop();
  document.body.style.overflow = drawerOpen ? 'hidden' : '';
}

function setSidebar(open) {
  const sidebar = $('#sidebar');
  if (!sidebar) return;
  sidebar.dataset.state = open ? 'open' : 'closed';
  const backdrop = $('#sidebar-backdrop');
  if (backdrop) backdrop.hidden = !open;
  const toggle = $('#menu-toggle');
  if (toggle) toggle.setAttribute('aria-expanded', String(open));
  syncBodyScroll();
}

function setSidebarCollapsed(collapsed) {
  const sidebar = $('#sidebar');
  if (!sidebar) return;
  sidebar.dataset.collapsed = String(collapsed);
  const button = $('#sidebar-collapse');
  if (button) {
    button.setAttribute('aria-expanded', String(!collapsed));
    button.setAttribute('aria-label', collapsed ? 'Expandir el menú' : 'Contraer el menú');
  }
  writeStorage(SIDEBAR_KEY, collapsed ? 'collapsed' : 'expanded');
}

function apiUrl(path) {
  return `${API_BASE}${path}`;
}

function enTauri() {
  return Boolean(window.__TAURI__ && window.__TAURI__.core && window.__TAURI__.core.invoke);
}

function aBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binario = '';
  const bloque = 0x8000;
  for (let indice = 0; indice < bytes.length; indice += bloque) {
    binario += String.fromCharCode.apply(null, bytes.subarray(indice, indice + bloque));
  }
  return btoa(binario);
}

/**
 * Guarda el archivo generado. En la aplicación de escritorio el visor web no
 * puede descargar por sí solo, así que los bytes se envían a la aplicación
 * nativa, que muestra el diálogo de guardado.
 */
async function guardarArchivo(nombre, blob) {
  if (enTauri()) {
    const contenido = aBase64(await blob.arrayBuffer());
    const ruta = await window.__TAURI__.core.invoke('guardar-archivo', { nombre, contenido });
    return { cancelado: ruta === null, ruta };
  }
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = nombre;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
  return { cancelado: false, ruta: null };
}

async function request(path, options = {}) {
  const response = await fetch(apiUrl(path), { credentials: CREDENTIALS, ...options });
  if (!response.ok) {
    let message = 'No se pudo completar la operación.';
    try { message = (await response.json()).error || message; } catch { /* Respuesta no JSON. */ }
    throw new Error(message);
  }
  return response;
}

async function post(path, data = {}) {
  const body = new URLSearchParams();
  if (data instanceof FormData || data instanceof URLSearchParams) {
    for (const [key, value] of data.entries()) body.append(key, value);
  } else {
    for (const [key, value] of Object.entries(data)) {
      if (Array.isArray(value)) value.forEach(item => body.append(key, item));
      else if (value !== undefined && value !== null) body.append(key, value);
    }
  }
  const response = await request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRFToken': csrf },
    body,
  });
  return response.json();
}

function initials(name) {
  const parts = String(name || '').trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '–';
  return (parts[0][0] + (parts[1] ? parts[1][0] : '')).toUpperCase();
}

function setCurrentNav(current) {
  for (const selector of ['#nav-home', '#nav-orders', '#nav-stock', '#nav-catalogo', '#nav-configuracion', '#nav-documentos-inet', '#nav-ventas', '#nav-shopify', '#nav-resumen-logistico']) {
    const element = $(selector);
    if (!element) continue;
    if (selector === current) element.setAttribute('aria-current', 'page');
    else element.removeAttribute('aria-current');
  }
  const grupoEcommerce = $('#nav-ecommerce');
  if (grupoEcommerce) grupoEcommerce.open = ['#nav-orders', '#nav-shopify', '#nav-resumen-logistico'].includes(current);
}

function displaySession(data) {
  csrf = data.csrf;
  $('#documentos-inet').hidden = true;
  $('#estado-ventas').hidden = true;
  $('#venta-detalle').hidden = true;
  puedeCrearInet = Boolean(data.puede_sincronizar);
  puedeDescargarCatalogo = Boolean(data.puede_ver_catalogo_web && data.puede_descargar_catalogo);
  puedeDescargarFacturas = Boolean(data.puede_descargar_facturas);
  $('#login-screen').hidden = Boolean(data.usuario);
  $('#app').hidden = !data.usuario;
  if (data.usuario) {
    $('#username').textContent = data.usuario;
    const avatar = $('#user-initials');
    if (avatar) avatar.textContent = initials(data.usuario);
  $('#greeting').textContent = `Hola, ${data.usuario}`;
    $('#nav-orders').hidden = !data.puede_ver_pedidos;
    $('#nav-shopify').hidden = !data.puede_ver_shopify;
    $('#nav-resumen-logistico').hidden = !data.puede_ver_resumen_logistico;
    $('#nav-ecommerce').hidden = !(data.puede_ver_pedidos || data.puede_ver_shopify || data.puede_ver_resumen_logistico);
    $('#nav-documentos-inet').hidden = !data.puede_ver_documentos_inet;
    $('#nav-ventas').hidden = !data.puede_ver_ventas;
    $('#nav-stock').hidden = !data.puede_ver_stock;
    $('#nav-inventario-group').hidden = !data.puede_supervisar_inventario;
    $('#nav-catalogo').hidden = !data.puede_ver_catalogo_web;
    const puedeConfigurar = Boolean(data.puede_configurar_usuarios || data.puede_administrar_token || data.puede_configurar_canales_inet);
    $('#nav-configuracion').hidden = !puedeConfigurar;
    $('#config-informat').hidden = !data.puede_administrar_token;
    $('#config-dispositivos-precios').hidden = !data.puede_configurar_usuarios;
    $('#config-acceso').hidden = !data.puede_configurar_usuarios;
    $('#config-shopify').hidden = !data.puede_configurar_usuarios;
    $('#config-canales-inet').hidden = !data.puede_configurar_canales_inet;
    $('#config-anymarket-tareas').hidden = !data.puede_controlar_tareas_anymarket;
    const hero = $('#hero-orders');
    if (hero) hero.hidden = !data.puede_ver_pedidos;
    $('#sync').hidden = !data.puede_sincronizar;
    const rutaActual = window.location.pathname || '/';
    if (rutaActual === '/ecommerce/resumen-logistico/' && data.puede_ver_resumen_logistico) {
      $('#home').hidden = true;
      $('#resumen-logistico').hidden = false;
      $('#page-title').textContent = 'Resumen logístico';
      setCurrentNav('#nav-resumen-logistico');
      resumenLogistico.abrir();
    } else if (rutaActual === '/shopify/pedidos/' && data.puede_ver_shopify) {
      $('#home').hidden = true;
      $('#shopify-pedidos').hidden = false;
      $('#page-title').textContent = 'Pedidos Shopify';
      setCurrentNav('#nav-shopify');
      shopifyPanel.abrir(csrf, toast);
    } else if (rutaActual === '/configuracion/' && puedeConfigurar) {
      $('#home').hidden = true;
      $('#stock').hidden = true;
      $('#orders').hidden = true;
      $('#catalogo-web').hidden = true;
      $('#user-profiles').hidden = true;
      $('#configuracion').hidden = false;
      $('#page-title').textContent = 'Configuración';
      setCurrentNav('#nav-configuracion');
      if (data.puede_configurar_usuarios
          && new URLSearchParams(window.location.search).get('seccion') === 'shopify') configShopify.abrir();
    } else if (rutaActual === '/usuarios/' && data.puede_configurar_usuarios) {
      $('#home').hidden = true;
      $('#stock').hidden = true;
      $('#orders').hidden = true;
      $('#catalogo-web').hidden = true;
      $('#user-profiles').hidden = false;
      $('#configuracion').hidden = true;
      $('#page-title').textContent = 'Perfiles de usuario';
      selectUsersTab('usuarios');
      loadUserProfiles(1, $('#perfiles-filtro').value.trim());
    } else if (rutaActual.startsWith('/catalogo/') && data.puede_ver_catalogo_web) {
      $('#home').hidden = true;
      $('#stock').hidden = true;
      $('#orders').hidden = true;
      $('#catalogo-web').hidden = false;
      $('#page-title').textContent = 'Catálogo';
      setCurrentNav('#nav-catalogo');
      renderCatalogoWebRoute();
    } else if (rutaActual.startsWith('/catalogo/') && !data.puede_ver_catalogo_web) {
      toast('No tienes permiso para consultar el catálogo.', 'error');
      setCurrentNav('#nav-home');
    } else if (rutaActual === '/stock/' && data.puede_ver_stock) {
      $('#home').hidden = true;
      $('#stock').hidden = false;
      $('#configuracion').hidden = true;
      $('#page-title').textContent = 'Stock Informat';
      setCurrentNav('#nav-stock');
      loadConsolidadoStock();
    } else if (rutaActual === '/ventas/atencion/' && data.puede_ver_ventas) {
      $('#home').hidden = true;
      $('#venta-detalle').hidden = false;
      $('#page-title').textContent = 'Detalle de atención I-NET';
      setCurrentNav('#nav-ventas');
      const id = new URLSearchParams(window.location.search).get('id');
      if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id || '')) {
        detalleVenta.abrir(id, data.puede_ver_pdf_dte);
      } else {
        $('#venta-detalle-estado').textContent = 'Referencia de atención inválida.';
      }
    } else if (rutaActual === '/ventas/estado/' && data.puede_ver_ventas) {
      $('#home').hidden = true;
      $('#estado-ventas').hidden = false;
      $('#page-title').textContent = 'Estado de ventas I-NET';
      setCurrentNav('#nav-ventas');
      ventasPanel.abrir();
    } else if (rutaActual === '/documentos-inet/' && data.puede_ver_documentos_inet) {
      $('#home').hidden = true;
      $('#documentos-inet').hidden = false;
      $('#page-title').textContent = 'Pedidos y atenciones I-NET';
      setCurrentNav('#nav-documentos-inet');
      documentosPanel.abrir();
    } else if (rutaActual === '/pedidos/' && data.puede_ver_pedidos) {
      $('#home').hidden = true;
      $('#orders').hidden = false;
      $('#configuracion').hidden = true;
      $('#page-title').textContent = 'Pedidos AnyMarket';
      setCurrentNav('#nav-orders');
      loadOrders();
    } else if (window.location.hash === '#pedidos' && data.puede_ver_pedidos) {
      $('#nav-orders').click();
    } else {
      setCurrentNav('#nav-home');
    }
  }
}

function channel(value) {
  return ({ mercado_livre: 'MERCADO LIBRE', 'c52434-09': 'YAKU',
    'www-wens-cl': 'WENS', portomenaje: 'PORTOMENAJE' })[String(value || '').toLowerCase()] || value || '—';
}

function params() {
  const result = new URLSearchParams(new FormData(form));
  result.set('canal', canal);
  result.set('estado', estado);
  result.set('documento_solicitado', documentoSolicitado);
  result.set('orden', order);
  result.set('direccion', direction);
  return result;
}

function filterHeader(field, values, selected) {
  return () => {
    const select = document.createElement('select');
    select.setAttribute('aria-label', `Filtrar por ${field === 'canal' ? 'canal' : 'status'}`);
    for (const value of ['', ...new Set([...values.filter(v => typeof v === 'string' && v), selected].filter(Boolean))]) {
      select.add(new Option(value ? (field === 'canal' ? channel(value) : value) : 'Todos', value));
    }
    select.value = selected;
    select.addEventListener('change', () => {
      if (field === 'canal') canal = select.value; else estado = select.value;
      loadOrders();
    });
    ['click', 'keydown', 'pointerdown'].forEach(type => select.addEventListener(type, event => event.stopPropagation()));
    return select;
  };
}

function filtroDocumentoSolicitado() {
  return () => {
    const select = document.createElement('select');
    select.setAttribute('aria-label', 'Filtrar por documento solicitado');
    for (const [valor, etiqueta] of [
      ['', 'Todos'], ['factura', 'Factura'], ['boleta', 'Boleta'],
      ['por_confirmar', 'Por confirmar'], ['no_aplica', 'Fulfillment'],
    ]) {
      select.add(new Option(etiqueta, valor));
    }
    select.value = documentoSolicitado;
    select.addEventListener('change', () => {
      documentoSolicitado = select.value;
      loadOrders();
    });
    ['click', 'keydown', 'pointerdown'].forEach(type => select.addEventListener(type, event => event.stopPropagation()));
    return select;
  };
}

function renderTable(data) {
  function botonLog(row) {
    const history = document.createElement('button');
    history.type = 'button'; history.className = 'btn btn-secondary btn-sm'; history.textContent = 'Ver log';
    history.setAttribute('aria-label', `Ver log I-NET del pedido ${row.pedido}`);
    history.addEventListener('click', async event => {
      event.stopPropagation();
      try {
        const data = await (await request(`/api/v1/pedidos/${row.uuid}/inet/errores/`)).json();
        showInetHistory(data.intentos, row.pedido, row.uuid);
      } catch (error) { showInetModal(error.message, row.pedido); }
    });
    return history;
  }
  const columns = [
    ['Canal', 'canal', 140], ['OC', 'pedido', 120], ['Cliente', 'cliente', 170], ['Fecha', 'fecha', 140],
    ['Ítems', 'items', 80], ['Venta', 'total', 110], ['Status', 'estado', 110],
  ];
  if (table) table.destroy();
  table = new Tabulator('#orders-table', {
    data: data.resultados.map(row => ({
      canal: channel(row.canal), pedido: row.numero ?? '—', cliente: row.cliente ?? '—',
      fecha: row.fecha_local ?? '—', items: row.items, total: row.total ?? '—',
      estado: esPedidoCancelado(row.estado_anymarket) ? 'Cancelado' : row.estado ?? '—',
      estado_anymarket: row.estado_anymarket,
      fulfillment: row.fulfillment === true,
      uuid: row.uuid, inet_estado: row.inet_estado,
      inet_error: row.inet_error,
      tipo: row.inet_estado === 'creado' ? row.inet_tipo_documento || 'No disponible' : '—',
      atencion: row.inet_estado === 'creado' ? row.inet_numero || '—' : '—',
      folio_sii: row.folio_sii === null ? 'No disponible' : String(row.folio_sii ?? 0),
      documento_solicitado: row.documento_solicitado === 'factura' ? 'Factura'
        : row.documento_solicitado === 'boleta'
          ? (row.documento_por_canal ? 'Boleta (por canal)' : 'Boleta')
           : row.documento_solicitado === 'no_aplica' ? 'Fulfillment' : 'Por confirmar',
    })),
    layout: 'fitData', responsiveLayout: false, placeholder: 'No hay pedidos que coincidan con los filtros.',
    rowFormatter: row => {
      row.getElement().classList.toggle('pedido-cancelado', esPedidoCancelado(row.getData().estado_anymarket));
    },
    columnDefaults: {
      headerSort: false,
      formatter: cell => { const span = document.createElement('span'); span.textContent = String(cell.getValue() ?? ''); return span; },
      headerClick: (_event, column) => {
        const field = column.getField();
        direction = order === field && direction === 'asc' ? 'desc' : 'asc';
        order = field;
        loadOrders();
      },
    },
    columns: [...columns.map(([label, field, minWidth]) => ({
      title: `${label}${order === field ? (direction === 'asc' ? ' ▲' : ' ▼') : ''}`,
      field, minWidth,
      ...(field === 'canal' ? { headerFilter: filterHeader(field, data.canales, canal), headerFilterFunc: () => true } : {}),
      ...(field === 'estado' ? { headerFilter: filterHeader(field, data.estados, estado), headerFilterFunc: () => true } : {}),
    })), {
      title: 'Documento solicitado', field: 'documento_solicitado', minWidth: 155,
      headerSort: false, headerClick: () => {},
      headerFilter: filtroDocumentoSolicitado(), headerFilterFunc: () => true,
    }, {
      title: 'Atención', field: 'atencion', minWidth: 110, headerSort: false, headerClick: () => {},
    }, {
      title: 'Tipo', field: 'tipo', minWidth: 110, headerSort: false, headerClick: () => {},
    }, {
      title: 'Folio SII', field: 'folio_sii', minWidth: 155, headerSort: false, headerClick: () => {},
      formatter: cell => {
        const row = cell.getRow().getData();
        const container = document.createElement('div');
        const folio = document.createElement('span');
        folio.textContent = row.folio_sii;
        container.append(folio);
         if (!puedeDescargarFacturas || row.inet_estado !== 'creado'
             || !/^[1-9][0-9]*$/.test(row.folio_sii)) return container;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-secondary btn-sm ml-2';
         button.textContent = 'PDF DTE';
         button.setAttribute('aria-label', `Descargar PDF DTE del pedido ${row.pedido}, folio ${row.folio_sii}`);
        button.addEventListener('click', async event => {
          event.stopPropagation();
          button.disabled = true;
          try {
             const respuesta = await request(`/api/v1/pedidos/${row.uuid}/dte/`);
             const guardado = await guardarArchivo(`DTE_${row.folio_sii}_NC.pdf`, await respuesta.blob());
             if (!guardado.cancelado) toast('PDF DTE descargado.', 'success');
          } catch (error) { toast(error.message, 'error'); }
          finally { button.disabled = false; }
        });
        container.append(button);
        return container;
      },
    }, {
      title: 'I-NET', field: 'inet_estado', minWidth: 190, headerSort: false,
      formatter: cell => {
        const row = cell.getRow().getData();
        const container = document.createElement('div');
        const status = document.createElement('span');
        status.className = row.inet_estado === 'error' ? 'chip chip-danger'
          : row.inet_estado === 'creado' ? 'chip chip-success' : 'chip chip-neutral';
        if (row.fulfillment) {
          status.className = 'chip chip-neutral';
          status.textContent = 'Fulfillment';
          container.append(status);
          return container;
        }
        status.textContent = row.inet_estado === 'creado' ? 'Creado'
          : ({ error: 'Con error', revision: 'En revisión', enviando: 'Enviando', pendiente: 'Pendiente' }[row.inet_estado] || row.inet_estado || 'Pendiente');
        const tieneDetalle = puedeCrearInet && row.inet_error
          && ['error', 'pendiente'].includes(row.inet_estado);
        if (!tieneDetalle) container.append(status);
        if (tieneDetalle) {
          const tipo = tipoErrorInet(row.inet_error);
          const detail = document.createElement('button');
          detail.type = 'button';
          detail.className = 'btn btn-danger btn-sm';
          detail.textContent = tipo;
          detail.setAttribute('aria-label', `Ver error de ${tipo.toLowerCase()} del pedido ${row.pedido}`);
          detail.addEventListener('click', event => {
            event.stopPropagation();
            showInetError(row.inet_error, row.pedido, tipo);
          });
          container.append(detail);
        }
        if (puedeCrearInet && !row.fulfillment && !esPedidoCancelado(row.estado_anymarket)
            && ['pendiente', 'error'].includes(row.inet_estado)) {
          const button = document.createElement('button');
          button.type = 'button'; button.className = 'btn btn-secondary btn-sm ml-2';
          button.textContent = row.inet_estado === 'error' ? 'Reintentar' : 'Crear';
          button.addEventListener('click', async event => {
            event.stopPropagation(); button.disabled = true;
            try {
              const result = await post(`/api/v1/pedidos/${row.uuid}/inet/`);
              toast(`${result.mensaje} Tipo: ${result.tipo_documento || 'No disponible'} · N.º: ${result.numero}`, 'success');
            } catch (error) { showInetModal(error.message, row.pedido); }
            finally { await loadOrders(page, true); }
          });
          container.append(button);
        }
        if (puedeCrearInet && row.inet_estado === 'revision') {
          const button = document.createElement('button');
          button.type = 'button'; button.className = 'btn btn-secondary btn-sm ml-2';
          button.textContent = 'Conciliar';
          button.setAttribute('aria-label', `Conciliar pedido ${row.numero} con I-NET`);
          button.addEventListener('click', async event => {
            event.stopPropagation(); button.disabled = true;
            try {
              const result = await post(`/api/v1/pedidos/${row.uuid}/inet/conciliar/`);
              toast(`${result.mensaje} Tipo: ${result.tipo_documento} · Atención: ${result.numero}`, 'success');
            } catch (error) { toast(error.message, 'error'); }
            finally { await loadOrders(page, true); }
          });
          container.append(button);
        }
        return container;
      },
    }, {
      title: 'Log', field: 'uuid', minWidth: 105, headerSort: false, headerClick: () => {},
      formatter: cell => {
        const row = cell.getRow().getData();
        if (!puedeCrearInet || row.fulfillment) return document.createElement('span');
        return botonLog(row);
      },
    }],
  });
}

function openModal(id, title, description, content) {
  const modal = document.getElementById(id);
  document.getElementById(`${id}-title`).textContent = title;
  document.getElementById(`${id}-description`).textContent = description;
  document.getElementById(`${id}-content`).replaceChildren(content);
  if (!modal.open) modal.showModal();
}

function showInetModal(message, pedido) {
  const detail = document.createElement('div');
  detail.className = 'rounded-xl border border-danger/20 bg-danger-soft p-4 text-sm leading-relaxed text-danger-ink whitespace-pre-wrap break-words';
  detail.textContent = message;
  openModal('inet-modal', 'No se pudo crear el pedido', `Pedido ${pedido} · Detalle de la operación en I-NET`, detail);
}

function showInetError(message, pedido, tipo) {
  const detail = document.createElement('div');
  detail.className = 'rounded-xl border border-danger/20 bg-danger-soft p-4 text-sm leading-relaxed text-danger-ink whitespace-pre-wrap break-words';
  detail.textContent = message;
  openModal('inet-modal', `Error de ${tipo.toLowerCase()}`, `Pedido ${pedido} · Detalle de I-NET`, detail);
}

function showInetHistory(intentos, pedido, pedidoUuid) {
  const list = document.createElement('ol');
  list.className = 'space-y-3';
  if (!intentos.length) {
    const empty = document.createElement('li');
    empty.className = 'rounded-xl bg-surface-muted p-4 text-sm text-ink-muted';
    empty.textContent = 'No hay intentos registrados para este pedido.';
    list.append(empty);
  }
  for (const intento of intentos) {
    const item = document.createElement('li');
    item.className = 'rounded-xl border border-line bg-surface-muted p-4';
    const header = document.createElement('div');
    header.className = 'flex flex-wrap items-center justify-between gap-2';
    const status = document.createElement('span');
    const labels = { error: 'Error', revision: 'Requiere revisión', creado: 'Creado' };
    status.className = intento.resultado === 'error' ? 'chip chip-danger' : 'chip chip-neutral';
    status.textContent = labels[intento.resultado] || intento.resultado;
    const date = document.createElement('time');
    date.className = 'text-xs text-ink-muted';
    const parsedDate = new Date(intento.fecha);
    date.textContent = Number.isNaN(parsedDate.getTime()) ? 'Fecha no disponible' : parsedDate.toLocaleString('es-CL');
    if (!Number.isNaN(parsedDate.getTime())) date.dateTime = parsedDate.toISOString();
    header.append(status, date);
    const detail = document.createElement('p');
    detail.className = 'mt-3 whitespace-pre-wrap break-words text-sm leading-relaxed text-ink';
    detail.textContent = intento.detalle || 'Sin detalle adicional.';
    item.append(header, detail);
    if (intento.uuid && pedidoUuid) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-secondary btn-sm mt-3';
      button.textContent = 'Ver solicitud y respuesta';
      const messages = document.createElement('div');
      messages.className = 'mt-3 space-y-3';
      messages.hidden = true;
      button.addEventListener('click', async () => {
        if (!messages.hidden) { messages.hidden = true; return; }
        button.disabled = true;
        try {
          const data = await (await request(`/api/v1/pedidos/${pedidoUuid}/inet/intentos/${intento.uuid}/`)).json();
          messages.replaceChildren();
          for (const [label, value] of [['Solicitud', data.solicitud], ['Respuesta', data.respuesta]]) {
            const section = document.createElement('section');
            const heading = document.createElement('h3');
            heading.className = 'text-sm font-semibold text-ink';
            heading.textContent = label;
            const pre = document.createElement('pre');
            pre.className = 'mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-surface p-3 text-xs text-ink';
            pre.textContent = value === null ? 'No disponible para este intento.' : JSON.stringify(value, null, 2);
            section.append(heading, pre);
            messages.append(section);
          }
          messages.hidden = false;
        } catch (error) { toast(error.message, 'error'); }
        finally { button.disabled = false; }
      });
      item.append(button, messages);
    }
    list.append(item);
  }
  openModal('inet-modal', 'Historial de envíos', `Pedido ${pedido} · Intentos registrados en I-NET`, list);
}

function renderSyncStatus(data) {
  const container = $('#sync-status');
  if (!container) return;
  container.replaceChildren();
  const format = value => value ? new Intl.DateTimeFormat('es-CL', {
    timeZone: data.zona_horaria, dateStyle: 'short', timeStyle: 'medium',
  }).format(new Date(value)) : 'Sin registro';
  for (const [key, label] of [['pedidos', 'Sincronización'], ['reconciliacion', 'Reconciliación']]) {
    const state = data.sincronizaciones[key] || {};
    const item = document.createElement('div');
    item.className = state.ultimo_error ? 'chip chip-danger' : 'chip chip-success';
    item.textContent = `${label}: ${format(state.ultimo_exito)}`;
    if (state.ultimo_error) {
      const error = document.createElement('span');
      error.textContent = `Error: ${state.ultimo_error}${state.ultimo_error_en ? ` (${format(state.ultimo_error_en)})` : ''}`;
      item.append(error);
    }
    container.append(item);
  }
}

async function loadOrdersTaskControl() {
  try {
    const data = await (await request('/api/v1/pedidos/control-tareas/')).json();
    const form = $('#orders-task-form');
    form.elements.importacion_pausada.checked = data.importacion_pausada;
    form.elements.emision_pausada.checked = data.emision_pausada;
    form.elements.importar_desde.value = data.importar_desde;
    $('#orders-task-note').textContent = [
      data.importacion_disponible ? '' : 'Importación deshabilitada en el servidor (ANYMARKET_ENABLED).',
      data.emision_disponible ? '' : 'Emisión automática deshabilitada en el servidor (ANYMARKET_AUTO_DOCUMENTOS_ENABLED).',
      data.carga_inicial_terminada ? 'La carga inicial ya terminó: cambiar la fecha no reinicia ni retrocede el cursor.' : '',
    ].filter(Boolean).join(' ');
  } catch (error) {
    toast(error.message, 'error');
  }
}

async function loadOrders(next = 1, keep = false) {
  const requestId = ++ordersRequest;
  try {
    const selected = keep ? new URLSearchParams(applied) : params();
    selected.set('page', String(next));
    const data = await (await request(`/api/v1/pedidos/?${selected}`)).json();
    if (requestId !== ordersRequest) return;
    selected.delete('page');
    applied = selected;
    page = data.pagina;
    pages = data.paginas;
    $('#pagination').textContent = `${data.total} pedidos · Página ${page} de ${pages}`;
    $('#previous').disabled = page <= 1;
    $('#next').disabled = page >= pages;
    renderSyncStatus(data);
    renderTable(data);
  } catch (error) {
    if (requestId !== ordersRequest) return;
    $('#pagination').textContent = 'Sin datos';
    toast(error.message, 'error');
  }
}

$('#login-form').addEventListener('submit', async event => {
  event.preventDefault();
  const loginForm = event.currentTarget;
  try {
    const formData = new FormData(loginForm);
    const result = await post('/api/v1/ingresar/', Object.fromEntries(formData));
    loginForm.reset();
    displaySession(result);
  } catch (error) { toast(error.message, 'error'); }
});
$('#logout').addEventListener('click', async () => {
  try { const data = await post('/api/v1/salir/'); displaySession({ ...data, usuario: null }); }
  catch (error) { toast(error.message, 'error'); }
});
$('#nav-home').addEventListener('click', () => { window.location.assign('/'); });
$('#nav-orders').addEventListener('click', () => { window.location.assign('/pedidos/'); });
$('#nav-stock').addEventListener('click', () => { window.location.assign('/stock/'); });
$('#nav-catalogo').addEventListener('click', () => { window.location.assign('/catalogo/'); });
$('#nav-configuracion').addEventListener('click', () => { window.location.assign('/configuracion/'); });
$('#config-anymarket-tareas-abrir').addEventListener('click', () => {
  $('#configuracion-inicio').hidden = true;
  $('#orders-task-controls').hidden = false;
  loadOrdersTaskControl();
  $('#config-anymarket-tareas-volver').focus();
});
$('#config-anymarket-tareas-volver').addEventListener('click', () => {
  $('#orders-task-controls').hidden = true;
  $('#configuracion-inicio').hidden = false;
  $('#config-anymarket-tareas-abrir').focus();
});
$('#config-informat-abrir').addEventListener('click', () => {
  $('#configuracion-inicio').hidden = true;
  $('#configuracion-informat-detalle').hidden = false;
  $('#token-valor').focus();
});
$('#config-informat-volver').addEventListener('click', () => {
  $('#configuracion-informat-detalle').hidden = true;
  $('#configuracion-inicio').hidden = false;
});
$('#config-dispositivos-precios-abrir').addEventListener('click', () => {
  $('#configuracion-inicio').hidden = true;
  $('#configuracion-dispositivos-precios-detalle').hidden = false;
  $('#dispositivo-precios-nombre').focus();
});
$('#config-dispositivos-precios-volver').addEventListener('click', () => {
  $('#dispositivo-precios-token').value = '';
  $('#dispositivo-precios-resultado').hidden = true;
  $('#configuracion-dispositivos-precios-detalle').hidden = true;
  $('#configuracion-inicio').hidden = false;
  $('#config-dispositivos-precios-abrir').focus();
});

function renderPermissionChoices(seleccionados = []) {
  const opciones = $('#perfil-permisos');
  opciones.replaceChildren();
  const seleccion = new Set(seleccionados);
  permisosDisponibles.forEach((permiso, indice) => {
    const label = catalogoElemento('label', 'flex cursor-pointer items-start gap-2 rounded-lg border border-line p-2.5 text-sm text-ink hover:bg-surface-muted');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.name = 'permisos';
    checkbox.value = permiso.clave;
    checkbox.checked = seleccion.has(permiso.clave);
    checkbox.className = 'mt-0.5 size-4 shrink-0 rounded accent-primary';
    checkbox.id = `permiso-perfil-${indice}`;
    label.htmlFor = checkbox.id;
    label.append(checkbox, document.createTextNode(permiso.nombre));
    opciones.append(label);
  });
}

function renderProfilesList() {
  const lista = $('#perfiles-lista');
  lista.replaceChildren();
  for (const perfil of perfilesDisponibles) {
    const tarjeta = catalogoElemento('article', 'rounded-lg border border-line p-3');
    const encabezado = catalogoElemento('div', 'flex flex-wrap items-center justify-between gap-2');
    encabezado.append(catalogoElemento('h4', 'font-semibold text-ink', perfil.nombre));
    encabezado.append(catalogoElemento('span', 'chip chip-neutral',
      perfil.administrador ? 'Perfil protegido' : `${perfil.usuarios_asignados} usuarios`));
    tarjeta.append(encabezado);
    const permisos = catalogoElemento('div', 'mt-2 flex flex-wrap gap-1.5');
    const etiquetas = perfil.permisos.map(clave => permisosDisponibles.find(opcion => opcion.clave === clave)?.nombre || clave);
    if (etiquetas.length) {
      for (const etiqueta of etiquetas) permisos.append(catalogoElemento('span', 'chip chip-neutral text-xs', etiqueta));
    } else {
      permisos.append(catalogoElemento('span', 'text-sm text-ink-muted', 'Sin permisos asignados'));
    }
    tarjeta.append(permisos);
    if (!perfil.administrador) {
      const acciones = catalogoElemento('div', 'mt-3 flex gap-2');
      const editar = catalogoElemento('button', 'btn btn-secondary btn-sm', 'Editar');
      editar.type = 'button';
      editar.dataset.editarPerfil = perfil.clave;
      const eliminar = catalogoElemento('button', 'btn btn-danger btn-sm', 'Eliminar');
      eliminar.type = 'button';
      eliminar.dataset.eliminarPerfil = perfil.clave;
      eliminar.disabled = perfil.usuarios_asignados > 0;
      eliminar.title = eliminar.disabled ? 'Retira el perfil de los usuarios antes de eliminarlo.' : '';
      acciones.append(editar, eliminar);
      tarjeta.append(acciones);
    }
    lista.append(tarjeta);
  }
  if (!perfilesDisponibles.length) {
    lista.append(catalogoElemento('p', 'text-sm text-ink-muted', 'Aún no hay perfiles configurados.'));
  }
}

function selectUsersTab(tabName, focus = false) {
  const mostrarPerfiles = tabName === 'perfiles';
  const tabPerfiles = $('#tab-perfiles');
  const tabUsuarios = $('#tab-usuarios');
  tabPerfiles.classList.toggle('is-active', mostrarPerfiles);
  tabUsuarios.classList.toggle('is-active', !mostrarPerfiles);
  tabPerfiles.setAttribute('aria-selected', String(mostrarPerfiles));
  tabUsuarios.setAttribute('aria-selected', String(!mostrarPerfiles));
  tabPerfiles.tabIndex = mostrarPerfiles ? 0 : -1;
  tabUsuarios.tabIndex = mostrarPerfiles ? -1 : 0;
  $('#panel-perfiles').hidden = !mostrarPerfiles;
  $('#panel-usuarios').hidden = mostrarPerfiles;
  if (focus) (mostrarPerfiles ? tabPerfiles : tabUsuarios).focus();
}

$('#tab-perfiles').addEventListener('click', () => selectUsersTab('perfiles'));
$('#tab-usuarios').addEventListener('click', () => selectUsersTab('usuarios'));
for (const [selector, nombre] of [['#tab-usuarios', 'usuarios'], ['#tab-perfiles', 'perfiles']]) {
  $(selector).addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const destino = event.key === 'Home' ? 'usuarios'
      : event.key === 'End' ? 'perfiles'
        : nombre === 'perfiles' ? 'usuarios' : 'perfiles';
    selectUsersTab(destino, true);
  });
}

function crearOpcionPerfil(perfilDisponible, marcado) {
  const etiqueta = catalogoElemento('label', 'perfil-opcion');
  const checkbox = document.createElement('input');
  checkbox.type = 'checkbox';
  checkbox.name = 'perfiles';
  checkbox.value = perfilDisponible.clave;
  checkbox.checked = marcado;
  const marca = catalogoElemento('span', 'perfil-opcion-marca');
  marca.setAttribute('aria-hidden', 'true');
  etiqueta.append(checkbox, marca, catalogoElemento('span', '', perfilDisponible.nombre));
  return etiqueta;
}

function estadoSeleccionPerfiles(formulario) {
  return [...formulario.querySelectorAll('input[name="perfiles"]:checked')]
    .map(input => input.value)
    .sort()
    .join('|');
}

async function loadUserProfiles(pagina = 1, busqueda = '') {
  const solicitud = ++perfilesRequest;
  $('#perfiles-estado').textContent = 'Cargando usuarios…';
  $('#perfiles-anterior').disabled = true;
  $('#perfiles-siguiente').disabled = true;
  try {
    const query = new URLSearchParams({ pagina: String(pagina), busqueda });
    const respuesta = await request(`/api/v1/acceso/perfiles/usuarios/?${query}`);
    const datos = await respuesta.json();
    if (solicitud !== perfilesRequest) return;
    perfilesPagina = datos.pagina;
    perfilesBusqueda = busqueda;
    perfilesDisponibles = datos.perfiles;
    permisosDisponibles = datos.permisos_disponibles;
    renderProfilesList();
    renderPermissionChoices();
    $('#perfiles-total').textContent = `${datos.total} usuarios`;
    $('#tab-usuarios-count').textContent = datos.total;
    $('#tab-perfiles-count').textContent = datos.perfiles.length;
    $('#perfiles-sin-configurar').hidden = datos.grupo_configurado;
    const filas = $('#perfiles-usuarios');
    filas.replaceChildren();
    if (!datos.usuarios.length) {
      const filaVacia = catalogoElemento('tr', '');
      const celdaVacia = catalogoElemento('td', 'px-4 py-6 text-center text-ink-muted', 'No se encontraron usuarios.');
      celdaVacia.colSpan = 4;
      filaVacia.append(celdaVacia);
      filas.append(filaVacia);
    }
    let indiceFila = 0;
    for (const usuario of datos.usuarios) {
      const fila = catalogoElemento('tr', 'align-middle');
      fila.append(catalogoElemento('th', 'px-4 py-3 font-medium text-ink', usuario.username));
      const estado = catalogoElemento('td', 'px-4 py-3');
      const chipEstado = catalogoElemento('span', `chip ${usuario.activo ? 'chip-success' : 'chip-neutral'}`, usuario.activo ? 'Activo' : 'Inactivo');
      const puntoEstado = catalogoElemento('span', 'size-1.5 rounded-full bg-current');
      puntoEstado.setAttribute('aria-hidden', 'true');
      chipEstado.prepend(puntoEstado);
      estado.append(chipEstado);
      fila.append(estado);
      const perfil = catalogoElemento('td', 'px-4 py-3');
      if (usuario.superusuario) {
        perfil.append(catalogoElemento('span', 'chip chip-primary', 'Superusuario · acceso total'));
      } else {
        const formulario = catalogoElemento('form', 'flex flex-wrap items-center gap-1.5');
        formulario.dataset.perfilUsuario = 'true';
        formulario.id = `perfil-usuario-form-${indiceFila}`;
        formulario.setAttribute('aria-label', `Perfiles de ${usuario.username}`);
        const nombre = document.createElement('input');
        nombre.type = 'hidden';
        nombre.name = 'username';
        nombre.value = usuario.username;
        formulario.append(nombre);
        const gruposAsignados = new Set(usuario.perfiles);
        for (const perfilDisponible of perfilesDisponibles) {
          formulario.append(crearOpcionPerfil(perfilDisponible, gruposAsignados.has(perfilDisponible.clave)));
        }
        if (!perfilesDisponibles.length) {
          formulario.append(catalogoElemento('span', 'text-xs text-ink-muted', 'Sin perfiles disponibles'));
        }
        formulario.dataset.estadoInicial = estadoSeleccionPerfiles(formulario);
        perfil.append(formulario);
      }
      fila.append(perfil);
      const accion = catalogoElemento('td', 'px-4 py-3 text-right');
      if (!usuario.superusuario) {
        const guardar = catalogoElemento('button', 'btn btn-secondary btn-sm', 'Guardar');
        guardar.type = 'submit';
        guardar.disabled = true;
        guardar.setAttribute('aria-label', `Guardar perfiles de ${usuario.username}`);
        guardar.setAttribute('form', `perfil-usuario-form-${indiceFila}`);
        indiceFila += 1;
        accion.append(guardar);
      }
      fila.append(accion);
      filas.append(fila);
    }
    $('#perfiles-estado').textContent = datos.usuarios.length
      ? 'Los superusuarios tienen acceso total y no requieren perfiles. Los cambios se aplican al guardar.'
      : '';
    $('#perfiles-pagina').textContent = `Página ${datos.pagina} de ${datos.paginas}`;
    $('#perfiles-anterior').disabled = !datos.hay_anterior;
    $('#perfiles-siguiente').disabled = !datos.hay_siguiente;
  } catch (error) {
    if (solicitud !== perfilesRequest) return;
    $('#perfiles-estado').textContent = 'No se pudieron cargar los usuarios.';
    toast(error.message, 'error');
  }
}

$('#perfiles-busqueda').addEventListener('submit', event => {
  event.preventDefault();
  loadUserProfiles(1, $('#perfiles-filtro').value.trim());
});
$('#perfiles-usuarios').addEventListener('change', event => {
  const formulario = event.target.closest('form[data-perfil-usuario]');
  if (!formulario) return;
  const guardar = document.querySelector(`button[form="${formulario.id}"]`);
  if (!guardar) return;
  const cambios = estadoSeleccionPerfiles(formulario) !== formulario.dataset.estadoInicial;
  guardar.disabled = !cambios;
  guardar.classList.toggle('btn-primary', cambios);
  guardar.classList.toggle('btn-secondary', !cambios);
});
$('#perfiles-usuarios').addEventListener('submit', async event => {
  const formulario = event.target.closest('form[data-perfil-usuario]');
  if (!formulario) return;
  event.preventDefault();
  const guardar = event.submitter instanceof HTMLButtonElement
    ? event.submitter
    : document.querySelector(`button[form="${formulario.id}"]`);
  if (guardar) guardar.disabled = true;
  try {
    const datos = new FormData(formulario);
    const actualizado = await post('/api/v1/acceso/perfiles/usuario/', {
      username: datos.get('username'),
      perfiles: datos.getAll('perfiles'),
    });
    toast(`Perfiles de ${actualizado.username} actualizados.`, 'success');
    await loadUserProfiles(perfilesPagina, perfilesBusqueda);
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    if (guardar) guardar.disabled = false;
  }
});
$('#perfil-editor').addEventListener('submit', async event => {
  event.preventDefault();
  const editor = event.currentTarget;
  const boton = $('#perfil-guardar');
  boton.disabled = true;
  try {
    const datos = new FormData(editor);
    const resultado = await post('/api/v1/acceso/perfiles/guardar/', {
      nombre: datos.get('nombre'),
      nombre_original: datos.get('nombre_original'),
      permisos: datos.getAll('permisos'),
    });
    toast(resultado.mensaje, 'success');
    editor.reset();
    editor.elements.nombre_original.value = '';
    $('#perfil-editor-titulo').textContent = 'Crear perfil';
    boton.textContent = 'Crear perfil';
    $('#perfil-cancelar').hidden = true;
    await loadUserProfiles(perfilesPagina, perfilesBusqueda);
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    boton.disabled = false;
  }
});
$('#perfil-cancelar').addEventListener('click', () => {
  const editor = $('#perfil-editor');
  editor.reset();
  editor.elements.nombre_original.value = '';
  $('#perfil-editor-titulo').textContent = 'Crear perfil';
  $('#perfil-guardar').textContent = 'Crear perfil';
  $('#perfil-cancelar').hidden = true;
});
$('#perfiles-lista').addEventListener('click', async event => {
  const editar = event.target.closest('[data-editar-perfil]');
  if (editar) {
    const perfil = perfilesDisponibles.find(item => item.clave === editar.dataset.editarPerfil);
    if (!perfil) return;
    const editor = $('#perfil-editor');
    editor.elements.nombre.value = perfil.nombre;
    editor.elements.nombre_original.value = perfil.nombre;
    renderPermissionChoices(perfil.permisos);
    $('#perfil-editor-titulo').textContent = `Editar perfil: ${perfil.nombre}`;
    $('#perfil-guardar').textContent = 'Guardar cambios';
    $('#perfil-cancelar').hidden = false;
    editor.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }
  const eliminar = event.target.closest('[data-eliminar-perfil]');
  if (!eliminar) return;
  try {
    const resultado = await post('/api/v1/acceso/perfiles/eliminar/', { clave: eliminar.dataset.eliminarPerfil });
    toast(resultado.mensaje, 'success');
    await loadUserProfiles(perfilesPagina, perfilesBusqueda);
  } catch (error) {
    toast(error.message, 'error');
  }
});
$('#perfiles-anterior').addEventListener('click', () => loadUserProfiles(perfilesPagina - 1, perfilesBusqueda));
$('#perfiles-siguiente').addEventListener('click', () => loadUserProfiles(perfilesPagina + 1, perfilesBusqueda));
$('#token-informat-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const result = await post('/api/v1/informat/token/', new FormData(form));
    form.reset();
    toast(result.mensaje, 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    button.disabled = false;
  }
});
$('#dispositivo-precios-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  $('#dispositivo-precios-token').value = '';
  $('#dispositivo-precios-resultado').hidden = true;
  try {
    const result = await post('/api/v1/informat/dispositivos-precios/', new FormData(form));
    form.reset();
    $('#dispositivo-precios-token').value = result.token;
    $('#dispositivo-precios-resultado').hidden = false;
    $('#dispositivo-precios-token').focus();
    toast('Lector creado. Copia el token antes de salir.', 'success');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    button.disabled = false;
  }
});
let catalogoWebRequest = 0;
let catalogoWebPagina = 1;
let catalogoWebFacetas = [];
let catalogoWebFacetasCargando;
const catalogoWebClavesAtributo = ['ATTUNO', 'ATTDOS', 'ATTTRE', 'ATTCUA', 'ATTCIN'];

function catalogoElemento(etiqueta, clases, texto) {
  const elemento = document.createElement(etiqueta);
  if (clases) elemento.className = clases;
  if (texto !== undefined) elemento.textContent = String(texto);
  return elemento;
}

function catalogoImagen(src, alt, clases = 'aspect-square w-full rounded-lg bg-white object-contain') {
  if (!src) return catalogoElemento('div', `${clases} grid place-items-center text-sm text-slate-500`, 'Imagen no disponible');
  const imagen = catalogoElemento('img', clases);
  imagen.src = src;
  imagen.alt = alt;
  imagen.loading = 'lazy';
  imagen.addEventListener('error', () => {
    imagen.replaceWith(catalogoElemento('div', `${clases} grid place-items-center text-sm text-slate-500`, 'Imagen no disponible'));
  }, { once: true });
  return imagen;
}

function filtrosCatalogoSeleccionados() {
  return Object.fromEntries(catalogoWebClavesAtributo.map(clave => [
    clave,
    [...document.querySelectorAll(`input[name="${clave}"]:checked`)].map(input => input.value),
  ]));
}

function filtrosCatalogoDesdeUrl(params) {
  return Object.fromEntries(catalogoWebClavesAtributo.map(clave => [clave, params.getAll(clave)]));
}

function actualizarContadorFiltrosCatalogo() {
  const seleccionados = filtrosCatalogoSeleccionados();
  const cantidad = Object.values(seleccionados).reduce((total, valores) => total + valores.length, 0);
  const boton = $('#catalogo-web-filtros-toggle');
  boton.textContent = cantidad ? `Filtros (${cantidad})` : 'Filtros';
  boton.setAttribute('aria-label', cantidad ? `Filtros, ${cantidad} activos` : 'Abrir filtros por atributos');

  const contenedor = $('#catalogo-web-filtros-activos');
  contenedor.replaceChildren();
  for (const [clave, valores] of Object.entries(seleccionados)) {
    const nombreGrupo = catalogoWebFacetas.find(grupo => grupo.clave === clave)?.nombre || `Atributo ${clave}`;
    for (const valor of valores) {
      const chip = catalogoElemento('span', 'chip chip-neutral inline-flex items-center gap-1.5', `${nombreGrupo}: ${valor}`);
      const quitar = catalogoElemento('button', 'ml-1 inline-grid h-5 w-5 place-items-center rounded-full text-ink-muted hover:bg-surface-muted hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary', '×');
      quitar.type = 'button';
      quitar.setAttribute('aria-label', `Quitar filtro ${nombreGrupo}: ${valor}`);
      quitar.addEventListener('click', () => {
        const checkbox = [...document.querySelectorAll(`input[name="${clave}"]`)]
          .find(input => input.value === valor);
        if (checkbox) {
          checkbox.checked = false;
          aplicarFiltrosCatalogo();
        }
      });
      chip.append(quitar);
      contenedor.append(chip);
    }
  }
}

function aplicarFiltrosCatalogo() {
  const busqueda = $('#catalogo-web-busqueda').value.trim();
  const filtros = filtrosCatalogoSeleccionados();
  const query = new URLSearchParams();
  for (const [clave, valores] of Object.entries(filtros)) {
    for (const valor of valores) query.append(clave, valor);
  }
  if (busqueda) query.set('busqueda', busqueda);
  window.history.pushState({}, '', `/catalogo/${query.size ? `?${query}` : ''}`);
  $('#catalogo-web-facetas-panel').hidden = true;
  $('#catalogo-web-filtros-toggle').setAttribute('aria-expanded', 'false');
  actualizarContadorFiltrosCatalogo();
  loadCatalogoWebListado(1, busqueda, filtros);
}

function renderCatalogoWebRoute() {
  const params = new URLSearchParams(window.location.search);
  const rutaDetalle = window.location.pathname.match(/^\/catalogo\/producto\/([0-9a-f-]+)\/?$/i);
  const publicId = params.get('producto') || (rutaDetalle ? rutaDetalle[1] : null);
  if (publicId) loadCatalogoWebDetalle(publicId);
  else {
    const filtros = filtrosCatalogoDesdeUrl(params);
    loadCatalogoWebListado(Number(params.get('pagina')) || 1, params.get('busqueda') || '', filtros);
    cargarFacetasCatalogo();
  }
}

async function cargarFacetasCatalogo() {
  if (catalogoWebFacetasCargando) return catalogoWebFacetasCargando;
  catalogoWebFacetasCargando = (async () => {
    try {
      const respuesta = await request('/api/v1/catalogo/atributos/');
      catalogoWebFacetas = (await respuesta.json()).atributos || [];
      const formulario = $('#catalogo-web-facetas');
      formulario.replaceChildren();
      for (const grupo of catalogoWebFacetas) {
        const campo = catalogoElemento('fieldset', 'max-h-40 min-w-0 overflow-y-auto rounded-lg border border-line p-2');
        const etiqueta = catalogoElemento('legend', 'px-1 text-sm font-semibold text-ink', grupo.nombre);
        const seleccionados = new Set(new URLSearchParams(window.location.search).getAll(grupo.clave));
        grupo.valores.forEach((valor, indice) => {
          const id = `filtro-${grupo.clave}-${indice}`;
          const fila = catalogoElemento('label', 'flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 text-sm text-ink hover:bg-surface-muted');
          const opcion = catalogoElemento('input', 'h-4 w-4 rounded border-line text-primary focus:ring-primary');
          opcion.type = 'checkbox';
          opcion.id = id;
          opcion.name = grupo.clave;
          opcion.value = valor.nombre;
          opcion.checked = seleccionados.has(valor.nombre);
          fila.htmlFor = id;
          fila.append(opcion, document.createTextNode(`${valor.nombre} (${valor.cantidad})`));
          campo.append(fila);
        });
        campo.prepend(etiqueta);
        formulario.append(campo);
      }
      actualizarContadorFiltrosCatalogo();
      $('#catalogo-web-facetas-estado').textContent = catalogoWebFacetas.length
        ? 'Marca una o varias opciones por atributo.'
        : 'Los filtros se poblarán a medida que se carguen los atributos de los productos.';
    } catch (error) {
      $('#catalogo-web-facetas-estado').textContent = 'No se pudieron cargar los filtros.';
      toast(error.message, 'error');
      catalogoWebFacetasCargando = null;
    }
  })();
  return catalogoWebFacetasCargando;
}

async function loadCatalogoWebListado(pagina, busqueda, filtros = {}) {
  const solicitud = ++catalogoWebRequest;
  const listado = $('#catalogo-web-listado');
  const detalle = $('#catalogo-web-detalle');
  listado.hidden = false;
  detalle.hidden = true;
  $('#catalogo-web-busqueda').value = busqueda;
  for (const clave of catalogoWebClavesAtributo) {
    const valores = new Set(Array.isArray(filtros[clave]) ? filtros[clave] : (filtros[clave] ? [filtros[clave]] : []));
    for (const opcion of document.querySelectorAll(`input[name="${clave}"]`)) opcion.checked = valores.has(opcion.value);
  }
  $('#catalogo-web-estado').textContent = 'Cargando productos…';
  const query = new URLSearchParams({ pagina: String(pagina), tamano: '24', busqueda });
  for (const clave of catalogoWebClavesAtributo) {
    const valores = Array.isArray(filtros[clave]) ? filtros[clave] : (filtros[clave] ? [filtros[clave]] : []);
    for (const valor of valores) query.append(clave, valor);
  }
  try {
    const respuesta = await request(`/api/v1/catalogo/productos/?${query}`);
    const datos = await respuesta.json();
    if (solicitud !== catalogoWebRequest) return;
    catalogoWebPagina = datos.pagina;
    const tarjetas = $('#catalogo-web-tarjetas');
    tarjetas.replaceChildren();
    for (const producto of datos.productos) {
      const tarjeta = catalogoElemento('article', 'card flex flex-col gap-3 p-3');
      const enlace = catalogoElemento('a', 'block text-ink no-underline');
      const detalleQuery = new URLSearchParams(window.location.search);
      detalleQuery.set('producto', producto.public_id);
      enlace.href = `/catalogo/?${detalleQuery}`;
      enlace.dataset.catalogoProducto = producto.public_id;
      enlace.append(catalogoImagen(producto.imagen, `Imagen de ${producto.sku}`));
      const sku = catalogoElemento('p', 'mt-3 text-sm font-bold', producto.sku);
      const descripcion = catalogoElemento('h3', 'mt-1 min-h-12 text-sm font-semibold', producto.descripcion || 'Sin descripción');
      enlace.append(sku, descripcion);
      const acciones = catalogoElemento('div', 'mt-auto flex items-center justify-center gap-3 pt-2');
      const ver = catalogoElemento('a', 'btn btn-secondary inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm');
      ver.href = enlace.href;
      ver.dataset.catalogoProducto = producto.public_id;
      ver.append(catalogoElemento('span', 'text-base', '◎'), document.createTextNode('Ver detalle'));
      acciones.append(ver);
      if (puedeDescargarCatalogo) {
        const descargas = catalogoElemento('details', 'relative');
        const abrirDescargas = catalogoElemento('summary', 'inline-flex cursor-pointer list-none items-center gap-2 whitespace-nowrap rounded-full bg-primary px-4 py-2 text-sm font-semibold text-primary-contrast hover:bg-primary-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary');
        abrirDescargas.append(catalogoElemento('span', 'text-base', '↓'), document.createTextNode('Descargar'));
        const opciones = catalogoElemento('div', 'absolute bottom-full right-0 z-10 mb-2 min-w-48 overflow-hidden rounded-xl border border-line bg-surface p-1 shadow-elevated');
        for (const [etiqueta, tamano] of [['Alta (original)', 'alta'], ['1500 × 1500', '1500'], ['800 × 800', '800']]) {
          const opcion = catalogoElemento('a', 'block rounded-lg px-3 py-2.5 text-sm font-semibold text-ink no-underline hover:bg-surface-muted', etiqueta);
          opcion.href = `/api/v1/catalogo/productos/${encodeURIComponent(producto.public_id)}/descargar/${tamano}/`;
          opciones.append(opcion);
        }
        descargas.append(abrirDescargas, opciones);
        acciones.append(descargas);
      }
      tarjeta.append(enlace, acciones);
      tarjetas.append(tarjeta);
    }
    $('#catalogo-web-total').textContent = `${datos.total} productos`;
    $('#catalogo-web-estado').textContent = datos.productos.length ? `${datos.productos.length} productos en esta página.` : 'No se encontraron productos.';
    $('#catalogo-web-pagina').textContent = `Página ${datos.pagina} de ${datos.paginas}`;
    $('#catalogo-web-anterior').disabled = !datos.hay_anterior;
    $('#catalogo-web-siguiente').disabled = !datos.hay_siguiente;
  } catch (error) {
    if (solicitud !== catalogoWebRequest) return;
    $('#catalogo-web-estado').textContent = 'No se pudo cargar el catálogo.';
    toast(error.message, 'error');
  }
}

async function loadCatalogoWebDetalle(publicId) {
  const solicitud = ++catalogoWebRequest;
  $('#catalogo-web-listado').hidden = true;
  const contenedor = $('#catalogo-web-detalle');
  contenedor.hidden = false;
  contenedor.replaceChildren(catalogoElemento('p', 'text-sm text-ink-muted', 'Cargando producto…'));
  try {
    const respuesta = await request(`/api/v1/catalogo/productos/${encodeURIComponent(publicId)}/`);
    const producto = await respuesta.json();
    if (solicitud !== catalogoWebRequest) return;
    contenedor.replaceChildren();
    const volver = catalogoElemento('button', 'btn btn-secondary', '← Volver al catálogo');
      volver.type = 'button';
      volver.addEventListener('click', () => {
      const query = new URLSearchParams(window.location.search);
      query.delete('producto');
      window.history.pushState({}, '', `/catalogo/${query.size ? `?${query}` : ''}`);
      renderCatalogoWebRoute();
    });
    const detalleWs = producto.detalle_ws || {};
    const venta = detalleWs.venta || {};
    const existencias = detalleWs.existencias || {};
    const metricas = detalleWs.metricas || {};
    const titulo = catalogoElemento('h2', 'mt-1 text-xl font-bold leading-snug tracking-tight text-ink',
      venta.descripcion_larga || producto.descripcion || 'Producto');
    const sku = catalogoElemento('p', 'text-sm font-semibold text-primary', producto.sku);
    const columnas = catalogoElemento('div', 'mt-5 grid items-start gap-5 xl:grid-cols-2');
    const galeria = catalogoElemento('div', 'space-y-3');
    const informacion = catalogoElemento('div', 'space-y-4');
    const ficha = catalogoElemento('dl', 'space-y-2');
    informacion.append(sku, titulo);
    const codigosBarra = (venta.codigos_barra || []).join(', ') || producto.codigo_barra || '—';
    const estado = existencias.estado === null || existencias.estado === undefined
      ? (producto.estado === null ? '—' : String(producto.estado)) : String(existencias.estado);
    const filas = [
      ['Estado I-NET', estado],
      ['Descripción corta', venta.descripcion_corta || producto.descripcion_corta || '—'],
      ['Unidad', [existencias.unidad, existencias.unidad_abreviada].filter(Boolean).join(' · ') || '—'],
      ['Clasificación', existencias.clasificacion || '—'],
      ['Largo', metricas.largo ? `${metricas.largo} cm` : '—'],
      ['Ancho', metricas.ancho ? `${metricas.ancho} cm` : '—'],
      ['Alto', metricas.alto ? `${metricas.alto} cm` : '—'],
      ['Peso', metricas.peso ? `${metricas.peso} kg` : '—'],
      ['EAN / código de barras', codigosBarra],
    ];
    for (const [etiqueta, valor] of filas) {
      const fila = catalogoElemento('div', 'flex items-center gap-3 rounded-lg border border-line bg-surface-muted/40 px-3 py-2');
      fila.append(catalogoElemento('span', 'grid h-8 w-8 shrink-0 place-items-center rounded-full bg-primary/10 text-sm text-primary', '✧'));
      fila.append(catalogoElemento('dt', 'min-w-0 flex-1 text-sm font-medium text-ink', etiqueta));
      fila.append(catalogoElemento('dd', 'm-0 text-right text-sm font-semibold text-ink', valor));
      ficha.append(fila);
    }
    if (detalleWs.atributos?.length) {
      const tarjetaAtributos = catalogoElemento('section', 'flex flex-wrap gap-2');
      for (const atributo of detalleWs.atributos) {
        tarjetaAtributos.append(catalogoElemento('span', 'chip chip-neutral text-xs font-semibold uppercase', `• ${atributo.nombre}`));
      }
      informacion.append(tarjetaAtributos);
    }
    informacion.append(ficha);
    if (puedeDescargarCatalogo) {
      const descargasProducto = catalogoElemento('section', 'flex flex-wrap items-center gap-2 border-t border-line pt-3');
      descargasProducto.append(catalogoElemento('span', 'mr-1 text-sm font-semibold text-ink', 'Descargar todas:'));
      for (const [texto, tamano] of [['Alta calidad', 'alta'], ['1500 × 1500', '1500'], ['800 × 800', '800']]) {
        const enlace = catalogoElemento('a', 'btn btn-primary btn-sm', `↓ ${texto}`);
        enlace.href = `/api/v1/catalogo/productos/${encodeURIComponent(producto.public_id)}/descargar/${tamano}/`;
        descargasProducto.append(enlace);
      }
      informacion.append(descargasProducto);
    }
    if (producto.detalle_ws_actualizado_en) {
      const fechaActualizacion = new Date(producto.detalle_ws_actualizado_en);
      informacion.append(catalogoElemento('p', 'text-xs text-ink-subtle',
        `Información de I-NET actualizada: ${fechaActualizacion.toLocaleString('es-CL')}`));
    } else if (!Object.keys(detalleWs).length) {
      informacion.append(catalogoElemento('p', 'text-sm text-ink-muted',
        'El detalle ampliado de I-NET no está disponible por ahora; se muestran los datos locales.'));
    }
    if (producto.imagenes.length) {
      let indiceActivo = Math.max(0, producto.imagenes.findIndex(imagen => imagen.portada));
      const imagenPrincipal = catalogoImagen(
        producto.imagenes[indiceActivo].preview,
        `${producto.sku}, imagen ${indiceActivo + 1}`,
        'h-72 w-full rounded-lg bg-white object-contain sm:h-80 xl:h-[28rem]',
      );
      const marco = catalogoElemento('div', 'card relative m-0 overflow-hidden p-3');
      marco.append(imagenPrincipal);
      const anterior = catalogoElemento('button', 'btn btn-secondary absolute left-5 top-1/2 -translate-y-1/2 rounded-full', '←');
      anterior.type = 'button';
      anterior.setAttribute('aria-label', 'Imagen anterior');
      const siguiente = catalogoElemento('button', 'btn btn-secondary absolute right-5 top-1/2 -translate-y-1/2 rounded-full', '→');
      siguiente.type = 'button';
      siguiente.setAttribute('aria-label', 'Imagen siguiente');
      marco.append(anterior, siguiente);
      const miniaturas = catalogoElemento('div', 'flex gap-2 overflow-x-auto pb-1');
      let enlacesDescarga = [];
      if (puedeDescargarCatalogo) {
        const descargas = catalogoElemento('details', 'relative inline-block');
        const menuDescargas = catalogoElemento('summary', 'inline-flex cursor-pointer list-none items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white');
        menuDescargas.append(catalogoElemento('span', '', '↓'), document.createTextNode('Imagen activa'));
        const opcionesImagenActiva = catalogoElemento('div', 'absolute bottom-full left-0 z-10 mb-2 min-w-48 overflow-hidden rounded-xl border border-line bg-surface p-1 shadow-elevated');
        enlacesDescarga = [
          ['Alta calidad', 'original'],
          ['1500 × 1500', 'resolucion_1500'],
          ['800 × 800', 'resolucion_800'],
        ].map(([texto, campo]) => {
          const enlace = catalogoElemento('a', 'block rounded-lg px-3 py-2.5 text-sm font-semibold text-ink no-underline hover:bg-surface-muted', texto);
          enlace.href = producto.imagenes[indiceActivo][campo];
          opcionesImagenActiva.append(enlace);
          return { enlace, campo };
        });
        descargas.append(menuDescargas, opcionesImagenActiva);
        galeria.append(descargas);
      }
      const leyenda = catalogoElemento('p', 'text-xs text-ink-muted');
      const botonesMiniatura = producto.imagenes.map((imagen, indice) => {
        const boton = catalogoElemento('button', 'shrink-0 rounded-lg border-2 border-transparent p-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary');
        boton.type = 'button';
        boton.setAttribute('aria-label', `Mostrar imagen ${indice + 1} de ${producto.imagenes.length}`);
        boton.append(catalogoImagen(imagen.miniatura, `${producto.sku}, miniatura ${indice + 1}`, 'h-20 w-20 rounded-md bg-white object-contain'));
        boton.addEventListener('click', () => actualizarImagenActiva(indice));
        miniaturas.append(boton);
        return boton;
      });
      function actualizarImagenActiva(indice) {
        indiceActivo = (indice + producto.imagenes.length) % producto.imagenes.length;
        const imagen = producto.imagenes[indiceActivo];
        imagenPrincipal.src = imagen.preview;
        imagenPrincipal.alt = `${producto.sku}, imagen ${indiceActivo + 1}`;
        leyenda.textContent = `${imagen.nombre}${imagen.portada ? ' · Portada' : ''} · ${indiceActivo + 1} de ${producto.imagenes.length}`;
        for (const { enlace, campo } of enlacesDescarga) enlace.href = imagen[campo];
        botonesMiniatura.forEach((boton, posicion) => {
          boton.classList.toggle('border-primary', posicion === indiceActivo);
          boton.setAttribute('aria-pressed', String(posicion === indiceActivo));
        });
      }
      anterior.addEventListener('click', () => actualizarImagenActiva(indiceActivo - 1));
      siguiente.addEventListener('click', () => actualizarImagenActiva(indiceActivo + 1));
      actualizarImagenActiva(indiceActivo);
      galeria.prepend(marco, leyenda, miniaturas);
    } else {
      galeria.append(catalogoElemento('p', 'text-sm text-ink-muted', 'No hay imágenes importadas para este producto.'));
    }
    columnas.append(galeria, informacion);
    contenedor.append(volver, columnas);
  } catch (error) {
    if (solicitud !== catalogoWebRequest) return;
    contenedor.replaceChildren(catalogoElemento('p', 'text-sm text-danger', 'No se pudo cargar el detalle del producto.'));
    toast(error.message, 'error');
  }
}

$('#catalogo-web-filtros').addEventListener('submit', event => {
  event.preventDefault();
  aplicarFiltrosCatalogo();
});
$('#catalogo-web-facetas').addEventListener('change', () => {
  actualizarContadorFiltrosCatalogo();
});
$('#catalogo-web-aplicar-filtros').addEventListener('click', aplicarFiltrosCatalogo);
$('#catalogo-web-limpiar-atributos').addEventListener('click', () => {
  for (const opcion of document.querySelectorAll('#catalogo-web-facetas input[type="checkbox"]')) opcion.checked = false;
  aplicarFiltrosCatalogo();
});
$('#catalogo-web-filtros-toggle').addEventListener('click', event => {
  const panel = $('#catalogo-web-facetas-panel');
  panel.hidden = !panel.hidden;
  event.currentTarget.setAttribute('aria-expanded', String(!panel.hidden));
});
$('#catalogo-web-anterior').addEventListener('click', () => {
  const query = new URLSearchParams(window.location.search);
  const page = catalogoWebPagina - 1;
  query.set('pagina', String(page));
  window.history.pushState({}, '', `/catalogo/?${query}`);
  loadCatalogoWebListado(page, $('#catalogo-web-busqueda').value, filtrosCatalogoDesdeUrl(query));
});
$('#catalogo-web-siguiente').addEventListener('click', () => {
  const query = new URLSearchParams(window.location.search);
  const page = catalogoWebPagina + 1;
  query.set('pagina', String(page));
  window.history.pushState({}, '', `/catalogo/?${query}`);
  loadCatalogoWebListado(page, $('#catalogo-web-busqueda').value, filtrosCatalogoDesdeUrl(query));
});
$('#catalogo-web-tarjetas').addEventListener('click', event => {
  const enlace = event.target.closest('[data-catalogo-producto]');
  if (!enlace) return;
  event.preventDefault();
  const publicId = enlace.dataset.catalogoProducto;
  window.history.pushState({}, '', `/catalogo/?producto=${encodeURIComponent(publicId)}`);
  loadCatalogoWebDetalle(publicId);
});
if (window.addEventListener) {
  window.addEventListener('popstate', () => {
    if (window.location.pathname.startsWith('/catalogo/')) renderCatalogoWebRoute();
  });
}

const stockNumberFormatter = new Intl.NumberFormat('es-CL', { maximumFractionDigits: 4 });

function formatearCantidadStock(value) {
  const numero = Number(value);
  return Number.isFinite(numero) ? stockNumberFormatter.format(numero) : '—';
}

function celdaCantidadStock(value) {
  const span = document.createElement('span');
  span.textContent = formatearCantidadStock(value);
  return span;
}

let consolidadoTable;
let consolidadoRequest = 0;

function cerrarPanelBodegasConsolidado(devolverFoco = false) {
  const panel = $('#consolidado-bodegas-panel');
  const toggle = $('#consolidado-bodegas-toggle');
  if (!panel || !toggle || panel.hidden) return;
  panel.hidden = true;
  toggle.setAttribute('aria-expanded', 'false');
  $('#consolidado-bodegas-chevron')?.classList.remove('rotate-180');
  if (devolverFoco) toggle.focus();
}

function actualizarResumenBodegasConsolidado() {
  const contenedor = $('#consolidado-bodegas');
  const resumen = $('#consolidado-bodegas-resumen');
  if (!contenedor || !resumen) return;
  const etiquetas = [...contenedor.querySelectorAll('input[name="bodega"]:checked')]
    .map(input => input.closest('label')?.querySelector('span')?.textContent || input.value);
  if (!etiquetas.length) resumen.textContent = 'Todas las bodegas';
  else if (etiquetas.length === 1) resumen.textContent = etiquetas[0];
  else resumen.textContent = `${etiquetas.length} bodegas seleccionadas`;
  resumen.title = etiquetas.length ? etiquetas.join(', ') : '';
}

function actualizarOpcionesBodegaConsolidado(bodegas) {
  const contenedor = $('#consolidado-bodegas');
  if (!contenedor || !Array.isArray(bodegas)) return;
  const seleccionadas = new Set(
    [...contenedor.querySelectorAll('input[name="bodega"]:checked')].map(input => input.value),
  );
  if (!bodegas.length) {
    const vacio = document.createElement('p');
    vacio.className = 'text-sm text-ink-subtle';
    vacio.textContent = 'No hay bodegas disponibles.';
    contenedor.replaceChildren(vacio);
    actualizarResumenBodegasConsolidado();
    return;
  }
  const fragmento = document.createDocumentFragment();
  for (const bodega of bodegas) {
    const codigo = String(bodega.codigo || '');
    const etiqueta = document.createElement('label');
    etiqueta.className = 'flex cursor-pointer items-center gap-2 rounded px-1 py-0.5 text-sm text-ink hover:bg-surface-muted';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.name = 'bodega';
    input.value = codigo;
    input.className = 'size-4 shrink-0 accent-primary';
    input.checked = seleccionadas.has(codigo);
    const texto = document.createElement('span');
    texto.textContent = bodega.nombre ? `${codigo} · ${bodega.nombre}` : codigo;
    etiqueta.append(input, texto);
    fragmento.append(etiqueta);
  }
  contenedor.replaceChildren(fragmento);
  actualizarResumenBodegasConsolidado();
}

async function loadConsolidadoStock() {
  const id = ++consolidadoRequest;
  const boton = $('#consolidado-actualizar');
  const botonFiltrar = $('#consolidado-filtros button[type="submit"]');
  if (boton) boton.disabled = true;
  if (botonFiltrar) botonFiltrar.disabled = true;
  $('#consolidado-status').textContent = 'Cargando consolidado…';
  try {
    const query = new URLSearchParams(new FormData($('#consolidado-filtros')));
    const sufijo = query.toString() ? `?${query}` : '';
    const data = await (await request(`/api/v1/informat/stock/consolidado/${sufijo}`)).json();
    if (id !== consolidadoRequest) return;
    const productos = Array.isArray(data.productos) ? data.productos : [];
    actualizarOpcionesBodegaConsolidado(data.bodegas);
    const periodo = data.periodo
      ? `Período ${data.periodo.anio}-${String(data.periodo.mes).padStart(2, '0')}`
      : 'Sin período de stock';
    $('#consolidado-status').textContent = productos.length
      ? `${periodo} · ${productos.length} registro(s) de producto y bodega.`
      : `${periodo} · No hay productos para los filtros indicados.`;
    if (consolidadoTable) {
      consolidadoTable.destroy();
      consolidadoTable = null;
    }
    consolidadoTable = new Tabulator('#consolidado-table', {
      data: productos,
      layout: 'fitData',
      responsiveLayout: false,
      pagination: true,
      paginationSize: 20,
      placeholder: 'No hay productos para mostrar.',
      columns: [
        { title: 'Producto', field: 'producto', formatter: 'plaintext', width: 125 },
        { title: 'Descripción', field: 'descripcion', formatter: 'plaintext', minWidth: 240 },
        { title: 'Código bodega', field: 'bodega', formatter: 'plaintext', width: 130 },
        { title: 'Bodega', field: 'bodega_nombre', formatter: 'plaintext', minWidth: 160 },
        {
          title: 'Stock sistema', field: 'stock_sistema', hozAlign: 'right',
          formatter: cell => celdaCantidadStock(cell.getValue()),
          bottomCalc: 'sum', bottomCalcFormatter: cell => celdaCantidadStock(cell.getValue()),
        },
        {
          title: 'Stock virtual / pendiente', field: 'stock_virtual', hozAlign: 'right',
          formatter: cell => celdaCantidadStock(cell.getValue()),
          bottomCalc: 'sum', bottomCalcFormatter: cell => celdaCantidadStock(cell.getValue()),
        },
        {
          title: 'Stock real disponible', field: 'stock_disponible', hozAlign: 'right',
          formatter: cell => celdaCantidadStock(cell.getValue()),
          bottomCalc: 'sum', bottomCalcFormatter: cell => celdaCantidadStock(cell.getValue()),
        },
      ],
    });
  } catch (error) {
    if (id !== consolidadoRequest) return;
    $('#consolidado-status').textContent = 'No se pudo cargar el consolidado de stock.';
    toast(error.message, 'error');
  } finally {
    if (id === consolidadoRequest) {
      if (boton) boton.disabled = false;
      if (botonFiltrar) botonFiltrar.disabled = false;
    }
  }
}

$('#consolidado-bodegas-toggle').addEventListener('click', () => {
  const panel = $('#consolidado-bodegas-panel');
  const toggle = $('#consolidado-bodegas-toggle');
  const abrir = panel.hidden;
  panel.hidden = !abrir;
  toggle.setAttribute('aria-expanded', String(abrir));
  $('#consolidado-bodegas-chevron')?.classList.toggle('rotate-180', abrir);
  if (abrir) $('#consolidado-bodegas input[name="bodega"]')?.focus();
});
$('#consolidado-bodegas').addEventListener('change', actualizarResumenBodegasConsolidado);
$('#consolidado-bodegas-cerrar').addEventListener('click', () => cerrarPanelBodegasConsolidado(true));
$('#consolidado-bodegas-limpiar').addEventListener('click', () => {
  for (const input of document.querySelectorAll('#consolidado-bodegas input[name="bodega"]')) input.checked = false;
  actualizarResumenBodegasConsolidado();
});
document.addEventListener('click', event => {
  const panel = $('#consolidado-bodegas-panel');
  if (!panel || panel.hidden) return;
  const dentro = event.target instanceof Element
    && (event.target.closest('#consolidado-bodegas-panel') || event.target.closest('#consolidado-bodegas-toggle'));
  if (!dentro) cerrarPanelBodegasConsolidado();
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') cerrarPanelBodegasConsolidado(true);
});
$('#consolidado-filtros').addEventListener('submit', event => {
  event.preventDefault();
  cerrarPanelBodegasConsolidado();
  loadConsolidadoStock();
});
$('#consolidado-limpiar').addEventListener('click', () => {
  $('#consolidado-filtros').reset();
  actualizarResumenBodegasConsolidado();
  cerrarPanelBodegasConsolidado();
  loadConsolidadoStock();
});

$('#consolidado-actualizar').addEventListener('click', () => loadConsolidadoStock());
$('#tab-stock-consolidado').addEventListener('click', () => loadConsolidadoStock());

$('#hero-orders').addEventListener('click', () => { window.location.assign('/pedidos/'); });
$('#menu-toggle').addEventListener('click', () => {
  const sidebar = $('#sidebar');
  setSidebar(sidebar.dataset.state !== 'open');
});
$('#sidebar-backdrop').addEventListener('click', () => setSidebar(false));
$('#sidebar-collapse').addEventListener('click', () => {
  const sidebar = $('#sidebar');
  setSidebarCollapsed(sidebar.dataset.collapsed !== 'true');
});
$('#theme-toggle').addEventListener('click', () => {
  const theme = currentTheme() === 'dark' ? 'light' : 'dark';
  writeStorage(THEME_KEY, theme);
  applyTheme(theme);
});
$('#toast-close').addEventListener('click', () => { $('#toast').hidden = true; });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    const sidebar = $('#sidebar');
    if (sidebar.dataset.state === 'open') setSidebar(false);
  }
});
if (window.addEventListener) window.addEventListener('resize', syncBodyScroll);
form.addEventListener('submit', event => { event.preventDefault(); loadOrders(); });
$('#filtro-inet-estado').addEventListener('change', () => loadOrders());
$('#filtro-busqueda').addEventListener('input', () => {
  ordersRequest++;
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => loadOrders(), 350);
});
$('#previous').addEventListener('click', () => loadOrders(page - 1, true));
$('#next').addEventListener('click', () => loadOrders(page + 1, true));
$('#sync').addEventListener('click', async () => { try { toast((await post('/api/v1/pedidos/sincronizar/')).mensaje, 'success'); } catch (error) { toast(error.message, 'error'); } });
$('#orders-task-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const data = {
      importacion_pausada: form.elements.importacion_pausada.checked ? 'on' : '',
      emision_pausada: form.elements.emision_pausada.checked ? 'on' : '',
      importar_desde: form.elements.importar_desde.value,
    };
    toast((await post('/api/v1/pedidos/control-tareas/actualizar/', data)).mensaje, 'success');
    await loadOrdersTaskControl();
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    button.disabled = false;
  }
});
$('#export').addEventListener('click', async () => {
  try {
    const response = await request(`/api/v1/pedidos/exportar/?${applied}`);
    const blob = await response.blob();
    const resultado = await guardarArchivo('pedidos.xlsx', blob);
    if (resultado.cancelado) toast('Se canceló el guardado del archivo.', 'info');
    else toast(resultado.ruta ? `Archivo guardado en ${resultado.ruta}` : 'Archivo generado correctamente.', 'success');
  } catch (error) { toast(error.message, 'error'); }
});

setSidebar(false);
setSidebarCollapsed(readStorage(SIDEBAR_KEY) === 'collapsed');
applyTheme(currentTheme());
aplicarRangoInicial($('#filtro-desde'), $('#filtro-hasta'));
if (window.Litepicker) {
  const controlFecha = $('#orders-importar-desde');
  controlFecha.type = 'text';
  controlFecha.placeholder = 'AAAA-MM-DD';
  new window.Litepicker({
    element: controlFecha,
    singleMode: true,
    format: 'YYYY-MM-DD',
    lang: 'es-ES',
  });
  const desde = $('#filtro-desde');
  const hasta = $('#filtro-hasta');
  let inicializandoRango = true;
  const picker = new window.Litepicker({
    element: $('#filtro-rango'),
    singleMode: false,
    format: 'DD-MM-YYYY',
    delimiter: ' - ',
    lang: 'es-ES',
    setup(instance) {
      instance.on('selected', (inicio, fin) => {
        desde.value = inicio.format('YYYY-MM-DD');
        hasta.value = fin.format('YYYY-MM-DD');
        if (inicializandoRango) return;
        window.clearTimeout(searchTimer);
        loadOrders();
      });
    },
  });
  if (desde.value && hasta.value) {
    picker.setDateRange(new Date(`${desde.value}T12:00:00`), new Date(`${hasta.value}T12:00:00`));
  }
  inicializandoRango = false;
  $('#limpiar-rango').addEventListener('click', () => {
    picker.clearSelection();
    desde.value = '';
    hasta.value = '';
    window.clearTimeout(searchTimer);
    loadOrders();
  });
  $('#fechas-alternativas').hidden = true;
  $('#rango-fechas').hidden = false;
} else {
  for (const input of [$('#filtro-desde'), $('#filtro-hasta')]) {
    input.addEventListener('change', () => loadOrders());
  }
}
const documentosPanel = crearPanelDocumentos({ request, post, toast, openModal });
const ventasPanel = crearPanelVentas({ request, toast, guardarArchivo });
const detalleVenta = crearDetalleVenta({ request, toast, guardarArchivo });
crearConfiguracionCanales({ request, post, toast });
const configShopify = crearConfiguracionShopify({ request, post, toast });
request('/api/v1/sesion/').then(response => response.json()).then(displaySession).catch(error => toast(error.message, 'error'));
