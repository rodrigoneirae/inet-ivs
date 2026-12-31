from datetime import date, timedelta

from django import forms


class FiltrosResumenLogistico(forms.Form):
    desde = forms.DateField(input_formats=['%Y-%m-%d'])
    hasta = forms.DateField(input_formats=['%Y-%m-%d'])
    pagina = forms.IntegerField(required=False, min_value=1, max_value=10000)

    def clean(self) -> dict[str, object]:
        datos = super().clean()
        desde: date | None = datos.get('desde')
        hasta: date | None = datos.get('hasta')
        if desde and hasta and (hasta < desde or hasta - desde > timedelta(days=92)):
            raise forms.ValidationError('Selecciona un rango válido de hasta 93 días.')
        return datos
