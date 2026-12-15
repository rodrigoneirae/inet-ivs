"""Resolución de valores comerciales por el código original del marketplace."""

from dataclasses import dataclass

from django.conf import settings

from ..models import ConfiguracionCanalInet
from .importes_inet import ImportePedidoError


@dataclass(frozen=True)
class ParametrosCanalInet:
    lista_precio: int
    forma_pago: int
    vendedor: int
    documento_boleta: int | None = None
    documento_factura: int | None = None
    bodega: int = 10
    sucursal: int = 1
    producto_despacho: str = '8030001'
    modo_cliente: str = 'actual'
    forma_pago_cupon: int | None = None
    boleta_si_falta_tipo: bool = False


def producto_despacho_general() -> str:
    codigo = str(getattr(settings, 'INET_PRODUCTO_DESPACHO', '8030001')).strip()
    if not codigo or len(codigo) > 30 or not codigo.isascii() or not all(
        caracter.isalnum() or caracter in '-_.' for caracter in codigo
    ):
        raise ImportePedidoError('El código general de despacho es inválido.')
    return codigo


def ubicacion_general() -> tuple[int, int]:
    try:
        bodega = int(settings.INET_PEDIDO_BODEGA)
        sucursal = int(settings.INET_PEDIDO_SUCURSAL)
    except (ValueError, TypeError) as exc:
        raise ImportePedidoError('Bodega o sucursal general inválida.') from exc
    if not (1 <= bodega <= 99999 and 0 <= sucursal <= 99):
        raise ImportePedidoError('Bodega o sucursal general fuera de rango.')
    return bodega, sucursal


def vendedor_general() -> int:
    try:
        vendedor = int(settings.INET_PEDIDO_VENDEDOR)
    except (ValueError, TypeError) as exc:
        raise ImportePedidoError('Vendedor general inválido.') from exc
    if not 0 <= vendedor <= 999999999999:
        raise ImportePedidoError('Vendedor general fuera de rango.')
    return vendedor


def parametros_generales() -> ParametrosCanalInet:
    try:
        lista = int(settings.INET_PEDIDO_LISTA)
        pago = int(settings.INET_RECAUDACION_FORMA_PAGO)
    except (ValueError, TypeError) as exc:
        raise ImportePedidoError('Lista de precios o forma de pago general inválida.') from exc
    if not (1 <= lista <= 9999 and 0 <= pago <= 9999):
        raise ImportePedidoError('Lista de precios o forma de pago general fuera de rango.')
    bodega, sucursal = ubicacion_general()
    return ParametrosCanalInet(lista_precio=lista, forma_pago=pago, vendedor=vendedor_general(),
                               bodega=bodega, sucursal=sucursal, producto_despacho=producto_despacho_general())


def resolver_parametros_canal(canal: object) -> ParametrosCanalInet:
    codigo = canal.strip() if isinstance(canal, str) else ''
    configuracion = ConfiguracionCanalInet.objects.filter(canal__iexact=codigo, activa=True).first() if codigo else None
    if configuracion is not None:
        bodega, sucursal = (
            (configuracion.bodega, configuracion.sucursal)
            if configuracion.bodega is not None else ubicacion_general()
        )
        if sucursal is None:
            raise ImportePedidoError('La bodega del canal no tiene sucursal configurada.')
        return ParametrosCanalInet(
            configuracion.lista_precio, configuracion.forma_pago,
            configuracion.vendedor if configuracion.vendedor is not None else vendedor_general(),
            configuracion.documento_boleta, configuracion.documento_factura,
            bodega, sucursal,
            configuracion.producto_despacho or producto_despacho_general(),
            configuracion.modo_cliente,
            configuracion.forma_pago_cupon,
            configuracion.boleta_si_falta_tipo,
        )
    return parametros_generales()
