"""Folio SII: asociación inequívoca y consulta de solo lectura."""

from types import SimpleNamespace
from unittest.mock import patch

from django.db import DatabaseError
from django.test import SimpleTestCase

from ..services.folios_inet import folios_pedidos_inet


def pedido_prueba(numero: str = '239') -> SimpleNamespace:
    return SimpleNamespace(
        pk=1, anymarket_id=42, inet_estado='creado', inet_numero=numero,
        inet_tipo_documento='726',
        datos={'marketPlace': 'SHOPIFY', 'accountName': 'c52434-09',
               'marketPlaceNumber': '2619'},
    )


class FoliosInetTests(SimpleTestCase):
    def test_coincide_referencia_oc_documento_y_atencion(self) -> None:
        pedido = pedido_prueba()
        with patch('modulo.anymarket.services.folios_inet.connections') as conexiones:
            conexiones.__contains__.return_value = True
            cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [
                ('ANYMARKET-42', 'Y_2619', 726, 239, 12),
            ]
            self.assertEqual(folios_pedidos_inet([pedido]), {1: 12})
            self.assertEqual(cursor.execute.call_args.args[1], ['ANYMARKET-42'])
            cursor.fetchall.return_value = [('ANYMARKET-42', 'Y_2619', 726, 239, 0)]
            self.assertEqual(folios_pedidos_inet([pedido]), {1: 0})
            cursor.fetchall.return_value = [('ANYMARKET-42', 'Y_2619', 726, 239, None)]
            self.assertEqual(folios_pedidos_inet([pedido]), {1: 0})

    def test_folio_existente_puede_ser_numero_guardado(self) -> None:
        with patch('modulo.anymarket.services.folios_inet.connections') as conexiones:
            conexiones.__contains__.return_value = True
            cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [('ANYMARKET-42', 'Y_2619', 726, 239, 12)]
            self.assertEqual(folios_pedidos_inet([pedido_prueba('12')]), {1: 12})

    def test_no_atribuye_folios_ambiguos_ni_de_otro_documento(self) -> None:
        with patch('modulo.anymarket.services.folios_inet.connections') as conexiones:
            conexiones.__contains__.return_value = True
            cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [
                ('ANYMARKET-42', 'Y_2619', 726, 239, 12),
                ('ANYMARKET-42', 'Y_2619', 726, 239, 13),
            ]
            self.assertEqual(folios_pedidos_inet([pedido_prueba()]), {1: None})
            cursor.fetchall.return_value = [('ANYMARKET-42', 'Y_otra', 726, 239, 12)]
            self.assertEqual(folios_pedidos_inet([pedido_prueba()]), {1: None})
            cursor.fetchall.return_value = [('ANYMARKET-42', 'Y_2619', 999, 239, 12)]
            self.assertEqual(folios_pedidos_inet([pedido_prueba()]), {1: None})

    def test_error_de_conexion_no_se_presenta_como_folio_cero(self) -> None:
        with patch('modulo.anymarket.services.folios_inet.connections') as conexiones:
            conexiones.__contains__.return_value = True
            cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
            cursor.execute.side_effect = DatabaseError('No disponible')
            self.assertEqual(folios_pedidos_inet([pedido_prueba()]), {1: None})
