"""Comprobaciones de configuración del módulo Informat."""
from collections.abc import Sequence
from typing import Any

from django.apps import AppConfig
from django.conf import settings
from django.core.checks import CheckMessage, Tags, Warning, register


@register(Tags.security)
def http_sin_cifrar(app_configs: Sequence[AppConfig] | None, **kwargs: Any) -> list[CheckMessage]:
    """Advierte cuando está activa la excepción de HTTP hacia Informat."""
    if settings.DEBUG or not settings.INFORMAT_PERMITIR_HTTP:
        return []
    mensajes: list[CheckMessage] = [
        Warning(
            'Informat se consulta por HTTP sin cifrar.',
            hint='Las credenciales de SSI y el token viajan en claro: usa una red privada '
                 'o un túnel cifrado, o publica el servicio con HTTPS.',
            id='informat.W001',
        )
    ]
    if not settings.INFORMAT_HTTP_HOSTS_PERMITIDOS:
        mensajes.append(Warning(
            'INFORMAT_HTTP_HOSTS_PERMITIDOS está vacío: no se autorizará ningún host HTTP.',
            hint='Indica el host o la IP de Informat, separados por comas.',
            id='informat.W002',
        ))
    return mensajes
