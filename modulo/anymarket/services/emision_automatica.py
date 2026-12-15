"""Emisión acotada de ventas nuevas; nunca reintenta envíos de I-NET."""

import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef

from ..models import ConfiguracionCanalInet, IntentoInet, Pedido
from .inet import crear_pedido
from .tipo_documento import tipo_documento_venta
from .canales import codigo_canal

logger = logging.getLogger(__name__)


def crear_documentos_nuevos(limite: int = 5) -> int:
    """Reserva pedidos sin intentos previos, antes de cualquier llamada externa."""
    if not settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
        return 0
    enviados = 0
    sin_intentos = ~Exists(IntentoInet.objects.filter(pedido_id=OuterRef('pk')))
    for _ in range(limite):
        with transaction.atomic():
            pedido = (Pedido.objects.select_for_update(skip_locked=True)
                      .filter(auto_inet_elegible=True, auto_inet_reservado=False, inet_estado='pendiente',
                              estado='PAID_WAITING_SHIP',
                              creado_en__gte=settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE)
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
