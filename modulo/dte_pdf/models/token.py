import hashlib
import secrets
from datetime import timedelta
from uuid import uuid4

from django.db import models
from django.utils import timezone


class TokenConsultaPdf(models.Model):
    uuid = models.UUIDField(default=uuid4, unique=True, editable=False)
    nombre = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    expira_en = models.DateTimeField()

    @classmethod
    def emitir(cls, nombre: str, *, dias: int = 90) -> tuple['TokenConsultaPdf', str]:
        if not nombre.strip() or len(nombre.strip()) > 80 or not 1 <= dias <= 365:
            raise ValueError('Indica un nombre y una vigencia entre 1 y 365 días.')
        secreto = secrets.token_urlsafe(48)
        registro = cls.objects.create(
            nombre=nombre.strip(),
            token_hash=hashlib.sha256(secreto.encode('ascii')).hexdigest(),
            expira_en=timezone.now() + timedelta(days=dias),
        )
        return registro, secreto
