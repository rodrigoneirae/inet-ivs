import re
import uuid

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import models

DOMINIO = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.myshopify\.com')


def _cipher() -> Fernet:
    key = settings.SHOPIFY_CREDENTIAL_KEY
    if not key:
        raise ImproperlyConfigured('Configura SHOPIFY_CREDENTIAL_KEY antes de guardar tiendas Shopify.')
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured('SHOPIFY_CREDENTIAL_KEY no es una clave Fernet válida.') from exc


class Tienda(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nombre = models.CharField(max_length=80)
    dominio = models.CharField(max_length=90, unique=True)
    namespace_entrega = models.SlugField(max_length=40, unique=True, help_text='Ej.: shopify_yaku; conservar la clave de la tienda anterior.')
    client_id = models.CharField(max_length=32, blank=True)
    secreto_cifrado = models.TextField()
    activa = models.BooleanField(default=True)
    grupos_consulta = models.ManyToManyField(Group, blank=True, related_name='tiendas_shopify_consulta')
    grupos_operacion = models.ManyToManyField(Group, blank=True, related_name='tiendas_shopify_operacion')

    class Meta:
        permissions = [
            ('consultar_shopify', 'Consultar pedidos de tiendas Shopify autorizadas'),
            ('operar_shopify', 'Editar direcciones y entregas de tiendas Shopify autorizadas'),
        ]
        ordering = ['nombre']

    def __str__(self) -> str:
        return self.nombre

    def clean(self) -> None:
        self.dominio = self.dominio.strip().lower()
        if not DOMINIO.fullmatch(self.dominio):
            raise ValidationError({'dominio': 'Usa el dominio tienda.myshopify.com, sin protocolo ni ruta.'})
        if self.client_id and not re.fullmatch(r'[0-9a-fA-F]{32}', self.client_id):
            raise ValidationError({'client_id': 'El Client ID debe contener 32 caracteres hexadecimales.'})

    def guardar_secreto(self, valor: str) -> None:
        if not valor.strip():
            raise ValidationError('Se requiere un token o Client secret.')
        self.secreto_cifrado = _cipher().encrypt(valor.strip().encode()).decode()

    def secreto(self) -> str:
        try:
            return _cipher().decrypt(self.secreto_cifrado.encode()).decode()
        except InvalidToken as exc:
            raise ImproperlyConfigured('No se pudo descifrar la credencial Shopify; revisa la clave del entorno.') from exc


class ReferenciaPedido(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tienda = models.ForeignKey(Tienda, on_delete=models.CASCADE, related_name='referencias')
    gid = models.CharField(max_length=60)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('tienda', 'gid'), name='shopify_tienda_pedido_unico')]
