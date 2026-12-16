"""Conciliación segura de una atención existente sin reenviar documentos."""

from uuid import UUID

from django.db import connections, transaction

from ..models import IntentoInet, Pedido
from .importes_inet import ImportePedidoError
from .referencias import referencias_pedido


class ConciliacionNoDisponible(Exception):
    """La atención no se pudo confirmar de forma inequívoca."""


def buscar_atenciones(referencia: str) -> list[tuple[int, int, int, str, int]]:
    with connections['sqlserver'].cursor() as cursor:
        cursor.execute(
            'SELECT TOP (2) AteNumRea, DocCod, AteNum, RTRIM(AteOrdCom), AteEst '
            'FROM dbo.ATECLIEN WHERE AteRefKey = %s',
            [referencia],
        )
        return list(cursor.fetchall())


def atencion_confirmada(pedido: Pedido) -> tuple[int, int] | None:
    if not pedido.intentos_inet.filter(resultado='revision').exclude(solicitud_cifrada='').exists():
        return None
    try:
        referencias = referencias_pedido(pedido)
    except ImportePedidoError:
        return None
    filas = buscar_atenciones(referencias['ClienteReferencia'])
    if len(filas) != 1:
        return None
    atencion, codigo, numero, oc, estado = filas[0]
    if (not isinstance(atencion, int) or atencion <= 0
            or not isinstance(codigo, int) or codigo <= 0
            or numero != 0 or estado != 0
            or oc != referencias['NroOrdenCompra']):
        return None
    return atencion, codigo


def conciliar_pedido(uuid_pedido: UUID) -> tuple[int, int]:
    """Consulta I-NET y cambia de estado solo con una coincidencia única."""
    pedido = Pedido.objects.get(uuid=uuid_pedido)
    if pedido.inet_estado != 'revision':
        raise ConciliacionNoDisponible('El pedido no está en revisión.')
    if 'sqlserver' not in connections:
        raise ConciliacionNoDisponible('No está disponible la consulta a I-NET.')
    try:
        referencias_originales = referencias_pedido(pedido)
    except ImportePedidoError as exc:
        raise ConciliacionNoDisponible('La referencia del pedido no es válida.') from exc
    resultado = atencion_confirmada(pedido)
    if resultado is None:
        raise ConciliacionNoDisponible('No se encontró una atención única que coincida con la OC.')
    atencion, codigo = resultado
    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
        try:
            referencias_actuales = referencias_pedido(pedido)
        except ImportePedidoError as exc:
            raise ConciliacionNoDisponible('El pedido cambió durante la conciliación.') from exc
        if pedido.inet_estado != 'revision' or referencias_actuales != referencias_originales:
            raise ConciliacionNoDisponible('El pedido cambió durante la conciliación.')
        pedido.inet_estado = 'creado'
        pedido.inet_numero = str(atencion)
        pedido.inet_tipo_documento = str(codigo)
        pedido.inet_error = ''
        pedido.save(update_fields=['inet_estado', 'inet_numero', 'inet_tipo_documento', 'inet_error'])
        IntentoInet.objects.create(
            pedido=pedido, resultado='creado',
            detalle=f'Conciliado con I-NET sin reenvío: atención {atencion}, documento {codigo}.',
        )
    return resultado
