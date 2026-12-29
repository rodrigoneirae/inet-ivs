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
  let condiciones = [];
  let vendedores = [];
  let boletas = [];
  let facturas = [];
  let bodegas = [];
  let metodosPago = {};
  let canales = [];
  let nombresCanales = {};
  let filasPago = [];
  let configActual = null;
  let guardando = false;
  let secuencia = 0;
  let opcionesCargadas = false;
  let opcionesPendientes = null;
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

  function canalActual() {
    return (el('canales-canal').value === '__manual__'
      ? el('canales-canal-manual').value : el('canales-canal').value).trim();
  }

  function mostrarCanalManual() {
    const manual = el('canales-canal').value === '__manual__';
    el('canales-canal-manual').hidden = !manual;
    el('canales-canal-manual').disabled = !manual;
    el('canales-canal-manual').required = manual;
    el('canales-canal-manual-etiqueta').hidden = !manual;
    mostrarMetodos();
  }

  function opcionesCanal(config) {
    const select = el('canales-canal');
    select.replaceChildren();
    const agregar = (valor, etiqueta) => {
      const opcion = document.createElement('option');
      opcion.value = valor;
      opcion.textContent = etiqueta;
      select.append(opcion);
    };
    agregar('', 'Selecciona un canal observado');
    for (const canal of canales) {
      const nombre = nombresCanales[canal] || canal;
      agregar(canal, nombre.toLowerCase() === canal.toLowerCase() ? canal : `${nombre} · ${canal}`);
    }
    const guardado = config?.canal || '';
    if (guardado && !canales.some(canal => canal.toLowerCase() === guardado.toLowerCase())) {
      agregar(guardado, `${guardado} · Configurado (sin pedidos recientes)`);
    }
    agregar('__manual__', 'Otro canal (escribir código)');
    select.value = guardado || '';
    el('canales-canal-manual').value = '';
    mostrarCanalManual();
  }

  function agregarMetodo(metodo = '', codigo = '') {
    const fila = document.createElement('div');
    fila.className = 'min-w-0 rounded-xl border border-line bg-surface-muted p-3';
    const etiqueta = document.createElement('label');
    etiqueta.className = 'field-label';
    etiqueta.textContent = 'Método de pago de la OC';
    const entrada = document.createElement('input');
    entrada.className = 'field';
    entrada.maxLength = 100;
    entrada.value = metodo;
    entrada.required = false;
    entrada.readOnly = Boolean(metodo);
    etiqueta.append(entrada);
    const pagoEtiqueta = document.createElement('label');
    const mercadoLibre = canalActual().toLowerCase() === 'mercado_livre';
    pagoEtiqueta.className = mercadoLibre ? 'hidden' : 'field-label mt-2';
    pagoEtiqueta.textContent = 'Código de forma de pago I-NET';
    pagoEtiqueta.hidden = mercadoLibre;
    const select = document.createElement('select');
    select.className = 'field';
    const vacio = document.createElement('option');
    vacio.value = '';
    vacio.textContent = 'Sin configurar (bloquea el envío)';
    select.append(vacio);
    for (const pago of pagos) {
      const opcion = document.createElement('option');
      opcion.value = String(pago.codigo);
      opcion.textContent = `${pago.codigo} · ${pago.nombre || 'Sin nombre'}`;
      select.append(opcion);
    }
    if (codigo !== '' && !pagos.some(pago => String(pago.codigo) === String(codigo))) {
      const opcion = document.createElement('option');
      opcion.value = String(codigo);
      opcion.textContent = `${codigo} · Valor guardado (no disponible en el catálogo)`;
      select.append(opcion);
    }
    select.value = String(codigo);
    pagoEtiqueta.append(select);
    fila.append(etiqueta, pagoEtiqueta);
    el('canales-metodos').append(fila);
    filasPago.push({ entrada, select });
  }

  function mostrarMetodos() {
    filasPago = [];
    el('canales-metodos').replaceChildren();
    const canal = canalActual().toLowerCase();
    const mercadoLibre = canal === 'mercado_livre';
    el('canales-pago-comun-contenedor').hidden = !mercadoLibre;
    el('canales-metodos-ayuda').textContent = canal === 'falabella'
      ? 'Configura el pago como TC. La referencia enviada a I-NET será la OC de Falabella (1 a 16 dígitos); CUPÓN usa una línea separada.'
      : mercadoLibre
        ? 'Todos los métodos observados en Mercado Libre usan el mismo código I-NET. La referencia de cada pago es la OC (1 a 16 dígitos).'
      : 'Configura cada método con su código I-NET. En Shopify solo TR es transferencia y no usa referencia; los demás se tratan como TC con la OC como referencia (1 a 16 dígitos).';
    const guardadas = configActual?.canal.toLowerCase() === canal ? configActual.formas_pago || {} : {};
    const observadas = metodosPago[canal] || [];
    const metodos = new Map();
    for (const metodo of [...observadas, ...Object.keys(guardadas)]) {
      metodos.set(metodo.toLowerCase(), metodo);
    }
    for (const [clave, metodo] of metodos) agregarMetodo(metodo, guardadas[clave] ?? '');
    if (!metodos.size) el('canales-metodos').textContent = 'Aún no hay métodos observados para este canal.';
    if (mercadoLibre) {
      const codigos = new Set(filasPago.map(({ select }) => select.value));
      const comun = codigos.size === 1 && !codigos.has('') ? [...codigos][0] : '';
      opciones('canales-pago-comun', [{ codigo: '', nombre: 'Selecciona un código para todos los métodos' }, ...pagos], comun);
    }
  }

  function editar(config = null) {
    editando = config?.uuid || null;
    configActual = config;
    opcionesCanal(config);
    opciones('canales-lista', listas, config?.lista_precio ?? generales.lista_precio);
    opciones('canales-cupon', [{ codigo: '', nombre: 'Sin configurar' }, ...pagos],
      config?.forma_pago_cupon ?? '');
    opciones('canales-condicion', [
      { codigo: '', nombre: `Usar condición general (${generales.condicion_venta ?? '0'})` },
      ...condiciones,
    ], config?.condicion_venta ?? '');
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

  async function cargarOpciones() {
    if (opcionesCargadas) return;
    if (opcionesPendientes) return opcionesPendientes;
    el('canales-catalogos-aviso').textContent = 'Cargando maestros y métodos de pago…';
    opcionesPendientes = (async () => {
      try {
        const opciones = { signal: typeof AbortSignal !== 'undefined' && AbortSignal.timeout
          ? AbortSignal.timeout(15000) : undefined };
        const datos = await (await request(`${ruta}?solo_opciones=1`, opciones)).json();
        listas = datos.listas_precio || [];
        pagos = datos.formas_pago || [];
        condiciones = datos.condiciones_venta || [];
        vendedores = datos.vendedores || [];
        boletas = datos.documentos_boleta || [];
        facturas = datos.documentos_factura || [];
        bodegas = datos.bodegas || [];
        metodosPago = datos.metodos_pago || {};
        canales = datos.canales || [];
        nombresCanales = datos.nombres_canales || {};
        el('canales-catalogos-aviso').textContent = datos.aviso_catalogos
          || (!listas.length || !pagos.length || !condiciones.length || !vendedores.length || !boletas.length || !facturas.length || !bodegas.length
            ? 'Uno de los maestros está vacío. Se conserva el valor configurado.' : '');
        opcionesCargadas = true;
        el('canales-guardar').disabled = false;
        tabla?.redraw?.(true);
        if (!guardando) editar(configActual);
      } catch (error) {
        el('canales-catalogos-aviso').textContent = 'No se cargaron los maestros. Vuelve a abrir esta sección para reintentar.';
        toast(error.name === 'TimeoutError' ? 'Tiempo de espera agotado al consultar maestros y métodos de pago.' : error.message, 'error');
      } finally {
        opcionesPendientes = null;
      }
    })();
    return opcionesPendientes;
  }

  async function cargar(siguiente = 1) {
    const version = ++secuencia;
    el('canales-tabla').setAttribute('aria-busy', 'true');
    try {
      const datos = await (await request(`${ruta}?solo_guardadas=1&pagina=${siguiente}`)).json();
      if (version !== secuencia) return;
      generales = datos.generales;
      pagina = datos.pagina;
      paginas = datos.paginas;
      el('canales-generales').textContent = `Valores generales de referencia: lista de precios ${generales.lista_precio} · condición de venta ${generales.condicion_venta ?? '0'} · vendedor ${generales.vendedor ?? '—'} · bodega ${generales.bodega ?? '—'} · sucursal ${generales.sucursal ?? '—'} · producto despacho ${generales.producto_despacho ?? '8030001'}. Sin una configuración activa y sus métodos de pago, no se envía a I-NET.`;
      el('canales-paginacion').textContent = `${datos.total} configuraciones · Página ${pagina} de ${paginas}`;
      el('canales-anterior').disabled = pagina <= 1;
      el('canales-siguiente').disabled = pagina >= paginas;
      if (tabla) tabla.destroy();
      tabla = new Tabulator(el('canales-tabla'), {
        data: datos.resultados, layout: 'fitColumns', responsiveLayout: 'collapse',
        placeholder: 'Sin configuraciones por canal. Se usan los valores generales.',
        columnDefaults: { headerSort: false, formatter: cell => texto(cell.getValue()) },
        columns: [
          { title: '', formatter: 'responsiveCollapse', width: 36, minWidth: 36, responsive: 0, headerSort: false },
          { title: 'Canal', field: 'canal', minWidth: 120 },
          { title: 'Lista de precios', field: 'lista_precio', minWidth: 105 },
          { title: 'Condición venta', field: 'condicion_venta', minWidth: 115,
            formatter: cell => texto(cell.getValue() ?? `General (${generales.condicion_venta ?? '0'})`) },
          { title: 'Métodos OC', field: 'formas_pago', minWidth: 220, variableHeight: true,
            formatter: cell => {
              const metodos = Object.entries(cell.getValue() || {});
              if (!metodos.length) return texto('Sin configurar');
              const grupos = new Map();
              for (const [metodo, codigo] of metodos) {
                const clave = String(codigo);
                if (!grupos.has(clave)) grupos.set(clave, []);
                grupos.get(clave).push(metodo);
              }
              const lista = document.createElement('div');
              lista.className = 'flex flex-col gap-1.5 whitespace-normal';
              for (const [codigo, nombres] of grupos) {
                const fila = document.createElement('div');
                fila.className = 'grid grid-cols-[minmax(0,1fr)_auto] items-start gap-2';
                const sonMercadoPago = nombres.length > 1
                  && nombres.every(metodo => /mercado pago/i.test(metodo));
                const etiqueta = sonMercadoPago
                  ? `Mercado Pago (${nombres.map(metodo => metodo.replace(/mercado pago/gi, '').trim()).join(' / ')})`
                  : nombres.map(metodo => metodo.trim().toLowerCase() === 'mercado pago checkout pro'
                    ? 'mercadopago' : metodo).join(' / ');
                const nombre = texto(etiqueta);
                nombre.className = 'min-w-0 break-words leading-snug';
                if (etiqueta !== nombres.join(' / ')) nombre.title = nombres.join(' / ');
                const valor = texto(codigo);
                valor.className = 'rounded-md bg-surface-muted px-1.5 py-0.5 text-xs font-semibold text-ink';
                fila.append(nombre, valor);
                lista.append(fila);
              }
              return lista;
            } },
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
            boton.disabled = !opcionesCargadas;
            boton.addEventListener('click', () => {
              if (guardando || !opcionesCargadas) return;
              editar(cell.getRow().getData());
              el('canales-canal').focus();
            });
            return boton;
          } },
        ],
      });
      if (!editando && !guardando) editar();
      await cargarOpciones();
    } catch (error) { toast(error.message, 'error'); }
    finally {
      if (version === secuencia) el('canales-tabla').setAttribute('aria-busy', 'false');
    }
  }

  el('config-canales-abrir').addEventListener('click', () => {
    el('configuracion-inicio').hidden = true;
    el('configuracion-canales-detalle').hidden = false;
    el('canales-guardar').disabled = !opcionesCargadas;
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
  el('canales-canal').addEventListener('change', mostrarCanalManual);
  el('canales-canal-manual').addEventListener('input', mostrarMetodos);
  el('canales-agregar-metodo').addEventListener('click', () => agregarMetodo());
  el('canales-anterior').addEventListener('click', () => cargar(pagina - 1));
  el('canales-siguiente').addEventListener('click', () => cargar(pagina + 1));
  el('canales-editor').addEventListener('submit', async event => {
    event.preventDefault();
    if (guardando || !opcionesCargadas) return;
    if (!canalActual()) {
      toast('Selecciona un canal o escribe su código original.', 'error');
      el('canales-canal').focus();
      return;
    }
    const codigoComun = canalActual().toLowerCase() === 'mercado_livre'
      ? el('canales-pago-comun').value : null;
    if (codigoComun !== null) {
      if (!codigoComun || !filasPago.length) {
        toast('Selecciona un código I-NET y al menos un método de Mercado Libre.', 'error');
        el('canales-pago-comun').focus();
        return;
      }
    }
    const formasPago = {};
    for (const { entrada, select } of filasPago) {
      const metodo = entrada.value.trim().toLowerCase();
      const codigo = codigoComun ?? select.value;
      if (!metodo || !codigo) continue;
      if (Object.hasOwn(formasPago, metodo)) {
        toast(`Método de pago duplicado: ${metodo}`, 'error');
        return;
      }
      formasPago[metodo] = Number(codigo);
    }
    const datos = {
      canal: canalActual(),
      lista_precio: el('canales-lista').value,
      formas_pago: JSON.stringify(formasPago),
      forma_pago_cupon: el('canales-cupon').value,
      condicion_venta: el('canales-condicion').value,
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
      el('canales-guardar').disabled = !opcionesCargadas;
    }
  });
}
