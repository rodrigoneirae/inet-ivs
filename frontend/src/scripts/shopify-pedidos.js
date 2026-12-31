import { TabulatorFull as Tabulator } from 'tabulator-tables';
import { aplicarRangoInicial } from './rango-pedidos.js';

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
const PAGOS = {
  PAID: ['Pagado', 'success'], PENDING: ['Pendiente', 'warning'],
  AUTHORIZED: ['Autorizado', 'primary'], PARTIALLY_PAID: ['Pago parcial', 'warning'],
  REFUNDED: ['Reembolsado', 'neutral'], PARTIALLY_REFUNDED: ['Reembolso parcial', 'neutral'],
  VOIDED: ['Anulado', 'neutral'], EXPIRED: ['Vencido', 'danger'],
};
const PREPARACION = {
  FULFILLED: ['Preparado', 'success'], UNFULFILLED: ['No preparado', 'warning'],
  PARTIALLY_FULFILLED: ['En parte', 'warning'], IN_PROGRESS: ['En preparación', 'primary'],
  ON_HOLD: ['En espera', 'warning'], SCHEDULED: ['Programado', 'primary'],
  OPEN: ['Abierto', 'warning'], PENDING_FULFILLMENT: ['Pendiente', 'warning'],
  REQUEST_DECLINED: ['Solicitud rechazada', 'danger'], RESTOCKED: ['Repuesto', 'neutral'],
};
const ACCIONES = {
  retiro_listo: ['Listo para retirar', 'Shopify enviará un aviso al cliente.'],
  retiro_completado: ['Registrar retiro', 'Confirma que el cliente recibió los productos. No se enviará el correo de retiro.'],
  entregado: ['Marcar entregado', 'Confirma que este despacho ya fue entregado.'],
  solo_registro: ['Agregar datos de entrega', 'Se guardarán los datos sin volver a cambiar el estado de la entrega.'],
};

function nodo(etiqueta, clase, contenido = '') {
  const elemento = document.createElement(etiqueta);
  elemento.className = clase;
  elemento.textContent = contenido;
  return elemento;
}

function tarjeta(titulo, contenido) {
  const seccion = nodo('section', 'card min-w-0 overflow-hidden');
  const cabecera = nodo('header', 'border-b border-line px-4 py-3 sm:px-5');
  cabecera.append(nodo('h3', 'text-base font-semibold text-ink', titulo));
  const cuerpo = nodo('div', 'min-w-0 p-4 sm:p-5');
  cuerpo.append(contenido);
  seccion.append(cabecera, cuerpo);
  return seccion;
}

function insignia(codigo, opciones) {
  const [nombre, variante] = opciones[codigo] || [estado(codigo), 'neutral'];
  return nodo('span', `chip chip-${variante}`, nombre);
}

function filaPago(etiqueta, valor, clase = '') {
  const fila = nodo('div', `flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 ${clase}`);
  fila.append(nodo('dt', 'text-ink-muted', etiqueta), nodo('dd', 'font-medium text-ink', valor));
  return fila;
}

