import { TabulatorFull as Tabulator } from 'tabulator-tables';

export function crearConfiguracionCanales({ request, post, toast }) {
  const el = id => document.getElementById(id);
  let tabla;
  let pagina = 1;
  let paginas = 1;
  let editando = null;
  let generales = { lista_precio: 1, forma_pago: 0 };
  let listas = [];
  let pagos = [];
  let vendedores = [];
  let boletas = [];
  let facturas = [];
  let bodegas = [];
  let guardando = false;
  let secuencia = 0;
  const ruta = '/api/v1/configuracion/canales-inet/';

  function texto(valor) {
    const span = document.createElement('span');
    span.textContent = String(valor ?? '—');
    return span;
  }

  function opciones(id, catalogo, valor) {
    const campo = el(id);
    campo.replaceChildren();
    for (const item of catalogo) {
      const opcion = document.createElement('option');
      opcion.value = String(item.codigo);
      opcion.textContent = `${item.codigo} · ${item.nombre || 'Sin nombre'}`;
      campo.append(opcion);
    }
    if (!catalogo.some(item => String(item.codigo) === String(valor))) {
      const opcion = document.createElement('option');
      opcion.value = String(valor);
      opcion.textContent = `${valor} · Valor configurado (no disponible en el catálogo)`;
      campo.append(opcion);
    }
    campo.value = String(valor);
  }

  function editar(config = null) {
    editando = config?.uuid || null;
    el('canales-canal').value = config?.canal || '';
    opciones('canales-lista', listas, config?.lista_precio ?? generales.lista_precio);
    opciones('canales-pago', pagos, config?.forma_pago ?? generales.forma_pago);
    opciones('canales-cupon', [{ codigo: '', nombre: 'Sin configurar' }, ...pagos],
      config?.forma_pago_cupon ?? '');
    opciones('canales-vendedor', [
      { codigo: '', nombre: `Usar vendedor general (${generales.vendedor ?? '—'})` },
      ...vendedores,
    ], config?.vendedor ?? '');
    opciones('canales-documento-boleta', [{ codigo: '', nombre: 'Usar reglas actuales' }, ...boletas],
      config?.documento_boleta ?? '');
    opciones('canales-documento-factura', [{ codigo: '', nombre: 'Usar reglas actuales' }, ...facturas],
      config?.documento_factura ?? '');
    opciones('canales-bodega', [
      { codigo: '', nombre: `Usar bodega general (${generales.bodega ?? '—'})` },
      ...bodegas.map(bodega => ({ ...bodega, nombre: `${bodega.nombre} · Sucursal ${bodega.sucursal ?? 'sin asignar'}` })),
    ], config?.bodega ?? '');
    mostrarSucursal(config?.sucursal);
    el('canales-producto-despacho').value = config?.producto_despacho || '';
    el('canales-producto-despacho').placeholder = `Usar código general (${generales.producto_despacho ?? '8030001'})`;
    el('canales-modo-cliente').value = config?.modo_cliente || 'actual';
    el('canales-boleta-si-falta-tipo').checked = config?.boleta_si_falta_tipo ?? false;
    el('canales-activa').checked = config?.activa ?? true;
    el('canales-editor-titulo').textContent = config ? 'Editar configuración' : 'Agregar configuración';
    el('canales-cancelar').hidden = !config;
  }

  function mostrarSucursal(guardada = null) {
    const codigo = el('canales-bodega').value;
    const sucursal = codigo === '' ? generales.sucursal
      : bodegas.find(bodega => String(bodega.codigo) === codigo)?.sucursal ?? guardada;
    el('canales-bodega-sucursal').textContent = `Sucursal de la atención: ${sucursal ?? 'sin asignar'}. Se valida con la lista de precios al guardar.`;
  }

  async function cargar(siguiente = 1) {
    const version = ++secuencia;
    el('canales-tabla').setAttribute('aria-busy', 'true');
    try {
      const datos = await (await request(`${ruta}?pagina=${siguiente}`)).json();
      if (version !== secuencia) return;
      generales = datos.generales;
      listas = datos.listas_precio || [];
      pagos = datos.formas_pago || [];
      vendedores = datos.vendedores || [];
      boletas = datos.documentos_boleta || [];
      facturas = datos.documentos_factura || [];
      bodegas = datos.bodegas || [];
      el('canales-catalogos-aviso').textContent = datos.aviso_catalogos
        || (!listas.length || !pagos.length || !vendedores.length || !boletas.length || !facturas.length || !bodegas.length
          ? 'Uno de los maestros está vacío. Se conserva el valor configurado.' : '');
      pagina = datos.pagina;
      paginas = datos.paginas;
      el('canales-generales').textContent = `Valores generales: lista de precios ${generales.lista_precio} · forma de pago ${generales.forma_pago} · vendedor ${generales.vendedor ?? '—'} · bodega ${generales.bodega ?? '—'} · sucursal ${generales.sucursal ?? '—'} · producto despacho ${generales.producto_despacho ?? '8030001'}. Se usan cuando el canal no tiene una configuración activa. La forma de pago se aplica a la recaudación de boletas y facturas.`;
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
          { title: 'Pago CUPÓN', field: 'forma_pago_cupon', minWidth: 105,
            formatter: cell => texto(cell.getValue() ?? 'Sin configurar') },
          { title: 'Vendedor', field: 'vendedor', minWidth: 120,
            formatter: cell => texto(cell.getValue() ?? `General (${generales.vendedor ?? '—'})`) },
          { title: 'Doc. boleta', field: 'documento_boleta', minWidth: 110,
            formatter: cell => texto(cell.getValue() ?? 'Reglas actuales') },
          { title: 'Doc. factura', field: 'documento_factura', minWidth: 110,
            formatter: cell => texto(cell.getValue() ?? 'Reglas actuales') },
          { title: 'Bodega', field: 'bodega', minWidth: 100,
            formatter: cell => texto(cell.getValue() ?? 'General') },
          { title: 'Sucursal', field: 'sucursal', minWidth: 100,
            formatter: cell => texto(cell.getValue() ?? 'General') },
          { title: 'Despacho', field: 'producto_despacho', minWidth: 100,
            formatter: cell => texto(cell.getValue() || `General (${generales.producto_despacho ?? '8030001'})`) },
          { title: 'Cliente', field: 'modo_cliente', minWidth: 100 },
          { title: 'Boleta si falta tipo', field: 'boleta_si_falta_tipo', minWidth: 110,
            formatter: cell => texto(cell.getValue() ? 'Sí' : 'No') },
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
  el('canales-bodega').addEventListener('change', () => mostrarSucursal());
  el('canales-anterior').addEventListener('click', () => cargar(pagina - 1));
  el('canales-siguiente').addEventListener('click', () => cargar(pagina + 1));
  el('canales-editor').addEventListener('submit', async event => {
    event.preventDefault();
    if (guardando) return;
    const datos = {
      canal: el('canales-canal').value,
      lista_precio: el('canales-lista').value,
      forma_pago: el('canales-pago').value,
      forma_pago_cupon: el('canales-cupon').value,
      vendedor: el('canales-vendedor').value,
      documento_boleta: el('canales-documento-boleta').value,
      documento_factura: el('canales-documento-factura').value,
      bodega: el('canales-bodega').value,
      producto_despacho: el('canales-producto-despacho').value,
      modo_cliente: el('canales-modo-cliente').value,
      boleta_si_falta_tipo: el('canales-boleta-si-falta-tipo').checked ? 'true' : '',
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
