"""Tiendas Shopify independientes y recaudación estricta por pago de la OC."""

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
