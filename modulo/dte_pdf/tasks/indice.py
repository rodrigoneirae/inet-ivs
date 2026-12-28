import logging

from celery import shared_task
from django.conf import settings
from redis import Redis

from ..services.indice import indexar_pdf, indexar_pdf_recientes

logger = logging.getLogger(__name__)
CLAVE_BLOQUEO = 'dte-pdf:indexacion'


def _ejecutar_indexacion(*, recientes: bool) -> int:
    cliente = Redis.from_url(settings.CELERY_BROKER_URL)
    bloqueo = cliente.lock(CLAVE_BLOQUEO, timeout=1500, blocking=False)
    try:
        if not bloqueo.acquire():
            logger.info('Indexación DTE PDF omitida: otro recorrido está en curso.')
            return 0
        try:
            return indexar_pdf_recientes() if recientes else indexar_pdf()
        finally:
            bloqueo.release()
    finally:
        cliente.close()


@shared_task(name='modulo.dte_pdf.tasks.indexar_dte_pdf', time_limit=1200)
def indexar_dte_pdf() -> int:
    return _ejecutar_indexacion(recientes=False)


@shared_task(name='modulo.dte_pdf.tasks.indexar_dte_pdf_recientes', time_limit=1200)
def indexar_dte_pdf_recientes() -> int:
    return _ejecutar_indexacion(recientes=True)
