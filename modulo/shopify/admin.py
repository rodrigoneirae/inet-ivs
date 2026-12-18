import uuid

from django import forms
from django.contrib import admin
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest

from .models import Tienda
from .models.tienda import _cipher


class TiendaForm(forms.ModelForm):
    credencial = forms.CharField(
        label='Token de Admin API o Client secret', required=False,
        widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'new-password'}),
        help_text='Deja vacío al editar para conservar la credencial existente.',
    )

    class Meta:
        model = Tienda
        fields = ('nombre', 'dominio', 'namespace_entrega', 'client_id', 'activa', 'grupos_consulta', 'grupos_operacion')

    def clean(self) -> dict[str, object]:
        datos = super().clean()
        if not datos.get('credencial') and not self.instance.secreto_cifrado:
            self.add_error('credencial', 'La credencial es obligatoria para una tienda nueva.')
        try:
            _cipher()
        except ImproperlyConfigured as exc:
            self.add_error(None, str(exc))
        return datos

    def clean_namespace_entrega(self) -> str:
        namespace = self.cleaned_data['namespace_entrega']
        if not self.instance._state.adding and self.instance.namespace_entrega != namespace:
            raise forms.ValidationError('No cambies el namespace: los registros anteriores dejarían de ser visibles.')
        return namespace

    def save(self, commit: bool = True) -> Tienda:
        tienda = super().save(commit=False)
        if self.cleaned_data['credencial']:
            tienda.guardar_secreto(self.cleaned_data['credencial'])
        if commit:
            tienda.save()
        return tienda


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

