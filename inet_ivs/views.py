from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpRequest, HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@require_safe
@never_cache
def inicio(request: HttpRequest) -> HttpResponse:
    """Entregar la interfaz Astro compilada mediante el middleware de Django."""
    try:
        archivo = (settings.BASE_DIR / 'frontend' / 'dist' / 'index.html').open('rb')
    except FileNotFoundError:
        return HttpResponse('La interfaz Astro aún no está compilada.', status=503, content_type='text/plain')
    return FileResponse(archivo, content_type='text/html; charset=utf-8')


@login_required
@permission_required('anymarket.view_pedido', raise_exception=True)
@require_safe
@never_cache
def pedidos(request: HttpRequest) -> HttpResponse:
    return inicio(request)


@login_required
@permission_required(('pedidos_inet.view_encpedidoapi', 'pedidos_inet.view_detpedidoapi'), raise_exception=True)
@require_safe
@never_cache
def documentos_inet(request: HttpRequest) -> HttpResponse:
    return inicio(request)


@login_required
@permission_required('informat.consultar_stock', raise_exception=True)
@require_safe
@never_cache
def stock(request: HttpRequest) -> HttpResponse:
    return inicio(request)


@login_required
@permission_required('inventario.supervisar_inventario', raise_exception=True)
@require_safe
@never_cache
def pagina_inventarios(request: HttpRequest) -> HttpResponse:
    try:
        archivo = (settings.BASE_DIR / 'frontend' / 'dist' / 'inventarios' / 'index.html').open('rb')
    except FileNotFoundError:
        return HttpResponse('La interfaz Astro aún no está compilada.', status=503, content_type='text/plain')
    return FileResponse(archivo, content_type='text/html; charset=utf-8')


@login_required
@require_safe
@never_cache
def configurar_usuarios(request: HttpRequest) -> HttpResponse:
    if not request.user.is_superuser:
        raise PermissionDenied
    return inicio(request)


@login_required
@require_safe
@never_cache
def configuracion(request: HttpRequest) -> HttpResponse:
    if not (request.user.is_superuser or request.user.has_perm('informat.administrar_token')
            or request.user.has_perm('anymarket.administrar_canales_inet')):
        raise PermissionDenied
    return inicio(request)
