"""Caché efímera del listado Shopify, aislada por usuario y tienda.

Usa la caché local en memoria: el listado puede contener nombres de clientes
y no debe persistirse en Redis. Cada proceso caduca sus datos en 30 segundos.
"""

import hashlib
import json
import uuid
from uuid import UUID

from django.core.cache import caches

LISTADO_TTL = 30


def _version_clave(tienda_uuid: UUID) -> str:
    return f'shopify:listado:version:{tienda_uuid}'


def _clave(tienda_uuid: UUID, usuario_pk: object, busqueda: str,
           after: str | None, before: str | None) -> str:
    cache = caches['default']
    version = cache.get(_version_clave(tienda_uuid), '0')
    parametros = json.dumps(
        [str(tienda_uuid), str(usuario_pk), str(version), busqueda, after, before],
        separators=(',', ':'), ensure_ascii=True,
    )
    return f'shopify:listado:{hashlib.sha256(parametros.encode()).hexdigest()}'


def obtener(tienda_uuid: UUID, usuario_pk: object, busqueda: str,
            after: str | None, before: str | None) -> dict | None:
    clave = _clave(tienda_uuid, usuario_pk, busqueda, after, before)
    return caches['default'].get(clave)


def guardar(tienda_uuid: UUID, usuario_pk: object, busqueda: str,
            after: str | None, before: str | None, resultado: dict) -> None:
    clave = _clave(tienda_uuid, usuario_pk, busqueda, after, before)
    caches['default'].set(clave, resultado, timeout=LISTADO_TTL)


def invalidar(tienda_uuid: UUID) -> None:
    caches['default'].set(_version_clave(tienda_uuid), uuid.uuid4().hex, timeout=LISTADO_TTL)
