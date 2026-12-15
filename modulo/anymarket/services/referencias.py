"""Referencias comerciales estables para documentos AnyMarket."""

import re
from typing import Any

from ..models import Pedido
from .canales import codigo_canal
from .importes_inet import ImportePedidoError


def referencias_pedido(pedido: Pedido) -> dict[str, Any]:
    """Mantiene la referencia estable y agrega la OC de todos los canales."""
    datos = pedido.datos
    canal = datos.get('marketPlace')
    numero = datos.get('marketPlaceNumber')
    if not isinstance(numero, (str, int)) or isinstance(numero, bool):
        raise ImportePedidoError('El pedido no tiene número de OC válido.')
    numero = str(numero).strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,15}', numero, flags=re.ASCII):
        raise ImportePedidoError('La OC debe tener entre 1 y 16 caracteres alfanuméricos.')
    resultado: dict[str, Any] = {
        'ClienteReferencia': f'ANYMARKET-{pedido.anymarket_id}',
        'Modulo': 'W16',
    }
    if isinstance(canal, str) and canal.strip().casefold() == 'shopify':
        prefijo = {
            'c52434-09': 'Y',
            'www-wens-cl': 'W',
        }.get(codigo_canal(datos).casefold(), 'P')
        resultado['NroOrdenCompra'] = f'{prefijo}_{numero}' if len(numero) <= 13 else numero[-15:]
    else:
        resultado['NroOrdenCompra'] = numero[-15:]
    return resultado
