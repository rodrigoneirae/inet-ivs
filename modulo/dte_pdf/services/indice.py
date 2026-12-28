"""Índice de PDFs NC de una empresa; el recurso SMB nunca se busca por petición."""

import logging
import os
import re
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from ..models import DocumentoPdf

logger = logging.getLogger(__name__)
NOMBRE = re.compile(r'^DTE_(?P<tipo>[0-9]{1,3})_(?P<folio>[0-9]{1,20})_NC_[^/\\]+\.pdf$', re.IGNORECASE)


def raiz_pdf() -> Path:
    configuracion = settings.DTE_PDF_SOURCE_DIR
    if not configuracion:
        raise ImproperlyConfigured('DTE_PDF_SOURCE_DIR no está configurado.')
    return Path(configuracion).resolve(strict=True)


def indexar_pdf(fecha: date | None = None, *, esperar_copia: bool = False) -> int:
    """Indexa una fecha sin desactivar otros registros, o recorre toda la raíz."""
    raiz = raiz_pdf()
    if not raiz.is_dir():
        raise NotADirectoryError(raiz)
    recorrido = uuid.uuid4()
    encontrados = 0

    def error_recorrido(error: OSError) -> None:
        raise error

    if fecha is None:
        carpetas = os.walk(raiz, onerror=error_recorrido, followlinks=False)
        activas: set[str] = set()
    else:
        carpeta_fecha = raiz / fecha.strftime('%Y/%m/%d')
        if not carpeta_fecha.is_dir():
            raise FileNotFoundError(carpeta_fecha)
        carpetas = [(str(carpeta_fecha), [], os.listdir(carpeta_fecha))]
        activas = set(DocumentoPdf.objects.filter(
            ruta_relativa__startswith=f'{fecha.strftime("%Y/%m/%d")}/', activo=True,
        ).values_list('ruta_relativa', flat=True))

    for carpeta, _, nombres in carpetas:
        directorio = Path(carpeta)
        partes = directorio.relative_to(raiz).parts
        if (len(partes) != 3
                or [len(item) for item in partes] != [4, 2, 2]
                or any(not item.isdigit() for item in partes)):
            continue
        try:
            date(int(partes[0]), int(partes[1]), int(partes[2]))
        except ValueError:
            continue
        for nombre in nombres:
            coincidencia = NOMBRE.fullmatch(nombre)
            if coincidencia is None:
                continue
            archivo = directorio / nombre
            if not archivo.is_file() or not archivo.resolve().is_relative_to(raiz):
                continue
            ruta = archivo.relative_to(raiz).as_posix()
            # En el recorrido frecuente, esperar a que termine una copia SMB.
            if esperar_copia and ruta not in activas and time.time() - archivo.stat().st_mtime < 15:
                continue
            if ruta not in activas:
                DocumentoPdf.objects.update_or_create(
                    ruta_relativa=ruta,
                    defaults={
                        'tipo_doc': coincidencia['tipo'],
                        'folio': coincidencia['folio'],
                        'activo': True,
                        'visto_en': recorrido,
                    },
                )
            encontrados += 1
    if encontrados and fecha is None:
        DocumentoPdf.objects.filter(activo=True).exclude(visto_en=recorrido).update(activo=False)
    elif not encontrados and not esperar_copia:
        logger.warning('Índice DTE PDF vacío; se conservan los registros previos.')
    return encontrados


def indexar_pdf_recientes(hoy: date | None = None) -> int:
    """Incorpora PDF de los últimos tres días sin desactivar el histórico."""
    raiz = raiz_pdf()
    if not raiz.is_dir():
        raise NotADirectoryError(raiz)
    actual = hoy or datetime.now(ZoneInfo(settings.CELERY_TIMEZONE)).date()
    encontrados = 0
    for dias in range(3):
        fecha = actual - timedelta(days=dias)
        if (raiz / fecha.strftime('%Y/%m/%d')).is_dir():
            encontrados += indexar_pdf(fecha, esperar_copia=True)
    return encontrados
