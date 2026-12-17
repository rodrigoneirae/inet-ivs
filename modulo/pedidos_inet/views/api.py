"""Consulta y envío individual del contrato de documentos por tablas."""

import logging
from uuid import UUID

from django.conf import settings
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Count, Q
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..forms.documentos import ConfirmarEnvioForm, ConfirmarReintentoForm, FiltrosDocumentosForm
from ..models import EncPedidoApi, IntentoEnvioInet
from ..services.auditoria import AuditoriaNoDisponible, leer_mensajes
from ..services.cola import procesar_pedido
from ..services.estado import tiene_envio_previo
from ..services.reintentos import error_seguro, errores_guardados, rechazo_confirmado, revision_reintento

logger = logging.getLogger(__name__)
PERMISOS_CONSULTA = ('pedidos_inet.view_encpedidoapi', 'pedidos_inet.view_detpedidoapi')


def _autorizar(request: HttpRequest, *, envio: bool = False) -> JsonResponse | None:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    permisos = (*PERMISOS_CONSULTA, 'pedidos_inet.change_encpedidoapi') if envio else PERMISOS_CONSULTA
    if not request.user.has_perms(permisos):
        return JsonResponse({'error': 'No tienes permiso para esta operación.'}, status=403)
    return None


def _habilitado(pedido: EncPedidoApi, *, reintento: bool = False) -> bool:
    return bool(
        settings.PEDIDOS_INET_ENABLED
        and str(pedido.documento_a_generar) in settings.PEDIDOS_INET_DOCUMENTOS_PERMITIDOS
        and pedido.documento_origen in (0, 2) and pedido.estado == 0
        and (rechazo_confirmado(pedido) if reintento else (
            pedido.estado_envio in ('R', 'P', 'ER') and not tiene_envio_previo(pedido)
        ))
    )


def _resumen(pedido: EncPedidoApi, *, puede_enviar: bool) -> dict[str, object]:
    tipo = {0: 'Atención', 2: 'Pedido'}.get(pedido.documento_origen, 'Otro')
    puede_reintentar = puede_enviar and _habilitado(pedido, reintento=True)
    return {
        'uuid': str(pedido.uuid), 'tipo': tipo, 'documento': pedido.documento_a_generar,
        'referencia': pedido.cliente_referencia, 'orden_compra': pedido.nro_orden_compra,
        'cliente': pedido.cliente_nombre, 'fecha': pedido.fecha_atencion,
        'estado': pedido.estado_envio, 'estado_descripcion': pedido.get_estado_envio_display(),
        'total': pedido.concepto_codigo_200, 'atencion': pedido.api_documento_atencion,
        'tipo_creado': pedido.api_documento_codigo if pedido.estado_envio == 'E' else None,
        'numero': pedido.api_documento_numero, 'error': error_seguro(pedido, pedido.api_documento_error or ''),
        'puede_enviar': puede_enviar and _habilitado(pedido),
        'puede_reintentar': puede_reintentar,
        'revision_reintento': revision_reintento(pedido) if puede_reintentar else None,
    }


@require_GET
@never_cache
def documentos(request: HttpRequest) -> JsonResponse:
    if (error := _autorizar(request)) is not None:
        return error
    filtros = FiltrosDocumentosForm(request.GET)
    if not filtros.is_valid():
        return JsonResponse({'error': 'Los filtros no son válidos.'}, status=400)
    datos = filtros.cleaned_data
    consulta = EncPedidoApi.objects.all()
    if datos['busqueda']:
        busqueda = datos['busqueda']
        consulta = consulta.filter(
            Q(cliente_referencia__icontains=busqueda) | Q(cliente_nombre__icontains=busqueda)
            | Q(nro_orden_compra__icontains=busqueda) | Q(api_documento_numero__icontains=busqueda)
            | Q(api_documento_atencion__icontains=busqueda)
        )
    for filtro, campo in (('documento', 'documento_a_generar'), ('origen', 'documento_origen'),
                           ('estado', 'estado_envio')):
        if datos[filtro] not in ('', None):
            consulta = consulta.filter(**{campo: datos[filtro]})
    if datos['desde']:
        consulta = consulta.filter(fecha_atencion__gte=datos['desde'])
    if datos['hasta']:
        consulta = consulta.filter(fecha_atencion__lte=datos['hasta'])
    pagina = Paginator(consulta.annotate(items=Count('detalles')).order_by('-created_at', '-id'), 20).get_page(datos['pagina'])
    puede_enviar = request.user.has_perm('pedidos_inet.change_encpedidoapi')
    resultados = [{**_resumen(pedido, puede_enviar=puede_enviar), 'items': pedido.items} for pedido in pagina]
    return JsonResponse({
        'resultados': resultados, 'pagina': pagina.number, 'paginas': pagina.paginator.num_pages,
        'total': pagina.paginator.count, 'cola_habilitada': settings.PEDIDOS_INET_ENABLED,
    })


