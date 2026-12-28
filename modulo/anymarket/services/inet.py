"""Creación manual de pedidos AnyMarket en el servicio comercial I-NET."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from modulo.informat.services.comercial import crear_documento, validar_cliente_documento
from modulo.informat.services.clientes import ConsultaClienteError

from .importes_inet import ImportePedidoError, calcular_importes, calcular_importes_con_cupon
from .auditoria_inet import AuditoriaInetError, cifrar_mensaje, descifrar_mensaje
from ..models import IntentoInet, Pedido
from .reglas_documento import buscar_regla
from .tipo_documento import tipo_documento_venta
from .configuracion_canales import parametros_pedido, pagos_pedido
from .canales import codigo_canal
from .cliente_documento import observaciones_cliente, preparar_cliente
from .despacho_documento import observacion_despacho, preparar_despacho
from .referencias import referencias_pedido


def _neto_e_iva_linea(bruto: Decimal, cantidad: Decimal, precio: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """Respeta el neto unitario del bruto y calcula el IVA como WSComercial."""
    centavo = Decimal('0.01')
    paso = Decimal('0.0001')
    neto_unitario = (precio / Decimal('1.19')).quantize(paso, rounding=ROUND_HALF_UP)
    neto_linea = (neto_unitario * cantidad).quantize(centavo, rounding=ROUND_HALF_UP)
    iva_linea = (neto_unitario * cantidad * Decimal('0.19')).quantize(centavo, rounding=ROUND_HALF_UP)
    # I-NET valida el precio neto y el IVA por separado. Redondearlos en
    # distinto orden puede dejar un centavo de diferencia con el bruto.
    if abs(bruto - neto_linea - iva_linea) > centavo:
        raise ImportePedidoError('No se puede conciliar el IVA de la línea con su importe bruto.')
    return neto_unitario, neto_linea, iva_linea


def _conciliar_redondeo_venta(
    lineas: list[dict[str, Any]], importes: dict[str, Any],
    neto_lineas: Decimal, iva_lineas: Decimal,
) -> Decimal:
    """Ajusta subcentavos de precio bruto, sin alterar líneas ni IVA declarado."""
    peso = Decimal('1')
    iva_documento = iva_lineas.quantize(peso, rounding=ROUND_HALF_UP)
    neto_documento = importes['total'] - iva_documento
    if neto_lineas.quantize(peso, rounding=ROUND_HALF_UP) == neto_documento:
        return neto_documento
    paso = Decimal('0.0001')
    for linea, item in zip(reversed(lineas), reversed(importes['lineas'])):
        cantidad = item['cantidad']
        bruto = item['total_con_iva']
        precio_original = Decimal(str(linea['PrecioBruto']))
        neto_original = Decimal(str(linea['PrecioNeto']))
        iva_original = Decimal(str(linea['Iva']))
        for direccion in (-1, 1):
            for unidades in range(1, 101):
                precio = precio_original + direccion * unidades * paso
                if precio <= 0 or (precio * cantidad).quantize(peso, rounding=ROUND_HALF_UP) != bruto:
                    continue
                try:
                    neto, _, iva = _neto_e_iva_linea(bruto, cantidad, precio)
                except ImportePedidoError:
                    continue
                if iva != iva_original:
                    continue
                nuevo_neto = neto_lineas + (neto - neto_original) * cantidad
                if nuevo_neto.quantize(peso, rounding=ROUND_HALF_UP) == neto_documento:
                    linea['PrecioLista'] = linea['PrecioBruto'] = float(precio)
                    linea['PrecioNeto'] = float(neto)
                    return neto_documento
    raise ImportePedidoError(
        'El neto y el IVA de las líneas no concilian con el total; se requiere revisión del pedido.'
    )


def preparar_venta(pedido: Pedido) -> dict[str, Any]:
    """Prepara un documento comercial bruto pendiente con su recaudación."""
    datos = pedido.datos
    canal = codigo_canal(datos)
    parametros = parametros_pedido(datos)
    pagos = pagos_pedido(datos, parametros)
    tipo = tipo_documento_venta(datos, boleta_si_falta_tipo=parametros.boleta_si_falta_tipo)
    if not tipo:
        raise ImportePedidoError('No se puede determinar si la venta requiere boleta o factura.')
    codigo_documento = parametros.documento_boleta if tipo == 'boleta' else parametros.documento_factura
    if codigo_documento is None:
        regla = buscar_regla(tipo, canal)
        if regla is None:
            raise ImportePedidoError('No hay una regla activa de documento para el tipo y canal de la venta.')
        codigo_documento = regla.codigo
    if isinstance(datos.get('marketPlace'), str) and datos['marketPlace'].strip().casefold() in (
        'falabella', 'mercado_livre',
    ):
        importes = calcular_importes_con_cupon(
            datos, producto_despacho=parametros.producto_despacho,
            forma_pago_cupon=parametros.forma_pago_cupon, forma_pago=pagos[0][0],
        )
    else:
        importes = calcular_importes(datos, producto_despacho=parametros.producto_despacho)
    try:
        equipo = int(settings.INET_RECAUDACION_EQUIPO)
        cajero = int(settings.INET_RECAUDACION_CAJERO)
    except (TypeError, ValueError) as exc:
        raise ImportePedidoError('La configuración de recaudación debe contener códigos numéricos.') from exc
    if not (0 <= equipo <= 99999 and 0 <= cajero <= 999999999999):
        raise ImportePedidoError('La configuración de recaudación contiene códigos fuera de rango.')
    fecha = timezone.localtime(timezone.now(), ZoneInfo(settings.ANYMARKET_TIME_ZONE)).date().isoformat()
    cliente = preparar_cliente(datos, tipo=tipo, modo=parametros.modo_cliente)
    despacho = preparar_despacho(datos)
    observacion_direccion = observacion_despacho(datos, despacho)
    lineas: list[dict[str, Any]] = []
    neto_total_lineas = Decimal('0')
    iva_total = Decimal('0')
    for numero, item in enumerate(importes['lineas'], 1):
        bruto = item['total_con_iva']
        precio = (bruto / item['cantidad']).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)
        if (precio * item['cantidad']).quantize(Decimal('1'), rounding=ROUND_HALF_UP) != bruto:
            raise ImportePedidoError('No se puede representar el precio bruto de una línea.')
        precio_neto, _, iva_linea = _neto_e_iva_linea(bruto, item['cantidad'], precio)
        neto_total_lineas += precio_neto * item['cantidad']
        iva_total += iva_linea
        lineas.append({'NroLinea': numero, 'ProductoVentas': item['producto'],
                       'Cantidad': float(item['cantidad']), 'PrecioLista': float(precio),
                       'PrecioBruto': float(precio), 'PrecioNeto': float(precio_neto),
                       'Iva': float(iva_linea), 'TotalLinea': float(bruto)})
    neto_total = _conciliar_redondeo_venta(lineas, importes, neto_total_lineas, iva_total)
    iva_total = iva_total.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    conceptos = [{'ConceptoCodigo': codigo, 'ConceptoValor': float(valor)} for codigo, valor in (
        (100, neto_total), (110, 0), (120, 0), (130, 0), (140, 0), (160, neto_total),
            (170, iva_total), (200, importes['total']))]
    plataforma = datos.get('marketPlace')
    plataforma = plataforma.strip().casefold() if isinstance(plataforma, str) else ''
    requiere_referencia = plataforma in ('mercado_livre', 'falabella') or (
        plataforma == 'shopify' and any(metodo != 'tr' for _, _, metodo in pagos)
    )
    referencia_pago = ''
    if requiere_referencia:
        numero_oc = datos.get('marketPlaceNumber')
        if not isinstance(numero_oc, (str, int)) or isinstance(numero_oc, bool):
            raise ImportePedidoError('La OC debe tener un número de 1 a 16 dígitos para la referencia del pago.')
        referencia_pago = str(numero_oc).strip()
        if not referencia_pago.isascii() or not referencia_pago.isdecimal() or not 1 <= len(referencia_pago) <= 16:
            raise ImportePedidoError('La OC debe tener un número de 1 a 16 dígitos para la referencia del pago.')
    detalle_pago = [
        {'RDCodigo': codigo, 'RDReferencia': '' if plataforma == 'shopify' and metodo == 'tr'
         else referencia_pago, 'RDMoneda': 1, 'RDMonedaTasa': 1,
         'RDMonto': format(monto, '.2f'), 'RDCuotas': 1, 'RecaudacionDet_extension': []}
        for codigo, monto, metodo in pagos
    ]
    if importes.get('cupon'):
        if parametros.forma_pago_cupon in {codigo for codigo, _, _ in pagos}:
            raise ImportePedidoError('La forma de pago CUPÓN debe ser distinta de las formas de pago de la OC.')
        if parametros.forma_pago_cupon == 1 and importes['cupon'] % 10 != 0:
            raise ImportePedidoError('El CUPÓN configurado como Efectivo (código 1) no es divisible por 10.')
        detalle_pago.append({
            'RDCodigo': parametros.forma_pago_cupon, 'RDReferencia': '', 'RDMoneda': 1,
            'RDMonedaTasa': 1, 'RDMonto': format(importes['cupon'], '.2f'),
            'RDCuotas': 1, 'RecaudacionDet_extension': [],
        })
    return {'Encabezado': {
        'Referencias': {**referencias_pedido(pedido),
                         **observaciones_cliente(
                             datos, cliente, reservar_observacion_dos=bool(observacion_direccion),
                         ), **observacion_direccion},
        'Cliente': cliente,
        'Despacho': despacho,
        'Facturacion': {'DocumentoOrigen': 0, 'DocumentoaGenerar': codigo_documento,
                        'DocumentoNro': 0, 'Estado': 0, 'FechaEmision': fecha, 'FechaAtencion': fecha,
                        'Moneda': 1, 'MonedaParidad': 1, 'CondicionVenta': settings.INET_PEDIDO_CONDICION,
                        'Equipo': equipo,
                        'BodegaSalida': parametros.bodega, 'Vendedor': parametros.vendedor,
                        'VendedorSec': 0, 'Sucursal': parametros.sucursal,
                        'ListaPrecio': parametros.lista_precio, 'ListaPrecioMoneda': 1},
    }, 'Detalle': {'LineasDetalle': lineas}, 'Totales': {'ConceptosTotales': conceptos},
        'Recaudacion': {
            'Encabezado': {'RECajero': cajero, 'RECajeroSecuencia': 0,
                           'REClienteCodigo': cliente['ClienteCodigo'], 'REClienteSecuencia': 0,
                           'RETipoVuelto': 0, 'RETotalRecaudacion': format(importes['total'], '.2f'),
                           'RecaudacionEnc_extension': []},
            'Detalle': detalle_pago,
        }}


def preparar_documento(pedido: Pedido) -> dict[str, Any]:
    parametros = parametros_pedido(pedido.datos)
    pagos_pedido(pedido.datos, parametros)
    cliente = preparar_cliente(pedido.datos, modo=parametros.modo_cliente)
    despacho = preparar_despacho(pedido.datos)
    observacion_direccion = observacion_despacho(pedido.datos, despacho)
    importes = calcular_importes(pedido.datos, producto_despacho=parametros.producto_despacho)
    fecha = timezone.localtime(pedido.creado_en, ZoneInfo(settings.ANYMARKET_TIME_ZONE)).date().isoformat()
    lineas = []
    neto_lineas = Decimal('0')
    for numero, item in enumerate(importes['lineas'], 1):
        # Los importes del documento en pesos se redondean por línea, antes
        # de calcular el precio unitario y los conceptos totales.
        neto = (item['total_con_iva'] / Decimal('1.19')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        neto_lineas += neto
        precio = (neto / item['cantidad']).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)
        if (precio * item['cantidad']).quantize(Decimal('1'), rounding=ROUND_HALF_UP) != neto:
            raise ImportePedidoError('No se puede representar el precio de una línea con cuatro decimales.')
        lineas.append({'NroLinea': numero, 'ProductoVentas': item['producto'],
                       'Cantidad': float(item['cantidad']), 'PrecioLista': float(precio),
                       'PrecioNeto': float(precio), 'TotalLinea': float(neto), 'FechaEntrega': fecha})
    # El servicio exige conceptos de acuerdo con la definición del documento.
    neto = neto_lineas.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    iva = importes['total'] - neto
    conceptos = [{'ConceptoCodigo': codigo, 'ConceptoValor': float(valor)} for codigo, valor in (
        (100, neto), (110, 0), (120, 0), (130, 0), (140, 0), (160, neto),
        (170, iva), (200, importes['total']), (180, 0))]
    return {'Encabezado': {
        'Referencias': {**referencias_pedido(pedido),
                         **observaciones_cliente(
                             pedido.datos, cliente, reservar_observacion_dos=bool(observacion_direccion),
                         ), **observacion_direccion},
        'Cliente': cliente,
        'Despacho': despacho,
        'Facturacion': {'DocumentoOrigen': 2, 'DocumentoaGenerar': int(settings.INET_PEDIDO_DOCUMENTO),
                        'DocumentoNro': '0', 'Estado': 0, 'Moneda': 1, 'MonedaParidad': 1,
                        'CondicionVenta': settings.INET_PEDIDO_CONDICION, 'Equipo': 1,
                        'BodegaSalida': parametros.bodega, 'Vendedor': parametros.vendedor,
                        'VendedorSec': 0, 'Sucursal': parametros.sucursal,
                        'ListaPrecio': parametros.lista_precio, 'ListaPrecioMoneda': 1,
                        'FechaAtencion': fecha},
        'Pedido': {'PedidoClasificacion': 1, 'PedidoSector': 0, 'PedidoReservaProducto': 0,
                   'PedidoTipoCalculoTC': 1},
    }, 'Detalle': {'LineasDetalle': lineas}, 'Totales': {'ConceptosTotales': conceptos}}


def _guardar_resultado(pedido_id: int, estado: str, detalle: str = '', numero: str = '',
                       tipo_documento: str = '', intento_id: int | None = None,
                       respuesta: dict[str, Any] | None = None) -> None:
    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().get(pk=pedido_id)
        pedido.inet_estado, pedido.inet_error, pedido.inet_numero = estado, detalle[:500], numero[:64]
        pedido.inet_tipo_documento = tipo_documento[:64]
        pedido.save(update_fields=['inet_estado', 'inet_error', 'inet_numero', 'inet_tipo_documento'])
        if intento_id is None:
            IntentoInet.objects.create(pedido=pedido, resultado=estado, detalle=detalle[:500])
        else:
            intento = IntentoInet.objects.select_for_update().get(pk=intento_id, pedido=pedido)
            intento.resultado, intento.detalle = estado, detalle[:500]
            intento.respuesta_cifrada = cifrar_mensaje(respuesta) if respuesta is not None else ''
            intento.save(update_fields=['resultado', 'detalle', 'respuesta_cifrada'])


def _documento_comparable(valor: object) -> object:
    """Ignora fechas generadas al enviar, no los parámetros comerciales."""
    if isinstance(valor, dict):
        return {clave: _documento_comparable(contenido) for clave, contenido in valor.items()
                if clave not in ('FechaEmision', 'FechaAtencion')}
    if isinstance(valor, list):
        return [_documento_comparable(item) for item in valor]
    return valor


def _reintento_confirmado(pedido: Pedido, documento: dict[str, Any]) -> bool:
    """Solo reintenta solicitudes rechazadas de forma explícita y modificadas."""
    solicitudes = 0
    for intento in IntentoInet.objects.filter(pedido=pedido).order_by('pk'):
        if not intento.solicitud_cifrada:
            continue
        solicitudes += 1
        try:
            respuesta = descifrar_mensaje(intento.respuesta_cifrada)
            anterior = descifrar_mensaje(intento.solicitud_cifrada)
        except AuditoriaInetError:
            return False
        proceso = respuesta.get('RespuestaProceso') if isinstance(respuesta, dict) else None
        if (intento.resultado != 'error' or not isinstance(proceso, dict)
                or proceso.get('Tipo') != 1 or not isinstance(anterior, dict)):
            return False
        if _documento_comparable(anterior.get('DocumentoComercial')) == _documento_comparable(documento):
            return False
    return solicitudes > 0


def crear_pedido(uuid_pedido: UUID, *, venta: bool = False, manual: bool = False,
                 solo_reintento_seguro: bool = False) -> None:
    """El envío manual tolera estados desfasados; el automático exige pago en AnyMarket."""
    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().get(uuid=uuid_pedido)
        if pedido.inet_estado not in ('pendiente', 'error'):
            raise ValueError('El pedido ya fue enviado o requiere revisión antes de otro intento.')
        if solo_reintento_seguro and IntentoInet.objects.filter(
            pedido=pedido, resultado__in=('revision', 'enviando', 'creado'),
        ).exists():
            raise ValueError('Existe un envío sin rechazo confirmado; requiere revisión manual.')
        if manual and pedido.estado in ('CANCELED', 'CANCELLED'):
            raise ValueError('No se pueden crear documentos de pedidos cancelados.')
        if (not manual and not solo_reintento_seguro
                and pedido.estado != 'PAID_WAITING_SHIP' and not settings.DEBUG):
            raise ValueError('Solo se pueden crear pedidos pagados pendientes de despacho.')
        if (solo_reintento_seguro and pedido.estado != 'PAID_WAITING_SHIP'
                and not IntentoInet.objects.filter(pedido=pedido).exclude(solicitud_cifrada='').exists()):
            raise ValueError('Este estado requiere un rechazo confirmado anterior.')
        if pedido.datos.get('fulfillment') is True:
            raise ValueError('Los pedidos fulfillment no generan documentos en I-NET.')
        try:
            documento = preparar_venta(pedido) if venta else preparar_documento(pedido)
            if venta:
                parametros = parametros_pedido(pedido.datos)
                tipo = tipo_documento_venta(
                    pedido.datos, boleta_si_falta_tipo=parametros.boleta_si_falta_tipo,
                )
                if tipo == 'boleta' and parametros.modo_cliente != 'api':
                    validar_cliente_documento(documento)
        except ConsultaClienteError as exc:
            mensaje = str(exc)
            pedido.inet_estado, pedido.inet_error = 'pendiente', mensaje
            pedido.save(update_fields=['inet_estado', 'inet_error'])
            IntentoInet.objects.create(pedido=pedido, resultado='pendiente', detalle=mensaje)
            return
        except (ImportePedidoError, ValueError, TypeError) as exc:
            mensaje = str(exc) if isinstance(exc, ImportePedidoError) else 'Configuración comercial inválida.'
            pedido.inet_estado, pedido.inet_error = 'error', mensaje
            pedido.save(update_fields=['inet_estado', 'inet_error'])
            IntentoInet.objects.create(pedido=pedido, resultado='error', detalle=mensaje)
            return
        if solo_reintento_seguro and IntentoInet.objects.filter(
            pedido=pedido,
        ).exclude(solicitud_cifrada='').exists() and not _reintento_confirmado(pedido, documento):
            raise ValueError('La solicitud no cambió o el rechazo no está confirmado.')
        pedido.inet_estado, pedido.inet_error = 'enviando', ''
        pedido.save(update_fields=['inet_estado', 'inet_error'])
        intento = IntentoInet.objects.create(
            pedido=pedido, resultado='enviando',
            solicitud_cifrada=cifrar_mensaje({'DocumentoComercial': documento}),
        )
        pedido_id = pedido.pk
        intento_id = intento.pk
    resultado = crear_documento(documento)
    _guardar_resultado(pedido_id, resultado.estado, resultado.detalle, numero=resultado.numero,
                       tipo_documento=resultado.tipo_documento, intento_id=intento_id, respuesta=resultado.respuesta)
