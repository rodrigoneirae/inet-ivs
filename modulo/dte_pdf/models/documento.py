from uuid import uuid4

from django.db import models


class DocumentoPdf(models.Model):
    uuid = models.UUIDField(default=uuid4, unique=True, editable=False)
    tipo_doc = models.CharField(max_length=3)
    folio = models.CharField(max_length=20)
    ruta_relativa = models.CharField(max_length=512, unique=True)
    activo = models.BooleanField(default=True)
    visto_en = models.UUIDField(default=uuid4, editable=False)

    class Meta:
        indexes = [
            models.Index(fields=['tipo_doc', 'folio', 'activo'], name='dte_pdf_busqueda_idx'),
        ]