export function crearPanelShopify() {
  let csrf = '';
  let toast = () => {};
  let tienda = '';
  let pedido = '';
  let detalle = null;
  let pagina = {};
  let tabla = null;
  let tablaProductos = null;
  let accion = null;
  let filtrosAplicados = null;
  const apiBase = (document.querySelector('meta[name="api-base"]')?.content || '').replace(/\/$/, '');
  const base = `${apiBase}/api/v1/shopify/tiendas/`;
  const ruta = () => `${base}${tienda}/pedidos/`;
  const pedidoRuta = () => `${ruta()}${pedido}/`;

  function configurarRango() {
    const desde = $('#shopify-desde');
    const hasta = $('#shopify-hasta');
    aplicarRangoInicial(desde, hasta);
    const hoy = new Date();
    const fechaHoy = `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, '0')}-${String(hoy.getDate()).padStart(2, '0')}`;
    desde.max = fechaHoy;
    hasta.max = fechaHoy;
    if (!window.Litepicker) return;
    const picker = new window.Litepicker({
      element: $('#shopify-rango'),
      singleMode: false,
      format: 'DD-MM-YYYY',
      delimiter: ' - ',
      lang: 'es-ES',
      maxDate: new Date(`${fechaHoy}T23:59:59`),
      setup(instance) {
        instance.on('selected', (inicio, fin) => {
          desde.value = inicio.format('YYYY-MM-DD');
          hasta.value = fin.format('YYYY-MM-DD');
        });
      },
    });
    picker.setDateRange(new Date(`${desde.value}T12:00:00`), new Date(`${hasta.value}T12:00:00`));
    $('#shopify-fechas-alternativas').hidden = true;
    $('#shopify-rango').hidden = false;
  }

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

  async function listado(cursor = '', direccion = 'after', refrescar = false) {
    if (!tienda) return;
    $('#shopify-listado').hidden = false;
    $('#shopify-detalle').hidden = true;
    $('#shopify-estado-carga').textContent = 'Cargando pedidos…';
    const parametros = cursor && filtrosAplicados
      ? new URLSearchParams(filtrosAplicados)
      : new URLSearchParams(new FormData($('#shopify-filtros')));
    if (cursor) parametros.set(direccion, cursor);
    if (refrescar) parametros.set('refrescar', '1');
    try {
      const datos = await solicitar(`${ruta()}?${parametros}`);
      if (!cursor) {
        filtrosAplicados = new URLSearchParams(parametros);
        filtrosAplicados.delete('refrescar');
      }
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
          layout: 'fitData', responsiveLayout: false, data: filas, pagination: false,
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
    if (tablaProductos) {
      tablaProductos.destroy();
      tablaProductos = null;
    }
    panel.replaceChildren();
    const orden = detalle.pedido;
    const columna = nodo('div', 'min-w-0 space-y-4');
    const cabecera = $('#shopify-detalle-cabecera');
    cabecera.replaceChildren();
    const titulo = nodo('div', 'flex flex-wrap items-center gap-2');
    titulo.append(nodo('h2', 'mr-1 text-2xl font-bold text-ink', texto(orden.name)),
      insignia(orden.displayFinancialStatus, PAGOS), insignia(orden.displayFulfillmentStatus, PREPARACION));
    if (orden.cancelledAt) titulo.append(nodo('span', 'chip chip-danger', 'Cancelado'));
    const nombreTienda = $('#shopify-tienda')?.selectedOptions?.[0]?.textContent || 'Shopify';
    cabecera.append(titulo, nodo('p', 'text-sm text-ink-muted', `${fecha(orden.createdAt)} · ${nombreTienda}`));
    if (detalle.entregas.length || detalle.aviso_entregas) {
      const entregas = nodo('div', 'space-y-4');
      if (detalle.aviso_entregas) {
        const aviso = nodo('p', 'rounded-lg bg-warning-soft p-3 text-sm text-warning-ink', detalle.aviso_entregas);
        aviso.setAttribute('role', 'status');
        entregas.append(aviso);
      }
      for (const fila of detalle.entregas) {
        const bloque = nodo('div', 'rounded-lg border border-line p-3 text-sm');
        bloque.append(nodo('p', 'font-semibold text-ink', `${fila.tipo}${fila.ubicacion ? ` · ${fila.ubicacion}` : ''}`));
        bloque.append(nodo('span', 'chip chip-neutral mt-2', fila.estado));
        if (fila.registro) {
          const registro = nodo('dl', 'mt-3 grid gap-2 text-sm');
          registro.append(filaPago('Recibido por', texto(fila.registro.recibido_por)));
          registro.append(filaPago('Registrado por',
            [fila.registro.registrado_por, fila.registro.registrado_en && fecha(fila.registro.registrado_en)].filter(Boolean).join(' · ') || '—'));
          if (fila.registro.observacion) registro.append(filaPago('Observación', fila.registro.observacion));
          bloque.append(registro);
        }
        if (fila.accion && detalle.puede_operar) {
          const boton = nodo('button', 'btn btn-secondary btn-sm mt-3', ACCIONES[fila.accion]?.[0] || estado(fila.accion));
          boton.type = 'button';
          boton.addEventListener('click', () => mostrarAccion(fila));
          bloque.append(boton);
        }
        entregas.append(bloque);
      }
      columna.append(tarjeta('Retiro y entrega', entregas));
    }
    const formasEntrega = (orden.shippingLines?.nodes || []).map((linea) => linea.title).filter(Boolean).join(', ');
    const productos = nodo('div', 'min-w-0');
    let nodoTablaProductos = null;
    if (formasEntrega) productos.append(nodo('p', 'mb-3 text-sm text-ink-muted', formasEntrega));
    if (detalle.productos.length) {
      nodoTablaProductos = nodo('div', 'min-w-0');
      productos.append(nodoTablaProductos);
      const unidades = detalle.productos.reduce((total, item) => total + (Number(item.quantity) || 0), 0);
      columna.append(tarjeta(`Productos · ${unidades} ${unidades === 1 ? 'unidad' : 'unidades'}`, productos));
    } else {
      productos.append(nodo('p', 'text-sm text-ink-muted', 'No hay productos para mostrar.'));
      columna.append(tarjeta('Productos', productos));
    }
    const pago = nodo('dl', 'space-y-3 text-sm');
    pago.append(filaPago('Subtotal', moneda(orden.currentSubtotalPriceSet)),
      filaPago('Envío', moneda(orden.currentShippingPriceSet)),
      filaPago(orden.taxesIncluded ? 'Impuestos · Incluidos' : 'Impuestos', moneda(orden.currentTotalTaxSet)),
      filaPago('Total', moneda(orden.currentTotalPriceSet), 'border-t border-line pt-3 font-semibold'),
      filaPago('Pagos recibidos', moneda(orden.totalReceivedSet), 'border-t border-line pt-3'));
    columna.append(tarjeta(`Pago · ${PAGOS[orden.displayFinancialStatus]?.[0] || estado(orden.displayFinancialStatus)}`, pago));
    const lateral = nodo('aside', 'min-w-0 space-y-4');
    lateral.append(tarjeta('Notas', nodo('p', 'whitespace-pre-wrap break-words text-sm text-ink-muted', orden.note || 'Sin notas')));
    lateral.append(tarjeta('Cliente', nodo('p', 'break-words text-sm text-ink',
      orden.billingAddress?.name || orden.shippingAddress?.name || 'Sin información disponible')));
    const domicilio = nodo('div', 'space-y-1 text-sm');
    const dir = orden.shippingAddress;
    if (detalle.aviso) domicilio.append(nodo('p', 'rounded-lg bg-warning-soft p-3 text-warning-ink', detalle.aviso));
    if (dir) {
      for (const valor of [dir.name, dir.address1, dir.address2, dir.city, dir.province, dir.zip, dir.countryCodeV2]) {
        if (valor) domicilio.append(nodo('p', 'break-words text-ink', valor));
      }
      if (detalle.puede_operar && !detalle.aviso && !orden.cancelledAt) {
        const editar = nodo('button', 'btn btn-secondary btn-sm mt-3', 'Editar dirección');
        editar.type = 'button';
        editar.addEventListener('click', () => mostrarAccion({ accion: 'direccion' }));
        domicilio.append(editar);
      }
      const alertas = [];
      if (!dir.address1) alertas.push('Falta la dirección principal.');
      else if (!/[0-9]/.test(dir.address1)) alertas.push('No se ve numeración en la dirección principal; confirma si corresponde.');
      if (!dir.city) alertas.push('Falta la ciudad/comuna de envío.');
      if (alertas.length) {
        const revision = nodo('div', 'mt-3 rounded-lg bg-warning-soft p-3 text-warning-ink');
        revision.append(nodo('p', 'font-semibold', 'Revisión de despacho'));
        for (const aviso of alertas) revision.append(nodo('p', 'mt-1', aviso));
        domicilio.append(revision);
      }
    } else domicilio.append(nodo('p', '', 'Sin dirección de envío disponible.'));
    lateral.append(tarjeta('Dirección de envío', domicilio));
    const etiquetas = nodo('div', 'flex flex-wrap gap-2');
    if (orden.tags?.length) {
      for (const etiqueta of orden.tags) etiquetas.append(nodo('span', 'chip chip-neutral break-all', etiqueta));
    } else etiquetas.append(nodo('p', 'text-sm text-ink-muted', 'Sin etiquetas'));
    lateral.append(tarjeta('Etiquetas', etiquetas));
    if (detalle.metacampos?.length || detalle.aviso_metacampos) {
      const contenido = nodo('div', 'space-y-3');
      if (detalle.aviso_metacampos) {
        const aviso = nodo('p', 'rounded-lg bg-warning-soft p-3 text-sm text-warning-ink', detalle.aviso_metacampos);
        aviso.setAttribute('role', 'status');
        contenido.append(aviso);
      }
      if (detalle.metacampos?.length) {
        const lista = nodo('dl', 'space-y-3 text-sm');
        for (const campo of detalle.metacampos) {
          const fila = nodo('div', 'min-w-0 border-b border-line pb-2 last:border-0');
          fila.append(nodo('dt', 'break-words font-medium text-ink', campo.nombre),
            nodo('dd', 'mt-1 whitespace-pre-wrap break-words text-ink-muted', campo.valor));
          lista.append(fila);
        }
        contenido.append(lista);
      }
      lateral.append(tarjeta('Metacampos', contenido));
    }
    panel.append(columna, lateral);
    if (nodoTablaProductos) {
      tablaProductos = new Tabulator(nodoTablaProductos, {
        layout: 'fitData', responsiveLayout: false, data: detalle.productos,
        pagination: detalle.productos.length > 10, paginationSize: 10,
        columns: [
          { title: 'Producto', field: 'title', minWidth: 220, widthGrow: 3, formatter: (celda) => {
            const producto = celda.getRow().getData();
            const fila = nodo('div', 'flex min-w-0 items-center gap-2');
            const url = producto.image?.url;
            if (typeof url === 'string' && url.startsWith('https://')) {
              const imagen = nodo('img', 'size-10 shrink-0 rounded-md object-contain');
              imagen.src = url;
              imagen.alt = '';
              imagen.width = 40;
              imagen.height = 40;
              imagen.loading = 'lazy';
              imagen.referrerPolicy = 'no-referrer';
              fila.append(imagen);
            }
            const contenido = nodo('div', 'min-w-0');
            contenido.append(nodo('span', 'block break-words font-semibold text-ink', texto(producto.title)));
            if (producto.sku) contenido.append(nodo('span', 'block break-all text-xs text-ink-muted', producto.sku));
            fila.append(contenido);
            return fila;
          } },
          { title: 'Precio unitario', field: 'originalUnitPriceSet', minWidth: 130,
            formatter: (celda) => moneda(celda.getValue()) },
          { title: 'Cantidad', field: 'quantity', minWidth: 90 },
          { title: 'Total', field: 'discountedTotalSet', minWidth: 130,
            formatter: (celda) => moneda(celda.getValue()) },
        ],
      });
    }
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
    $('#shopify-dialogo-titulo').textContent = direccion ? 'Editar dirección' : ACCIONES[fila.accion]?.[0] || 'Confirmar entrega';
    $('#shopify-dialogo-aviso').textContent = direccion
      ? 'El cambio se aplicará directamente en Shopify. Confirma los datos con el cliente.'
      : ACCIONES[fila.accion]?.[1] || 'Verifica la entrega antes de confirmar.';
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
        configurarRango();
        $('#shopify-filtros').addEventListener('submit', (e) => { e.preventDefault(); listado('', 'after', true); });
        $('#shopify-tienda').addEventListener('change', (e) => { tienda = e.target.value; filtrosAplicados = null; listado(); });
        $('#shopify-anterior').addEventListener('click', () => listado(pagina.startCursor, 'before'));
        $('#shopify-siguiente').addEventListener('click', () => listado(pagina.endCursor));
        $('#shopify-volver').addEventListener('click', () => listado('', 'after', true));
        $('#shopify-cancelar').addEventListener('click', () => $('#shopify-dialogo').close());
        $('#shopify-accion-form').addEventListener('submit', enviar);
      }
      tiendas().catch((error) => { $('#shopify-estado-carga').textContent = error.message; toast(error.message, 'error'); });
    },
  };
}
