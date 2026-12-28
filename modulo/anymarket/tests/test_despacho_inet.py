"""Regresión del bloque de despacho propio de la atención I-NET."""

from datetime import datetime, timezone
from unittest.mock import patch

from django.test import TestCase

from ..models import ConfiguracionCanalInet, Pedido
from ..services.inet import crear_pedido, preparar_documento, preparar_venta
from modulo.informat.services.comercial import ResultadoComercial


class DespachoInetTests(TestCase):
    CAMPOS_NEUTROS = {
        'DespachoVia': 0, 'DespachoTransportista': 0, 'DespachoChofer': 0,
        'DespachoPatente': '', 'DespachoTarifaTransporte': 0,
    }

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

    def test_despacho_usa_facturacion_si_no_hay_envio(self) -> None:
        self.pedido.datos['billingAddress'] = {
            'address': 'Calle ficticia 582 - Santiago',
            'neighborhood': 'Santiago', 'city': 'Santiago',
        }
        esperado = {**self.CAMPOS_NEUTROS, 'DespachoDireccion': 'Calle ficticia 582 - Santiago',
                    'DespachoComuna': 'Santiago', 'DespachoCiudad': 'Santiago'}
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                self.assertEqual(preparar(self.pedido)['Encabezado']['Despacho'], esperado)

        self.pedido.save(update_fields=['datos'])
        with patch('modulo.anymarket.services.inet.validar_cliente_documento'), patch(
            'modulo.anymarket.services.inet.crear_documento',
            return_value=ResultadoComercial('creado', numero='13'),
        ) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_called_once()
        self.assertEqual(enviar.call_args.args[0]['Encabezado']['Despacho'], esperado)

    def test_despacho_prioriza_envio_sin_mezclar_facturacion(self) -> None:
        self.pedido.datos.update({
            'billingAddress': {'address': 'Calle de facturación 1',
                               'neighborhood': 'Centro', 'city': 'Santiago'},
            'shippingAddress': {'street': '  Calle   de envío 2  ', 'city': 'Valparaíso'},
        })
        esperado = {**self.CAMPOS_NEUTROS, 'DespachoDireccion': 'Calle de envío 2',
                    'DespachoComuna': 'Valparaíso', 'DespachoCiudad': 'Valparaíso'}
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                documento = preparar(self.pedido)
                self.assertEqual(documento['Encabezado']['Despacho'], esperado)
                self.assertEqual(documento['Encabezado']['Cliente']['ClienteDireccion'],
                                 'Calle de facturación 1')

    def test_despacho_ausente_no_inventa_direccion(self) -> None:
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Despacho'], {})
        self.pedido.datos['shippingAddress'] = {'city': 'Ciudad ficticia'}
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Despacho'], {})

    def test_despacho_largo_se_acorta_y_original_va_a_observacion_dos(self) -> None:
        self.pedido.datos['shippingAddress'] = {'address': 'X' * 41, 'city': 'Ciudad ficticia'}
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                documento = preparar(self.pedido)['Encabezado']
                self.assertEqual(documento['Despacho']['DespachoDireccion'], 'X' * 37 + '...')
                self.assertEqual(documento['Referencias']['ObservacionDos'], 'X' * 41)

    def test_despacho_elimina_ciudad_repetida_y_conserva_numeros(self) -> None:
        self.pedido.datos['billingAddress'] = {
            'address': 'Avenida Presidente Ejemplo 2150 SANTIAGO 304',
            'city': 'SANTIAGO',
        }
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                self.assertEqual(preparar(self.pedido)['Encabezado']['Despacho'], {
                    **self.CAMPOS_NEUTROS,
                    'DespachoDireccion': 'Avenida Presidente Ejemplo 2150 304',
                    'DespachoComuna': 'SANTIAGO', 'DespachoCiudad': 'SANTIAGO',
                })

    def test_despacho_abrevia_sin_perder_sector_ni_numero(self) -> None:
        self.pedido.datos['billingAddress'] = {
            'address': 'Avenida Ignacio Carrera Pinto, SN, Sector copec Pichidegua - Pichidegua',
            'street': 'Avenida Ignacio Carrera Pinto', 'number': 'SN',
            'neighborhood': 'Pichidegua', 'city': 'Pichidegua',
        }
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                self.assertEqual(preparar(self.pedido)['Encabezado']['Despacho'], {
                    **self.CAMPOS_NEUTROS,
                    'DespachoDireccion': 'Av. Ignacio Carrera Pinto SN Sec. copec',
                    'DespachoComuna': 'Pichidegua', 'DespachoCiudad': 'Pichidegua',
                })

    def test_despacho_no_elimina_ciudad_del_nombre_de_la_calle(self) -> None:
        self.pedido.datos['shippingAddress'] = {
            'address': 'Avenida Pichidegua 123 Sector copec',
            'city': 'Pichidegua',
        }
        self.assertEqual(
            preparar_documento(self.pedido)['Encabezado']['Despacho']['DespachoDireccion'],
            'Avenida Pichidegua 123 Sector copec',
        )

    def test_despacho_quita_calle_y_ciudad_duplicadas(self) -> None:
        self.pedido.datos['shippingAddress'] = {
            'address': 'Las Pimpinelas, 1164, Las Pimpinelas 1164 - Con-Con',
            'street': 'Las Pimpinelas', 'number': '1164',
            'city': 'Con-Con',
        }
        self.assertEqual(
            preparar_documento(self.pedido)['Encabezado']['Despacho']['DespachoDireccion'],
            'Las Pimpinelas, 1164',
        )

    def test_despacho_quita_ciudad_final_sin_perder_indicaciones(self) -> None:
        self.pedido.datos['shippingAddress'] = {
            'address': 'Krupp, 678, departamento 202 torre E - Linares',
            'city': 'Linares',
        }
        self.assertEqual(
            preparar_documento(self.pedido)['Encabezado']['Despacho']['DespachoDireccion'],
            'Krupp, 678, departamento 202 torre E',
        )
        self.assertEqual(
            preparar_documento(self.pedido)['Encabezado']['Referencias']['ObservacionDos'],
            'Krupp, 678, departamento 202 torre E - Linares',
        )

    def test_despacho_usa_calle_y_numero_y_guarda_indicaciones_en_observacion(self) -> None:
        self.pedido.datos['shippingAddress'] = {
            'address': '17 Poniente, 977, Casa blanca con reja con maderas - Talca',
            'street': '17 Poniente', 'number': '977', 'city': 'Talca',
        }
        encabezado = preparar_documento(self.pedido)['Encabezado']
        self.assertEqual(encabezado['Despacho']['DespachoDireccion'], '17 Poniente 977')
        self.assertEqual(
            encabezado['Referencias']['ObservacionDos'],
            '17 Poniente, 977, Casa blanca con reja con maderas - Talca',
        )

    def test_direccion_de_mas_de_80_deja_vista_corta_en_observacion_dos(self) -> None:
        original = 'Calle 123, ' + 'Indicaciones de entrega detalladas ' * 4
        self.pedido.datos['shippingAddress'] = {'address': original, 'city': 'Talca'}
        encabezado = preparar_documento(self.pedido)['Encabezado']
        self.assertLessEqual(len(encabezado['Despacho']['DespachoDireccion']), 40)
        self.assertEqual(encabezado['Referencias']['ObservacionDos'], original[:77].rstrip() + '...')
        self.assertEqual(self.pedido.datos['shippingAddress']['address'], original)

    def test_observacion_dos_acepta_direccion_original_de_80_caracteres(self) -> None:
        original = 'Calle 123 ' + 'X' * 70
        self.pedido.datos['shippingAddress'] = {'address': original, 'city': 'Talca'}
        referencias = preparar_venta(self.pedido)['Encabezado']['Referencias']
        self.assertEqual(referencias['ObservacionDos'], original)
        self.assertEqual(len(referencias['ObservacionDos']), 80)

    def test_reserva_observacion_dos_sin_partir_resumen_del_comprador(self) -> None:
        self.pedido.datos.update({
            'buyer': {'name': 'Comprador ficticio', 'document': '12345678-5'},
            'billingAddress': {'address': 'Calle ficticia muy larga 123 numero de departamento 4',
                               'city': 'Ciudad ficticia'},
        })
        referencias = preparar_documento(self.pedido)['Encabezado']['Referencias']
        self.assertIn('RUT: 12345678-5', referencias['ObservacionUno'])
        self.assertLessEqual(len(referencias['ObservacionUno']), 80)
        self.assertEqual(
            referencias['ObservacionDos'],
            'Calle ficticia muy larga 123 numero de departamento 4',
        )

    def test_despacho_acepta_longitudes_limite(self) -> None:
        self.pedido.datos['shippingAddress'] = {
            'address': 'X' * 40, 'neighborhood': 'Y' * 15, 'city': 'Z' * 40,
        }
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Despacho'], {
            **self.CAMPOS_NEUTROS,
            'DespachoDireccion': 'X' * 40, 'DespachoComuna': 'Y' * 15,
            'DespachoCiudad': 'Z' * 40,
        })
