"""Validación de importes de pedidos AnyMarket para documentos I-NET."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


class ImportePedidoError(ValueError):
    """Los importes no pueden conciliarse sin intervención."""


def _importe(valor: Any) -> Decimal:
    if isinstance(valor, bool) or not isinstance(valor, (int, float, str, Decimal)):
        raise ImportePedidoError('Importe inválido.')
    try:
        numero = Decimal(str(valor))
    except InvalidOperation as exc:
        raise ImportePedidoError('Importe inválido.') from exc
    if not numero.is_finite() or numero < 0:
        raise ImportePedidoError('Importe inválido.')
    return numero


def calcular_importes(datos: dict[str, Any], tasa_iva: Decimal = Decimal('0.19'),
                     *, producto_despacho: str = '8030001') -> dict[str, Any]:
    """Comprueba el total y desglosa IVA incluido sin enviar ningún documento."""
    if not tasa_iva.is_finite() or tasa_iva < 0:
        raise ImportePedidoError('Tasa de IVA inválida.')
    items = datos.get('items')
    if not isinstance(items, list) or not items:
        raise ImportePedidoError('El pedido no tiene líneas.')
    lineas = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get('sku'), dict):
            raise ImportePedidoError('Línea de pedido inválida.')
        codigo = item['sku'].get('partnerId')
        if not isinstance(codigo, str) or not codigo.strip() or len(codigo) > 30:
            raise ImportePedidoError('La línea no tiene un código de producto válido.')
        cantidad = _importe(item.get('amount'))
        if cantidad <= 0:
            raise ImportePedidoError('Cantidad inválida.')
        total = _importe(item.get('total'))
        lineas.append({'producto': codigo.strip(), 'cantidad': cantidad, 'total_con_iva': total})
    envio = _importe(datos.get('freight'))
    if envio:
        lineas.append({'producto': producto_despacho, 'cantidad': Decimal('1'), 'total_con_iva': envio})
    total = _importe(datos.get('total'))
    if sum((linea['total_con_iva'] for linea in lineas), Decimal('0')) != total:
        raise ImportePedidoError('Las líneas y el envío no coinciden con el total del pedido.')
    neto = (total / (1 + tasa_iva)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    return {'lineas': lineas, 'neto': neto, 'iva': total - neto, 'total': total}


def calcular_importes_con_cupon(
    datos: dict[str, Any], *, producto_despacho: str, forma_pago_cupon: int | None,
    forma_pago: int,
) -> dict[str, Any]:
    """Desglosa la venta bruta y el cupón, sin sumar pagos rechazados."""
    items = datos.get('items')
    if not isinstance(items, list) or not items:
        raise ImportePedidoError('El pedido no tiene líneas.')
    total_pagado = _importe(datos.get('total'))
    flete = _importe(datos.get('freight'))
    descuento_orden = _importe(datos.get('discount') if datos.get('discount') is not None else 0)
    bruto_items = Decimal('0')
    neto_items = Decimal('0')
    descuento_items = Decimal('0')
    lineas_brutas: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            raise ImportePedidoError('Línea de pedido inválida.')
        total_linea = _importe(item.get('total'))
        bruto = _importe(item.get('gross') if item.get('gross') is not None else item.get('total'))
        descuento = _importe(item.get('discount') if item.get('discount') is not None else 0)
        if bruto - total_linea != descuento:
            raise ImportePedidoError('El descuento del ítem no coincide con su importe bruto.')
        bruto_items += bruto
        neto_items += total_linea
        descuento_items += descuento
        lineas_brutas.append({**item, 'total': bruto})
    if neto_items + flete - descuento_orden != total_pagado:
        raise ImportePedidoError('El pago y los descuentos no concilian con la compra.')
    cupon = bruto_items + flete - total_pagado
    if cupon != descuento_items + descuento_orden or cupon < 0:
        raise ImportePedidoError('El cupón no coincide con los descuentos del pedido.')
    if cupon == 0:
        return calcular_importes(datos, producto_despacho=producto_despacho)
    if forma_pago_cupon is None:
        raise ImportePedidoError('Configura la forma de pago CUPÓN del canal antes de crear la atención.')
    if forma_pago_cupon == forma_pago:
        raise ImportePedidoError('La forma de pago CUPÓN debe ser distinta de la principal.')
    if total_pagado <= 0:
        raise ImportePedidoError('El pago principal del documento debe ser mayor que cero.')
    pagos = datos.get('payments')
    if not isinstance(pagos, list) or not pagos:
        raise ImportePedidoError('No hay pagos confirmados para conciliar el cupón.')
    aprobados = Decimal('0')
    for pago in pagos:
        if not isinstance(pago, dict):
            raise ImportePedidoError('Pago inválido.')
        if str(pago.get('status', '')).strip().casefold() in ('approved', 'pago'):
            aprobados += _importe(pago.get('value'))
    if aprobados != total_pagado:
        raise ImportePedidoError('Los pagos aprobados no coinciden con el total del pedido.')
    total_bruto = bruto_items + flete
    importes = calcular_importes(
        {**datos, 'items': lineas_brutas, 'total': total_bruto},
        producto_despacho=producto_despacho,
    )
    importes['pago'] = total_pagado
    importes['cupon'] = cupon
    return importes