@require_GET
@never_cache
def detalle(request: HttpRequest, uuid_pedido: UUID) -> JsonResponse:
    if (error := _autorizar(request)) is not None:
        return error
    pedido = EncPedidoApi.objects.filter(uuid=uuid_pedido).first()
    if pedido is None:
        return JsonResponse({'error': 'Documento no encontrado.'}, status=404)
    logger.info('Consulta de documento de la cola I-NET %s.', pedido.uuid)
    lineas = list(pedido.detalles.values(
        'nro_linea', 'producto_ventas', 'cantidad', 'precio_lista', 'precio_neto', 'iva', 'total_linea',
    )[:1001])
    historial = [{
        'uuid': str(intento.uuid), 'numero': intento.numero, 'estado': intento.estado,
        'detalle': error_seguro(pedido, intento.detalle), 'fecha': intento.creado_en,
        'finalizado': intento.finalizado_en, 'historico': intento.historico,
        'errores': errores_guardados(pedido, intento.respuesta_cifrada),
    } for intento in pedido.intentos_envio.defer('solicitud_cifrada').order_by('-numero')[:20]]
    return JsonResponse({
        'documento': {
            **_resumen(pedido, puede_enviar=request.user.has_perm('pedidos_inet.change_encpedidoapi')),
            'cliente_codigo': pedido.cliente_codigo, 'cliente_secuencia': pedido.cliente_secuencia,
            'vendedor': pedido.vendedor, 'bodega': pedido.bodega_salida,
            'fecha_emision': pedido.fecha_emision, 'estado_comercial': pedido.estado,
            'neto': pedido.concepto_codigo_160, 'iva': pedido.concepto_codigo_170,
            'tipo_documento_creado': pedido.api_documento_codigo,
            'estado_inet': pedido.api_documento_estado,
        },
        'lineas': [{**fila, 'nro_linea_envio': numero} for numero, fila in enumerate(lineas[:1000], 1)],
        'lineas_truncadas': len(lineas) > 1000,
        'errores_inet': errores_guardados(pedido, pedido.respuesta_cifrada),
        'historial': historial,
        'puede_ver_mensajes': request.user.has_perm('pedidos_inet.change_encpedidoapi'),
        'mensajes_disponibles': bool(pedido.solicitud_cifrada or pedido.respuesta_cifrada),
    })


def _mensajes(solicitud: str, respuesta: str) -> JsonResponse:
    try:
        datos = leer_mensajes(solicitud, respuesta)
    except AuditoriaNoDisponible:
        logger.warning('No fue posible leer los mensajes cifrados de un envío I-NET.')
        return JsonResponse({'error': 'No fue posible leer el JSON guardado. Revisa la clave de auditoría.'}, status=503)
    return JsonResponse(datos)


@require_GET
@never_cache
def mensajes_documento(request: HttpRequest, uuid_pedido: UUID) -> JsonResponse:
    if (error := _autorizar(request, envio=True)) is not None:
        return error
    pedido = EncPedidoApi.objects.filter(uuid=uuid_pedido).only('solicitud_cifrada', 'respuesta_cifrada').first()
    if pedido is None:
        return JsonResponse({'error': 'Documento no encontrado.'}, status=404)
    logger.info('Consulta de JSON del último envío I-NET %s.', uuid_pedido)
    return _mensajes(pedido.solicitud_cifrada, pedido.respuesta_cifrada)


@require_GET
@never_cache
def mensajes_intento(request: HttpRequest, uuid_pedido: UUID, uuid_intento: UUID) -> JsonResponse:
    if (error := _autorizar(request, envio=True)) is not None:
        return error
    intento = IntentoEnvioInet.objects.filter(uuid=uuid_intento, pedido__uuid=uuid_pedido).only(
        'solicitud_cifrada', 'respuesta_cifrada',
    ).first()
    if intento is None:
        return JsonResponse({'error': 'Intento no encontrado.'}, status=404)
    logger.info('Consulta de JSON del intento I-NET %s del documento %s.', uuid_intento, uuid_pedido)
    return _mensajes(intento.solicitud_cifrada, intento.respuesta_cifrada)


@require_POST
@never_cache
def enviar(request: HttpRequest, uuid_pedido: UUID) -> JsonResponse:
    return _ejecutar_envio(request, uuid_pedido)


@require_POST
@never_cache
def reintentar(request: HttpRequest, uuid_pedido: UUID) -> JsonResponse:
    return _ejecutar_envio(request, uuid_pedido, reintento=True)


def _ejecutar_envio(request: HttpRequest, uuid_pedido: UUID, *, reintento: bool = False) -> JsonResponse:
    if (error := _autorizar(request, envio=True)) is not None:
        return error
    formulario = ConfirmarReintentoForm(request.POST) if reintento else ConfirmarEnvioForm(request.POST)
    if not formulario.is_valid():
        return JsonResponse({'error': 'Confirma la operación y, para reintentar, verifica antes la referencia en I-NET.'}, status=400)
    pedido = EncPedidoApi.objects.filter(uuid=uuid_pedido).first()
    if pedido is None:
        return JsonResponse({'error': 'Documento no encontrado.'}, status=404)
    if not _habilitado(pedido, reintento=reintento):
        return JsonResponse({'error': 'El documento no está habilitado o ya tiene un envío. Revisa su estado.'}, status=409)
    # El servicio reclama R/P/ER directamente bajo bloqueo, sin publicar un P
    # intermedio que pudiera ser tomado por Beat antes de esta operación.
    try:
        procesar_pedido(
            uuid_pedido, manual=True, usuario=request.user,
            reintento_revision=formulario.cleaned_data['revision'] if reintento else None,
        )
    except DatabaseError:
        logger.warning('No fue posible confirmar la auditoría del envío I-NET %s.', uuid_pedido)
        return JsonResponse({'error': 'No se pudo confirmar la operación. Consulta su estado y revisa en I-NET antes de reintentar.'}, status=503)
    pedido.refresh_from_db()
    logger.info('Envío manual desde el panel I-NET %s: %s.', pedido.uuid, pedido.estado_envio)
    respuesta: dict[str, object] = {
        'mensaje': 'Documento creado en I-NET.' if pedido.estado_envio == 'E' else 'Consulta el resultado del envío.',
        'documento': _resumen(pedido, puede_enviar=True),
    }
    if pedido.estado_envio != 'E':
        respuesta['error'] = pedido.api_documento_error or 'El documento no pudo enviarse. Consulta su estado.'
    return JsonResponse(respuesta, status=200 if pedido.estado_envio == 'E' else 409)
