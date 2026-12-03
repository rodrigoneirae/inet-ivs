import { TabulatorFull as Tabulator } from 'tabulator-tables';

export function crearConfiguracionCanales({ request, post, toast }) {
  const el = id => document.getElementById(id);
  let tabla;
  let pagina = 1;
  let paginas = 1;
  let editando = null;
  let generales = { lista_precio: 1, forma_pago: 0 };
  let guardando = false;
  let secuencia = 0;
  const ruta = '/api/v1/configuracion/canales-inet/';

  function texto(valor) {
    const span = document.createElement('span');
    span.textContent = String(valor ?? '—');
    return span;
  }

  function editar(config = null) {
    editando = config?.uuid || null;
    el('canales-canal').value = config?.canal || '';
    el('canales-lista').value = String(config?.lista_precio ?? generales.lista_precio);
    el('canales-pago').value = String(config?.forma_pago ?? generales.forma_pago);
    el('canales-activa').checked = config?.activa ?? true;
    el('canales-editor-titulo').textContent = config ? 'Editar configuración' : 'Agregar configuración';
    el('canales-cancelar').hidden = !config;
  }

  async function cargar(siguiente = 1) {
    const version = ++secuencia;
    el('canales-tabla').setAttribute('aria-busy', 'true');
    try {
      const datos = await (await request(`${ruta}?pagina=${siguiente}`)).json();
      if (version !== secuencia) return;
      generales = datos.generales;
      pagina = datos.pagina;
      paginas = datos.paginas;
      el('canales-generales').textContent = `Valores generales: lista de precios ${generales.lista_precio} · forma de pago ${generales.forma_pago}. Se usan cuando el canal no tiene una configuración activa. La forma de pago se aplica a la recaudación de boletas y facturas.`;
      el('canales-paginacion').textContent = `${datos.total} configuraciones · Página ${pagina} de ${paginas}`;
      el('canales-anterior').disabled = pagina <= 1;
      el('canales-siguiente').disabled = pagina >= paginas;
      el('canales-opciones').replaceChildren();
      for (const canal of datos.canales) {
        const opcion = document.createElement('option');
        opcion.value = canal;
        el('canales-opciones').append(opcion);
      }
      if (tabla) tabla.destroy();
      tabla = new Tabulator(el('canales-tabla'), {
        data: datos.resultados, layout: 'fitColumns', responsiveLayout: 'collapse',
        placeholder: 'Sin configuraciones por canal. Se usan los valores generales.',
        columnDefaults: { headerSort: false, formatter: cell => texto(cell.getValue()) },
        columns: [
          { title: '', formatter: 'responsiveCollapse', width: 36, minWidth: 36, responsive: 0, headerSort: false },
          { title: 'Canal', field: 'canal', minWidth: 120 },
          { title: 'Lista de precios', field: 'lista_precio', minWidth: 105 },
          { title: 'Forma de pago', field: 'forma_pago', minWidth: 105 },
          { title: 'Estado', field: 'activa', minWidth: 105,
            formatter: cell => texto(cell.getValue() ? 'Activa' : 'Usa generales') },
          { title: 'Acciones', minWidth: 90, responsive: 0, formatter: cell => {
            const boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'btn btn-secondary btn-sm';
            boton.textContent = 'Editar';
            boton.addEventListener('click', () => {
              if (guardando) return;
              editar(cell.getRow().getData());
              el('canales-canal').focus();
            });
            return boton;
          } },
        ],
      });
      if (!editando && !guardando) editar();
    } catch (error) { toast(error.message, 'error'); }
    finally {
      if (version === secuencia) el('canales-tabla').setAttribute('aria-busy', 'false');
    }
  }

  el('config-canales-abrir').addEventListener('click', () => {
    el('configuracion-inicio').hidden = true;
    el('configuracion-canales-detalle').hidden = false;
    return cargar();
  });
  el('config-canales-volver').addEventListener('click', () => {
    el('configuracion-canales-detalle').hidden = true;
    el('configuracion-inicio').hidden = false;
    el('config-canales-abrir').focus();
  });
  el('canales-cancelar').addEventListener('click', () => {
    if (!guardando) editar();
  });
  el('canales-anterior').addEventListener('click', () => cargar(pagina - 1));
  el('canales-siguiente').addEventListener('click', () => cargar(pagina + 1));
  el('canales-editor').addEventListener('submit', async event => {
    event.preventDefault();
    if (guardando) return;
    const datos = {
      canal: el('canales-canal').value,
      lista_precio: el('canales-lista').value,
      forma_pago: el('canales-pago').value,
      activa: el('canales-activa').checked ? 'true' : '',
    };
    guardando = true;
    el('canales-guardar').disabled = true;
    try {
      const respuesta = await post(editando ? `${ruta}${editando}/` : ruta, datos);
      toast(respuesta.mensaje, 'success');
      editar();
      await cargar(pagina);
    } catch (error) { toast(error.message, 'error'); }
    finally {
      guardando = false;
      el('canales-guardar').disabled = false;
    }
  });
}
