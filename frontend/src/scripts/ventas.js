import { TabulatorFull as Tabulator } from 'tabulator-tables';

export function crearPanelVentas({ request, toast, guardarArchivo }) {
  const el = id => document.getElementById(id);
  let tabla;
  let pagina = 1;
  let secuencia = 0;
  let documentoFiltro = '';
  let selectorDocumento;

  function filtroDocumento() {
    const contenedor = document.createElement('div');
    contenedor.className = 'flex w-full min-w-0 flex-col gap-1';
    const etiqueta = document.createElement('span');
    etiqueta.textContent = 'Documento';
    etiqueta.className = 'block';
    const selector = document.createElement('select');
    selector.className = 'field block w-full min-w-0 font-normal normal-case tracking-normal';
    selector.setAttribute('aria-label', 'Filtrar por tipo de documento');
    selector.disabled = true;
    selector.add(new Option('Cargando tipos…', ''));
    selectorDocumento = selector;
    selector.addEventListener('change', () => {
      documentoFiltro = selector.value;
      cargar(1);
    });
    for (const evento of ['click', 'pointerdown', 'keydown']) {
      selector.addEventListener(evento, event => event.stopPropagation());
    }
    contenedor.append(etiqueta, selector);
    return contenedor;
  }

  async function cargarDocumentos() {
    try {
      const datos = await (await request('/api/v1/informat/ventas/documentos/')).json();
      selectorDocumento.replaceChildren(new Option('Todos los documentos', ''));
      for (const documento of datos.documentos) {
        selectorDocumento.add(new Option(
          `${documento.nombre} (${documento.codigo})`, String(documento.codigo),
        ));
      }
      selectorDocumento.value = documentoFiltro;
      selectorDocumento.disabled = false;
    } catch (error) {
      selectorDocumento.replaceChildren(new Option('Tipos no disponibles', ''));
      toast(error.message, 'error');
    }
  }

  function botonPdf(cell) {
    const venta = cell.getRow().getData();
    const contenedor = document.createElement('span');
    contenedor.className = 'inline-flex flex-wrap gap-1';
    function agregarBoton(texto, descripcion, ruta, nombre) {
      const boton = document.createElement('button');
      boton.type = 'button';
      boton.className = 'btn btn-secondary btn-sm';
      boton.textContent = texto;
      boton.setAttribute('aria-label', descripcion);
      boton.addEventListener('click', async () => {
        boton.disabled = true;
        try {
          const respuesta = await request(ruta);
          const guardado = await guardarArchivo(nombre, await respuesta.blob());
          if (!guardado.cancelado) toast('PDF descargado.', 'success');
        } catch (error) {
          toast(error.message, 'error');
        } finally {
          boton.disabled = false;
        }
      });
      contenedor.append(boton);
    }
    if (venta.folio_sii && venta.tipo_sii) {
      const parametros = new URLSearchParams({
        tipo_doc: String(venta.tipo_sii), folio: String(venta.folio_sii),
      });
      agregarBoton('PDF DTE', `Buscar PDF DTE del folio SII ${venta.folio_sii}`,
        `/api/v1/dte-pdf/nc/?${parametros}`,
        `DTE_${venta.tipo_sii}_${venta.folio_sii}.pdf`);
    }
    if (venta.public_id) {
      agregarBoton('Copia PDF',
        `Descargar copia de consulta de la atención ${venta.atencion} (no es un DTE)`,
        `/api/v1/informat/ventas/${encodeURIComponent(venta.public_id)}/pedido/pdf/`,
        `Atencion_${venta.atencion}_${venta.tipo}.pdf`);
    }
    return contenedor.childNodes.length ? contenedor : document.createTextNode('—');
  }

  function enlaceAtencion(cell) {
    const venta = cell.getRow().getData();
    if (!venta.public_id) return document.createTextNode(String(venta.atencion ?? '—'));
    const enlace = document.createElement('a');
    enlace.href = `/ventas/atencion/?id=${encodeURIComponent(venta.public_id)}`;
    enlace.target = '_blank';
    enlace.rel = 'noopener noreferrer';
    enlace.className = 'btn btn-secondary btn-sm';
    enlace.textContent = String(venta.atencion);
    enlace.setAttribute('aria-label', `Ver atención ${venta.atencion} en una pantalla nueva`);
    return enlace;
  }

  function inicializar() {
    if (tabla) return;
    tabla = new Tabulator('#ventas-tabla', {
      layout: 'fitDataStretch',
      responsiveLayout: 'collapse',
      placeholder: 'No se encontraron pedidos para estos filtros.',
      columns: [
        { title: 'Tipo', field: 'tipo' },
        { title: 'Pedido', field: 'pedido', sorter: 'number' },
        { title: 'N.º documento', field: 'numero_documento', sorter: 'number' },
        { title: 'Doc. referencia', field: 'documento_referencia', sorter: 'number' },
        { title: 'Atención', field: 'atencion', sorter: 'number', formatter: enlaceAtencion },
        { title: 'OC', field: 'oc' },
        { title: 'Documento', field: 'documento', minWidth: 220,
          titleFormatter: filtroDocumento, headerSort: false },
        { title: 'Estado', field: 'estado' },
        { title: 'Fecha', field: 'fecha' },
        { title: 'Ingreso', field: 'ingreso' },
        { title: 'Cliente', field: 'cliente_codigo' },
        { title: 'Suc.', field: 'sucursal' },
        { title: 'Nombre', field: 'cliente' },
        { title: 'Vendedor', field: 'vendedor' },
        { title: 'Folio SII', field: 'folio_sii', formatter: cell => cell.getValue() || '—' },
        { title: 'PDF', field: 'tipo_sii', formatter: botonPdf, headerSort: false },
      ],
    });
    const form = el('ventas-filtros');
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      cargar(1);
    });
    cargarDocumentos();
    el('ventas-anterior').addEventListener('click', () => cargar(pagina - 1));
    el('ventas-siguiente').addEventListener('click', () => cargar(pagina + 1));
    const hoy = new Date();
    const reciente = new Date(hoy);
    reciente.setDate(reciente.getDate() - 30);
    const fechaLocal = fecha => `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(2, '0')}-${String(fecha.getDate()).padStart(2, '0')}`;
    el('ventas-hasta').value = fechaLocal(hoy);
    el('ventas-desde').value = fechaLocal(reciente);
    if (window.Litepicker) {
      let inicializando = true;
      const picker = new window.Litepicker({
        element: el('ventas-rango'), singleMode: false, format: 'DD-MM-YYYY', lang: 'es-ES',
        setup(instance) {
          instance.on('selected', (desde, hasta) => {
            el('ventas-desde').value = desde.format('YYYY-MM-DD');
            el('ventas-hasta').value = hasta.format('YYYY-MM-DD');
            if (!inicializando) cargar(1);
          });
        },
      });
      picker.setDateRange(
        new Date(`${el('ventas-desde').value}T12:00:00`),
        new Date(`${el('ventas-hasta').value}T12:00:00`),
      );
      inicializando = false;
      el('ventas-rango-wrapper').hidden = false;
      el('ventas-fechas').hidden = true;
    }
  }

  async function cargar(destino) {
    if (destino < 1) return;
    const id = ++secuencia;
    const params = new URLSearchParams(new FormData(el('ventas-filtros')));
    params.set('pagina', String(destino));
    params.set('documento', documentoFiltro);
    el('ventas-tabla').setAttribute('aria-busy', 'true');
    el('ventas-pagina').textContent = 'Consultando…';
    try {
      const datos = await (await request(`/api/v1/informat/ventas/?${params}`)).json();
      if (id !== secuencia) return;
      pagina = datos.pagina;
      tabla.setData(datos.ventas);
      el('ventas-pagina').textContent = `Página ${pagina} · ${datos.ventas.length} pedidos`;
      el('ventas-anterior').disabled = pagina <= 1;
      el('ventas-siguiente').disabled = !datos.hay_mas;
    } catch (error) {
      if (id !== secuencia) return;
      el('ventas-pagina').textContent = 'No disponible';
      toast(error.message, 'error');
    } finally {
      if (id === secuencia) el('ventas-tabla').setAttribute('aria-busy', 'false');
    }
  }

  return { abrir() { inicializar(); cargar(1); } };
}
