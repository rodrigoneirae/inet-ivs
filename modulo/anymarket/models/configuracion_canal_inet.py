import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower


class ConfiguracionCanalInet(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    canal = models.CharField(max_length=100)
    lista_precio = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    forma_pago = models.PositiveSmallIntegerField(validators=[MaxValueValidator(9999)])
    formas_pago = models.JSONField(default=dict, blank=True)
    condicion_venta = models.PositiveSmallIntegerField(
        blank=True, null=True, validators=[MaxValueValidator(9999)],
    )
    forma_pago_cupon = models.PositiveSmallIntegerField(
        blank=True, null=True, validators=[MaxValueValidator(9999)],
    )
    vendedor = models.PositiveBigIntegerField(
        blank=True, null=True, validators=[MaxValueValidator(999999999999)],
    )
    documento_boleta = models.PositiveSmallIntegerField(
        blank=True, null=True, validators=[MinValueValidator(1), MaxValueValidator(999)],
    )
    documento_factura = models.PositiveSmallIntegerField(
        blank=True, null=True, validators=[MinValueValidator(1), MaxValueValidator(999)],
    )
    producto_despacho = models.CharField(max_length=30, blank=True, default='')
    modo_cliente = models.CharField(
        max_length=10, default='actual',
        choices=[('actual', 'Comportamiento actual'), ('generico', 'RUT genérico'), ('api', 'Comprador por API')],
    )
    boleta_si_falta_tipo = models.BooleanField(default=False)
    activa = models.BooleanField(default=True)
    bodega = models.PositiveIntegerField(
        blank=True, null=True, validators=[MinValueValidator(1), MaxValueValidator(99999)],
    )
    sucursal = models.PositiveSmallIntegerField(
        blank=True, null=True, editable=False, validators=[MaxValueValidator(99)],
    )

    class Meta:
        ordering = ['canal']
        default_permissions = ()
        permissions = [('administrar_canales_inet', 'Administrar configuración de canales I-NET')]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(bodega__isnull=True, sucursal__isnull=True)
                    | models.Q(bodega__isnull=False, bodega__gte=1, bodega__lte=99999,
                               sucursal__isnull=False, sucursal__gte=0, sucursal__lte=99)
                ),
                name='anymarket_canal_bodega_sucursal_valida',
            ),
            models.UniqueConstraint(Lower('canal'), name='anymarket_canal_inet_unico'),
            models.CheckConstraint(condition=~models.Q(canal=''), name='anymarket_canal_inet_no_vacio'),
            models.CheckConstraint(condition=models.Q(lista_precio__gte=1, lista_precio__lte=9999),
                                   name='anymarket_canal_lista_valida'),
            models.CheckConstraint(condition=models.Q(forma_pago__gte=0, forma_pago__lte=9999),
                                   name='anymarket_canal_pago_valido'),
            models.CheckConstraint(
                condition=models.Q(condicion_venta__isnull=True)
                | models.Q(condicion_venta__gte=0, condicion_venta__lte=9999),
                name='anymarket_canal_condicion_valida',
            ),
            models.CheckConstraint(
                condition=models.Q(forma_pago_cupon__isnull=True)
                | models.Q(forma_pago_cupon__gte=0, forma_pago_cupon__lte=9999),
                name='anymarket_canal_cupon_valido',
            ),
            models.CheckConstraint(
                condition=models.Q(vendedor__isnull=True) | models.Q(vendedor__gte=0, vendedor__lte=999999999999),
                name='anymarket_canal_vendedor_valido',
            ),
            models.CheckConstraint(
                condition=models.Q(documento_boleta__isnull=True) | models.Q(documento_boleta__gte=1, documento_boleta__lte=999),
                name='anymarket_canal_boleta_valida',
            ),
            models.CheckConstraint(
                condition=models.Q(documento_factura__isnull=True) | models.Q(documento_factura__gte=1, documento_factura__lte=999),
                name='anymarket_canal_factura_valida',
            ),
        ]

    def clean(self) -> None:
        super().clean()
        self.canal = self.canal.strip().lower()

    def __str__(self) -> str:
        return self.canal
