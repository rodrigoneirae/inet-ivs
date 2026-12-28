import uuid

from django.db import models


class ReferenciaVentaInet(models.Model):
    """Referencia pública estable para la clave compuesta de una atención I-NET."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cajcod = models.SmallIntegerField()
    doccod = models.SmallIntegerField()
    atenumrea = models.IntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['cajcod', 'doccod', 'atenumrea'], name='informat_venta_erp_unica'),
        ]
