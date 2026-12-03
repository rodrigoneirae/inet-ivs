from typing import Any

from django import forms

from ..models import EncPedidoApi


class FiltrosDocumentosForm(forms.Form):
    busqueda = forms.CharField(required=False, max_length=100)
    documento = forms.IntegerField(required=False, min_value=1, max_value=999)
    origen = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('0', 'Atención'), ('2', 'Pedido')))
    estado = forms.ChoiceField(required=False, choices=(('', 'Todos'), *EncPedidoApi.EstadoEnvioChoices.choices))
    desde = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    hasta = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    pagina = forms.IntegerField(required=False, min_value=1, max_value=100000)

    def clean(self) -> dict[str, Any]:
        datos = super().clean()
        if datos.get('desde') and datos.get('hasta') and datos['desde'] > datos['hasta']:
            raise forms.ValidationError('El rango de fechas no es válido.')
        return datos


class ConfirmarEnvioForm(forms.Form):
    confirmar = forms.BooleanField(required=True)


class ConfirmarReintentoForm(ConfirmarEnvioForm):
    verificado_en_inet = forms.BooleanField(required=True)
    revision = forms.RegexField(regex=r'\A[0-9a-f]{64}\Z', max_length=64, min_length=64)
