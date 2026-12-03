"""Auditoría cifrada; los tokens SSI nunca se incluyen en el documento guardado."""

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _sin_secretos(valor: Any) -> Any:
    reservados = {
        'token', 'access_token', 'refresh_token', 'password', 'authorization',
        'seguridad', 'api_key', 'apikey', 'secret', 'client_secret',
    }
    if isinstance(valor, dict):
        if str(valor.get('NOMBRE', '')).casefold() in reservados:
            return {'NOMBRE': '[reservado]'}
        return {k: _sin_secretos(v) for k, v in valor.items()
                if k.casefold() not in reservados}
    if isinstance(valor, list):
        return [_sin_secretos(v) for v in valor]
    return valor


def cifrar(valor: dict[str, Any]) -> str:
    clave = hashlib.sha256(('pedidos-inet-auditoria-v1:' + settings.SECRET_KEY).encode()).digest()
    contenido = json.dumps(_sin_secretos(valor), ensure_ascii=False, allow_nan=False).encode()
    return Fernet(base64.urlsafe_b64encode(clave)).encrypt(contenido).decode('ascii')


class AuditoriaNoDisponible(Exception):
    """No se pudo leer un mensaje de auditoría; nunca habilita un reintento."""


def descifrar(valor: str) -> dict[str, Any]:
    clave = hashlib.sha256(('pedidos-inet-auditoria-v1:' + settings.SECRET_KEY).encode()).digest()
    try:
        datos = json.loads(Fernet(base64.urlsafe_b64encode(clave)).decrypt(valor.encode('ascii')))
    except (InvalidToken, ValueError, UnicodeError, TypeError) as exc:
        raise AuditoriaNoDisponible('No fue posible leer la respuesta guardada.') from exc
    if not isinstance(datos, dict):
        raise AuditoriaNoDisponible('La respuesta guardada no tiene el formato esperado.')
    return _sin_secretos(datos)


def leer_mensajes(solicitud_cifrada: str, respuesta_cifrada: str) -> dict[str, Any]:
    """Lee las instantáneas guardadas, nunca reconstruye datos comerciales actuales."""
    solicitud = descifrar(solicitud_cifrada) if solicitud_cifrada else None
    respuesta = descifrar(respuesta_cifrada) if respuesta_cifrada else None
    envoltura_reconstruida = bool(
        solicitud is not None and 'DocumentoComercial' not in solicitud
        and 'Encabezado' in solicitud and 'Detalle' in solicitud
    )
    if envoltura_reconstruida:
        # Compatibilidad visual: las primeras versiones guardaban el cuerpo
        # comercial sin su envoltura HTTP. Los valores se leen del cifrado.
        solicitud = {'DocumentoComercial': solicitud}
    return {
        'solicitud': solicitud, 'respuesta': respuesta,
        'envoltura_reconstruida': envoltura_reconstruida,
    }
