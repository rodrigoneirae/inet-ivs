import logging
from datetime import date, timedelta
from uuid import UUID

from django import forms
from django.conf import settings
from django.db import DatabaseError
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from ..models import ReferenciaVentaInet
from ..services.detalle_venta import consultar_detalle_venta
from ..services.pdf_pedido import generar_pdf_pedido
from ..services.referencias_ventas import referencias_publicas
from ..services.ventas import consultar_documentos_venta, consultar_ventas

logger = logging.getLogger(__name__)


class VentasForm(forms.Form):
    desde = forms.DateField()
    hasta = forms.DateField()
    busqueda = forms.CharField(required=False, max_length=80)
    documento = forms.IntegerField(required=False, min_value=1, max_value=32767)
    pagina = forms.IntegerField(required=False, min_value=1, max_value=10000)
    tamano = forms.IntegerField(required=False, min_value=1, max_value=100)

    def clean(self) -> dict[str, object]:
        datos = super().clean()
        desde = datos.get('desde')
        hasta = datos.get('hasta')
        if isinstance(desde, date) and isinstance(hasta, date) and (
            hasta < desde or hasta - desde > timedelta(days=366)
        ):
            raise forms.ValidationError('El rango debe ser válido y no superar un año.')
        return datos


@require_GET
@never_cache
def ventas(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('informat.consultar_ventas'):
        return JsonResponse({'error': 'No tienes permiso para consultar ventas.'}, status=403)
    hoy = timezone.localdate()
    datos = request.GET.copy()
    if 'desde' not in datos:
        datos['desde'] = (hoy - timedelta(days=30)).isoformat()
    if 'hasta' not in datos:
        datos['hasta'] = hoy.isoformat()
    formulario = VentasForm(datos)
    if not formulario.is_valid():
        return JsonResponse({'error': 'Filtros o paginación inválidos.'}, status=400)
    if 'sqlserver' not in settings.DATABASES:
        return JsonResponse({'error': 'La conexión a I-NET no está configurada.'}, status=503)
    filtros = formulario.cleaned_data
    try:
        resultado = consultar_ventas(filtros['desde'], filtros['hasta'], filtros['busqueda'],
                                    filtros['pagina'] or 1, filtros['tamano'] or 20, filtros['documento'])
        claves = [(venta['_caja'], venta['tipo'], venta['atencion'])
                  for venta in resultado['ventas'] if venta['atencion'] is not None]
        referencias = referencias_publicas(claves)
        for venta in resultado['ventas']:
            clave = (venta.pop('_caja'), venta['tipo'], venta['atencion'])
            venta['public_id'] = str(referencias[clave]) if venta['atencion'] is not None else None
    except DatabaseError:
        logger.warning('No fue posible consultar el estado de ventas en I-NET.')
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    return JsonResponse(resultado)


@require_GET
@never_cache
def detalle_venta(request: HttpRequest, public_id: UUID) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('informat.consultar_ventas'):
        return JsonResponse({'error': 'No tienes permiso para consultar ventas.'}, status=403)
    referencia = ReferenciaVentaInet.objects.filter(public_id=public_id).first()
    if referencia is None:
        return JsonResponse({'error': 'Atención no encontrada.'}, status=404)
    if 'sqlserver' not in settings.DATABASES:
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    try:
        datos = consultar_detalle_venta(referencia.cajcod, referencia.doccod, referencia.atenumrea)
    except DatabaseError:
        logger.warning('No fue posible consultar el detalle de la atención en I-NET.')
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    if datos is None:
        return JsonResponse({'error': 'Atención no encontrada.'}, status=404)
    return JsonResponse(datos)


@require_GET
@never_cache
def pdf_pedido(request: HttpRequest, public_id: UUID) -> HttpResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('informat.consultar_ventas'):
        return JsonResponse({'error': 'No tienes permiso para consultar ventas.'}, status=403)
    referencia = ReferenciaVentaInet.objects.filter(public_id=public_id).first()
    if referencia is None:
        return JsonResponse({'error': 'Atención no encontrada.'}, status=404)
    if 'sqlserver' not in settings.DATABASES:
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    try:
        datos = consultar_detalle_venta(referencia.cajcod, referencia.doccod, referencia.atenumrea)
    except DatabaseError:
        logger.warning('No fue posible consultar el pedido PDF en I-NET.')
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    if datos is None:
        return JsonResponse({'error': 'Atención no encontrada.'}, status=404)
    try:
        archivo = generar_pdf_pedido(datos)
    except ValueError:
        return JsonResponse({'error': 'El documento excede el límite para generar un PDF completo.'}, status=409)
    return HttpResponse(
        archivo, content_type='application/pdf',
        headers={'Content-Disposition': (
            f'inline; filename="Pedido_{datos["pedido"]}.pdf"' if datos.get('pedido')
            else f'inline; filename="Atencion_{referencia.atenumrea}_{referencia.doccod}.pdf"'
        )},
    )


@require_GET
@never_cache
def documentos_venta(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('informat.consultar_ventas'):
        return JsonResponse({'error': 'No tienes permiso para consultar ventas.'}, status=403)
    if 'sqlserver' not in settings.DATABASES:
        return JsonResponse({'error': 'La conexión a I-NET no está configurada.'}, status=503)
    try:
        documentos = consultar_documentos_venta()
    except DatabaseError:
        logger.warning('No fue posible consultar los tipos de documento I-NET.')
        return JsonResponse({'error': 'I-NET temporalmente no disponible.'}, status=503)
    return JsonResponse({'documentos': documentos})
