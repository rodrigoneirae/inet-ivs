from collections.abc import Sequence
from uuid import UUID

from django.db import transaction
from django.db.models import Q

from ..models import ReferenciaVentaInet


def referencias_publicas(claves: Sequence[tuple[int, int, int]]) -> dict[tuple[int, int, int], UUID]:
    """Resuelve claves compuestas sin exponerlas en enlaces ni rutas."""
    unicas = set(claves)
    if not unicas:
        return {}
    with transaction.atomic():
        ReferenciaVentaInet.objects.bulk_create(
            [ReferenciaVentaInet(cajcod=caja, doccod=doc, atenumrea=atencion)
             for caja, doc, atencion in unicas],
            ignore_conflicts=True,
        )
        filtro = Q()
        for caja, doc, atencion in unicas:
            filtro |= Q(cajcod=caja, doccod=doc, atenumrea=atencion)
        return {(ref.cajcod, ref.doccod, ref.atenumrea): ref.public_id
                for ref in ReferenciaVentaInet.objects.filter(filtro)}
