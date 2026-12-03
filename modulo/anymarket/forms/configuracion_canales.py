from django import forms

from ..models import ConfiguracionCanalInet


class ConfiguracionCanalInetForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionCanalInet
        fields = ['canal', 'lista_precio', 'forma_pago', 'activa']

    def clean_canal(self) -> str:
        canal = self.cleaned_data['canal'].strip().lower()
        if not canal:
            raise forms.ValidationError('Ingresa el código original del canal AnyMarket.')
        return canal
