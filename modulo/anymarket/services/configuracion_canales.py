"""Resolución de valores comerciales por el código original del marketplace."""

from dataclasses import dataclass

from django.conf import settings

from ..models import ConfiguracionCanalInet
from .importes_inet import ImportePedidoError


@dataclass(frozen=True)
class ParametrosCanalInet:
    lista_precio: int
    forma_pago: int


def parametros_generales() -> ParametrosCanalInet:
    try:
        lista = int(settings.INET_PEDIDO_LISTA)
        pago = int(settings.INET_RECAUDACION_FORMA_PAGO)
    except (ValueError, TypeError) as exc:
        raise ImportePedidoError('Lista de precios o forma de pago general inválida.') from exc
    if not (1 <= lista <= 9999 and 0 <= pago <= 9999):
        raise ImportePedidoError('Lista de precios o forma de pago general fuera de rango.')
    return ParametrosCanalInet(lista_precio=lista, forma_pago=pago)


def resolver_parametros_canal(canal: object) -> ParametrosCanalInet:
    codigo = canal.strip() if isinstance(canal, str) else ''
    configuracion = ConfiguracionCanalInet.objects.filter(canal__iexact=codigo, activa=True).first() if codigo else None
    if configuracion is not None:
        return ParametrosCanalInet(configuracion.lista_precio, configuracion.forma_pago)
    return parametros_generales()
