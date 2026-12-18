import logging
from uuid import UUID

from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from modulo.shopify.forms import TiendaForm
from modulo.shopify.models import Tienda
from modulo.shopify.services import cache_pedidos

logger = logging.getLogger(__name__)


def _denegado(request: HttpRequest) -> JsonResponse | None:
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Debes iniciar sesión.'}, status=401)
    if not request.user.is_superuser:
        return JsonResponse({'error': 'Acceso no autorizado.'}, status=403)
    return None


def _serializar(tienda: Tienda) -> dict[str, object]:
    return {
        'uuid': str(tienda.uuid), 'nombre': tienda.nombre, 'dominio': tienda.dominio,
        'namespace_entrega': tienda.namespace_entrega, 'client_id': tienda.client_id,
        'activa': tienda.activa,
        'grupos_consulta': [grupo.name for grupo in tienda.grupos_consulta.all()],
        'grupos_operacion': [grupo.name for grupo in tienda.grupos_operacion.all()],
    }


@require_GET
@never_cache
def listado(request: HttpRequest) -> JsonResponse:
    if denegado := _denegado(request):
        return denegado
    tiendas = Tienda.objects.prefetch_related('grupos_consulta', 'grupos_operacion').all()
    return JsonResponse({
        'tiendas': [_serializar(tienda) for tienda in tiendas],
        'grupos': list(Group.objects.order_by('name').values_list('name', flat=True)),
    })


def _guardar(request: HttpRequest, instancia: Tienda) -> JsonResponse:
    formulario = TiendaForm(request.POST, instance=instancia)
    if not formulario.is_valid():
        campos = {campo: errores[0] for campo, errores in formulario.errors.items()}
        campo, mensaje = next(iter(campos.items()))
        etiqueta = formulario.fields[campo].label if campo in formulario.fields else 'Tienda'
        return JsonResponse({'error': f'{etiqueta}: {mensaje}', 'campos': campos}, status=400)
    try:
        with transaction.atomic():
            tienda = formulario.save()
    except IntegrityError:
        return JsonResponse({'error': 'El dominio o namespace ya está registrado.'}, status=400)
    transaction.on_commit(lambda: cache_pedidos.invalidar(tienda.uuid))
    logger.info('Configuración Shopify guardada: tienda %s, usuario %s.', tienda.uuid, request.user.pk)
    return JsonResponse({'tienda': _serializar(tienda), 'mensaje': 'Tienda Shopify guardada.'})


@require_POST
@never_cache
def crear(request: HttpRequest) -> JsonResponse:
    if denegado := _denegado(request):
        return denegado
    return _guardar(request, Tienda())


@require_POST
@never_cache
def editar(request: HttpRequest, tienda_uuid: UUID) -> JsonResponse:
    if denegado := _denegado(request):
        return denegado
    with transaction.atomic():
        tienda = Tienda.objects.select_for_update().filter(uuid=tienda_uuid).first()
        if tienda is None:
            return JsonResponse({'error': 'Tienda no encontrada.'}, status=404)
        return _guardar(request, tienda)
