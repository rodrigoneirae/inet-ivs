"""Copias de prueba retenidas, con identidad solo cuando se solicita."""

from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from django.db import models

from ..models import DetPedidoApi, EncPedidoApi


CAMPOS_ENCABEZADO = {
    'documento_origen', 'documento_a_generar', 'fecha_emision', 'moneda',
    'moneda_paridad', 'condicion_venta', 'equipo', 'bodega_salida',
    'bodega_entrada', 'vendedor', 'vendedor_sec', 'vendedor2', 'vendedor2_sec',
    'sucursal', 'lista_precio', 'lista_precio_moneda', 'fecha_atencion',
    'pedido_clasificacion', 'pedido_sector', 'pedido_reserva_producto',
    'pedido_reserva_fecha_vencto', 'pedido_tipo_calculo_tc',
    'despacho_via', 'despacho_tarifa_transporte',
}
# Los importes y códigos comerciales no incluyen textos libres ni identidad.
CAMPOS_ENCABEZADO.update(
    campo.name for campo in EncPedidoApi._meta.fields
    if campo.name.startswith(('concepto_codigo_', 'dyr_'))
)
CAMPOS_DETALLE = {
    campo.name for campo in DetPedidoApi._meta.fields
    if campo.name not in {
        'id', 'enc_pedido', 'estado_envio', 'producto_cliente',
        'created_at', 'updated_at',
    }
}


CAMPOS_ENCABEZADO_COMPLETOS = {
    campo.name for campo in EncPedidoApi._meta.fields
    if campo.name not in {
        'id', 'uuid', 'estado_envio', 'cliente_referencia', 'created_at',
        'updated_at', 'solicitud_cifrada', 'respuesta_cifrada',
        'procesando_desde', 'notificacion', 'estado_notificacion',
    } and not campo.name.startswith('api_')
}
CAMPOS_DETALLE_COMPLETOS = CAMPOS_DETALLE | {'producto_cliente'}


def uuid_importacion(origen: str, identificador: int) -> UUID:
    """Permite repetir la selección sin duplicar un registro ya importado."""
    return uuid5(NAMESPACE_URL, f'inet-ivs:pruebas:{origen}:{identificador}')


def campos_disponibles(
    modelo: type[models.Model], columnas: set[str], *, completos: bool = False,
) -> list[str]:
    if completos:
        permitidos = CAMPOS_ENCABEZADO_COMPLETOS if modelo is EncPedidoApi else CAMPOS_DETALLE_COMPLETOS
    else:
        permitidos = CAMPOS_ENCABEZADO if modelo is EncPedidoApi else CAMPOS_DETALLE
    return sorted(permitidos & columnas)


def preparar_copia(
    encabezado: dict[str, Any], detalles: list[dict[str, Any]], *, uuid: UUID,
    completos: bool = False,
) -> tuple[EncPedidoApi, list[DetPedidoApi]]:
    pedido = EncPedidoApi(**{
        nombre: valor for nombre, valor in encabezado.items()
        if nombre in (CAMPOS_ENCABEZADO_COMPLETOS if completos else CAMPOS_ENCABEZADO)
    })
    pedido.uuid = uuid
    pedido.cliente_referencia = f'PRUEBA-{uuid}'
    pedido.estado_envio = 'R'
    pedido.estado = 0
    # Por defecto no corresponde a un cliente real; el modo completo requiere
    # autorización explícita y maestros compatibles en I-NET de pruebas.
    if not completos:
        pedido.cliente_codigo = '0'
        pedido.cliente_secuencia = 0
        pedido.cliente_nombre = 'CLIENTE DE PRUEBA ANONIMIZADO'
        pedido.vendedor = None
        pedido.vendedor2 = None
    lineas = [DetPedidoApi(**{
        nombre: valor for nombre, valor in detalle.items()
        if nombre in (CAMPOS_DETALLE_COMPLETOS if completos else CAMPOS_DETALLE)
    }, estado_envio='R') for detalle in detalles]
    return pedido, lineas
