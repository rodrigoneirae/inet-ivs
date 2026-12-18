"""Tiendas Shopify independientes y recaudación estricta por pago de la OC."""

from decimal import Decimal, ROUND_HALF_UP
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.utils import timezone

from ..models import ConfiguracionCanalInet, Pedido, ReglaDocumentoInet
from ..forms.configuracion_canales import ConfiguracionCanalInetForm
from ..services.canales import codigo_canal
from ..services.importes_inet import ImportePedidoError
from ..services.inet import crear_pedido, preparar_documento, preparar_venta


@override_settings(INET_PEDIDO_LISTA='1', INET_RECAUDACION_FORMA_PAGO='0',
                   INET_PEDIDO_VENDEDOR='12345678', INET_PEDIDO_BODEGA='10',
                   INET_PEDIDO_SUCURSAL='1')
class TiendasYPagosTests(TestCase):
    def setUp(self) -> None:
        self.datos = {
            'marketPlace': 'SHOPIFY', 'accountName': 'c52434-09',
            'marketPlaceNumber': '2569', 'metadata': {'invoiceRequired': 'boleta'},
            'items': [{'sku': {'partnerId': '001'}, 'amount': 1, 'total': 1190}],
            'freight': 0, 'total': 1190,
            'payments': [{'method': 'Mercado Pago Tarjetas', 'value': 1190}],
        }
        self.pedido = Pedido.objects.create(
            anymarket_id=1, creado_en=timezone.now(), estado='PAID_WAITING_SHIP', datos=self.datos,
        )
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')

    def test_portomenaje_25_unidades_concilia_iva_de_linea_en_venta(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='c52434-09', lista_precio=1, forma_pago=0,
            formas_pago={'mercado pago tarjetas': 22},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlaceNumber': '31989',
            'items': [{'sku': {'partnerId': '25112825'}, 'amount': 25, 'total': 137250}],
            'freight': 0, 'total': 137250,
            'payments': [{'method': 'Mercado Pago Tarjetas', 'value': 137250}],
        }
        documento = preparar_venta(self.pedido)
        linea = documento['Detalle']['LineasDetalle'][0]
        self.assertEqual((linea['Cantidad'], linea['PrecioBruto'], linea['PrecioNeto'],
                          linea['Iva'], linea['TotalLinea']),
                         (25, 5490, 4613.4454, 21913.87, 137250))
        calculado = (Decimal(str(linea['PrecioNeto'])) * Decimal(str(linea['Cantidad'])) * Decimal('0.19'))
        self.assertEqual(calculado.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
                         Decimal(str(linea['Iva'])))
        self.assertEqual(documento['Recaudacion']['Encabezado']['RETotalRecaudacion'], '137250.00')

    def test_yaku_2619_suma_netos_sin_redondear_lineas_a_centavos(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='c52434-09', lista_precio=1, forma_pago=0,
            formas_pago={'mercado pago tarjetas': 22},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlaceNumber': '2619',
            'items': [
                {'sku': {'partnerId': f'producto-{indice}'}, 'amount': 1, 'total': bruto}
                for indice, bruto in enumerate((8990, 9990, 9990, 9990), start=1)
            ],
            'total': 38960, 'payments': [{'method': 'Mercado Pago Tarjetas', 'value': 38960}],
        }
        documento = preparar_venta(self.pedido)
        lineas = documento['Detalle']['LineasDetalle']
        neto = sum(Decimal(str(linea['PrecioNeto'])) * Decimal(str(linea['Cantidad']))
                   for linea in lineas)
        self.assertEqual(neto, Decimal('32739.4958'))
        self.assertEqual(sum(Decimal(str(linea['Iva'])) for linea in lineas), Decimal('6220.50'))
        totales = {concepto['ConceptoCodigo']: concepto['ConceptoValor']
                   for concepto in documento['Totales']['ConceptosTotales']}
        self.assertEqual((totales[100], totales[160], totales[170], totales[200]),
                         (32739, 32739, 6221, 38960))

    def test_tiendas_separadas_y_filtro_de_pedidos(self) -> None:
        self.assertEqual(codigo_canal(self.datos), 'c52434-09')
        Pedido.objects.create(
            anymarket_id=2, creado_en=timezone.now(), estado='PAID_WAITING_SHIP',
            datos={**self.datos, 'accountName': 'www-wens-cl', 'marketPlaceNumber': '1573'},
        )
        usuario = get_user_model().objects.create_user(username='lector-tiendas')
        usuario.user_permissions.add(Permission.objects.get(
            content_type__app_label='anymarket', codename='view_pedido',
        ))
        self.client.force_login(usuario)
        respuesta = self.client.get('/api/v1/pedidos/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['canales'], ['c52434-09', 'www-wens-cl'])
        filtrada = self.client.get('/api/v1/pedidos/', {'canal': 'www-wens-cl'}).json()
        self.assertEqual((filtrada['total'], filtrada['resultados'][0]['canal']), (1, 'www-wens-cl'))

    def test_sin_tienda_o_metodo_configurado_no_contacta_inet(self) -> None:
        with patch('modulo.anymarket.services.inet.crear_documento') as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertIn('Configura el canal c52434-09', self.pedido.inet_error)
        ConfiguracionCanalInet.objects.create(canal='c52434-09', lista_precio=1, forma_pago=0)
        with patch('modulo.anymarket.services.inet.crear_documento') as enviar:
            crear_pedido(self.pedido.uuid)
        enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertIn('Mercado Pago Tarjetas', self.pedido.inet_error)

    def test_pago_de_cada_tienda_y_varios_detalles(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='c52434-09', lista_precio=1, forma_pago=0,
            formas_pago={'mercado pago tarjetas': 7, 'ventipay': 8},
        )
        ConfiguracionCanalInet.objects.create(
            canal='www-wens-cl', lista_precio=1, forma_pago=0,
            formas_pago={'mercado pago tarjetas': 9},
        )
        self.pedido.datos['payments'] = [
            {'method': 'Mercado Pago Tarjetas', 'value': 800},
            {'method': 'VentiPay', 'value': 390},
        ]
        detalle = preparar_venta(self.pedido)['Recaudacion']['Detalle']
        self.assertEqual([(item['RDCodigo'], item['RDMonto']) for item in detalle],
                         [(7, '800.00'), (8, '390.00')])
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Facturacion']['ListaPrecio'], 1)
        self.pedido.datos['accountName'] = 'www-wens-cl'
        with self.assertRaisesMessage(ImportePedidoError, 'VentiPay'):
            preparar_documento(self.pedido)
        self.pedido.datos['payments'] = [{'method': 'Mercado Pago Tarjetas', 'value': 1190}]
        self.assertEqual(preparar_venta(self.pedido)['Recaudacion']['Detalle'][0]['RDCodigo'], 9)

    def test_pago_sin_metodo_o_con_importe_inconsistente_se_bloquea(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='c52434-09', lista_precio=1, forma_pago=0,
            formas_pago={'mercado pago tarjetas': 7},
        )
        for pagos in ([{'value': 1190}], [{'method': 'Mercado Pago Tarjetas', 'value': 1000}],
                      [{'method': 'Mercado Pago Tarjetas', 'value': 1190, 'status': 'refunded'}]):
            with self.subTest(pagos=pagos):
                self.pedido.datos['payments'] = pagos
                with self.assertRaises(ImportePedidoError):
                    preparar_venta(self.pedido)

    def test_formulario_valida_mapa_y_listado_descubre_metodos_de_la_oc(self) -> None:
        usuario = get_user_model().objects.create_user(username='configurador-tiendas')
        usuario.user_permissions.add(Permission.objects.get(
            content_type__app_label='anymarket', codename='administrar_canales_inet',
        ))
        self.client.force_login(usuario)
        with patch('modulo.anymarket.views.configuracion_canales.consultar_catalogos_comerciales',
                   return_value={'listas_precio': [], 'formas_pago': [], 'vendedores': [],
                                 'documentos_boleta': [], 'documentos_factura': [], 'bodegas': []}):
            listado = self.client.get('/api/v1/configuracion/canales-inet/').json()
        self.assertEqual(listado['canales'], ['c52434-09'])
        self.assertEqual(listado['metodos_pago']['c52434-09'], ['Mercado Pago Tarjetas'])
        formulario = ConfiguracionCanalInetForm({
            'canal': 'c52434-09', 'lista_precio': '1', 'forma_pago': '0',
            'formas_pago': '{"Mercado Pago Tarjetas": 7}',
        })
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertEqual(formulario.save().formas_pago, {'mercado pago tarjetas': 7})
        sin_heredado = ConfiguracionCanalInetForm({
            'canal': 'www-wens-cl', 'lista_precio': '1',
            'formas_pago': '{"checkout mercado pago": 53}',
        })
        self.assertTrue(sin_heredado.is_valid(), sin_heredado.errors)
        self.assertEqual(sin_heredado.save().forma_pago, 0)
        cupon = ConfiguracionCanalInetForm({
            'canal': 'portomenaje', 'lista_precio': '1', 'forma_pago': '0',
            'forma_pago_cupon': '7', 'formas_pago': '{"Mercado Pago Tarjetas": 7}',
        })
        self.assertFalse(cupon.is_valid())
        self.assertIn('forma_pago_cupon', cupon.errors)
        for mapa in ('{"Mercado Pago Tarjetas": -1}', '{"Mercado Pago Tarjetas": true}',
                     '{"Mercado Pago Tarjetas": 10000}', '{"Mercado Pago Tarjetas": "7"}'):
            with self.subTest(mapa=mapa):
                formulario = ConfiguracionCanalInetForm({
                    'canal': 'portomenaje', 'lista_precio': '1', 'forma_pago': '0',
                    'formas_pago': mapa,
                })
                self.assertFalse(formulario.is_valid())

    def test_mercado_libre_configura_cada_pago_y_mantiene_cupon_separado(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='mercado_livre', lista_precio=1, forma_pago=1, forma_pago_cupon=9,
            formas_pago={'account_money': 22, 'debvisa': 22},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlace': 'MERCADO_LIVRE',
            'items': [{'sku': {'partnerId': '001'}, 'amount': 1,
                       'gross': 20000, 'total': 20000, 'discount': 0}],
            'discount': 2000, 'total': 18000,
            'payments': [
                {'method': 'account_money', 'status': 'approved', 'value': 9000},
                {'method': 'debvisa', 'status': 'approved', 'value': 9000},
            ],
        }
        recaudacion = preparar_venta(self.pedido)['Recaudacion']
        self.assertEqual(recaudacion['Encabezado']['RETotalRecaudacion'], '20000.00')
        self.assertEqual([(item['RDCodigo'], item['RDMonto']) for item in recaudacion['Detalle']],
                         [(22, '18000.00'), (9, '2000.00')])

    def test_mercado_libre_rechaza_codigos_distintos_incluso_en_configuraciones_antiguas(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='mercado_livre', lista_precio=1, forma_pago=22,
            formas_pago={'account_money': 22, 'debvisa': 23},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlace': 'MERCADO_LIVRE',
            'payments': [
                {'method': 'account_money', 'status': 'approved', 'value': 500},
                {'method': 'debvisa', 'status': 'approved', 'value': 690},
            ],
        }
        with self.assertRaisesMessage(ImportePedidoError, 'mismo código I-NET'):
            preparar_venta(self.pedido)
        formulario = ConfiguracionCanalInetForm({
            'canal': 'mercado_livre', 'lista_precio': '1',
            'formas_pago': '{"account_money": 22, "debvisa": 23}',
        })
        self.assertFalse(formulario.is_valid())
        self.assertIn('formas_pago', formulario.errors)

    def test_mercado_libre_no_usa_forma_pago_heredada_si_falta_metodo(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='mercado_livre', lista_precio=1, forma_pago=22,
            formas_pago={'account_money': 22},
        )
        self.pedido.datos = {**self.datos, 'marketPlace': 'MERCADO_LIVRE',
                             'payments': [{'method': 'debvisa', 'status': 'approved', 'value': 1190}]}
        with self.assertRaisesMessage(ImportePedidoError, 'debvisa'):
            preparar_venta(self.pedido)
        with patch('modulo.anymarket.services.inet.crear_documento') as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_not_called()

    def test_mercado_libre_efectivo_no_redondea_una_oc_incompatible(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='mercado_livre', lista_precio=1, forma_pago=1, forma_pago_cupon=9,
            formas_pago={'account_money': 1},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlace': 'MERCADO_LIVRE',
            'items': [{'sku': {'partnerId': '001'}, 'amount': 1,
                       'gross': 19990, 'total': 19990, 'discount': 0}],
            'discount': 1999, 'total': 17991,
            'payments': [{'method': 'account_money', 'status': 'approved', 'value': 17991}],
        }
        self.pedido.save(update_fields=['datos'])
        with patch('modulo.anymarket.services.inet.crear_documento') as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'error')
        self.assertIn('divisible por 10', self.pedido.inet_error)

    def test_mercado_libre_usa_oc_en_referencia_tc_sin_aplicarla_al_cupon(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='mercado_livre', lista_precio=1, forma_pago=22, forma_pago_cupon=9,
            formas_pago={'account_money': 22},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlace': 'MERCADO_LIVRE',
            'marketPlaceNumber': '2000020225023064',
            'items': [{'sku': {'partnerId': '001'}, 'amount': 1,
                       'gross': 19990, 'total': 19990, 'discount': 0}],
            'discount': 1999, 'total': 17991,
            'payments': [{'method': 'account_money', 'status': 'approved', 'value': 17991}],
        }
        venta = preparar_venta(self.pedido)
        detalles = venta['Recaudacion']['Detalle']
        self.assertTrue(all(detalle['RDCuotas'] == 1 for detalle in detalles))
        referencias = venta['Encabezado']['Referencias']
        self.assertEqual(referencias['NroOrdenCompra'], '000020225023064')
        self.assertTrue(referencias['ObservacionUno'].startswith('OC: 2000020225023064'))
        self.assertEqual(
            [(item['RDCodigo'], item['RDMonto'], item['RDReferencia']) for item in detalles],
            [(22, '17991.00', '2000020225023064'), (9, '1999.00', '')],
        )
        for numero in (None, '', '20000-A', '1' * 17, True):
            with self.subTest(numero=numero):
                self.pedido.datos['marketPlaceNumber'] = numero
                with self.assertRaisesMessage(ImportePedidoError, '1 a 16 dígitos'):
                    preparar_venta(self.pedido)

    def test_shopify_tarjeta_usa_oc_y_transferencia_tr_no(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='c52434-09', lista_precio=1, forma_pago=0,
            formas_pago={'mercado pago tarjetas': 22, 'tr': 32},
        )
        detalle = preparar_venta(self.pedido)['Recaudacion']['Detalle']
        self.assertEqual((detalle[0]['RDCodigo'], detalle[0]['RDReferencia']), (22, '2569'))
        self.pedido.datos['payments'] = [
            {'method': 'Mercado Pago Tarjetas', 'value': 500},
            {'method': 'TR', 'value': 690},
        ]
        detalles = preparar_venta(self.pedido)['Recaudacion']['Detalle']
        self.assertEqual([detalle['RDCuotas'] for detalle in detalles], [1, 1])
        self.assertEqual([(item['RDCodigo'], item['RDReferencia']) for item in detalles],
                         [(22, '2569'), (32, '')])
        self.pedido.datos['marketPlaceNumber'] = ''
        with self.assertRaisesMessage(ImportePedidoError, '1 a 16 dígitos'):
            preparar_venta(self.pedido)
        self.pedido.datos['payments'] = [{'method': 'TR', 'value': 1190}]
        self.pedido.datos['marketPlaceNumber'] = 'OC-TR'
        self.assertEqual(preparar_venta(self.pedido)['Recaudacion']['Detalle'][0]['RDReferencia'], '')

    def test_yaku_y_wens_informan_prefijo_de_oc_en_venta_y_pedido(self) -> None:
        for tienda, prefijo in (('c52434-09', 'Y'), ('www-wens-cl', 'W')):
            ConfiguracionCanalInet.objects.create(
                canal=tienda, lista_precio=1, forma_pago=0,
                formas_pago={'mercado pago tarjetas': 22},
            )
            self.pedido.datos['accountName'] = tienda
            with self.subTest(tienda=tienda):
                for preparar in (preparar_venta, preparar_documento):
                    referencias = preparar(self.pedido)['Encabezado']['Referencias']
                    self.assertEqual(referencias['NroOrdenCompra'], f'{prefijo}_2569')
                    self.assertEqual(referencias['ClienteReferencia'], 'ANYMARKET-1')

    def test_falabella_usa_oc_en_documento_y_referencia_del_pago(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='falabella', lista_precio=1, forma_pago=1,
            formas_pago={'ecommpay': 22},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlace': 'FALABELLA', 'marketPlaceNumber': '3269929332',
            'payments': [{'method': 'ecommPay', 'status': 'Pago', 'value': 1190}],
        }
        venta = preparar_venta(self.pedido)
        self.assertEqual(venta['Recaudacion']['Detalle'][0]['RDReferencia'], '3269929332')
        self.assertEqual(venta['Encabezado']['Referencias']['NroOrdenCompra'], '3269929332')
        self.assertEqual(venta['Encabezado']['Referencias']['ClienteReferencia'], 'ANYMARKET-1')
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Referencias']['NroOrdenCompra'],
                         '3269929332')

    def test_falabella_rechaza_oc_invalida_para_orden_de_compra(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='falabella', lista_precio=1, forma_pago=1, formas_pago={'ecommpay': 22},
        )
        self.pedido.datos = {
            **self.datos, 'marketPlace': 'FALABELLA',
            'payments': [{'method': 'ecommPay', 'status': 'Pago', 'value': 1190}],
        }
        for numero in (None, '', 'OC-123', '1' * 17, True):
            with self.subTest(numero=numero):
                self.pedido.datos['marketPlaceNumber'] = numero
                with self.assertRaises(ImportePedidoError):
                    preparar_venta(self.pedido)
        self.pedido.datos['marketPlaceNumber'] = '1' * 16
        venta = preparar_venta(self.pedido)
        self.assertEqual(venta['Encabezado']['Referencias']['NroOrdenCompra'], '1' * 15)
        self.assertEqual(venta['Recaudacion']['Detalle'][0]['RDReferencia'], '1' * 16)
