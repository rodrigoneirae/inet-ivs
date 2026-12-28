"""Dirección de entrega de AnyMarket en las observaciones de I-NET."""

from typing import Any


def _direccion_original(datos: dict[str, Any]) -> str:
    """Prioriza envío, luego facturación, solo si informan un domicilio."""
    for clave in ('shippingAddress', 'billingAddress'):
        origen = datos.get(clave)
        if not isinstance(origen, dict):
            continue
        for campo in ('address', 'street'):
            valor = origen.get(campo)
            if isinstance(valor, str) and valor.strip():
                return ' '.join(valor.split())
    return ''


def observacion_despacho(datos: dict[str, Any]) -> dict[str, str]:
    """ObservacionDos admite 80 caracteres; la dirección íntegra queda en Pedido.datos."""
    direccion = _direccion_original(datos)
    if not direccion:
        return {}
    return {'ObservacionDos': direccion if len(direccion) <= 80 else direccion[:77].rstrip() + '...'}
