import logging
from uuid import UUID
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from modulo.anymarket.views import consulta_pedidos, exportar_pedidos, solicitar_sincronizacion
from modulo.anymarket.models import ConfiguracionCanalInet, ControlTareas, IntentoInet, Pedido, Sincronizacion
from modulo.anymarket.forms.control_tareas import ControlTareasForm
from modulo.anymarket.services.inet import crear_pedido
from modulo.anymarket.services.tipo_documento import tipo_documento_solicitado, tipo_documento_venta
from modulo.anymarket.services.auditoria_inet import AuditoriaInetError, descifrar_mensaje
from modulo.anymarket.services.canales import codigo_canal, con_canal
from modulo.anymarket.services.conciliacion_inet import ConciliacionNoDisponible, conciliar_pedido
from modulo.anymarket.services.folios_inet import folios_pedidos_inet

logger = logging.getLogger(__name__)


@require_GET
@never_cache
def consultar_control_tareas(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.is_superuser:
        return JsonResponse({'error': 'No tienes permiso para administrar las tareas.'}, status=403)
    control, _ = ControlTareas.objects.get_or_create(clave='anymarket')
    sincronizacion = Sincronizacion.objects.filter(clave='pedidos').first()
    return JsonResponse({
        'importacion_pausada': control.importacion_pausada,
        'emision_pausada': control.emision_pausada,
        'importar_desde': control.importar_desde.isoformat(),
        'importacion_disponible': settings.ANYMARKET_ENABLED,
        'emision_disponible': settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED,
        'carga_inicial_terminada': bool(sincronizacion and sincronizacion.actualizado_hasta),
    })


@require_POST
@never_cache
def actualizar_control_tareas(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.is_superuser:
        return JsonResponse({'error': 'No tienes permiso para administrar las tareas.'}, status=403)
    # Exigir los tres campos evita restablecer accidentalmente una pausa por un POST parcial.
    if set(request.POST) != {'importacion_pausada', 'emision_pausada', 'importar_desde'}:
        return JsonResponse({'error': 'Envía la configuración completa.'}, status=400)
    control, _ = ControlTareas.objects.get_or_create(clave='anymarket')
    form = ControlTareasForm(request.POST, instance=control)
    if not form.is_valid():
        primer_error = next(iter(form.errors.values()))[0]
        return JsonResponse({
            'error': f'Configuración inválida: {primer_error}',
            'campos': form.errors.get_json_data(),
        }, status=400)
    form.save()
    logger.info('Control de tareas AnyMarket actualizado por usuario interno %s.', request.user.pk)
    return JsonResponse({'mensaje': 'Control de tareas actualizado.'})


@require_POST
@never_cache
def sincronizar(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.change_pedido'):
        return JsonResponse({'error': 'No tienes permiso para ejecutar la sincronización.'}, status=403)
    nivel, mensaje = solicitar_sincronizacion()
    return JsonResponse({'mensaje': mensaje} if nivel == 'success' else {'error': mensaje},
                        status={'success': 200, 'warning': 429, 'error': 503}[nivel])


@require_POST
@never_cache
def crear_pedido_inet(request: HttpRequest, uuid_pedido: object) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.change_pedido'):
        return JsonResponse({'error': 'No tienes permiso para crear pedidos en I-NET.'}, status=403)
    try:
        crear_pedido(uuid_pedido, venta=True, manual=True)
    except Pedido.DoesNotExist:
        return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=409)
    pedido = Pedido.objects.get(uuid=uuid_pedido)
    if pedido.inet_estado != 'creado':
        return JsonResponse({'error': pedido.inet_error}, status=409)
    return JsonResponse({'mensaje': 'Documento creado en I-NET.', 'numero': pedido.inet_numero,
                         'tipo_documento': pedido.inet_tipo_documento})


@require_POST
@never_cache
def conciliar_pedido_inet(request: HttpRequest, uuid_pedido: UUID) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.change_pedido'):
        return JsonResponse({'error': 'No tienes permiso para conciliar pedidos.'}, status=403)
    try:
        atencion, codigo = conciliar_pedido(uuid_pedido)
    except Pedido.DoesNotExist:
        return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
    except ConciliacionNoDisponible as exc:
        return JsonResponse({'error': str(exc)}, status=409)
    except DatabaseError:
        logger.warning('No fue posible consultar I-NET durante la conciliación.')
        return JsonResponse({'error': 'I-NET no está disponible; el pedido sigue en revisión.'}, status=503)
    logger.info('Pedido I-NET conciliado por usuario interno %s.', request.user.pk)
    return JsonResponse({'mensaje': 'Atención confirmada en I-NET sin reenvío.',
                         'numero': str(atencion), 'tipo_documento': str(codigo)})


@require_GET
@never_cache
def errores_pedido_inet(request: HttpRequest, uuid_pedido: object) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.change_pedido'):
        return JsonResponse({'error': 'No tienes permiso para consultar errores.'}, status=403)
    pedido = Pedido.objects.filter(uuid=uuid_pedido).first()
    if pedido is None:
        return JsonResponse({'error': 'Pedido no encontrado.'}, status=404)
    intentos = pedido.intentos_inet.order_by('-fecha').values('uuid', 'fecha', 'resultado', 'detalle')[:100]
    return JsonResponse({'intentos': list(intentos)})


@require_GET
@never_cache
def detalle_intento_inet(request: HttpRequest, uuid_pedido: object, uuid_intento: object) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.change_pedido'):
        return JsonResponse({'error': 'No tienes permiso para consultar el detalle.'}, status=403)
    intento = IntentoInet.objects.filter(uuid=uuid_intento, pedido__uuid=uuid_pedido).first()
    if intento is None:
        return JsonResponse({'error': 'Intento no encontrado.'}, status=404)
    try:
        solicitud = descifrar_mensaje(intento.solicitud_cifrada)
        respuesta = descifrar_mensaje(intento.respuesta_cifrada)
    except AuditoriaInetError:
        logger.warning('No se pudieron descifrar los detalles de un intento I-NET.')
        return JsonResponse({'error': 'No fue posible leer el detalle guardado.'}, status=503)
    logger.info('Consulta del detalle de un intento I-NET por usuario interno %s.', request.user.pk)
    return JsonResponse({'solicitud': solicitud, 'respuesta': respuesta})


@require_GET
@never_cache
def exportar(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.view_pedido'):
        return JsonResponse({'error': 'No tienes permiso para exportar pedidos.'}, status=403)
    response = exportar_pedidos(request)
    if response.status_code == 400:
        return JsonResponse({'error': response.content.decode('utf-8')}, status=400)
    return response


@require_GET
@never_cache
def pedidos(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.view_pedido'):
        return JsonResponse({'error': 'No tienes permiso para ver pedidos.'}, status=403)
    queryset, filtros, _, _ = consulta_pedidos(request)
    if not filtros.is_valid():
        return JsonResponse({'error': 'Los filtros no son válidos.'}, status=400)
    pagina = Paginator(queryset, 20).get_page(request.GET.get('page'))
    results = []
    puede_ver_error_inet = request.user.has_perm('anymarket.change_pedido')
    pedidos_pagina = list(pagina)
    folios = folios_pedidos_inet(pedidos_pagina)
    canales_boleta = {
        canal.casefold() for canal in ConfiguracionCanalInet.objects.filter(
            activa=True, boleta_si_falta_tipo=True,
        ).values_list('canal', flat=True)
    }
    for pedido in pedidos_pagina:
        datos = pedido.datos
        buyer = datos.get('buyer') or {}
        canal = codigo_canal(datos)
        boleta_por_canal = isinstance(canal, str) and canal.strip().casefold() in canales_boleta
        solicitado = tipo_documento_solicitado(datos)
        tipo_venta = tipo_documento_venta(datos, boleta_si_falta_tipo=boleta_por_canal)
        results.append({'uuid': str(pedido.uuid), 'numero': pedido.numero_mercado,
                        'canal': canal, 'cliente': buyer.get('name') if isinstance(buyer, dict) else None,
                        'fecha': pedido.creado_en.isoformat(),
                        'fecha_local': timezone.localtime(pedido.creado_en, ZoneInfo(settings.ANYMARKET_TIME_ZONE)).strftime('%d/%m/%Y %H:%M:%S'),
                        'items': pedido.cantidad_items,
                          'total': datos.get('total'), 'estado': datos.get('marketPlaceStatus'),
                          'estado_anymarket': pedido.estado,
                          'inet_estado': pedido.inet_estado, 'inet_numero': pedido.inet_numero,
                          'inet_tipo_documento': pedido.inet_tipo_documento,
                          'folio_sii': folios.get(pedido.pk) if pedido.inet_estado == 'creado' else 0,
                          'documento_solicitado': ('no_aplica' if datos.get('fulfillment') is True
                                                  else tipo_venta),
                          'documento_por_canal': (datos.get('fulfillment') is not True
                                                   and solicitado is None and tipo_venta == 'boleta'),
                          'fulfillment': datos.get('fulfillment') is True,
                          'inet_error': (
                              pedido.inet_error if puede_ver_error_inet
                              and pedido.inet_estado in ('error', 'pendiente') else ''
                          )})
    canales = list(con_canal(Pedido.objects).exclude(codigo_canal__isnull=True).exclude(codigo_canal='')
                   .values_list('codigo_canal', flat=True).distinct().order_by('codigo_canal')[:200])
    estados = list(Pedido.objects.exclude(datos__marketPlaceStatus__isnull=True)
                   .values_list('datos__marketPlaceStatus', flat=True).distinct()
                   .order_by('datos__marketPlaceStatus')[:100])
    sincronizaciones = {
        registro.clave: {
            'ultimo_exito': registro.ultimo_exito.isoformat() if registro.ultimo_exito else None,
            'ultimo_error_en': registro.ultimo_error_en.isoformat() if registro.ultimo_error_en else None,
            'ultimo_error': registro.ultimo_error,
        }
        for registro in Sincronizacion.objects.filter(clave__in=['pedidos', 'reconciliacion'])
    }
    return JsonResponse({'resultados': results, 'pagina': pagina.number,
                         'paginas': pagina.paginator.num_pages, 'total': pagina.paginator.count,
                         'canales': canales, 'estados': estados, 'sincronizaciones': sincronizaciones,
                         'zona_horaria': settings.ANYMARKET_TIME_ZONE})
