import { TabulatorFull as Tabulator } from 'tabulator-tables';

const $ = (selector) => document.querySelector(selector);
const texto = (valor) => String(valor ?? '—');
const moneda = (set) => {
  const valor = set?.shopMoney;
  if (!valor) return '—';
  const monto = Number(valor.amount);
  if (!Number.isFinite(monto)) return '—';
  return new Intl.NumberFormat('es-CL', { style: 'currency', currency: valor.currencyCode || 'CLP' }).format(monto);
};
const fecha = (valor) => valor ? new Date(valor).toLocaleString('es-CL') : '—';
const estado = (valor) => texto(valor).replaceAll('_', ' ');

function nodo(etiqueta, clase, contenido = '') {
  const elemento = document.createElement(etiqueta);
  elemento.className = clase;
  elemento.textContent = contenido;
  return elemento;
}

function tarjeta(titulo, contenido) {
  const seccion = nodo('section', 'card min-w-0 p-5');
  seccion.append(nodo('h3', 'text-lg font-semibold text-ink', titulo), contenido);
  return seccion;
}

export function crearPanelShopify() {
  let csrf = '';
  let toast = () => {};
  let tienda = '';
  let pedido = '';
  let detalle = null;
  let pagina = {};
  let tabla = null;
  let accion = null;
  const apiBase = (document.querySelector('meta[name="api-base"]')?.content || '').replace(/\/$/, '');
  const base = `${apiBase}/api/v1/shopify/tiendas/`;
  const ruta = () => `${base}${tienda}/pedidos/`;
  const pedidoRuta = () => `${ruta()}${pedido}/`;

  async function solicitar(url, opciones = {}) {
    const respuesta = await fetch(url, { credentials: apiBase ? 'include' : 'same-origin', cache: 'no-store',
      ...opciones, headers: { 'X-CSRFToken': csrf, ...(opciones.headers || {}) } });
    const tipo = respuesta.headers.get('content-type') || '';
    if (!tipo.toLowerCase().includes('application/json')) {
      const rutaSolicitada = url.split('?')[0];
      const motivo = respuesta.redirected
        ? 'La sesión pudo vencer o la solicitud se redirigió. Inicia sesión de nuevo.'
        : 'Comprueba que el frontend y el proxy dirijan /api/ a Django.';
      throw new Error(`La API Shopify devolvió HTML en ${rutaSolicitada} (HTTP ${respuesta.status}). ${motivo}`);
    }
    const datos = await respuesta.json();
    if (!respuesta.ok) throw new Error(datos.error || 'No se pudo consultar Shopify.');
    return datos;
  }

  async function tiendas() {
    const resultado = await solicitar(base);
    const selector = $('#shopify-tienda');
    selector.replaceChildren();
    for (const t of resultado.tiendas) {
      const opcion = nodo('option', '', t.nombre);
      opcion.value = t.uuid;
      selector.append(opcion);
    }
    const preferida = new URLSearchParams(window.location.search).get('tienda');
    if (preferida && resultado.tiendas.some((item) => item.uuid === preferida)) selector.value = preferida;
    tienda = selector.value;
    if (!tienda) $('#shopify-estado-carga').textContent = 'No tienes tiendas asignadas. Solicita acceso al administrador.';
    else await listado();
  }

  async function listado(cursor = '', direccion = 'after') {
    if (!tienda) return;
    $('#shopify-listado').hidden = false;
    $('#shopify-detalle').hidden = true;
    $('#shopify-estado-carga').textContent = 'Cargando pedidos…';
    const parametros = new URLSearchParams(new FormData($('#shopify-filtros')));
    if (cursor) parametros.set(direccion, cursor);
    try {
      const datos = await solicitar(`${ruta()}?${parametros}`);
      pagina = datos.paginacion;
      $('#shopify-anterior').disabled = !pagina.hasPreviousPage;
      $('#shopify-siguiente').disabled = !pagina.hasNextPage;
      $('#shopify-estado-carga').textContent = datos.aviso || `${datos.pedidos.length} pedidos en esta página.`;
      const filas = datos.pedidos.map((item) => ({
        ...item,
        cliente: item.billingAddress?.name || item.shippingAddress?.name || '—',
        total: moneda(item.currentTotalPriceSet),
        fecha: fecha(item.createdAt),
        pago: estado(item.displayFinancialStatus),
        preparacion: estado(item.displayFulfillmentStatus),
        entrega: (item.shippingLines?.nodes || []).map((linea) => linea.title).filter(Boolean).join(', '),
        etiquetas: (item.tags || []).join(', '),
      }));
      if (!tabla) {
        tabla = new Tabulator('#shopify-tabla', {
          layout: 'fitColumns', responsiveLayout: 'collapse', data: filas, pagination: false,
          columns: [
            { title: 'Pedido', field: 'name', minWidth: 110, formatter: (celda) => {
              const enlace = nodo('button', 'font-semibold text-primary underline', texto(celda.getValue()));
              enlace.type = 'button';
              enlace.addEventListener('click', () => abrirPedido(celda.getRow().getData().uuid));
              return enlace;
            } },
            { title: 'Fecha', field: 'fecha', minWidth: 150 }, { title: 'Cliente', field: 'cliente', minWidth: 150 },
            { title: 'Total', field: 'total', minWidth: 110 }, { title: 'Pago', field: 'pago', minWidth: 110 },
            { title: 'Preparación', field: 'preparacion', minWidth: 140 },
            { title: 'Entrega', field: 'entrega', minWidth: 140 }, { title: 'Etiquetas', field: 'etiquetas', minWidth: 140 },
          ],
        });
      } else tabla.replaceData(filas);
    } catch (error) {
      $('#shopify-estado-carga').textContent = error.message;
      toast(error.message, 'error');
    }
  }

  function detalleVista() {
    const panel = $('#shopify-detalle-contenido');
    panel.replaceChildren();
    const orden = detalle.pedido;
    const columna = nodo('div', 'space-y-4');
    const cabecera = nodo('div', 'space-y-1');
    cabecera.append(nodo('h2', 'text-2xl font-bold text-ink', texto(orden.name)),
      nodo('p', 'text-sm text-ink-muted', `${fecha(orden.createdAt)} · ${estado(orden.displayFinancialStatus)} · ${estado(orden.displayFulfillmentStatus)}`));
    columna.append(cabecera);
    if (detalle.aviso_entregas) columna.append(nodo('p', 'text-sm text-warning-ink', detalle.aviso_entregas));
    const entregas = nodo('div', 'mt-3 space-y-3');
    for (const fila of detalle.entregas) {
      const bloque = nodo('div', 'rounded-lg border border-line p-3 text-sm');
      bloque.append(nodo('p', 'font-semibold', `${fila.tipo} · ${fila.estado}`),
        nodo('p', 'text-ink-muted', texto(fila.ubicacion)));
      if (fila.registro) bloque.append(nodo('p', 'mt-2', `Recibido por: ${texto(fila.registro.recibido_por)} · ${texto(fila.registro.observacion)}`));
      if (fila.accion && detalle.puede_operar) {
        const boton = nodo('button', 'btn btn-secondary btn-sm mt-2', {
          retiro_listo: 'Listo para retirar', retiro_completado: 'Registrar retiro',
          entregado: 'Marcar entregado', solo_registro: 'Agregar datos de entrega',
        }[fila.accion]);
        boton.type = 'button';
        boton.addEventListener('click', () => mostrarAccion(fila));
        bloque.append(boton);
      }
      entregas.append(bloque);
    }
    columna.append(tarjeta('Retiro y entrega', entregas));
    const productos = nodo('div', 'mt-3 space-y-2');
    for (const producto of detalle.productos) {
      productos.append(nodo('p', 'border-b border-line pb-2 text-sm',
        `${texto(producto.title)} · SKU ${texto(producto.sku)} · ${producto.quantity} × ${moneda(producto.originalUnitPriceSet)} · ${moneda(producto.discountedTotalSet)}`));
    }
    columna.append(tarjeta('Productos', productos));
    const pago = nodo('div', 'mt-3 space-y-2 text-sm');
    for (const [titulo, campo] of [['Subtotal', 'currentSubtotalPriceSet'], ['Envío', 'currentShippingPriceSet'],
      ['Impuestos', 'currentTotalTaxSet'], ['Total', 'currentTotalPriceSet'], ['Recibido', 'totalReceivedSet']]) {
      pago.append(nodo('p', 'flex justify-between gap-2', `${titulo}: ${moneda(orden[campo])}`));
    }
    columna.append(tarjeta('Pago', pago));
    const lateral = nodo('div', 'space-y-4');
    lateral.append(tarjeta('Notas', nodo('p', 'mt-3 whitespace-pre-wrap break-words text-sm', texto(orden.note))));
    const domicilio = nodo('div', 'mt-3 space-y-1 text-sm');
    const dir = orden.shippingAddress;
    if (detalle.aviso) domicilio.append(nodo('p', 'text-warning-ink', detalle.aviso));
    if (dir) {
      for (const valor of [dir.name, dir.address1, dir.address2, dir.city, dir.province, dir.zip, dir.countryCodeV2]) {
        if (valor) domicilio.append(nodo('p', '', valor));
      }
      if (detalle.puede_operar && !orden.cancelledAt) {
        const editar = nodo('button', 'btn btn-secondary btn-sm mt-3', 'Editar dirección');
        editar.type = 'button';
        editar.addEventListener('click', () => mostrarAccion({ accion: 'direccion' }));
        domicilio.append(editar);
      }
      if (!dir.address1 || !/[0-9]/.test(dir.address1)) domicilio.append(nodo('p', 'text-warning-ink', 'Verifica calle y numeración antes de despachar.'));
    } else domicilio.append(nodo('p', '', 'Sin dirección de envío disponible.'));
    lateral.append(tarjeta('Dirección de envío', domicilio));
    lateral.append(tarjeta('Etiquetas', nodo('p', 'mt-3 text-sm', (orden.tags || []).join(', ') || 'Sin etiquetas')));
    panel.append(columna, lateral);
  }

  async function abrirPedido(uuid) {
    pedido = uuid;
    $('#shopify-estado-carga').textContent = 'Cargando detalle…';
    try {
      detalle = await solicitar(pedidoRuta());
      $('#shopify-listado').hidden = true;
      $('#shopify-detalle').hidden = false;
      $('#shopify-estado-carga').textContent = '';
      detalleVista();
    } catch (error) {
      toast(error.message, 'error');
      $('#shopify-estado-carga').textContent = error.message;
    }
  }

  function mostrarAccion(fila) {
    accion = fila;
    const direccion = fila.accion === 'direccion';
    $('#shopify-direccion-campos').hidden = !direccion;
    $('#shopify-entrega-campos').hidden = direccion || fila.accion === 'retiro_listo';
    $('#shopify-calle').required = direccion;
    $('#shopify-comuna').required = direccion;
    $('#shopify-recibido').required = !direccion && fila.accion !== 'retiro_listo';
    $('#shopify-dialogo-titulo').textContent = direccion ? 'Editar dirección' : `Confirmar ${fila.accion.replaceAll('_', ' ')}`;
    $('#shopify-dialogo-aviso').textContent = direccion
      ? 'El cambio se aplicará directamente en Shopify. Confirma los datos con el cliente.'
      : 'La acción puede notificar al cliente o cambiar el estado del pedido. Verifica la entrega antes de confirmar.';
    $('#shopify-accion-form').reset();
    if (direccion) {
      const dir = detalle.pedido.shippingAddress;
      $('#shopify-calle').value = dir.address1 || '';
      $('#shopify-complemento').value = dir.address2 || '';
      $('#shopify-comuna').value = dir.city || '';
    }
    $('#shopify-dialogo').showModal();
  }

  async function enviar(evento) {
    evento.preventDefault();
    if (!accion) return;
    const enviarBoton = evento.currentTarget.querySelector('button[type="submit"]');
    if (enviarBoton.disabled) return;
    enviarBoton.disabled = true;
    const direccion = accion.accion === 'direccion';
    const datos = new URLSearchParams(new FormData(evento.currentTarget));
    if (direccion) datos.set('version', detalle.pedido.updatedAt);
    else {
      datos.set('accion', accion.accion);
      datos.set('destino', accion.destino);
      datos.set('confirmar', 'on');
    }
    try {
      const resultado = await solicitar(`${pedidoRuta()}${direccion ? 'direccion/' : 'entrega/'}`, {
        method: 'POST', body: datos,
      });
      $('#shopify-dialogo').close();
      toast(resultado.mensaje, 'success');
      await abrirPedido(pedido);
    } catch (error) { toast(error.message, 'error'); }
    finally { enviarBoton.disabled = false; }
  }

  let iniciado = false;
  return {
    abrir(token, avisar) {
      csrf = token;
      toast = avisar;
      if (!iniciado) {
        iniciado = true;
        $('#shopify-filtros').addEventListener('submit', (e) => { e.preventDefault(); listado(); });
        $('#shopify-tienda').addEventListener('change', (e) => { tienda = e.target.value; listado(); });
        $('#shopify-anterior').addEventListener('click', () => listado(pagina.startCursor, 'before'));
        $('#shopify-siguiente').addEventListener('click', () => listado(pagina.endCursor));
        $('#shopify-volver').addEventListener('click', () => listado());
        $('#shopify-cancelar').addEventListener('click', () => $('#shopify-dialogo').close());
        $('#shopify-accion-form').addEventListener('submit', enviar);
      }
      tiendas().catch((error) => { $('#shopify-estado-carga').textContent = error.message; toast(error.message, 'error'); });
    },
  };
}
