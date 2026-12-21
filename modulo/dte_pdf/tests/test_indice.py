import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from modulo.dte_pdf.models import DocumentoPdf
from modulo.dte_pdf.services.indice import indexar_pdf
from modulo.anymarket.models import Pedido


class IndicePdfTests(TestCase):
    def setUp(self) -> None:
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.raiz = Path(self.temporal.name)
        self.configuracion = override_settings(DTE_PDF_SOURCE_DIR=str(self.raiz))
        self.configuracion.enable()
        self.addCleanup(self.configuracion.disable)
        self.carpeta = self.raiz / '2026' / '12' / '14'
        self.carpeta.mkdir(parents=True)
        self.url = reverse('dte_pdf:pdf_nc')
        self.usuario = get_user_model().objects.create_user(username='lector', password='clave-de-prueba')

    def crear_pdf(self, nombre: str) -> None:
        (self.carpeta / nombre).write_bytes(b'%PDF-1.4\nprueba')

    def test_indexa_solo_nc_y_entrega_pdf_con_permiso(self) -> None:
        self.crear_pdf('DTE_33_501_C_upload.PDF')
        self.crear_pdf('DTE_33_501_NC_upload.PDF')
        self.assertEqual(indexar_pdf(), 1)
        self.assertEqual(DocumentoPdf.objects.count(), 1)
        self.assertEqual(self.client.get(self.url, {'tipo_doc': '33', 'folio': '501'}).status_code, 401)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url, {'tipo_doc': '33', 'folio': '501'}).status_code, 403)
        permiso = Permission.objects.get(codename='view_documentopdf')
        self.usuario.user_permissions.add(permiso)
        respuesta = self.client.get(self.url, {'tipo_doc': '33', 'folio': '501'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b''.join(respuesta.streaming_content), b'%PDF-1.4\nprueba')
        self.assertIn('attachment', respuesta['Content-Disposition'])

    def test_entrada_invalida_y_duplicados(self) -> None:
        self.crear_pdf('DTE_33_501_NC_uno.PDF')
        self.crear_pdf('DTE_33_501_NC_dos.PDF')
        self.assertEqual(indexar_pdf(), 2)
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_documentopdf'))
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url, {'tipo_doc': '../33', 'folio': '501'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'tipo_doc': '33', 'folio': '501'}).status_code, 409)
        self.assertEqual(self.client.get(self.url, {'tipo_doc': '39', 'folio': '501'}).status_code, 404)

    def test_desactiva_pdf_ausente_solo_con_recorrido_no_vacio(self) -> None:
        self.crear_pdf('DTE_33_501_NC_uno.PDF')
        self.crear_pdf('DTE_39_502_NC_dos.PDF')
        indexar_pdf()
        (self.carpeta / 'DTE_33_501_NC_uno.PDF').unlink()
        self.assertEqual(indexar_pdf(), 1)
        self.assertFalse(DocumentoPdf.objects.get(tipo_doc='33').activo)
        (self.carpeta / 'DTE_39_502_NC_dos.PDF').unlink()
        self.assertEqual(indexar_pdf(), 0)
        self.assertTrue(DocumentoPdf.objects.get(tipo_doc='39').activo)

    def test_archivo_indexado_desaparecido_no_revela_ruta(self) -> None:
        self.crear_pdf('DTE_33_501_NC_uno.PDF')
        indexar_pdf()
        (self.carpeta / 'DTE_33_501_NC_uno.PDF').unlink()
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_documentopdf'))
        self.client.force_login(self.usuario)
        respuesta = self.client.get(self.url, {'tipo_doc': '33', 'folio': '501'})
        self.assertEqual(respuesta.status_code, 503)
        self.assertNotIn(str(self.raiz), respuesta.content.decode())

    def test_no_indexa_enlaces_fuera_de_la_raiz(self) -> None:
        with tempfile.TemporaryDirectory() as externo:
            destino = Path(externo) / 'DTE_33_501_NC_ajeno.PDF'
            destino.write_bytes(b'%PDF-1.4\najeno')
            (self.carpeta / destino.name).symlink_to(destino)
            self.assertEqual(indexar_pdf(), 0)
            self.assertFalse(DocumentoPdf.objects.exists())

    def test_montaje_ausente_no_modifica_indice(self) -> None:
        self.crear_pdf('DTE_33_501_NC_uno.PDF')
        indexar_pdf()
        with override_settings(DTE_PDF_SOURCE_DIR=str(self.raiz / 'ausente')):
            with self.assertRaises(FileNotFoundError):
                indexar_pdf()
        self.assertTrue(DocumentoPdf.objects.get(tipo_doc='33').activo)

    @patch('modulo.anymarket.views.pdf.folios_pedidos_inet')
    @patch('modulo.anymarket.views.pdf.tipo_sii_factura')
    @patch('modulo.anymarket.views.pdf.connections')
    def test_descarga_del_pedido_verifica_tipo_folio_y_permisos(
        self, conexiones: MagicMock, tipo_sii: MagicMock, folios: MagicMock,
    ) -> None:
        pedido = Pedido.objects.create(
            anymarket_id=10, creado_en=timezone.now(), estado='PAID_WAITING_SHIP',
            datos={'marketPlaceNumber': 'OC-10'},
            inet_estado='creado', inet_tipo_documento='726', inet_numero='239',
        )
        url = reverse('pedido_factura_pdf', args=[pedido.uuid])
        self.crear_pdf('DTE_33_501_NC_upload.PDF')
        indexar_pdf()
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.usuario.user_permissions.add(
            Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'),
            Permission.objects.get(codename='view_documentopdf', content_type__app_label='dte_pdf'),
        )
        conexiones.__contains__.return_value = True
        tipo_sii.return_value = '33'
        folios.return_value = {pedido.pk: 501}
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b''.join(respuesta.streaming_content), b'%PDF-1.4\nprueba')
        tipo_sii.assert_called_once_with('726')
        folios.return_value = {pedido.pk: 0}
        self.assertEqual(self.client.get(url).status_code, 404)
        folios.return_value = {pedido.pk: None}
        self.assertEqual(self.client.get(url).status_code, 503)
        tipo_sii.return_value = None
        self.assertEqual(self.client.get(url).status_code, 404)
