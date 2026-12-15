from decimal import Decimal

from django.test import SimpleTestCase

from ..services.importes_inet import ImportePedidoError, calcular_importes, calcular_importes_con_cupon


class ImportesInetTests(SimpleTestCase):
    def test_desglosa_total_con_iva_y_agrega_envio(self) -> None:
        resultado = calcular_importes({
            'items': [{'sku': {'partnerId': '00123'}, 'amount': 1, 'total': 11900}],
            'freight': 1190, 'total': 13090,
        })
        self.assertEqual(resultado['neto'], Decimal('11000'))
        self.assertEqual(resultado['iva'], Decimal('2090'))
        self.assertEqual(resultado['lineas'][0]['producto'], '00123')
        self.assertEqual(resultado['lineas'][1]['producto'], '8030001')

    def test_rechaza_total_que_no_concilia(self) -> None:
        with self.assertRaises(ImportePedidoError):
            calcular_importes({'items': [{'sku': {'partnerId': '1'}, 'amount': 1, 'total': 119}],
                               'freight': 0, 'total': 120})

    def test_rechaza_producto_sin_codigo(self) -> None:
        with self.assertRaises(ImportePedidoError):
            calcular_importes({'items': [{'sku': {}, 'amount': 1, 'total': 119}],
                               'freight': 0, 'total': 119})

    def test_falabella_separa_descuento_del_item_como_cupon(self) -> None:
        datos = {
            'items': [{'sku': {'partnerId': 'SKU'}, 'amount': 1,
                       'gross': 31990, 'discount': 3000, 'total': 28990}],
            'discount': 0, 'freight': 0, 'total': 28990,
            'payments': [{'status': 'Pago', 'value': 28990}],
        }
        importes = calcular_importes_con_cupon(
            datos, producto_despacho='8030001', forma_pago_cupon=8, forma_pago=7,
        )
        self.assertEqual(importes['total'], Decimal('31990'))
        self.assertEqual(importes['pago'], Decimal('28990'))
        self.assertEqual(importes['cupon'], Decimal('3000'))
        self.assertEqual(importes['lineas'][0]['total_con_iva'], Decimal('31990'))
        with self.assertRaisesMessage(ImportePedidoError, 'Configura la forma de pago CUPÓN'):
            calcular_importes_con_cupon(datos, producto_despacho='8030001',
                                        forma_pago_cupon=None, forma_pago=7)

    def test_mercado_libre_separa_descuento_de_orden_y_omite_pago_rechazado(self) -> None:
        datos = {
            'items': [{'sku': {'partnerId': 'SKU'}, 'amount': 1,
                       'gross': 34639, 'discount': 0, 'total': 34639}],
            'discount': 1649, 'freight': 0, 'total': 32990,
            'payments': [{'status': 'rejected', 'value': 32990},
                         {'status': 'approved', 'value': 32990}],
        }
        importes = calcular_importes_con_cupon(
            datos, producto_despacho='8030001', forma_pago_cupon=8, forma_pago=7,
        )
        self.assertEqual((importes['total'], importes['pago'], importes['cupon']),
                         (Decimal('34639'), Decimal('32990'), Decimal('1649')))
        datos['payments'][1]['value'] = 32989
        with self.assertRaisesMessage(ImportePedidoError, 'pagos aprobados'):
            calcular_importes_con_cupon(datos, producto_despacho='8030001',
                                        forma_pago_cupon=8, forma_pago=7)

    def test_no_confunde_diferencias_no_explicadas_con_cupon(self) -> None:
        datos = {
            'items': [{'sku': {'partnerId': 'SKU'}, 'amount': 1,
                       'gross': 34639, 'discount': 0, 'total': 34639}],
            'discount': 0, 'freight': 0, 'total': 32990,
            'payments': [{'status': 'approved', 'value': 32990}],
        }
        with self.assertRaisesMessage(ImportePedidoError, 'no concilian'):
            calcular_importes_con_cupon(datos, producto_despacho='8030001',
                                        forma_pago_cupon=8, forma_pago=7)
