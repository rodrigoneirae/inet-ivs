"""Comprobaciones de configuración del módulo Informat."""
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from django.apps import AppConfig
from django.conf import settings
from django.core.checks import CheckMessage, Tags, Warning, register

URLS_INFORMAT: tuple[str, ...] = ('URLTOKEN', 'URL_WSPRODUCTOSVENTAS', 'URL_WSCOMERCIAL')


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


@register(Tags.security)
def hosts_http_sin_autorizar(app_configs: Sequence[AppConfig] | None, **kwargs: Any) -> list[CheckMessage]:
    """Avisa si una URL HTTP configurada apunta a un host fuera de la lista permitida."""
    if settings.DEBUG or not settings.INFORMAT_PERMITIR_HTTP:
        return []
    permitidos = settings.INFORMAT_HTTP_HOSTS_PERMITIDOS
    if not permitidos:
        return []
    mensajes: list[CheckMessage] = []
    for nombre in URLS_INFORMAT:
        url = getattr(settings, nombre, '')
        partes = urlsplit(url)
        if partes.scheme != 'http':
            continue
        if partes.hostname in permitidos or partes.netloc.lower() in permitidos:
            continue
        mensajes.append(Warning(
            f'{nombre} usa HTTP y su host no está en INFORMAT_HTTP_HOSTS_PERMITIDOS.',
            hint='Agrega el host (sin ruta, con puerto solo si la URL lo incluye) o usa HTTPS.',
            id='informat.W003',
        ))
    return mensajes
