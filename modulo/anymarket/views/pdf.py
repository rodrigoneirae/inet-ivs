"""Descarga de PDF DTE NC vinculados a pedidos AnyMarket."""

import logging
from typing import Callable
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


def tipo_sii_documento(codigo_inet: str) -> str | None:
    """Obtiene el tipo SII desde I-NET, sin confiar en el código del cliente."""
    if not codigo_inet.isdecimal():
        return None
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute(
            'SELECT DOCCODSII FROM dbo.TIPDOC WHERE DocCod = %s '
            'AND DOCCODSII BETWEEN 1 AND 999',
            [int(codigo_inet)],
        )
        fila = cursor.fetchone()
    return str(fila[0]) if fila else None


@require_GET
@never_cache
def factura_pdf(request: HttpRequest, uuid_pedido: UUID) -> HttpResponse:
    return _pdf_pedido(request, uuid_pedido, tipo_sii_factura)


@require_GET
@never_cache
def dte_pdf(request: HttpRequest, uuid_pedido: UUID) -> HttpResponse:
    return _pdf_pedido(request, uuid_pedido, tipo_sii_documento)


def _pdf_pedido(request: HttpRequest, uuid_pedido: UUID,
                buscar_tipo: Callable[[str], str | None]) -> HttpResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perms(('anymarket.view_pedido', 'dte_pdf.view_documentopdf')):
        return JsonResponse({'error': 'No tienes permiso para descargar el PDF DTE.'}, status=403)
    pedido = Pedido.objects.filter(uuid=uuid_pedido, inet_estado='creado').first()
    if pedido is None:
        return JsonResponse({'error': 'Documento no encontrado.'}, status=404)
    if 'sqlserver' not in connections:
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    try:
        tipo = buscar_tipo(pedido.inet_tipo_documento)
        if tipo is None:
            return JsonResponse({'error': 'Documento no encontrado.'}, status=404)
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
        logger.info('PDF DTE NC entregado para pedido %s por usuario %s.', pedido.uuid, request.user.pk)
    return respuesta
