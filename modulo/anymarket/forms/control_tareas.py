from datetime import date, timedelta

from django import forms
from django.utils import timezone
from zoneinfo import ZoneInfo
from django.conf import settings

from modulo.anymarket.models import ControlTareas


class ControlTareasForm(forms.ModelForm):
    class Meta:
        model = ControlTareas
        fields = ('importacion_pausada', 'emision_pausada', 'importar_desde')

    def clean_importar_desde(self) -> date:
        fecha: date = self.cleaned_data['importar_desde']
        if fecha < date(2026, 10, 27):
            raise forms.ValidationError('La fecha no puede ser anterior al 27/10/2026.')
        if fecha > timezone.localdate(timezone=ZoneInfo(settings.ANYMARKET_TIME_ZONE)) + timedelta(days=365):
            raise forms.ValidationError('La fecha no puede superar un año desde hoy.')
        return fecha
