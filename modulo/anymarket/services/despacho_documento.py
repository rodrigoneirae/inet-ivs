"""Dirección de la atención I-NET, independiente del maestro de clientes."""

from typing import Any

from .importes_inet import ImportePedidoError


def preparar_despacho(datos: dict[str, Any]) -> dict[str, str]:
    """Prioriza el despacho original; si no existe, usa la dirección de facturación.

    WSComercial admite dirección, comuna y ciudad en Encabezado.Despacho.
    No se mezclan campos de direcciones distintas ni se inventa una dirección.
    """
    origen = datos.get('shippingAddress')
    if not isinstance(origen, dict) or not origen:
        origen = datos.get('billingAddress')
    if not isinstance(origen, dict):
        return {}

    campos = {
        'DespachoDireccion': (origen.get('address') or origen.get('street'), 40),
        'DespachoComuna': (origen.get('neighborhood') or origen.get('city'), 15),
        'DespachoCiudad': (origen.get('city'), 40),
    }
    despacho: dict[str, str] = {}
    for nombre, (valor, limite) in campos.items():
        if not isinstance(valor, str) or not valor.strip():
            continue
        normalizado = ' '.join(valor.split())
        if len(normalizado) > limite:
            raise ImportePedidoError(f'{nombre} supera el máximo de {limite} caracteres de I-NET.')
        despacho[nombre] = normalizado
    return despacho if 'DespachoDireccion' in despacho else {}
