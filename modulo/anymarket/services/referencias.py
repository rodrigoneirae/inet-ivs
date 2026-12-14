"""Referencias comerciales estables para documentos AnyMarket."""

import re
from typing import Any

from ..models import Pedido
from .importes_inet import ImportePedidoError


def referencias_pedido(pedido: Pedido) -> dict[str, Any]:
    """Mantiene la referencia estable y agrega la OC para PORTOMENAJE."""
    datos = pedido.datos
    canal = datos.get('marketPlace')
    resultado: dict[str, Any] = {
        'ClienteReferencia': f'ANYMARKET-{pedido.anymarket_id}',
        'Modulo': 'W16',
    }
    if isinstance(canal, str) and canal.strip().casefold() == 'shopify':
        numero = datos.get('marketPlaceNumber')
        if not isinstance(numero, (str, int)) or isinstance(numero, bool):
            raise ImportePedidoError('El pedido de PORTOMENAJE no tiene número de OC válido.')
        numero = str(numero).strip()
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,12}', numero, flags=re.ASCII):
            raise ImportePedidoError('El número de OC de PORTOMENAJE debe tener hasta 13 caracteres alfanuméricos.')
        resultado['NroOrdenCompra'] = f'P_{numero}'
    return resultado
