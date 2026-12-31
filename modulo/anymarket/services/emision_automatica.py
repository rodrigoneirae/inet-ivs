"""Emisión acotada de ventas nuevas y reintentos de rechazos confirmados."""

from datetime import timedelta
import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, Subquery
from django.utils import timezone

from ..models import ConfiguracionCanalInet, ControlTareas, IntentoInet, Pedido
from .inet import crear_pedido
from .tipo_documento import tipo_documento_venta
from .canales import codigo_canal

logger = logging.getLogger(__name__)


def crear_documentos_nuevos(limite: int = 5) -> int:
    """Reserva pedidos sin intentos previos, antes de cualquier llamada externa."""
    if not settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
        return 0
    if ControlTareas.objects.filter(clave='anymarket', emision_pausada=True).exists():
        return 0
    enviados = 0
    sin_intentos = ~Exists(IntentoInet.objects.filter(pedido_id=OuterRef('pk')))
    for _ in range(limite):
        with transaction.atomic():
            if ControlTareas.objects.filter(clave='anymarket', emision_pausada=True).exists():
                break
            pedido = (Pedido.objects.select_for_update(skip_locked=True)
                      .filter(auto_inet_elegible=True, auto_inet_reservado=False, inet_estado='pendiente',
                               estado='PAID_WAITING_SHIP',
                               creado_en__gte=settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE,
                               anymarket_id__gt=settings.ANYMARKET_IMPORTAR_DESPUES_ID)
                      .filter(sin_intentos)
                      .order_by('creado_en', 'pk').first())
            if pedido is None:
                break
            # La reserva se confirma antes del WS: un proceso interrumpido
            # requiere revisión manual, nunca una segunda emisión automática.
            pedido.auto_inet_elegible = False
            pedido.auto_inet_reservado = True
            pedido.save(update_fields=['auto_inet_elegible', 'auto_inet_reservado'])
            uuid_pedido = pedido.uuid
            canal = codigo_canal(pedido.datos)
            boleta_por_canal = (
                isinstance(canal, str) and ConfiguracionCanalInet.objects.filter(
                    canal__iexact=canal.strip(), activa=True, boleta_si_falta_tipo=True,
                ).exists()
            )
            tipo = tipo_documento_venta(pedido.datos, boleta_si_falta_tipo=boleta_por_canal)
            fulfillment = pedido.datos.get('fulfillment') is True
        if tipo not in ('boleta', 'factura') or fulfillment:
            continue
        try:
            crear_pedido(uuid_pedido, venta=True)
        except ValueError:
            logger.warning('No se pudo iniciar una emisión automática de AnyMarket.')
            continue
        enviados += 1
    return enviados


def reintentar_documentos_sin_envio(limite: int = 10) -> int:
    """Reintenta validaciones previas y rechazos confirmados con solicitud modificada."""
    if not settings.ANYMARKET_AUTO_REINTENTOS_ENABLED or not settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
        return 0
    if ControlTareas.objects.filter(clave='anymarket', emision_pausada=True).exists():
        return 0
    intentos = IntentoInet.objects.filter(pedido_id=OuterRef('pk'))
    total = (intentos.order_by().values('pedido_id').annotate(cantidad=Count('pk'))
             .values('cantidad')[:1])
    candidatos = (Pedido.objects.filter(
        auto_inet_reintento_reservado=False, inet_estado__in=('pendiente', 'error'),
        anymarket_id__gt=settings.ANYMARKET_IMPORTAR_DESPUES_ID,
    ).annotate(
        ultimo_intento=Subquery(intentos.order_by('-fecha', '-pk').values('fecha')[:1]),
        cantidad_intentos=Subquery(total),
        con_rechazo=Exists(intentos.filter(resultado='error').exclude(solicitud_cifrada='')),
    ).filter(
        ultimo_intento__lte=timezone.now() - timedelta(minutes=10),
        cantidad_intentos__gte=1,
    ).filter(
        Q(con_rechazo=True)
        | Q(auto_inet_reservado=True, estado='PAID_WAITING_SHIP',
            creado_en__gte=settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE,
            cantidad_intentos__lt=3),
    )
        .order_by('ultimo_intento', 'pk'))
    reintentados = 0
    for uuid_pedido in candidatos.values_list('uuid', flat=True).iterator(chunk_size=200):
        if reintentados >= limite:
            break
        with transaction.atomic():
            if ControlTareas.objects.filter(clave='anymarket', emision_pausada=True).exists():
                break
            pedido = (Pedido.objects.select_for_update(skip_locked=True)
                      .filter(uuid=uuid_pedido, auto_inet_reintento_reservado=False,
                              inet_estado__in=('pendiente', 'error')).first())
            if pedido is None or pedido.datos.get('fulfillment') is True:
                continue
            pedido.auto_inet_reintento_reservado = True
            pedido.save(update_fields=['auto_inet_reintento_reservado'])
        try:
            crear_pedido(uuid_pedido, venta=True, solo_reintento_seguro=True)
        except ValueError as exc:
            # Una edición o envío manual concurrente puede invalidar la reserva.
            logger.info('Reintento automático I-NET omitido: uuid=%s motivo=%s.', uuid_pedido, exc)
            Pedido.objects.filter(uuid=uuid_pedido).update(auto_inet_reintento_reservado=False)
            continue
        except Exception:
            # Conservar la reserva si se interrumpió el proceso: requiere revisión.
            logger.exception('Reintento automático I-NET interrumpido; requiere revisión manual.')
            continue
        with transaction.atomic():
            Pedido.objects.filter(uuid=uuid_pedido).update(auto_inet_reintento_reservado=False)
        reintentados += 1
    logger.info('Ciclo de reintentos automáticos I-NET finalizado: %s intentos.', reintentados)
    return reintentados
