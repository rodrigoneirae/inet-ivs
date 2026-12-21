"""Autenticación acotada a la descarga de PDF NC para integraciones externas."""

import hashlib
import logging
import re

from django.core.cache import caches
from django.db.models import Q
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from redis.exceptions import RedisError

from ..models import TokenConsultaPdf

logger = logging.getLogger(__name__)
FORMATO_TOKEN = re.compile(r'^[A-Za-z0-9_-]{64}$')


def _limitar(clave: str, maximo: int) -> bool:
    cache = caches['api_rate_limit']
    if cache.add(clave, 1, timeout=60):
        return True
    try:
        return cache.incr(clave) <= maximo
    except ValueError:
        return cache.add(clave, 1, timeout=60)


def autorizar_pdf(request: HttpRequest) -> JsonResponse | None:
    header = request.headers.get('Authorization')
    if header is None:
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Inicia sesión.'}, status=401)
        if not request.user.has_perm('dte_pdf.view_documentopdf'):
            return JsonResponse({'error': 'No tienes permiso para consultar PDF.'}, status=403)
        return None
    ip = hashlib.sha256(request.META.get('REMOTE_ADDR', '').encode()).hexdigest()
    try:
        if not _limitar(f'dte-pdf:ip:{ip}', 120):
            return JsonResponse({'error': 'Demasiadas solicitudes.'}, status=429)
    except RedisError:
        logger.warning('No está disponible el límite de solicitudes de PDF NC.')
        return JsonResponse({'error': 'Servicio temporalmente no disponible.'}, status=503)
    if not header.startswith('Bearer ') or not FORMATO_TOKEN.fullmatch(header[7:]):
        return JsonResponse({'error': 'Token no válido.'}, status=401)
    huella = hashlib.sha256(header[7:].encode('ascii')).hexdigest()
    registro = TokenConsultaPdf.objects.filter(
        Q(expira_en__isnull=True) | Q(expira_en__gt=timezone.now()),
        token_hash=huella, activo=True,
    ).first()
    if registro is None:
        return JsonResponse({'error': 'Token no válido.'}, status=401)
    try:
        if not _limitar(f'dte-pdf:token:{huella}', 60):
            return JsonResponse({'error': 'Demasiadas solicitudes.'}, status=429)
    except RedisError:
        logger.warning('No está disponible el límite de solicitudes de PDF NC.')
        return JsonResponse({'error': 'Servicio temporalmente no disponible.'}, status=503)
    logger.info('Acceso a PDF NC autorizado mediante token %s.', registro.uuid)
    return None
