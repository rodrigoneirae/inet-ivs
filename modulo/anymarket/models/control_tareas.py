from datetime import date

from django.db import models


class ControlTareas(models.Model):
    """Configuración operativa única, compartida por web, Beat y workers."""

    clave = models.CharField(max_length=16, primary_key=True, default='anymarket', editable=False)
    importacion_pausada = models.BooleanField(default=False)
    emision_pausada = models.BooleanField(default=False)
    importar_desde = models.DateField(default=date(2026, 10, 27))
