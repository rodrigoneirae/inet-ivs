import { TabulatorFull as Tabulator } from 'tabulator-tables';

export function crearDetalleVenta({ request, toast, guardarArchivo }) {
  const el = id => document.getElementById(id);
  const secciones = ['despacho', 'detalle', 'otros', 'total', 'activaciones'];
  let lineas;
  let totales;
  let preparado = false;
  let referenciaActual;
  let datosActuales;
  let permisoPdfDte = false;
  const etiqueta = referencia => referencia?.nombre
    ? `${valor(referencia.codigo)} · ${referencia.nombre}` : valor(referencia?.codigo);
  const valor = dato => dato === null || dato === undefined || dato === '' ? '—' : String(dato);
  const cifra = dato => dato === null || dato === undefined ? '—'
    : new Intl.NumberFormat('es-CL', { maximumFractionDigits: 4 }).format(Number(dato));
  const sumar = valores => valores.reduce((total, dato) => total + (Number(dato) || 0), 0);
  const fecha = dato => dato ? new Intl.DateTimeFormat('es-CL', {
    dateStyle: 'medium', timeStyle: 'short',
  }).format(new Date(dato)) : '—';

  function nodo(texto, clase = '') {
    const elemento = document.createElement('span');
    elemento.textContent = valor(texto);
    elemento.className = clase;
    return elemento;
  }

  function campos(contenedor, entradas) {
    contenedor.replaceChildren();
    const lista = document.createElement('dl');
    lista.className = 'grid w-full min-w-0 gap-4 [grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr))]';
    for (const [nombre, dato] of entradas) {
      const bloque = document.createElement('div');
      bloque.className = 'min-w-0';
      const titulo = document.createElement('dt');
      titulo.className = 'text-xs font-semibold uppercase tracking-wide text-ink-subtle';
      titulo.textContent = nombre;
      const descripcion = document.createElement('dd');
      descripcion.className = 'mt-1 break-words text-sm font-medium text-ink';
      descripcion.textContent = valor(dato);
      bloque.append(titulo, descripcion);
      lista.append(bloque);
    }
    contenedor.append(lista);
  }

  function grupo(contenedor, titulo, entradas) {
    const seccion = document.createElement('section');
    seccion.className = 'mb-6 min-w-0 rounded-lg border border-line p-4 last:mb-0';
    const encabezado = document.createElement('h3');
    encabezado.className = 'mb-4 font-semibold text-ink';
    encabezado.textContent = titulo;
    seccion.append(encabezado);
    const contenido = document.createElement('div');
    campos(contenido, entradas);
    seccion.append(contenido);
    contenedor.append(seccion);
  }

  function seleccionar(nombre) {
    for (const seccion of secciones) {
      const tab = el(`venta-tab-${seccion}`);
      const activo = nombre === seccion;
      tab.setAttribute('aria-selected', String(activo));
      tab.tabIndex = activo ? 0 : -1;
      el(`venta-panel-${seccion}`).hidden = !activo;
    }
    if (nombre === 'detalle' && datosActuales) {
      if (lineas) lineas.redraw(true);
      else crearLineas();
    }
    if (nombre === 'total' && datosActuales) {
      if (totales) totales.redraw(true);
      else crearTotales();
    }
  }

  async function verPdf(boton, url, nombre) {
    // Abrir la pestaña durante el clic evita el bloqueo de ventanas emergentes.
    const visor = window.__TAURI__ ? null : window.open('', '_blank');
    if (visor) {
      visor.opener = null;
      visor.document.title = 'Cargando PDF…';
      visor.document.body.textContent = 'Cargando PDF…';
    }
    boton.disabled = true;
    try {
      const archivo = await (await request(url)).blob();
      if (visor) {
        const temporal = URL.createObjectURL(archivo);
        visor.location.replace(temporal);
        window.setTimeout(() => URL.revokeObjectURL(temporal), 600000);
      } else {
        await guardarArchivo(nombre, archivo);
      }
    } catch (error) {
      visor?.close();
      toast(error.message, 'error');
    } finally {
      boton.disabled = false;
    }
  }

  function preparar() {
    if (preparado) return;
    preparado = true;
    el('venta-pdf-pedido').addEventListener('click', () => {
      if (!referenciaActual || !datosActuales) return;
      verPdf(el('venta-pdf-pedido'),
        `/api/v1/informat/ventas/${encodeURIComponent(referenciaActual)}/pedido/pdf/`,
        datosActuales.pedido ? `Pedido_${datosActuales.pedido}.pdf`
          : `Atencion_${datosActuales.atencion}_${datosActuales.tipo}.pdf`);
    });
    el('venta-pdf-sii').addEventListener('click', () => {
      if (!permisoPdfDte || !datosActuales?.folio_sii || !datosActuales?.tipo_sii) return;
      const parametros = new URLSearchParams({
        tipo_doc: String(datosActuales.tipo_sii), folio: String(datosActuales.folio_sii),
      });
      verPdf(el('venta-pdf-sii'), `/api/v1/dte-pdf/nc/?${parametros}`,
        `DTE_${datosActuales.tipo_sii}_${datosActuales.folio_sii}.pdf`);
    });
    secciones.forEach((nombre, indice) => {
      const tab = el(`venta-tab-${nombre}`);
      tab.addEventListener('click', () => seleccionar(nombre));
      tab.addEventListener('keydown', evento => {
        const siguiente = evento.key === 'ArrowRight' ? (indice + 1) % secciones.length
          : evento.key === 'ArrowLeft' ? (indice + secciones.length - 1) % secciones.length : null;
        if (siguiente === null) return;
        evento.preventDefault();
        seleccionar(secciones[siguiente]);
        el(`venta-tab-${secciones[siguiente]}`).focus();
      });
    });
  }

  function crearLineas() {
    lineas = new Tabulator('#venta-detalle-lineas', {
      data: datosActuales.detalle,
      layout: 'fitColumns', responsiveLayout: 'collapse',
      placeholder: 'Esta atención no tiene líneas registradas.',
      columns: [
        { title: 'N.º', field: 'linea' }, { title: 'Producto', field: 'producto' },
        { title: 'Descripción', field: 'descripcion', minWidth: 200,
          bottomCalc: () => 'Suma líneas' },
        { title: 'Cantidad', field: 'cantidad', formatter: cell => cifra(cell.getValue()),
          bottomCalc: sumar, bottomCalcFormatter: cell => cifra(cell.getValue()) },
        { title: 'Precio lista', field: 'precio_lista', formatter: cell => cifra(cell.getValue()) },
        { title: 'Precio', field: 'precio', formatter: cell => cifra(cell.getValue()) },
        { title: 'Precio neto', field: 'precio_neto', formatter: cell => cifra(cell.getValue()) },
        { title: 'Desc. 1 %', field: 'descuento_uno', formatter: cell => cifra(cell.getValue()) },
        { title: 'Desc. 2 %', field: 'descuento_dos', formatter: cell => cifra(cell.getValue()) },
        { title: 'IVA %', field: 'porcentaje_iva', formatter: cell => cifra(cell.getValue()) },
        { title: 'IVA', field: 'iva', formatter: cell => cifra(cell.getValue()) },
        { title: 'Unid. paquete', field: 'unidades_por_paquete', formatter: cell => cifra(cell.getValue()) },
        { title: 'Entrega', field: 'fecha_entrega', formatter: cell => fecha(cell.getValue()) },
        { title: 'Observación', field: 'observacion' },
        { title: 'Total línea', field: 'total', formatter: cell => cifra(cell.getValue()),
          bottomCalc: sumar, bottomCalcFormatter: cell => cifra(cell.getValue()) },
      ],
    });
  }

  function crearTotales() {
    totales = new Tabulator('#venta-detalle-totales', {
      data: datosActuales.totales,
      layout: 'fitColumns', responsiveLayout: 'collapse', placeholder: 'No hay totales registrados.',
      columns: [
        { title: 'N.º', field: 'linea' }, { title: 'Concepto', field: 'descripcion', minWidth: 200 },
        { title: 'Código', field: 'codigo' },
        { title: 'Valor', field: 'valor', formatter: cell => cifra(cell.getValue()) },
      ],
    });
  }

  function mostrar(datos) {
    lineas?.destroy();
    totales?.destroy();
    lineas = null;
    totales = null;
    datosActuales = datos;
    el('venta-pdf-pedido').hidden = !datos.pedido && !datos.atencion;
    el('venta-pdf-pedido').textContent = datos.pedido
      ? 'Ver PDF del pedido' : 'Ver PDF de la atención';
    el('venta-pdf-sii').hidden = !permisoPdfDte || !datos.folio_sii || !datos.tipo_sii;
    el('venta-detalle-titulo').textContent = datos.atencion
      ? `Atención ${datos.atencion}${datos.numero_documento ? ` · Documento ${datos.numero_documento}` : ''}`
      : `Pedido ${valor(datos.pedido)}`;
    el('venta-detalle-estado').textContent = `${valor(datos.estado)} · Documento ${valor(datos.tipo)}`;
    campos(el('venta-detalle-resumen'), [
      ['Pedido', datos.pedido], ['N.º documento', datos.numero_documento],
      ['Doc. referencia', datos.documento_referencia],
      ['Tipo referencia', datos.tipo_referencia], ['Atención', datos.atencion],
      ['Documento', `${valor(datos.tipo)} · ${valor(datos.documento)}`],
      ['Fecha ingreso', fecha(datos.fecha_ingreso)], ['Estado', datos.estado],
      ['Clasificación / SII', datos.tipo_sii], ['Folio SII', datos.folio_sii],
      ['Sucursal', datos.sucursal], ['Orden de compra', datos.oc],
      ['Vendedor', etiqueta(datos.vendedor)], ['Vendedor · secuencia', datos.vendedor.secuencia],
      ['Cliente', etiqueta(datos.cliente)], ['Cliente · secuencia', datos.cliente.secuencia],
      ['Lista de precios', etiqueta(datos.lista)],
      ['Moneda', datos.moneda],
      ['Condición de venta', etiqueta(datos.condicion)],
      ['Bodega de salida', etiqueta(datos.despacho.bodega)],
      ['Glosa del documento', datos.otros.glosa],
      ['Observación uno', datos.otros.observacion_uno],
      ['Observación dos', datos.otros.observacion_dos],
    ]);
    campos(el('venta-panel-despacho'), [
      ['Dirección', datos.despacho.direccion], ['Comuna', datos.despacho.comuna],
      ['Ciudad', datos.despacho.ciudad],
      ['Vía de despacho', etiqueta(datos.despacho.via)],
      ['Bodega de salida', etiqueta(datos.despacho.bodega)],
      ['Reserva', datos.despacho.reserva ? 'Sí' : 'No'],
      ['Vencimiento de reserva', fecha(datos.despacho.vencimiento_reserva)],
    ]);
    const totalDocumento = datos.totales.find(total => Number(total.codigo) === 200);
    const ivaDocumento = datos.totales.find(total => Number(total.codigo) === 170);
    campos(el('venta-detalle-resumen-totales'), [
      [datos.detalle_truncado ? 'Cantidad mostrada' : 'Cantidad total',
        cifra(sumar(datos.detalle.map(linea => linea.cantidad)))],
      [datos.detalle_truncado ? 'Suma de líneas mostradas' : 'Suma de líneas',
        cifra(sumar(datos.detalle.map(linea => linea.total)))],
      ['IVA del documento (I-NET)', ivaDocumento ? cifra(ivaDocumento.valor) : '—'],
      ['Total documento (I-NET)', totalDocumento ? cifra(totalDocumento.valor) : '—'],
    ]);
    if (datos.detalle_truncado) el('venta-panel-detalle').append(nodo('Hay más de 500 líneas; consulta I-NET para ver las restantes.', 'block mt-3 text-warning-ink'));
    if (datos.totales_truncados) el('venta-panel-total').append(nodo('Hay más de 50 totales; consulta I-NET para ver los restantes.', 'block mt-3 text-warning-ink'));
    const otros = el('venta-panel-otros');
    otros.replaceChildren();
    grupo(otros, 'Observaciones', [
      ['Glosa del documento', datos.otros.glosa],
      ['Observación uno', datos.otros.observacion_uno],
      ['Observación dos', datos.otros.observacion_dos],
    ]);
    grupo(otros, 'Descuentos y recargos', [
      ...datos.otros.descuentos.flatMap((descuento, indice) => [
        [`Descuento ${indice + 1} · código`, descuento.codigo],
        [`Descuento ${indice + 1} · %`, cifra(descuento.porcentaje)],
        [`Descuento ${indice + 1} · monto`, cifra(descuento.monto)],
      ]),
      ['Recargo · código', datos.otros.recargo.codigo],
      ['Recargo · %', cifra(datos.otros.recargo.porcentaje)],
      ['Recargo · monto', cifra(datos.otros.recargo.monto)],
    ]);
    const activaciones = el('venta-panel-activaciones');
    activaciones.replaceChildren();
    grupo(activaciones, 'Administración de ventas', [
      ['Retenido', datos.activaciones.retenido_ventas ? 'Sí' : 'No'],
      ['Observaciones', datos.activaciones.observacion_ventas],
    ]);
    grupo(activaciones, 'Crédito y cobranzas', [
      ['Retenido', datos.activaciones.retenido_credito ? 'Sí' : 'No'],
      ['Observaciones', datos.activaciones.observacion_credito],
    ]);
    grupo(activaciones, 'Aprobaciones registradas en I-NET', [
      ...datos.activaciones.aprobaciones.map((dato, indice) => [`Fecha ${indice + 1}`, fecha(dato)]),
      ...datos.activaciones.usuarios.map((dato, indice) => [`Usuario ${indice + 1}`, dato]),
    ]);
    seleccionar('despacho');
    el('venta-detalle-contenido').hidden = false;
  }

  return {
    async abrir(publicId, puedeVerPdfDte = false) {
      preparar();
      referenciaActual = publicId;
      datosActuales = null;
      permisoPdfDte = puedeVerPdfDte;
      el('venta-pdf-pedido').hidden = true;
      el('venta-pdf-sii').hidden = true;
      el('venta-detalle-contenido').hidden = true;
      try {
        mostrar(await (await request(`/api/v1/informat/ventas/${encodeURIComponent(publicId)}/`)).json());
      } catch (error) {
        el('venta-detalle-estado').textContent = 'No se pudo cargar la atención.';
        toast(error.message, 'error');
      }
    },
  };
}
