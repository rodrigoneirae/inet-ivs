"""Descarga de factura NC vinculada a un pedido AnyMarket."""

import logging
from uuid import UUID

from django.db import DatabaseError, connections
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from modulo.dte_pdf.views.api import servir_pdf_nc

from ..models import Pedido
from ..services.folios_inet import folios_pedidos_inet

logger = logging.getLogger(__name__)


def tipo_sii_factura(codigo_inet: str) -> str | None:
    """TIPDOC.DocCod es interno; el nombre del PDF usa TIPDOC.DOCCODSII."""
    if not codigo_inet.isdecimal():
        return None
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute(
            'SELECT DOCCODSII FROM dbo.TIPDOC WHERE DocCod = %s AND DOCCODSII IN (33, 34)',
            [int(codigo_inet)],
        )
        fila = cursor.fetchone()
    return str(fila[0]) if fila else None


@require_GET
@never_cache
def factura_pdf(request: HttpRequest, uuid_pedido: UUID) -> HttpResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perms(('anymarket.view_pedido', 'dte_pdf.view_documentopdf')):
        return JsonResponse({'error': 'No tienes permiso para descargar facturas.'}, status=403)
    pedido = Pedido.objects.filter(uuid=uuid_pedido, inet_estado='creado').first()
    if pedido is None:
        return JsonResponse({'error': 'Factura no encontrada.'}, status=404)
    if 'sqlserver' not in connections:
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    try:
        tipo = tipo_sii_factura(pedido.inet_tipo_documento)
        if tipo is None:
            return JsonResponse({'error': 'Factura no encontrada.'}, status=404)
        folio = folios_pedidos_inet([pedido]).get(pedido.pk)
    except DatabaseError:
        logger.warning('No se pudo comprobar el tipo SII o folio de un pedido.')
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    if folio is None:
        return JsonResponse({'error': 'No fue posible verificar el folio SII.'}, status=503)
    if not isinstance(folio, int) or folio <= 0:
        return JsonResponse({'error': 'Factura sin folio SII.'}, status=404)
    respuesta = servir_pdf_nc(tipo, str(folio))
    if respuesta.status_code == 200:
        logger.info('Factura NC entregada para pedido %s por usuario %s.', pedido.uuid, request.user.pk)
    return respuesta
