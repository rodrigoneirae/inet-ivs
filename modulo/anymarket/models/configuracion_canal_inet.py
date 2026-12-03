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
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ['canal']
        default_permissions = ()
        permissions = [('administrar_canales_inet', 'Administrar configuración de canales I-NET')]
        constraints = [
            models.UniqueConstraint(Lower('canal'), name='anymarket_canal_inet_unico'),
            models.CheckConstraint(condition=~models.Q(canal=''), name='anymarket_canal_inet_no_vacio'),
            models.CheckConstraint(condition=models.Q(lista_precio__gte=1, lista_precio__lte=9999),
                                   name='anymarket_canal_lista_valida'),
            models.CheckConstraint(condition=models.Q(forma_pago__gte=0, forma_pago__lte=9999),
                                   name='anymarket_canal_pago_valido'),
        ]

    def clean(self) -> None:
        super().clean()
        self.canal = self.canal.strip().lower()

    def __str__(self) -> str:
        return self.canal
