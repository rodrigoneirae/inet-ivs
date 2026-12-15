from decimal import Decimal, ROUND_HALF_UP

from django.test import SimpleTestCase

from ..services.importes_inet import ImportePedidoError
from ..services.inet import _neto_e_iva_linea


class IvaVentaTests(SimpleTestCase):
    def test_portomenaje_respeta_neto_del_bruto_e_iva_calculado_por_inet(self) -> None:
        precio_neto, neto, iva = _neto_e_iva_linea(
            Decimal('137250'), Decimal('25'), Decimal('5490'),
        )
        self.assertEqual(precio_neto, Decimal('4613.4454'))
        self.assertEqual(neto, Decimal('115336.14'))
        self.assertEqual(iva, Decimal('21913.87'))
        self.assertEqual(neto + iva, Decimal('137250.01'))
        self.assertEqual(
            (precio_neto * 25 * Decimal('0.19')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
            iva,
        )

    def test_precio_ya_conciliado_no_cambia(self) -> None:
        self.assertEqual(_neto_e_iva_linea(
            Decimal('54990'), Decimal('1'), Decimal('54990'),
        ), (Decimal('46210.0840'), Decimal('46210.08'), Decimal('8779.92')))

    def test_no_inventa_iva_si_cantidad_y_bruto_no_concilian(self) -> None:
        with self.assertRaises(ImportePedidoError):
            _neto_e_iva_linea(Decimal('1000'), Decimal('1'), Decimal('1'))
