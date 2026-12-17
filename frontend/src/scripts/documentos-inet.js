import { TabulatorFull as Tabulator } from 'tabulator-tables';

export function crearPanelDocumentos({ request, post, toast, openModal }) {
  const el = id => document.getElementById(id);
  let tabla;
  let tablaDetalle;
  let pagina = 1;
  let paginas = 1;
  let secuencia = 0;
  let temporizador;
  let fechasListas = false;
  let contadorJson = 0;
  let filtrosAplicados = new URLSearchParams();
  let filtroOperacion = '';
  let filtroDocumento = '';
  const enviando = new Set();
  const texto = cell => nodo('span', cell.getValue() ?? '');
  const moneda = valor => valor === null || valor === undefined ? '—'
    : new Intl.NumberFormat('es-CL', { maximumFractionDigits: 2 }).format(Number(valor));

  function nodo(tag, valor, clase = '') {
    const elemento = document.createElement(tag);
    elemento.textContent = String(valor);
    elemento.className = clase;
    return elemento;
  }

  function boton(etiqueta, accion) {
    const elemento = nodo('button', etiqueta, 'btn btn-secondary btn-sm');
    elemento.type = 'button';
    elemento.addEventListener('click', accion);
    return elemento;
  }

  function filtroCabeceraOperacion() {
    const selector = document.createElement('select');
    selector.className = 'field';
    selector.setAttribute('aria-label', 'Filtrar operación');
    for (const [valor, etiqueta] of [['', 'Todas'], ['2', 'Pedidos'], ['0', 'Atenciones']]) {
      const opcion = document.createElement('option');
      opcion.value = valor;
      opcion.textContent = etiqueta;
      selector.append(opcion);
    }
    selector.value = filtroOperacion;
    selector.addEventListener('change', () => { filtroOperacion = selector.value; cargar(); });
    for (const evento of ['click', 'keydown', 'pointerdown']) {
      selector.addEventListener(evento, event => event.stopPropagation());
    }
    return selector;
  }

  function filtroCabeceraDocumento() {
    const entrada = document.createElement('input');
    entrada.type = 'number';
    entrada.min = '1';
    entrada.max = '999';
    entrada.className = 'field';
    entrada.placeholder = 'Todos';
    entrada.value = filtroDocumento;
    entrada.setAttribute('aria-label', 'Filtrar código de documento solicitado');
    entrada.addEventListener('change', () => { filtroDocumento = entrada.value; cargar(); });
    for (const evento of ['click', 'keydown', 'pointerdown']) {
      entrada.addEventListener(evento, event => event.stopPropagation());
    }
    return entrada;
  }

  function crearPestanas(contenedor, entradas, inicial = 0) {
    const id = `documentos-tabs-${++contadorJson}`;
    const barra = nodo('div', '', 'documentos-tabs');
    barra.setAttribute('role', 'tablist');
    barra.setAttribute('aria-label', 'Secciones del documento');
    const botones = entradas.map(([titulo, panel], indice) => {
      const tab = boton(titulo, () => seleccionar(indice));
      tab.className = 'documentos-tab';
      tab.id = `${id}-tab-${indice}`;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', `${id}-panel-${indice}`);
      panel.id = `${id}-panel-${indice}`;
      panel.setAttribute('role', 'tabpanel');
      panel.setAttribute('aria-labelledby', tab.id);
      panel.tabIndex = 0;
      tab.addEventListener('keydown', event => {
        let siguiente;
        if (event.key === 'ArrowRight') siguiente = (indice + 1) % entradas.length;
        if (event.key === 'ArrowLeft') siguiente = (indice + entradas.length - 1) % entradas.length;
        if (event.key === 'Home') siguiente = 0;
        if (event.key === 'End') siguiente = entradas.length - 1;
        if (siguiente === undefined) return;
        event.preventDefault();
        seleccionar(siguiente);
        botones[siguiente].focus();
      });
      barra.append(tab);
      return tab;
    });
    function seleccionar(indice) {
      entradas.forEach(([, panel, activar], posicion) => {
        panel.hidden = posicion !== indice;
        botones[posicion].setAttribute('aria-selected', String(posicion === indice));
        botones[posicion].tabIndex = posicion === indice ? 0 : -1;
        if (posicion === indice) activar?.();
      });
    }
    contenedor.append(barra, ...entradas.map(([, panel]) => panel));
    seleccionar(inicial);
  }

  function agregarVisorJson(contenedor, ruta, etiqueta = 'Ver JSON enviado / respuesta') {
    const mostrar = boton(etiqueta, async () => {
      if (mostrar.disabled) return;
      mostrar.disabled = true;
      mostrar.textContent = 'Cargando JSON…';
      try {
        const datos = await (await request(ruta)).json();
        const visor = nodo('div', '', 'documentos-workspace');
        const herramientas = nodo('div', '', 'documentos-toolbar');
        herramientas.append(nodo('p',
          'Instantáneas guardadas · Sin credenciales · Datos del cliente: no compartir sin autorización.',
          'text-xs text-ink-muted'));
        const etiquetaAjuste = nodo('label', '', 'flex shrink-0 items-center gap-2 text-xs text-ink');
        const ajuste = document.createElement('input');
        ajuste.type = 'checkbox';
        ajuste.checked = true;
        etiquetaAjuste.append(ajuste, nodo('span', 'Ajustar líneas'));
        herramientas.append(etiquetaAjuste);
        visor.append(herramientas);
        if (datos.envoltura_reconstruida) visor.append(nodo('p',
          'Envío antiguo: envoltura DocumentoComercial añadida para visualización.', 'px-5 py-2 text-xs text-ink-muted'));
        const paneles = [];
        for (const [titulo, valor] of [['Solicitud', datos.solicitud], ['Respuesta', datos.respuesta]]) {
          const seccion = nodo('section', '', 'documentos-json-panel');
          const pre = nodo('pre', valor === null || valor === undefined
            ? 'No disponible: no existe un JSON guardado para esta parte del envío.'
            : JSON.stringify(valor, null, 2),
          'documentos-json documentos-json-wrap');
          pre.tabIndex = 0;
          pre.setAttribute('aria-label', titulo);
          seccion.append(pre);
          paneles.push([titulo, seccion]);
        }
        ajuste.addEventListener('change', () => {
          for (const [, panel] of paneles) panel.children[0].className =
            `documentos-json${ajuste.checked ? ' documentos-json-wrap' : ''}`;
        });
        crearPestanas(visor, paneles);
        openModal('documentos-json-modal', 'JSON del envío', etiqueta, visor);
      } catch (error) { toast(error.message, 'error'); }
      finally {
        mostrar.disabled = false;
        mostrar.textContent = etiqueta;
      }
    });
    mostrar.setAttribute('aria-haspopup', 'dialog');
    contenedor.append(mostrar);
  }

  function confirmarEnvio(documento, reintento = false) {
    const contenido = nodo('div', '', 'space-y-4');
    contenido.append(nodo('p',
      `Se enviará ${documento.tipo.toLowerCase()} de tipo ${documento.documento} a I-NET, con el cliente y las líneas del registro. No se solicita emisión: el estado comercial es pendiente.`,
      'text-sm leading-relaxed text-ink'));
    contenido.append(nodo('p', `Referencia: ${documento.referencia || documento.uuid}`, 'break-words text-sm text-ink-muted'));
    contenido.append(nodo('p', 'Verifica que el servicio configurado corresponda al ambiente esperado. No vuelvas a enviar si el resultado queda incierto.',
      'rounded-lg bg-surface-muted p-3 text-sm text-ink-muted'));
    let verificado;
    if (reintento) {
      contenido.append(nodo('p', 'Se conserva el intento rechazado y se generará uno nuevo. Las líneas se enviarán con numeración consecutiva, sin cambiar las cantidades ni los precios.',
        'text-sm text-ink-muted'));
      const etiqueta = nodo('label', '', 'flex items-start gap-3 text-sm text-ink');
      verificado = document.createElement('input');
      verificado.type = 'checkbox';
      verificado.className = 'mt-1 size-4 accent-primary';
      etiqueta.append(verificado, nodo('span', 'Verifiqué en I-NET que esta referencia no creó un documento.'));
      contenido.append(etiqueta);
    }
    const confirmar = boton(reintento ? 'Confirmar reintento' : 'Confirmar envío a I-NET', async () => {
      if (enviando.has(documento.uuid) || (reintento && !verificado.checked)) return;
      enviando.add(documento.uuid);
      confirmar.disabled = true;
      cancelar.disabled = true;
      try {
        const accion = reintento ? 'reintentar' : 'enviar';
        const datos = reintento ? {
          confirmar: 'true', verificado_en_inet: 'true', revision: documento.revision_reintento,
        } : { confirmar: 'true' };
        const respuesta = await post(`/api/v1/documentos-inet/${documento.uuid}/${accion}/`, datos);
        toast(respuesta.mensaje, 'success');
      } catch (error) {
        toast(error.message, 'error');
      } finally {
        enviando.delete(documento.uuid);
        el('documentos-confirm-modal').close();
        await cargar(pagina, true);
        await mostrarDetalle(documento.uuid);
      }
    });
    confirmar.className = 'btn btn-primary';
    if (reintento) {
      confirmar.disabled = true;
      verificado.addEventListener('change', () => { confirmar.disabled = !verificado.checked; });
    }
    const cancelar = boton('Cancelar', () => el('documentos-confirm-modal').close());
    const acciones = nodo('div', '', 'flex flex-wrap gap-2');
    acciones.append(cancelar, confirmar);
    contenido.append(acciones);
    openModal('documentos-confirm-modal', reintento ? 'Confirmar reintento' : 'Confirmar envío individual',
      'Esta acción crea un documento en el servicio I-NET configurado.', contenido);
    cancelar.focus();
  }

  async function mostrarDetalle(uuid, pestañaInicial = 0) {
    try {
      const datos = await (await request(`/api/v1/documentos-inet/${uuid}/`)).json();
      const doc = datos.documento;
      const contenido = nodo('div', '', 'documentos-workspace');
      const cabecera = nodo('div', '', 'documentos-toolbar');
      cabecera.append(nodo('span', doc.estado_descripcion || doc.estado,
        `chip ${doc.estado === 'E' ? 'chip-success' : ['ER', 'RV'].includes(doc.estado) ? 'chip-danger' : 'chip-neutral'}`),
      nodo('span', doc.referencia || 'Sin referencia', 'break-words text-sm font-semibold text-ink'));
      contenido.append(cabecera);
      const general = nodo('section', '', 'documentos-panel space-y-5');
      const detalleLineas = nodo('section', '', 'documentos-panel space-y-4');
      const actividad = nodo('section', '', 'documentos-panel space-y-4');
      const resumen = nodo('dl', '', 'grid grid-cols-1 gap-3 text-sm sm:grid-cols-2');
      for (const [etiqueta, valor] of [
        ['Referencia', doc.referencia], ['Orden de compra', doc.orden_compra],
        ['Cliente', doc.cliente], ['Código cliente', `${doc.cliente_codigo ?? '—'} / ${doc.cliente_secuencia ?? 0}`],
        ['Vendedor', doc.vendedor], ['Bodega', doc.bodega], ['Fecha de atención', doc.fecha],
        ['Fecha de emisión', doc.fecha_emision], ['Estado de envío', doc.estado_descripcion],
        ['Atención I-NET', doc.atencion], ['Número I-NET', doc.numero], ['Estado I-NET', doc.estado_inet],
      ]) {
        const campo = nodo('div', '', 'min-w-0');
        campo.append(nodo('dt', etiqueta, 'text-xs text-ink-muted'), nodo('dd', valor || '—', 'break-words font-medium text-ink'));
        resumen.append(campo);
      }
      const totales = nodo('div', '', 'grid grid-cols-3 gap-3');
      for (const [nombre, valor] of [['Neto', doc.neto], ['IVA', doc.iva], ['Total', doc.total]]) {
        const tarjeta = nodo('div', '', 'rounded-xl border border-line bg-surface-muted p-3');
        tarjeta.append(nodo('p', nombre, 'text-xs text-ink-muted'),
          nodo('p', moneda(valor), 'mt-1 break-words text-base font-semibold text-ink sm:text-xl'));
        totales.append(tarjeta);
      }
      general.append(totales, resumen);
      if (datos.puede_ver_mensajes && datos.mensajes_disponibles) agregarVisorJson(
        general, `/api/v1/documentos-inet/${doc.uuid}/mensajes/`, 'Ver JSON del último envío / respuesta',
      );
      if (doc.error) general.append(nodo('p', doc.error, 'rounded-lg bg-danger-soft p-3 text-sm text-danger-ink whitespace-pre-wrap break-words'));
      if (datos.errores_inet?.length) {
        const errores = nodo('ul', '', 'space-y-2 rounded-lg bg-danger-soft p-3 text-sm text-danger-ink');
        for (const error of datos.errores_inet) errores.append(nodo('li',
          `${error.codigo === null ? '' : `Código ${error.codigo}: `}${error.descripcion}`, 'whitespace-pre-wrap break-words'));
        general.append(nodo('h3', 'Respuesta de I-NET', 'font-semibold text-ink'), errores);
      }
      if (doc.estado === 'RV') general.append(nodo('p', 'Resultado incierto. Conciliar en I-NET; no reenviar.', 'text-sm font-semibold text-danger-ink'));
      detalleLineas.append(nodo('h3', 'Líneas del documento', 'font-semibold text-ink'));
      detalleLineas.append(nodo('p', 'Línea I-NET es la posición consecutiva enviada al servicio; Origen conserva la numeración del registro original.', 'text-xs text-ink-muted'));
      const lineas = document.createElement('div');
      lineas.setAttribute('aria-label', 'Líneas del documento');
      detalleLineas.append(lineas);
      if (datos.lineas_truncadas) detalleLineas.append(nodo('p', 'Se muestran las primeras 1000 líneas.', 'text-sm text-ink-muted'));
      if (datos.historial?.length) {
        actividad.append(nodo('h3', 'Historial de intentos', 'font-semibold text-ink'));
        const historial = nodo('ol', '', 'space-y-3');
        for (const intento of datos.historial) {
          const item = nodo('li', '', 'rounded-lg border border-line p-3 text-sm text-ink');
          const estadoIntento = { PR: 'Procesando', E: 'Enviado', ER: 'Error', RV: 'Requiere revisión' }[intento.estado] || intento.estado;
          item.append(nodo('p', `Intento ${intento.numero} · ${estadoIntento}${intento.historico ? ' · Histórico preservado' : ''}`, 'font-semibold'));
          item.append(nodo('p', new Date(intento.fecha).toLocaleString('es-CL'), 'text-xs text-ink-muted'));
          for (const error of intento.errores || []) item.append(nodo('p', error.descripcion, 'mt-2 whitespace-pre-wrap break-words'));
          if (!intento.errores?.length && intento.detalle) item.append(nodo('p', intento.detalle, 'mt-2 whitespace-pre-wrap break-words'));
          if (datos.puede_ver_mensajes) agregarVisorJson(
            item, `/api/v1/documentos-inet/${doc.uuid}/intentos/${intento.uuid}/mensajes/`,
          );
          historial.append(item);
        }
        actividad.append(historial, nodo('p', 'Se muestran los últimos 20 intentos.', 'text-xs text-ink-muted'));
      } else {
        actividad.append(nodo('p', 'Todavía no hay intentos registrados.', 'text-sm text-ink-muted'));
      }
      if (tablaDetalle) { tablaDetalle.destroy(); tablaDetalle = null; }
      crearPestanas(contenido, [
        ['Resumen', general], ['Líneas', detalleLineas, () => {
          if (tablaDetalle) return;
          tablaDetalle = new Tabulator(lineas, {
            data: datos.lineas, layout: 'fitColumns', responsiveLayout: 'collapse',
            pagination: true, paginationSize: 10, placeholder: 'Sin líneas registradas.',
            columnDefaults: { formatter: texto, headerSort: false },
            columns: [
              { title: 'Línea I-NET', field: 'nro_linea_envio', minWidth: 95 },
              { title: 'Origen', field: 'nro_linea', minWidth: 70 },
              { title: 'Producto', field: 'producto_ventas', minWidth: 130 },
              { title: 'Cantidad', field: 'cantidad', minWidth: 90 },
              { title: 'Precio neto', field: 'precio_neto', minWidth: 110, formatter: cell => nodo('span', moneda(cell.getValue())) },
              { title: 'Total', field: 'total_linea', minWidth: 110, formatter: cell => nodo('span', moneda(cell.getValue())) },
            ],
          });
        }], ['Historial', actividad],
      ], pestañaInicial);
      const pie = nodo('footer', '', 'documentos-toolbar border-t border-line');
      pie.append(nodo('p', 'Consulta y trazabilidad del documento', 'text-xs text-ink-muted'));
      if (doc.puede_enviar && !enviando.has(doc.uuid)) pie.append(boton('Enviar a I-NET…', () => confirmarEnvio(doc)));
      if (doc.puede_reintentar && !enviando.has(doc.uuid)) pie.append(boton('Reintentar…', () => confirmarEnvio(doc, true)));
      contenido.append(pie);
      openModal('documentos-modal', `${doc.tipo} · Tipo ${doc.documento}`, `UUID ${doc.uuid}`, contenido);
    } catch (error) { toast(error.message, 'error'); }
  }

  async function cargar(siguiente = 1, conservar = false) {
    const version = ++secuencia;
    const filtros = conservar ? new URLSearchParams(filtrosAplicados)
      : new URLSearchParams(new FormData(el('documentos-filtros')));
    if (filtroOperacion) filtros.set('origen', filtroOperacion);
    else filtros.delete('origen');
    if (filtroDocumento) filtros.set('documento', filtroDocumento);
    else filtros.delete('documento');
    filtros.set('pagina', String(siguiente));
    el('documentos-tabla').setAttribute('aria-busy', 'true');
    try {
      const datos = await (await request(`/api/v1/documentos-inet/?${filtros}`)).json();
      if (version !== secuencia) return;
      filtros.delete('pagina');
      filtrosAplicados = filtros;
      pagina = datos.pagina;
      paginas = datos.paginas;
      el('documentos-paginacion').textContent = `${datos.total} documentos · Página ${pagina} de ${paginas}`;
      const indicadorCola = el('documentos-cola');
      indicadorCola.textContent = datos.cola_habilitada ? 'Envío automático habilitado' : 'Envío automático deshabilitado';
      indicadorCola.className = `chip ${datos.cola_habilitada ? 'chip-success' : 'chip-warning'}`;
      const hayFiltros = [...filtrosAplicados.values()].some(Boolean);
      el('documentos-anterior').disabled = pagina <= 1;
      el('documentos-siguiente').disabled = pagina >= paginas;
      if (tabla) tabla.destroy();
      tabla = new Tabulator('#documentos-tabla', {
        data: datos.resultados, layout: 'fitColumns', responsiveLayout: 'collapse',
        placeholder: datos.total === 0 && !hayFiltros
          ? 'Sin registros recibidos.'
          : 'No hay documentos que coincidan con los filtros.',
        columnDefaults: { formatter: texto, headerSort: false },
        columns: [
          { title: '', formatter: 'responsiveCollapse', width: 36, minWidth: 36, responsive: 0, resizable: false },
          { title: 'OC / Referencia', field: 'orden_compra', minWidth: 165, formatter: cell => {
            const doc = cell.getRow().getData();
            const referencia = nodo('div', doc.orden_compra || doc.referencia || '—');
            if (doc.orden_compra && doc.referencia) referencia.append(
              nodo('div', doc.referencia, 'break-words text-xs text-ink-muted'),
            );
            return referencia;
          } },
          { title: 'Cliente', field: 'cliente', minWidth: 170 },
          { title: 'Fecha', field: 'fecha', minWidth: 125 },
          { title: 'Ítems', field: 'items', minWidth: 70 },
          { title: 'Venta', field: 'total', minWidth: 100, formatter: cell => nodo('span', moneda(cell.getValue())) },
          { title: 'Operación', field: 'tipo', minWidth: 135,
            headerFilter: filtroCabeceraOperacion, headerFilterFunc: () => true },
          { title: 'Documento solicitado', field: 'documento', minWidth: 155,
            headerFilter: filtroCabeceraDocumento, headerFilterFunc: () => true },
          { title: 'Atención', field: 'atencion', minWidth: 110, formatter: cell =>
            nodo('span', cell.getValue() || '—') },
          { title: 'Tipo', field: 'tipo_creado', minWidth: 95, formatter: cell =>
            nodo('span', cell.getValue() ?? '—') },
          { title: 'Número I-NET', field: 'numero', minWidth: 120, formatter: cell =>
            nodo('span', cell.getValue() || '—') },
          { title: 'I-NET', field: 'estado_descripcion', minWidth: 135, formatter: cell => {
            const doc = cell.getRow().getData();
            const estado = nodo('div', '', 'flex flex-wrap items-center gap-2');
            estado.append(nodo('span', doc.estado_descripcion,
              `chip ${doc.estado === 'E' ? 'chip-success' : ['ER', 'RV'].includes(doc.estado) ? 'chip-danger' : 'chip-neutral'}`));
            if (doc.puede_enviar && !enviando.has(doc.uuid)) estado.append(boton('Enviar a I-NET…', () => confirmarEnvio(doc)));
            if (doc.puede_reintentar && !enviando.has(doc.uuid)) estado.append(boton('Reintentar…', () => confirmarEnvio(doc, true)));
            return estado;
          } },
          { title: 'Log', minWidth: 105, responsive: 0, formatter: cell => {
            const doc = cell.getRow().getData();
            const ver = boton('Ver log', () => mostrarDetalle(doc.uuid, 2));
            ver.setAttribute('aria-label', `Ver log I-NET de ${doc.referencia || doc.uuid}`);
            return ver;
          } },
          { title: 'Detalle', minWidth: 105, responsive: 0, formatter: cell => {
            const doc = cell.getRow().getData();
            return boton('Ver detalle', () => mostrarDetalle(doc.uuid));
          } },
        ],
      });
    } catch (error) {
      if (version !== secuencia) return;
      el('documentos-paginacion').textContent = 'No se pudo cargar';
      toast(error.message, 'error');
    } finally {
      if (version === secuencia) el('documentos-tabla').setAttribute('aria-busy', 'false');
    }
  }

  function configurarFechas() {
    if (fechasListas || !window.Litepicker) return;
    fechasListas = true;
    const picker = new window.Litepicker({
      element: el('documentos-rango'), singleMode: false, format: 'DD-MM-YYYY', lang: 'es-ES',
      setup(instance) {
        instance.on('selected', (desde, hasta) => {
          el('documentos-desde').value = desde.format('YYYY-MM-DD');
          el('documentos-hasta').value = hasta.format('YYYY-MM-DD');
          cargar();
        });
      },
    });
    el('documentos-limpiar-rango').addEventListener('click', () => {
      picker.clearSelection();
      el('documentos-desde').value = '';
      el('documentos-hasta').value = '';
      cargar();
    });
    el('documentos-rango-wrapper').hidden = false;
    el('documentos-fechas').hidden = true;
  }

  el('documentos-filtros').addEventListener('submit', event => { event.preventDefault(); cargar(); });
  el('documentos-filtros').addEventListener('change', () => cargar());
  el('documentos-busqueda').addEventListener('input', () => {
    secuencia++;
    window.clearTimeout(temporizador);
    temporizador = window.setTimeout(() => cargar(), 350);
  });
  el('documentos-anterior').addEventListener('click', () => cargar(pagina - 1, true));
  el('documentos-siguiente').addEventListener('click', () => cargar(pagina + 1, true));
  return { abrir() { configurarFechas(); return cargar(); } };
}
