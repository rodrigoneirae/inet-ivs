from django.db import models


class ConsultaVentas(models.Model):
    """Permiso de lectura para el estado de pedidos del ERP."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [('consultar_ventas', 'Puede consultar el estado de ventas en I-NET')]
        verbose_name = 'consulta de ventas'
