"""Consulta de folios SII de atenciones AnyMarket sin modificar pedidos."""

import logging

from django.db import DatabaseError, connections

from ..models import Pedido
from .importes_inet import ImportePedidoError
from .referencias import referencias_pedido

logger = logging.getLogger(__name__)


def folios_pedidos_inet(pedidos: list[Pedido]) -> dict[int, int | None]:
    """Obtiene AteNum por referencia, OC y documento; None indica consulta no fiable."""
    creados = [pedido for pedido in pedidos if pedido.inet_estado == 'creado']
    if not creados:
        return {}
    referencias: dict[str, tuple[Pedido, str]] = {}
    for pedido in creados:
        try:
            datos = referencias_pedido(pedido)
        except ImportePedidoError:
            continue
        referencias[datos['ClienteReferencia']] = (pedido, datos['NroOrdenCompra'])
    if not referencias:
        return {}
    if 'sqlserver' not in connections:
        return {pedido.pk: None for pedido in creados}
    marcadores = ', '.join(['%s'] * len(referencias))
    try:
        with connections['sqlserver'].cursor() as cursor:
            cursor.execute(
                f'SELECT TOP (201) RTRIM(AteRefKey), RTRIM(AteOrdCom), DocCod, '
                f'AteNumRea, AteNum FROM dbo.ATECLIEN WHERE AteRefKey IN ({marcadores})',
                list(referencias),
            )
            filas = cursor.fetchall()
    except DatabaseError:
        logger.warning('No se pudieron consultar los folios I-NET de los pedidos mostrados.')
        return {pedido.pk: None for pedido in creados}
    if len(filas) > 200:
        logger.warning('La consulta de folios I-NET superó el límite de coincidencias.')
        return {pedido.pk: None for pedido in creados}
    coincidencias: dict[int, list[int]] = {pedido.pk: [] for pedido in creados}
    for referencia, oc, codigo, atencion, folio in filas:
        esperado = referencias.get(referencia)
        if esperado is None:
            continue
        pedido, oc_esperada = esperado
        if (oc != oc_esperada or
                (pedido.inet_tipo_documento and str(codigo) != pedido.inet_tipo_documento) or
                pedido.inet_numero not in (str(atencion), str(folio))):
            continue
        if folio is None or folio == 0:
            coincidencias[pedido.pk].append(0)
        elif isinstance(folio, int) and folio > 0:
            coincidencias[pedido.pk].append(folio)
    return {
        pedido.pk: (coincidencias[pedido.pk][0] if len(coincidencias[pedido.pk]) == 1 else None)
        for pedido in creados
    }
