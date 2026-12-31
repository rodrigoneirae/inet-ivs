"""Dirección de entrega de AnyMarket en las observaciones de I-NET."""

from typing import Any

from .cliente_documento import observaciones_cliente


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


def observacion_despacho(datos: dict[str, Any], *, observacion_uno: str = '') -> dict[str, str]:
    """Conserva la identidad en ObservacionUno y usa solo su espacio libre."""
    direccion = _direccion_original(datos)
    if not direccion:
        return {}
    if len(direccion) <= 80:
        return {'ObservacionDos': direccion}
    continuacion = direccion[80:]
    prefijo = 'Dir. (cont.): '
    encabezado = observacion_uno + ' | ' if observacion_uno else ''
    disponible = 80 - len(encabezado) - len(prefijo)
    if disponible < 4:
        return {'ObservacionDos': direccion[:77].rstrip() + '...'}
    if len(continuacion) > disponible:
        continuacion = continuacion[:disponible - 3].rstrip() + '...'
    return {'ObservacionUno': encabezado + prefijo + continuacion, 'ObservacionDos': direccion[:80]}


def observaciones_despacho(datos: dict[str, Any], cliente: dict[str, Any]) -> dict[str, str]:
    """Compone identidad y domicilio sin desplazar RUT o nombre por datos de contacto."""
    direccion = _direccion_original(datos)
    cliente_obs = observaciones_cliente(
        datos, cliente, reservar_observacion_dos=bool(direccion),
    )
    if not direccion:
        return cliente_obs
    return {**cliente_obs, **observacion_despacho(
        datos, observacion_uno=cliente_obs.get('ObservacionUno', ''),
    )}
