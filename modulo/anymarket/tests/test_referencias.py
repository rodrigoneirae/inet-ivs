from datetime import datetime, timezone

from django.test import SimpleTestCase

from ..models import Pedido
from ..services.cliente_documento import observaciones_cliente
from ..services.importes_inet import ImportePedidoError
from ..services.referencias import referencias_pedido


class ReferenciasTodosLosCanalesTests(SimpleTestCase):
    def pedido(self, canal: str, numero: object) -> Pedido:
        return Pedido(
            anymarket_id=123, creado_en=datetime(2026, 12, 15, tzinfo=timezone.utc),
            estado='PAID_WAITING_SHIP',
            datos={'marketPlace': canal, 'marketPlaceNumber': numero},
        )

    def test_incluye_oc_en_todos_los_canales_sin_cambiar_referencia_unica(self) -> None:
        for canal, esperado in (
            ('FALABELLA', '3270000920'), ('MERCADO_LIVRE', '3270000920'),
            ('SHOPIFY', 'P_3270000920'), ('OTRO', '3270000920'),
        ):
            with self.subTest(canal=canal):
                referencias = referencias_pedido(self.pedido(canal, '3270000920'))
                self.assertEqual(referencias['NroOrdenCompra'], esperado)
                self.assertEqual(referencias['ClienteReferencia'], 'ANYMARKET-123')

    def test_oc_de_16_caracteres_guarda_ultimos_15_y_completa_en_observaciones(self) -> None:
        numero = '2000020225023064'
        for canal in ('FALABELLA', 'MERCADO_LIVRE', 'SHOPIFY', 'OTRO'):
            with self.subTest(canal=canal):
                pedido = self.pedido(canal, numero)
                self.assertEqual(referencias_pedido(pedido)['NroOrdenCompra'], numero[-15:])
                observaciones = observaciones_cliente(pedido.datos, {})
                self.assertTrue(observaciones['ObservacionUno'].startswith(f'OC: {numero}'))
                self.assertTrue(all(len(texto) <= 80 for texto in observaciones.values()))

    def test_shopify_usa_prefijo_de_la_tienda_sin_cambiar_la_referencia_estable(self) -> None:
        for tienda, esperado in (
            ('c52434-09', 'Y_31989'), (' WWW-WENS-CL ', 'W_31989'),
            ('portomenaje', 'P_31989'),
        ):
            with self.subTest(tienda=tienda):
                pedido = self.pedido('SHOPIFY', '31989')
                pedido.datos['accountName'] = tienda
                referencias = referencias_pedido(pedido)
                self.assertEqual(referencias['NroOrdenCompra'], esperado)
                self.assertEqual(referencias['ClienteReferencia'], 'ANYMARKET-123')

    def test_shopify_orden_larga_prioriza_ultimos_15_sin_prefijo(self) -> None:
        pedido = self.pedido('SHOPIFY', '1234567890123456')
        pedido.datos['accountName'] = 'c52434-09'
        self.assertEqual(referencias_pedido(pedido)['NroOrdenCompra'], '234567890123456')

    def test_no_inventa_oc_ausente_o_invalida(self) -> None:
        for numero in (None, '', True, '1' * 17, 'OC/123'):
            with self.subTest(numero=numero), self.assertRaises(ImportePedidoError):
                referencias_pedido(self.pedido('OTRO', numero))
