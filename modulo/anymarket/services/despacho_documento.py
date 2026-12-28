"""Dirección de la atención I-NET, independiente del maestro de clientes."""

import re
from typing import Any

from .importes_inet import ImportePedidoError


def _origen_despacho(datos: dict[str, Any]) -> dict[str, Any]:
    origen = datos.get('shippingAddress')
    if not isinstance(origen, dict) or not origen:
        origen = datos.get('billingAddress')
    return origen if isinstance(origen, dict) else {}


def _direccion_original(origen: dict[str, Any]) -> str:
    valor = origen.get('address') or origen.get('street')
    return ' '.join(valor.split()) if isinstance(valor, str) else ''


def _quitar_ciudad_repetida(direccion: str, ciudad: object) -> str:
    """Quita ciudad redundante entre números o tras un guion final.

    Conserva los números y referencias de la dirección; city sigue en su campo.
    """
    if not isinstance(ciudad, str) or not ciudad.strip():
        return direccion
    nombre = re.escape(' '.join(ciudad.split()))
    patron = rf'(?<=\d)\s+{nombre}\s+(?=\d+[A-Za-z]?$)'
    direccion = re.sub(patron, ' ', direccion, count=1, flags=re.IGNORECASE)
    direccion = re.sub(rf'\s+{nombre}\s*-\s*{nombre}$', '', direccion, flags=re.IGNORECASE)
    return re.sub(rf'\s*-\s*{nombre}$', '', direccion, flags=re.IGNORECASE)


def _quitar_calle_duplicada(direccion: str, origen: dict[str, Any]) -> str:
    """Evita repetir «calle, número, calle número» en el campo de despacho."""
    calle = origen.get('street')
    numero = origen.get('number')
    if not isinstance(calle, str) or not calle.strip() or not isinstance(numero, str) or not numero.strip():
        return direccion
    calle = ' '.join(calle.split())
    numero = ' '.join(numero.split())
    # Un separador o fin de cadena impide eliminar coincidencias parciales.
    patron = rf'^({re.escape(calle)},\s*{re.escape(numero)}),\s*{re.escape(calle)}\s+{re.escape(numero)}(?=$|[, -])'
    return re.sub(patron, r'\1', direccion, count=1, flags=re.IGNORECASE)


def _abreviar_direccion(direccion: str) -> str:
    """Abrevia palabras explícitas y puntuación, sin truncar el domicilio."""
    for patron, reemplazo in ((r'^Avenida\b', 'Av.'), (r'\bSector\b', 'Sec.'),
                              (r',\s*', ' ')):
        if len(direccion) <= 40:
            break
        direccion = re.sub(patron, reemplazo, direccion, flags=re.IGNORECASE)
        direccion = ' '.join(direccion.split())
    return direccion


def _direccion_corta(direccion: str, origen: dict[str, Any]) -> str:
    """Prefiere calle y número estructurados; si no caben, usa una vista corta."""
    calle = origen.get('street')
    numero = origen.get('number')
    if isinstance(calle, str) and calle.strip():
        base = ' '.join(calle.split())
        if isinstance(numero, str) and numero.strip() and not re.search(
            rf'(?<!\w){re.escape(numero.strip())}$', base, flags=re.IGNORECASE,
        ):
            base = f'{base} {numero.strip()}'
        if len(base) <= 40:
            return base
    return direccion[:37].rstrip() + '...'


def observacion_despacho(datos: dict[str, Any], despacho: dict[str, str | int]) -> dict[str, str]:
    """Reserva ObservacionDos para el original si la dirección enviada se acortó."""
    direccion = _direccion_original(_origen_despacho(datos))
    if not direccion or direccion == despacho.get('DespachoDireccion'):
        return {}
    return {'ObservacionDos': direccion if len(direccion) <= 80 else direccion[:77].rstrip() + '...'}


def preparar_despacho(datos: dict[str, Any]) -> dict[str, str | int]:
    """Prioriza el despacho original; si no existe, usa la dirección de facturación.

    WSComercial admite dirección, comuna y ciudad en Encabezado.Despacho.
    No se mezclan campos de direcciones distintas ni se inventa una dirección.
    """
    origen = _origen_despacho(datos)
    if not origen:
        return {}

    campos = {
        'DespachoDireccion': (_direccion_original(origen), 40),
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
            normalizado = _quitar_calle_duplicada(normalizado, origen)
            if len(normalizado) > limite:
                normalizado = _abreviar_direccion(normalizado)
            if len(normalizado) > limite:
                normalizado = _direccion_corta(normalizado, origen)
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
