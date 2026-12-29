import logging
from uuid import UUID

from django.core.paginator import Paginator
from django.db import DatabaseError, IntegrityError, transaction
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from modulo.informat.services.catalogos_comerciales import consultar_catalogos_comerciales

from ..forms.configuracion_canales import ConfiguracionCanalInetForm
from ..models import ConfiguracionCanalInet, Pedido
from ..services.configuracion_canales import parametros_generales
from ..services.importes_inet import ImportePedidoError
from ..services.canales import codigo_canal, con_canal, nombre_canal

logger = logging.getLogger(__name__)


def _autorizar(request: HttpRequest) -> JsonResponse | None:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.administrar_canales_inet'):
        return JsonResponse({'error': 'No tienes permiso para configurar canales I-NET.'}, status=403)
    return None


@require_http_methods(['GET', 'POST'])
@never_cache
def configuraciones(request: HttpRequest) -> JsonResponse:
    if (error := _autorizar(request)) is not None:
        return error
    if request.method == 'POST':
        return _guardar(request)
    if request.GET.get('solo_opciones') == '1':
        return JsonResponse(_opciones())
    pagina = Paginator(ConfiguracionCanalInet.objects.all(), 50).get_page(request.GET.get('pagina'))
    try:
        generales = parametros_generales()
    except ImportePedidoError:
        return JsonResponse({'error': 'La configuración comercial general es inválida.'}, status=503)
    resultado = {
        'resultados': [{'uuid': str(config.uuid), 'canal': config.canal,
                        'lista_precio': config.lista_precio, 'forma_pago': config.forma_pago,
                         'forma_pago_cupon': config.forma_pago_cupon, 'formas_pago': config.formas_pago,
                         'condicion_venta': config.condicion_venta,
                        'vendedor': config.vendedor, 'documento_boleta': config.documento_boleta,
                        'documento_factura': config.documento_factura,
                        'producto_despacho': config.producto_despacho,
                        'modo_cliente': config.modo_cliente,
                        'boleta_si_falta_tipo': config.boleta_si_falta_tipo,
                        'bodega': config.bodega, 'sucursal': config.sucursal,
                        'activa': config.activa} for config in pagina],
        'pagina': pagina.number, 'paginas': pagina.paginator.num_pages,
        'total': pagina.paginator.count,
         'generales': {'lista_precio': generales.lista_precio, 'forma_pago': generales.forma_pago,
                       'condicion_venta': generales.condicion_venta,
                      'vendedor': generales.vendedor, 'bodega': generales.bodega,
                      'sucursal': generales.sucursal,
                      'producto_despacho': generales.producto_despacho},
    }
    if request.GET.get('solo_guardadas') != '1':
        resultado.update(_opciones())
    return JsonResponse(resultado)


def _opciones() -> dict:
    """Consulta sugerencias y maestros sin bloquear la lectura de filas guardadas."""
    aviso_catalogos = ''
    try:
        catalogos = consultar_catalogos_comerciales()
    except DatabaseError:
        logger.warning('No se pudieron consultar los maestros comerciales de I-NET.')
        catalogos = {'listas_precio': [], 'formas_pago': [], 'condiciones_venta': [], 'vendedores': [],
                     'documentos_boleta': [], 'documentos_factura': [], 'bodegas': []}
        aviso_catalogos = 'No se pudieron cargar los maestros comerciales de I-NET. Vuelve a abrir esta sección para reintentar.'
    canales = list(con_canal(Pedido.objects).exclude(codigo_canal__isnull=True).exclude(codigo_canal='')
                   .values_list('codigo_canal', flat=True).distinct().order_by('codigo_canal')[:200])
    metodos: dict[str, dict[str, str]] = {canal.casefold(): {} for canal in canales}
    for plataforma, cuenta, pagos in Pedido.objects.values_list(
        'datos__marketPlace', 'datos__accountName', 'datos__payments',
    ).iterator(chunk_size=500):
        canal = codigo_canal({'marketPlace': plataforma, 'accountName': cuenta})
        if canal.casefold() not in metodos or not isinstance(pagos, list):
            continue
        for pago in pagos:
            if isinstance(pago, dict) and isinstance(pago.get('method'), str):
                metodo = pago['method'].strip()
                if metodo and len(metodo) <= 100:
                    metodos[canal.casefold()][metodo.casefold()] = metodo
    return {
        'canales': [canal for canal in canales if isinstance(canal, str) and canal.strip()],
        'nombres_canales': {canal: nombre_canal(canal) for canal in canales if isinstance(canal, str)},
        'metodos_pago': {canal: sorted(valores.values(), key=str.casefold)
                         for canal, valores in metodos.items()},
        **catalogos,
        'aviso_catalogos': aviso_catalogos,
    }


@require_POST
@never_cache
def actualizar(request: HttpRequest, uuid_configuracion: UUID) -> JsonResponse:
    if (error := _autorizar(request)) is not None:
        return error
    config = ConfiguracionCanalInet.objects.filter(uuid=uuid_configuracion).first()
    if config is None:
        return JsonResponse({'error': 'Configuración no encontrada.'}, status=404)
    return _guardar(request, config)


def _guardar(request: HttpRequest, config: ConfiguracionCanalInet | None = None) -> JsonResponse:
    formulario = ConfiguracionCanalInetForm(request.POST, instance=config)
    if not formulario.is_valid():
        mensaje = ' '.join(formulario.errors.get('bodega', [])) or 'Revisa los datos de la configuración.'
        return JsonResponse({'error': mensaje, 'errores': formulario.errors}, status=400)
    try:
        with transaction.atomic():
            guardada = formulario.save()
    except IntegrityError:
        return JsonResponse({'error': 'Ya existe una configuración para ese canal.'}, status=409)
    logger.info('Configuración de canal I-NET guardada: %s.', guardada.uuid)
    return JsonResponse({'mensaje': 'Configuración guardada. Se aplicará en los próximos envíos.',
                         'uuid': str(guardada.uuid)}, status=200 if config is not None else 201)
