import { TabulatorFull as Tabulator } from 'tabulator-tables';

export function crearConfiguracionShopify({ request, post, toast }) {
  const el = id => document.getElementById(id);
  const ruta = '/api/v1/shopify/configuracion/tiendas/';
  let tiendas = [];
  let grupos = [];
  let tabla = null;
  let editando = null;
  let guardando = false;

  function texto(valor) {
    const span = document.createElement('span');
    span.textContent = String(valor ?? '—');
    return span;
  }

  function seleccionGrupos(campo, seleccionados) {
    const destino = el(`config-shopify-${campo}`);
    destino.replaceChildren();
    if (!grupos.length) {
      destino.textContent = 'No hay perfiles disponibles. Créalos en Usuarios y perfiles.';
      return;
    }
    for (const nombre of grupos) {
      const etiqueta = document.createElement('label');
      etiqueta.className = 'flex cursor-pointer items-center gap-2 text-sm text-ink';
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.name = campo;
      checkbox.value = nombre;
      checkbox.checked = seleccionados.includes(nombre);
      checkbox.className = 'accent-primary';
      const texto = document.createElement('span');
      texto.textContent = nombre;
      etiqueta.append(checkbox, texto);
      destino.append(etiqueta);
    }
  }

  function editar(tienda = null) {
    editando = tienda?.uuid || null;
    const form = el('config-shopify-form');
    form.reset();
    el('config-shopify-nombre').value = tienda?.nombre || '';
    el('config-shopify-dominio').value = tienda?.dominio || '';
    el('config-shopify-namespace').value = tienda?.namespace_entrega || '';
    el('config-shopify-namespace').readOnly = Boolean(tienda);
    el('config-shopify-client-id').value = tienda?.client_id || '';
    el('config-shopify-credencial').value = '';
    el('config-shopify-credencial').required = !tienda;
    el('config-shopify-activa').checked = tienda?.activa ?? true;
    seleccionGrupos('grupos-consulta', tienda?.grupos_consulta || []);
    seleccionGrupos('grupos-operacion', tienda?.grupos_operacion || []);
    el('config-shopify-editor-titulo').textContent = tienda ? `Editar ${tienda.nombre}` : 'Agregar tienda Shopify';
    form.hidden = false;
    el('config-shopify-nombre').focus();
  }

  function cerrarEditor() {
    const form = el('config-shopify-form');
    form.reset();
    form.hidden = true;
    editando = null;
    el('config-shopify-nueva').focus();
  }

  async function cargar() {
    el('config-shopify-tabla').setAttribute('aria-busy', 'true');
    try {
      const datos = await (await request(ruta)).json();
      tiendas = datos.tiendas || [];
      grupos = datos.grupos || [];
      if (tabla) tabla.destroy();
      tabla = new Tabulator(el('config-shopify-tabla'), {
        data: tiendas, layout: 'fitColumns', responsiveLayout: 'collapse',
        pagination: true, paginationSize: 10,
        placeholder: 'Todavía no hay tiendas Shopify registradas.',
        columnDefaults: { formatter: celda => texto(celda.getValue()) },
        columns: [
          { title: 'Tienda', field: 'nombre', minWidth: 150 },
          { title: 'Dominio', field: 'dominio', minWidth: 180 },
          { title: 'Estado', field: 'activa', minWidth: 100, formatter: celda => {
            const insignia = document.createElement('span');
            insignia.className = celda.getValue() ? 'chip chip-success' : 'chip chip-neutral';
            insignia.textContent = celda.getValue() ? 'Activa' : 'Inactiva';
            return insignia;
          } },
          { title: 'Consulta', field: 'grupos_consulta', minWidth: 140,
            formatter: celda => texto((celda.getValue() || []).join(', ') || 'Sin perfiles') },
          { title: 'Operación', field: 'grupos_operacion', minWidth: 140,
            formatter: celda => texto((celda.getValue() || []).join(', ') || 'Sin perfiles') },
          { title: 'Acciones', minWidth: 90, formatter: celda => {
            const boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'btn btn-secondary btn-sm';
            boton.textContent = 'Editar';
            boton.addEventListener('click', () => editar(celda.getRow().getData()));
            return boton;
          } },
        ],
      });
    } catch (error) { toast(error.message, 'error'); }
    finally { el('config-shopify-tabla').setAttribute('aria-busy', 'false'); }
  }

  async function guardar(evento) {
    evento.preventDefault();
    if (guardando) return;
    guardando = true;
    const boton = el('config-shopify-guardar');
    boton.disabled = true;
    try {
      const destino = editando ? `${ruta}${editando}/` : `${ruta}nueva/`;
      const resultado = await post(destino, new FormData(evento.currentTarget));
      cerrarEditor();
      toast(resultado.mensaje, 'success');
      await cargar();
    } catch (error) { toast(error.message, 'error'); }
    finally { guardando = false; boton.disabled = false; }
  }

  function abrir() {
    el('configuracion-inicio').hidden = true;
    el('configuracion-shopify-detalle').hidden = false;
    return cargar();
  }
  el('config-shopify-abrir').addEventListener('click', abrir);
  el('config-shopify-volver').addEventListener('click', () => {
    cerrarEditor();
    el('configuracion-shopify-detalle').hidden = true;
    el('configuracion-inicio').hidden = false;
    el('config-shopify-abrir').focus();
  });
  el('config-shopify-nueva').addEventListener('click', () => editar());
  el('config-shopify-cancelar').addEventListener('click', cerrarEditor);
  el('config-shopify-form').addEventListener('submit', guardar);

  return { abrir };
}
