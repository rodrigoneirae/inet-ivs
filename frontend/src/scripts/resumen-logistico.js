import { TabulatorFull as Tabulator } from 'tabulator-tables';
import { paginasVisibles } from './paginas-logistico.js';

export function crearResumenLogistico({ request, toast, guardarArchivo, apiUrl }) {
  const el = id => document.getElementById(id);
  let tabla;
  let pagina = 1;
  let paginas = 1;
  let solicitud = 0;

  function mostrarPaginas() {
    const botones = el('logistico-numeros');
    botones.replaceChildren();
    for (const numero of paginasVisibles(pagina, paginas)) {
      const boton = document.createElement('button');
      boton.type = 'button';
      boton.className = `btn btn-sm min-w-10 shrink-0 ${numero === pagina ? 'btn-primary' : 'btn-secondary'}`;
      boton.textContent = String(numero);
      boton.setAttribute('aria-label', `Ir a la página ${numero}`);
      if (numero === pagina) boton.setAttribute('aria-current', 'page');
      boton.addEventListener('click', () => { if (numero !== pagina) cargar(numero); });
      botones.append(boton);
    }
    el('logistico-pagina').textContent = `Página ${pagina} de ${paginas}`;
    el('logistico-anterior').disabled = pagina <= 1;
    el('logistico-siguiente').disabled = pagina >= paginas;
  }

  function pdf(cell) {
    const fila = cell.getRow().getData();
    if (!fila.pdf_url) return document.createTextNode('—');
    const enlace = document.createElement('a');
    enlace.href = new URL(apiUrl(fila.pdf_url), window.location.href).href;
    enlace.target = '_blank';
    enlace.rel = 'noopener noreferrer';
    enlace.className = 'text-primary underline underline-offset-2 hover:text-primary-ink focus-visible:outline-2 focus-visible:outline-offset-2';
    enlace.textContent = enlace.href;
    enlace.setAttribute('aria-label', `Abrir PDF DTE del folio ${fila.folio_sii} en nueva pestaña`);
    return enlace;
  }

  function inicializar() {
    if (tabla) return;
    tabla = new Tabulator('#logistico-tabla', {
      layout: 'fitData',
      responsiveLayout: false,
      placeholder: 'No hay atenciones con folio SII en el período.',
      columns: [
        { title: 'Fecha', field: 'fecha' },
        { title: 'Canal', field: 'canal' },
        { title: 'Cliente', field: 'cliente' },
        { title: 'OC', field: 'oc' },
        { title: 'Atención', field: 'atencion', sorter: 'number' },
        { title: 'Folio SII', field: 'folio_sii' },
        { title: 'Tipo doc.', field: 'documento' },
        { title: 'Despacho', field: 'despacho', headerFilter: 'list',
          headerFilterParams: { valuesLookup: true, clearable: true } },
        { title: 'Dirección', field: 'direccion' },
        { title: 'Teléfono', field: 'telefono' },
        { title: 'Ítems', field: 'items' },
        { title: 'PDF', field: 'pdf_url', formatter: pdf, headerSort: false, minWidth: 260 },
      ],
    });
    const hoy = new Date();
    const inicio = new Date(hoy);
    inicio.setDate(inicio.getDate() - 15);
    const local = fecha => `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(2, '0')}-${String(fecha.getDate()).padStart(2, '0')}`;
    el('logistico-desde').value = local(inicio);
    el('logistico-hasta').value = local(hoy);
    if (window.Litepicker) {
      let inicializando = true;
      const picker = new window.Litepicker({
        element: el('logistico-rango'), singleMode: false, format: 'DD-MM-YYYY', lang: 'es-ES',
        setup(instance) {
          instance.on('selected', (desde, hasta) => {
            el('logistico-desde').value = desde.format('YYYY-MM-DD');
            el('logistico-hasta').value = hasta.format('YYYY-MM-DD');
            if (!inicializando) cargar(1);
          });
        },
      });
      picker.setDateRange(new Date(`${local(inicio)}T12:00:00`), new Date(`${local(hoy)}T12:00:00`));
      inicializando = false;
      el('logistico-rango-wrapper').hidden = false;
      el('logistico-fechas').hidden = true;
    }
    el('logistico-filtros').addEventListener('submit', event => {
      event.preventDefault();
      cargar(1);
    });
    el('logistico-busqueda').addEventListener('input', event => {
      const valor = event.target.value.trim().toLocaleLowerCase();
      if (valor) tabla.setFilter(datos => Object.values(datos).some(campo => String(campo ?? '').toLocaleLowerCase().includes(valor)));
      else tabla.clearFilter();
    });
    el('logistico-anterior').addEventListener('click', () => cargar(pagina - 1));
    el('logistico-siguiente').addEventListener('click', () => { if (pagina < paginas) cargar(pagina + 1); });
    el('logistico-exportar').addEventListener('click', async () => {
      if (!tabla.getData().length) return toast('No hay registros para descargar.', 'error');
      const boton = el('logistico-exportar');
      boton.disabled = true;
      try {
        const parametros = new URLSearchParams({
          desde: el('logistico-desde').value, hasta: el('logistico-hasta').value,
          pagina: String(pagina),
        });
        const respuesta = await request(`/api/v1/ecommerce/resumen-logistico/exportar/?${parametros}`);
        const resultado = await guardarArchivo(`resumen-logistico-pagina-${pagina}.xlsx`, await respuesta.blob());
        if (!resultado.cancelado) toast('Excel descargado.', 'success');
      } catch (error) {
        toast(error.message, 'error');
      } finally {
        boton.disabled = false;
      }
    });
  }

  async function cargar(destino) {
    if (destino < 1 || !el('logistico-filtros').reportValidity()) return;
    const desde = el('logistico-desde').value;
    const hasta = el('logistico-hasta').value;
    const dias = Math.round((new Date(`${hasta}T12:00:00`) - new Date(`${desde}T12:00:00`)) / 86400000);
    if (dias < 0 || dias > 92) return toast('Selecciona un período de hasta 93 días.', 'error');
    const actual = ++solicitud;
    el('logistico-estado').textContent = 'Cargando…';
    try {
      const parametros = new URLSearchParams({ desde, hasta, pagina: String(destino) });
      const datos = await (await request(`/api/v1/ecommerce/resumen-logistico/?${parametros}`)).json();
      if (actual !== solicitud) return;
      pagina = datos.pagina;
      paginas = datos.paginas;
      tabla.replaceData(datos.resultados);
      el('logistico-busqueda').dispatchEvent(new Event('input'));
      el('logistico-estado').textContent = `${datos.resultados.length} atenciones en esta página`;
      mostrarPaginas();
    } catch (error) {
      if (actual !== solicitud) return;
      el('logistico-estado').textContent = 'No fue posible cargar el resumen.';
      toast(error.message, 'error');
    }
  }

  return { abrir() { inicializar(); cargar(1); } };
}
