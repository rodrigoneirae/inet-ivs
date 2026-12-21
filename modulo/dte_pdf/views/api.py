import logging
import re

from django.core.exceptions import ImproperlyConfigured
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from ..models import DocumentoPdf
from ..services.indice import NOMBRE, raiz_pdf

logger = logging.getLogger(__name__)
NUMERO = re.compile(r'^[0-9]{1,20}$')


@require_GET
@never_cache
def pdf_nc(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('dte_pdf.view_documentopdf'):
        return JsonResponse({'error': 'No tienes permiso para consultar PDF.'}, status=403)
    tipo = request.GET.get('tipo_doc', '')
    folio = request.GET.get('folio', '')
    return servir_pdf_nc(tipo, folio)


def servir_pdf_nc(tipo: str, folio: str) -> HttpResponse:
    """Resuelve únicamente PDF NC indexados; el solicitante valida sus permisos."""
    if not NUMERO.fullmatch(tipo) or len(tipo) > 3 or not NUMERO.fullmatch(folio):
        return JsonResponse({'error': 'Tipo de documento o folio inválido.'}, status=400)
    registros = list(DocumentoPdf.objects.filter(
        tipo_doc=tipo, folio=folio, activo=True,
    ).values_list('ruta_relativa', flat=True)[:2])
    if not registros:
        return JsonResponse({'error': 'PDF no encontrado.'}, status=404)
    if len(registros) > 1:
        logger.warning('PDF NC duplicado para tipo %s y folio %s.', tipo, folio)
        return JsonResponse({'error': 'Hay más de un PDF para este documento.'}, status=409)
    try:
        if NOMBRE.fullmatch(registros[0].rsplit('/', 1)[-1]) is None:
            raise ValueError('Nombre no permitido.')
        raiz = raiz_pdf()
        archivo = (raiz / registros[0]).resolve(strict=True)
        if not archivo.is_relative_to(raiz) or not archivo.is_file():
            raise ValueError('Ruta fuera de la raíz configurada.')
        flujo = archivo.open('rb')
    except (OSError, ValueError, ImproperlyConfigured):
        logger.warning('No se pudo abrir un PDF NC indexado.')
        return JsonResponse({'error': 'PDF temporalmente no disponible.'}, status=503)
    return FileResponse(flujo, as_attachment=True, filename=archivo.name, content_type='application/pdf')
