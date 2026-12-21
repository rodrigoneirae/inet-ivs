from celery import shared_task

from ..services.indice import indexar_pdf


@shared_task(name='modulo.dte_pdf.tasks.indexar_dte_pdf', time_limit=1800)
def indexar_dte_pdf() -> int:
    return indexar_pdf()
