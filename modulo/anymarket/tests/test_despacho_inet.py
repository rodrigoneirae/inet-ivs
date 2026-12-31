"""La dirección de entrega se informa en ObservacionDos, no en Despacho."""

from datetime import datetime, timezone
from unittest.mock import patch

from django.test import TestCase

from modulo.informat.services.comercial import ResultadoComercial

from ..models import ConfiguracionCanalInet, Pedido
from ..services.inet import crear_pedido, preparar_documento, preparar_venta


class DireccionObservacionInetTests(TestCase):
    def setUp(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='tienda-prueba', lista_precio=1, forma_pago=7, formas_pago={'tarjeta': 7},
            vendedor=0, bodega=10, sucursal=1, documento_boleta=756,
        )
        self.pedido = Pedido.objects.create(
            anymarket_id=123, creado_en=datetime(2026, 10, 27, tzinfo=timezone.utc),
            estado='PAID_WAITING_SHIP',
            datos={
                'marketPlace': 'SHOPIFY', 'accountName': 'tienda-prueba',
                'marketPlaceNumber': '123',
                'metadata': {'invoiceRequired': 'boleta'},
                'payments': [{'method': 'tarjeta', 'status': 'APPROVED', 'value': 1309}],
                'items': [{'sku': {'partnerId': '001'}, 'amount': 1, 'total': 1190}],
                'freight': 119, 'total': 1309,
            },
        )

    def test_facturacion_sin_envio_va_a_observacion_dos(self) -> None:
        self.pedido.datos['billingAddress'] = {
            'address': 'Las Pimpinelas, 1164, Las Pimpinelas 1164 - Con-Con',
            'city': 'Con-Con',
        }
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                encabezado = preparar(self.pedido)['Encabezado']
                self.assertNotIn('Despacho', encabezado)
                self.assertEqual(
                    encabezado['Referencias']['ObservacionDos'],
                    'Las Pimpinelas, 1164, Las Pimpinelas 1164 - Con-Con',
                )

        self.pedido.save(update_fields=['datos'])
        with patch('modulo.anymarket.services.inet.validar_cliente_documento'), patch(
            'modulo.anymarket.services.inet.crear_documento',
            return_value=ResultadoComercial('creado', numero='13', tipo_documento='724'),
        ) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        self.assertNotIn('Despacho', enviar.call_args.args[0]['Encabezado'])
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.inet_estado, self.pedido.inet_numero), ('creado', '13'))

    def test_prioriza_direccion_de_envio_y_no_mezcla_facturacion(self) -> None:
        self.pedido.datos.update({
            'shippingAddress': {'address': 'Calle de envío 2', 'city': 'Valparaíso'},
            'billingAddress': {'address': 'Calle de facturación 1', 'city': 'Santiago'},
        })
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                encabezado = preparar(self.pedido)['Encabezado']
                self.assertEqual(encabezado['Referencias']['ObservacionDos'], 'Calle de envío 2')
                self.assertNotIn('Despacho', encabezado)

    def test_envio_sin_calle_usa_direccion_de_facturacion(self) -> None:
        self.pedido.datos.update({
            'shippingAddress': {'city': 'Valparaíso'},
            'billingAddress': {'street': 'Calle de facturación 1'},
        })
        self.assertEqual(
            preparar_documento(self.pedido)['Encabezado']['Referencias']['ObservacionDos'],
            'Calle de facturación 1',
        )

    def test_direccion_de_mas_de_80_es_vista_corta_sin_modificar_original(self) -> None:
        original = 'Calle 123, ' + 'Indicaciones de entrega detalladas ' * 4
        self.pedido.datos['shippingAddress'] = {'address': original}
        encabezado = preparar_documento(self.pedido)['Encabezado']
        self.assertNotIn('Despacho', encabezado)
        self.assertEqual(encabezado['Referencias']['ObservacionDos'], original[:80])
        self.assertTrue(encabezado['Referencias']['ObservacionUno'].startswith(
            'Dir. (cont.): ' + original[80:90],
        ))
        self.assertTrue(encabezado['Referencias']['ObservacionUno'].endswith('...'))
        self.assertEqual(self.pedido.datos['shippingAddress']['address'], original)

    def test_direccion_larga_desplaza_email_y_telefono_en_ambos_tipos(self) -> None:
        direccion = 'Calle principal 123, departamento 45, edificio norte, sector industrial, ' + 'B' * 23
        self.pedido.datos.update({
            'shippingAddress': {'address': direccion},
            'buyer': {
                'name': 'Ana Pérez', 'document': '12345678-5',
                'email': 'prueba@example.test', 'phone': '987654321',
            },
        })
        for preparar in (preparar_documento, preparar_venta):
            with self.subTest(preparar=preparar.__name__):
                referencias = preparar(self.pedido)['Encabezado']['Referencias']
                self.assertEqual(referencias['ObservacionDos'], direccion[:80])
                self.assertEqual(
                    referencias['ObservacionUno'],
                    'RUT: 12345678-5 | Cliente: Ana Pérez | Dir. (cont.): ' + direccion[80:],
                )
                self.assertTrue(all(len(referencias[campo]) <= 80 for campo in (
                    'ObservacionUno', 'ObservacionDos',
                )))
                self.assertNotIn('Email:', referencias['ObservacionUno'])
                self.assertNotIn('Tel.:', referencias['ObservacionUno'])

    def test_nombre_largo_no_se_reemplaza_por_continuacion(self) -> None:
        self.pedido.datos.update({
            'buyer': {'name': 'N' * 100, 'document': '12345678-5'},
            'shippingAddress': {'address': 'D' * 120},
        })
        referencias = preparar_documento(self.pedido)['Encabezado']['Referencias']
        self.assertTrue(referencias['ObservacionUno'].startswith('RUT: 12345678-5 | Cliente: '))
        self.assertNotIn('Dir. (cont.):', referencias['ObservacionUno'])
        self.assertEqual(referencias['ObservacionDos'], 'D' * 77 + '...')

    def test_direccion_exacta_de_80_caracteres(self) -> None:
        original = 'Calle 123 ' + 'X' * 70
        self.pedido.datos['shippingAddress'] = {'address': original}
        self.assertEqual(
            preparar_venta(self.pedido)['Encabezado']['Referencias']['ObservacionDos'],
            original,
        )

    def test_sin_direccion_no_inventa_observacion_dos(self) -> None:
        for datos in ({}, {'shippingAddress': {'city': 'Ciudad ficticia'}}):
            with self.subTest(datos=datos):
                self.pedido.datos.update(datos)
                encabezado = preparar_documento(self.pedido)['Encabezado']
                self.assertNotIn('Despacho', encabezado)
                self.assertNotIn('ObservacionDos', encabezado['Referencias'])

    def test_reserva_observacion_dos_sin_partir_resumen_del_comprador(self) -> None:
        self.pedido.datos.update({
            'buyer': {'name': 'Comprador ficticio', 'document': '12345678-5'},
            'billingAddress': {'address': 'Calle ficticia 123', 'city': 'Ciudad ficticia'},
        })
        referencias = preparar_documento(self.pedido)['Encabezado']['Referencias']
        self.assertIn('RUT: 12345678-5', referencias['ObservacionUno'])
        self.assertNotIn('OC:', referencias['ObservacionUno'])
        self.assertLessEqual(len(referencias['ObservacionUno']), 80)
        self.assertEqual(referencias['ObservacionDos'], 'Calle ficticia 123')
