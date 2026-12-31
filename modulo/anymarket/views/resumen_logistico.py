import logging
from tempfile import TemporaryFile
from uuid import UUID

from django.db import DatabaseError
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from django.utils.http import content_disposition_header

from modulo.anymarket.forms.resumen_logistico import FiltrosResumenLogistico
from modulo.anymarket.services.resumen_logistico import consultar_resumen, documento_pdf_logistico
from modulo.dte_pdf.views.api import servir_pdf_nc
from modulo.informat.models import ReferenciaVentaInet

logger = logging.getLogger(__name__)


def _filtros(request: HttpRequest) -> FiltrosResumenLogistico:
    return FiltrosResumenLogistico(request.GET)


@require_GET
@never_cache
def pdf_resumen(request: HttpRequest, public_id: UUID) -> HttpResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.ver_resumen_logistico'):
        return JsonResponse({'error': 'No tienes permiso para ver el documento.'}, status=403)
    referencia = ReferenciaVentaInet.objects.filter(public_id=public_id).first()
    if referencia is None:
        return JsonResponse({'error': 'Documento no encontrado.'}, status=404)
    try:
        documento = documento_pdf_logistico(
            referencia.cajcod, referencia.doccod, referencia.atenumrea,
        )
    except DatabaseError:
        logger.warning('No se pudo validar un documento del resumen logístico en I-NET.')
        return JsonResponse({'error': 'I-NET no está disponible.'}, status=503)
    if documento is None:
        return JsonResponse({'error': 'Documento no encontrado.'}, status=404)
    respuesta = servir_pdf_nc(*documento)
    if respuesta.status_code == 200:
        respuesta['Content-Disposition'] = content_disposition_header(False, respuesta.filename)
    return respuesta


@require_GET
@never_cache
def resumen_logistico(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.ver_resumen_logistico'):
        return JsonResponse({'error': 'No tienes permiso para consultar el resumen.'}, status=403)
    filtros = _filtros(request)
    if not filtros.is_valid():
        return JsonResponse({'error': 'Selecciona fechas y página válidas (máximo 93 días).'}, status=400)
    try:
        return JsonResponse(consultar_resumen(
            filtros.cleaned_data['desde'], filtros.cleaned_data['hasta'],
            filtros.cleaned_data.get('pagina') or 1,
        ))
    except DatabaseError:
        logger.warning('No se pudo consultar el resumen logístico en I-NET.')
        return JsonResponse({'error': 'I-NET no está disponible.'}, status=503)


@require_GET
@never_cache
def exportar_resumen(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.has_perm('anymarket.ver_resumen_logistico'):
        return JsonResponse({'error': 'No tienes permiso para exportar el resumen.'}, status=403)
    filtros = _filtros(request)
    if not filtros.is_valid():
        return JsonResponse({'error': 'Selecciona fechas y página válidas (máximo 93 días).'}, status=400)
    try:
        datos = consultar_resumen(
            filtros.cleaned_data['desde'], filtros.cleaned_data['hasta'],
            filtros.cleaned_data.get('pagina') or 1,
        )
    except DatabaseError:
        logger.warning('No se pudo exportar el resumen logístico de I-NET.')
        return JsonResponse({'error': 'I-NET no está disponible.'}, status=503)
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet('Atenciones')
    campos = (
        ('fecha', 'Fecha'), ('canal', 'Canal'), ('cliente', 'Cliente'), ('oc', 'OC'),
        ('atencion', 'Atención'), ('folio_sii', 'Folio SII'), ('documento', 'Tipo doc.'),
        ('despacho', 'Despacho'), ('tipo_sii', 'Tipo SII'), ('direccion', 'Dirección'),
        ('telefono', 'Teléfono'), ('items', 'Ítems'), ('pdf_url', 'PDF'),
    )
    hoja.append([etiqueta for _, etiqueta in campos])
    for registro in datos['resultados']:
        fila: list[object] = []
        for campo, _ in campos:
            valor = request.build_absolute_uri(registro[campo]) if campo == 'pdf_url' else registro[campo]
            if isinstance(valor, str):
                celda = WriteOnlyCell(hoja, value=ILLEGAL_CHARACTERS_RE.sub('', valor)[:32767])
                celda.data_type = 's'
                fila.append(celda)
            else:
                fila.append(valor)
        hoja.append(fila)
    archivo = TemporaryFile()
    try:
        libro.save(archivo)
        archivo.seek(0)
        return FileResponse(
            archivo, as_attachment=True, filename='resumen-logistico.xlsx',
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
    except Exception:
        archivo.close()
        raise
