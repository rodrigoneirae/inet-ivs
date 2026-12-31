import logging

from django import forms
from django.conf import settings
from django.db import DatabaseError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from ..models import DispositivoPrecios
from ..services.precios import lista_existe

logger = logging.getLogger(__name__)


class DispositivoPreciosForm(forms.Form):
    nombre = forms.CharField(max_length=100, strip=True)
    lista = forms.IntegerField(min_value=0, max_value=32767)


@require_POST
@never_cache
def crear_dispositivo(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Inicia sesión.'}, status=401)
    if not request.user.is_superuser:
        return JsonResponse({'error': 'No tienes permiso para crear dispositivos.'}, status=403)
    form = DispositivoPreciosForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'error': 'Indica un nombre y una lista I-NET válidos.'}, status=400)
    if 'sqlserver' not in settings.DATABASES:
        return JsonResponse({'error': 'La consulta I-NET no está disponible.'}, status=503)
    nombre: str = form.cleaned_data['nombre']
    lista: int = form.cleaned_data['lista']
    try:
        if not lista_existe(lista):
            return JsonResponse({'error': 'La lista I-NET no existe.'}, status=400)
        dispositivo, token = DispositivoPrecios.crear_con_token(nombre, lista)
    except DatabaseError:
        logger.warning('No se pudo crear un dispositivo de consulta de precios')
        return JsonResponse({'error': 'No fue posible crear el dispositivo.'}, status=503)
    logger.info('Dispositivo de precios creado: %s', dispositivo.public_id)
    return JsonResponse({
        'dispositivo': str(dispositivo.public_id),
        'lista': lista,
        'token': token,
    }, status=201)
