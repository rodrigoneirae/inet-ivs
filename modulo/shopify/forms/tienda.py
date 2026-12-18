from django import forms
from django.contrib.auth.models import Group
from django.core.exceptions import ImproperlyConfigured

from modulo.shopify.models import Tienda
from modulo.shopify.models.tienda import _cipher


class TiendaForm(forms.ModelForm):
    credencial = forms.CharField(
        label='Token de Admin API o Client secret', required=False, max_length=512,
        widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'new-password'}),
        help_text='Deja vacío al editar para conservar la credencial existente.',
    )
    grupos_consulta = forms.ModelMultipleChoiceField(
        queryset=Group.objects.all().order_by('name'), to_field_name='name', required=False,
    )
    grupos_operacion = forms.ModelMultipleChoiceField(
        queryset=Group.objects.all().order_by('name'), to_field_name='name', required=False,
    )

    class Meta:
        model = Tienda
        fields = ('nombre', 'dominio', 'namespace_entrega', 'client_id', 'activa',
                  'grupos_consulta', 'grupos_operacion')

    def clean(self) -> dict[str, object]:
        datos = super().clean()
        if not datos.get('credencial') and not self.instance.secreto_cifrado:
            self.add_error('credencial', 'La credencial es obligatoria para una tienda nueva.')
        elif not datos.get('credencial') and not self.instance._state.adding and (
            datos.get('client_id') != self.instance.client_id
            or str(datos.get('dominio', '')).strip().lower() != self.instance.dominio
        ):
            self.add_error('credencial', 'Al cambiar el dominio o Client ID, ingresa la nueva credencial.')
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
            self.save_m2m()
        return tienda
