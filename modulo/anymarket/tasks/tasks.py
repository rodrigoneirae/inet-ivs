from celery import shared_task
from django.db import DatabaseError

from modulo.anymarket.services import AnyMarketError, reconciliar, sincronizar
from modulo.anymarket.services.emision_automatica import crear_documentos_nuevos, reintentar_documentos_sin_envio


@shared_task(name='modulo.anymarket.tasks.sincronizar_pedidos',
             ignore_result=True, autoretry_for=(AnyMarketError, DatabaseError),
             retry_backoff=True, retry_kwargs={'max_retries': 3})
def sincronizar_pedidos() -> None:
    sincronizar()


@shared_task(name='modulo.anymarket.tasks.reconciliar_pedidos',
              ignore_result=True, autoretry_for=(AnyMarketError, DatabaseError),
              retry_backoff=60, retry_backoff_max=600, retry_kwargs={'max_retries': 3})
def reconciliar_pedidos() -> None:
    reconciliar()


@shared_task(name='modulo.anymarket.tasks.crear_documentos_pendientes',
             ignore_result=True, soft_time_limit=210, time_limit=240)
def crear_documentos_pendientes() -> int:
    return crear_documentos_nuevos()


@shared_task(name='modulo.anymarket.tasks.reintentar_documentos_seguros',
             ignore_result=True, soft_time_limit=210, time_limit=240)
def reintentar_documentos_seguros() -> int:
    return reintentar_documentos_sin_envio()
