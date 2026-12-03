import uuid

from django.conf import settings
from django.db import models


class IntentoEnvioInet(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pedido = models.ForeignKey('EncPedidoApi', related_name='intentos_envio', on_delete=models.PROTECT)
    numero = models.PositiveIntegerField()
    estado = models.CharField(max_length=2, default='PR')
    detalle = models.CharField(max_length=255, default='', blank=True)
    solicitud_cifrada = models.TextField(default='', editable=False)
    respuesta_cifrada = models.TextField(default='', editable=False)
    solicitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    creado_en = models.DateTimeField(auto_now_add=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)
    historico = models.BooleanField(default=False)

    class Meta:
        ordering = ['numero']
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=['pedido', 'numero'], name='inet_intento_numero_unico')]
