"""Dirección de la atención I-NET, independiente del maestro de clientes."""

import re
from typing import Any

from .importes_inet import ImportePedidoError


def _quitar_ciudad_repetida(direccion: str, ciudad: object) -> str:
    """Quita ciudad duplicada entre números o repetida al final con guion.

    Conserva los números y referencias de la dirección; city sigue en su campo.
    """
    if not isinstance(ciudad, str) or not ciudad.strip():
        return direccion
    nombre = re.escape(' '.join(ciudad.split()))
    patron = rf'(?<=\d)\s+{nombre}\s+(?=\d+[A-Za-z]?$)'
    direccion = re.sub(patron, ' ', direccion, count=1, flags=re.IGNORECASE)
    return re.sub(rf'\s+{nombre}\s*-\s*{nombre}$', '', direccion, flags=re.IGNORECASE)


def _abreviar_direccion(direccion: str) -> str:
    """Abrevia palabras explícitas y puntuación, sin truncar el domicilio."""
    for patron, reemplazo in ((r'^Avenida\b', 'Av.'), (r'\bSector\b', 'Sec.'),
                              (r',\s*', ' ')):
        if len(direccion) <= 40:
            break
        direccion = re.sub(patron, reemplazo, direccion, flags=re.IGNORECASE)
        direccion = ' '.join(direccion.split())
    return direccion


def preparar_despacho(datos: dict[str, Any]) -> dict[str, str | int]:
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
        if nombre == 'DespachoDireccion' and len(normalizado) > limite:
            normalizado = _quitar_ciudad_repetida(normalizado, origen.get('city'))
            if len(normalizado) > limite:
                normalizado = _abreviar_direccion(normalizado)
        if len(normalizado) > limite:
            raise ImportePedidoError(f'{nombre} supera el máximo de {limite} caracteres de I-NET.')
        despacho[nombre] = normalizado
    if 'DespachoDireccion' not in despacho:
        return {}
    return {
        'DespachoVia': 0,
        **despacho,
        'DespachoTransportista': 0,
        'DespachoChofer': 0,
        'DespachoPatente': '',
        'DespachoTarifaTransporte': 0,
    }
