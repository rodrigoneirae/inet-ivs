import uuid

from django.contrib import admin
from django.http import HttpRequest

from .forms import TiendaForm
from .models import Tienda


@admin.register(Tienda)
class TiendaAdmin(admin.ModelAdmin):
    form = TiendaForm
    list_display = ('nombre', 'dominio', 'activa')
    list_filter = ('activa',)
    search_fields = ('nombre', 'dominio')
    readonly_fields = ('uuid',)
    fields = ('uuid', 'nombre', 'dominio', 'namespace_entrega', 'client_id', 'credencial',
              'activa', 'grupos_consulta', 'grupos_operacion')
    filter_horizontal = ('grupos_consulta', 'grupos_operacion')

    def has_module_permission(self, request: HttpRequest) -> bool:
        return request.user.is_superuser

    def has_view_permission(self, request: HttpRequest, obj: Tienda | None = None) -> bool:
        return request.user.is_superuser

    def has_add_permission(self, request: HttpRequest) -> bool:
        return request.user.is_superuser

    def has_change_permission(self, request: HttpRequest, obj: Tienda | None = None) -> bool:
        return request.user.is_superuser

    def has_delete_permission(self, request: HttpRequest, obj: Tienda | None = None) -> bool:
        return request.user.is_superuser

    def get_object(self, request: HttpRequest, object_id: str, from_field: str | None = None) -> Tienda | None:
        try:
            uuid.UUID(str(object_id))
        except (ValueError, TypeError):
            return None
        return Tienda.objects.filter(uuid=object_id).first()

