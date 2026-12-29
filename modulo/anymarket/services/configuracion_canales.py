"""Resolución de valores comerciales por el código original del marketplace."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.conf import settings

from ..models import ConfiguracionCanalInet
from .canales import codigo_canal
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
    formas_pago: dict[str, int] | None = None
    condicion_venta: str = '0'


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


def condicion_venta_general() -> str:
    try:
        codigo = int(settings.INET_PEDIDO_CONDICION)
    except (ValueError, TypeError) as exc:
        raise ImportePedidoError('Condición de venta general inválida.') from exc
    if not 0 <= codigo <= 9999:
        raise ImportePedidoError('Condición de venta general fuera de rango.')
    return str(codigo)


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
                                bodega=bodega, sucursal=sucursal, producto_despacho=producto_despacho_general(),
                                condicion_venta=condicion_venta_general())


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
            configuracion.formas_pago,
            str(configuracion.condicion_venta) if configuracion.condicion_venta is not None
            else condicion_venta_general(),
        )
    return parametros_generales()


def parametros_pedido(datos: dict[str, object]) -> ParametrosCanalInet:
    """No permite envíos sin configuración de tienda y de cada pago de la OC."""
    canal = codigo_canal(datos)
    if not canal:
        raise ImportePedidoError('La OC no informa una tienda identificable para I-NET.')
    config = ConfiguracionCanalInet.objects.filter(canal__iexact=canal, activa=True).first()
    if config is None:
        raise ImportePedidoError(f'Configura el canal {canal} antes de crear el pedido en I-NET.')
    return resolver_parametros_canal(canal)


def pagos_pedido(datos: dict[str, object], parametros: ParametrosCanalInet) -> list[tuple[int, Decimal, str]]:
    """Concilia pagos vigentes de la OC y los traduce a códigos del maestro I-NET."""
    pagos = datos.get('payments')
    if not isinstance(pagos, list) or not pagos:
        raise ImportePedidoError('La OC no informa formas de pago; no se enviará a I-NET.')
    detalles: list[tuple[int, Decimal, str]] = []
    mercado_libre = str(datos.get('marketPlace') or '').strip().casefold() == 'mercado_livre'
    for pago in pagos:
        if not isinstance(pago, dict):
            raise ImportePedidoError('La OC contiene una forma de pago inválida.')
        estado = str(pago.get('status') or '').strip().casefold()
        if estado in ('rejected', 'cancelled', 'canceled'):
            continue
        if estado not in ('', 'approved', 'pago'):
            raise ImportePedidoError('La OC contiene un pago sin estado confirmado.')
        metodo = pago.get('method')
        if not isinstance(metodo, str) or not metodo.strip() or len(metodo) > 100:
            raise ImportePedidoError('La OC contiene un pago sin método identificable.')
        codigo = (parametros.formas_pago or {}).get(metodo.strip().casefold())
        if codigo is None:
            canal = codigo_canal(datos)
            raise ImportePedidoError(f'Configura la forma de pago {metodo.strip()} del canal {canal} antes de enviar a I-NET.')
        if not isinstance(codigo, int) or isinstance(codigo, bool) or not 0 <= codigo <= 9999:
            raise ImportePedidoError('El código I-NET del método de pago configurado es inválido.')
        try:
            monto = Decimal(str(pago.get('value')))
        except (TypeError, InvalidOperation) as exc:
            raise ImportePedidoError('La OC contiene un importe de pago inválido.') from exc
        if (not monto.is_finite() or monto <= 0 or monto > Decimal('999999999999.99')
                or monto * 100 != (monto * 100).to_integral_value()):
            raise ImportePedidoError('La OC contiene un importe de pago inválido.')
        detalles.append((codigo, monto, metodo.strip().casefold()))
    try:
        total = Decimal(str(datos.get('total')))
    except (TypeError, InvalidOperation) as exc:
        raise ImportePedidoError('El total de la OC es inválido.') from exc
    if not total.is_finite() or sum((monto for _, monto, _ in detalles), Decimal('0')) != total:
        raise ImportePedidoError('Los pagos de la OC no coinciden con el total del pedido.')
    if mercado_libre and detalles:
        codigos = {codigo for codigo, _, _ in detalles}
        if len(codigos) != 1:
            raise ImportePedidoError('Todos los métodos de Mercado Libre deben tener el mismo código I-NET.')
        detalles = [(codigos.pop(), total, '')]
    if any(codigo == 1 and monto % 10 != 0 for codigo, monto, _ in detalles):
        raise ImportePedidoError(
            'El pago configurado como Efectivo (código 1) no es divisible por 10; '
            'I-NET lo rechazaría. Revisa la forma de pago del canal sin alterar la OC.',
        )
    return detalles
