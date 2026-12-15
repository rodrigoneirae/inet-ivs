from django.test import SimpleTestCase

from ..services.tipo_documento import tipo_documento_solicitado, tipo_documento_venta


class TipoDocumentoTests(SimpleTestCase):
    def test_valores_de_anymarket(self) -> None:
        for clave, valor, esperado in (
            ('invoiceRequired', 'factura', 'factura'),
            ('invoiceRequired', 'boleta', 'boleta'),
            ('invoice_required', True, 'factura'),
            ('invoice_required', False, 'boleta'),
            ('invoice_required', 'true', 'factura'),
            ('invoice_required', 'false', 'boleta'),
        ):
            with self.subTest(clave=clave, valor=valor):
                self.assertEqual(tipo_documento_solicitado({'metadata': {clave: valor}}), esperado)

    def test_faltante_desconocido_y_contradiccion_no_se_adivinan(self) -> None:
        for metadata in ({}, {'needInvoiceXML': True}, {'invoiceRequired': 'desconocido'},
                         {'invoiceRequired': 'factura', 'invoice_required': False}):
            with self.subTest(metadata=metadata):
                self.assertIsNone(tipo_documento_solicitado({'metadata': metadata}))

    def test_boleta_por_canal_solo_cuando_falta_indicador(self) -> None:
        for datos in ({}, {'metadata': {}}, {'metadata': {'needInvoiceXML': 'false'}}):
            with self.subTest(datos=datos):
                self.assertEqual(tipo_documento_venta(datos, boleta_si_falta_tipo=True), 'boleta')
                self.assertIsNone(tipo_documento_venta(datos))
        for metadata in ({'invoiceRequired': 'factura'},
                         {'invoice_required': True}):
            self.assertEqual(tipo_documento_venta(
                {'metadata': metadata}, boleta_si_falta_tipo=True,
            ), 'factura')
        for metadata in ({'invoiceRequired': 'desconocido'},
                         {'invoiceRequired': None},
                         {'invoiceRequired': 'factura', 'invoice_required': False}):
            self.assertIsNone(tipo_documento_venta(
                {'metadata': metadata}, boleta_si_falta_tipo=True,
            ))
