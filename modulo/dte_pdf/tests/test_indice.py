import os
import tempfile
import time
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from redis.exceptions import RedisError

from modulo.dte_pdf.models import DocumentoPdf, TokenConsultaPdf
from modulo.dte_pdf.services.indice import indexar_pdf, indexar_pdf_recientes
from modulo.dte_pdf.tasks.indice import indexar_dte_pdf, indexar_dte_pdf_recientes
from modulo.anymarket.models import Pedido


@override_settings(ROOT_URLCONF='modulo.dte_pdf.tests.urls')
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

    def test_indexar_una_fecha_no_desactiva_documentos_de_otras_fechas(self) -> None:
        self.crear_pdf('DTE_39_45_NC_primero.PDF')
        indexar_pdf()
        anterior = DocumentoPdf.objects.get(tipo_doc='39', folio='45')
        (self.carpeta / 'DTE_39_45_NC_primero.PDF').unlink()
        otra_fecha = self.raiz / '2026' / '12' / '28'
        otra_fecha.mkdir(parents=True)
        (otra_fecha / 'DTE_39_46_NC_segundo.PDF').write_bytes(b'%PDF-1.4\nprueba')
        salida = StringIO()
        call_command('indexar_dte_pdf', fecha=date(2026, 12, 28), stdout=salida)
        self.assertIn('PDF NC encontrados: 1', salida.getvalue())
        anterior.refresh_from_db()
        self.assertTrue(anterior.activo)
        self.assertTrue(DocumentoPdf.objects.get(tipo_doc='39', folio='46').activo)

    def test_indexacion_reciente_agrega_nuevos_sin_reescribir_ni_desactivar_historico(self) -> None:
        self.crear_pdf('DTE_33_501_NC_antiguo.PDF')
        indexar_pdf()
        anterior = DocumentoPdf.objects.get(tipo_doc='33', folio='501')
        otra_fecha = self.raiz / '2026' / '12' / '28'
        otra_fecha.mkdir(parents=True)
        nuevo = otra_fecha / 'DTE_52_26_NC_nuevo.PDF'
        nuevo.write_bytes(b'%PDF-1.4\nprueba')
        self.assertEqual(indexar_pdf_recientes(date(2026, 12, 28)), 0)
        pasado = time.time() - 30
        os.utime(nuevo, (pasado, pasado))
        with patch('modulo.dte_pdf.services.indice.DocumentoPdf.objects.update_or_create',
                   wraps=DocumentoPdf.objects.update_or_create) as guardar:
            self.assertEqual(indexar_pdf_recientes(date(2026, 12, 28)), 1)
            self.assertEqual(indexar_pdf_recientes(date(2026, 12, 28)), 1)
            self.assertEqual(guardar.call_count, 1)
        anterior.refresh_from_db()
        self.assertTrue(anterior.activo)
        self.assertTrue(DocumentoPdf.objects.get(tipo_doc='52', folio='26').activo)

    @patch('modulo.dte_pdf.tasks.indice.Redis.from_url')
    @patch('modulo.dte_pdf.tasks.indice.indexar_pdf_recientes', return_value=2)
    @patch('modulo.dte_pdf.tasks.indice.indexar_pdf', return_value=3)
    def test_tareas_comparten_bloqueo_y_omiten_recorridos_solapados(
        self, completo: MagicMock, recientes: MagicMock, redis: MagicMock,
    ) -> None:
        bloqueo = redis.return_value.lock.return_value
        bloqueo.acquire.side_effect = [False, True, True]
        self.assertEqual(indexar_dte_pdf_recientes(), 0)
        completo.assert_not_called()
        recientes.assert_not_called()
        self.assertEqual(indexar_dte_pdf_recientes(), 2)
        self.assertEqual(indexar_dte_pdf(), 3)
        self.assertEqual(bloqueo.release.call_count, 2)
        self.assertEqual(redis.return_value.close.call_count, 3)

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

    @patch('modulo.anymarket.views.pdf.folios_pedidos_inet')
    @patch('modulo.anymarket.views.pdf.connections')
    def test_pedido_boleta_descarga_dte_y_verifica_su_tipo_erp(
        self, conexiones: MagicMock, folios: MagicMock,
    ) -> None:
        pedido = Pedido.objects.create(
            anymarket_id=11, creado_en=timezone.now(), estado='PAID_WAITING_SHIP',
            datos={'marketPlaceNumber': 'OC-11'},
            inet_estado='creado', inet_tipo_documento='724', inet_numero='1647',
        )
        url = reverse('pedido_dte_pdf', args=[pedido.uuid])
        self.crear_pdf('DTE_39_45_NC_upload.PDF')
        indexar_pdf()
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.usuario.user_permissions.add(
            Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'),
            Permission.objects.get(codename='view_documentopdf', content_type__app_label='dte_pdf'),
        )
        conexiones.__contains__.return_value = True
        cursor = conexiones['sqlserver'].cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (39,)
        folios.return_value = {pedido.pk: 45}
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b''.join(respuesta.streaming_content), b'%PDF-1.4\nprueba')
        self.assertEqual(cursor.execute.call_args.args[1], [724])
        self.assertIn('DOCCODSII BETWEEN 1 AND 999', cursor.execute.call_args.args[0])
        folios.return_value = {pedido.pk: None}
        self.assertEqual(self.client.get(url).status_code, 503)
        cursor.fetchone.return_value = None
        self.assertEqual(self.client.get(url).status_code, 404)
        pedido.inet_estado = 'pendiente'
        pedido.save(update_fields=['inet_estado'])
        self.assertEqual(self.client.get(url).status_code, 404)


@override_settings(
    ROOT_URLCONF='modulo.dte_pdf.tests.urls',
    CACHES={'api_rate_limit': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
)
class TokenPdfTests(TestCase):
    def setUp(self) -> None:
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        raiz = Path(temporal.name)
        configuracion = override_settings(DTE_PDF_SOURCE_DIR=str(raiz))
        configuracion.enable()
        self.addCleanup(configuracion.disable)
        carpeta = raiz / '2026' / '12' / '14'
        carpeta.mkdir(parents=True)
        (carpeta / 'DTE_33_501_NC_upload.PDF').write_bytes(b'%PDF-1.4\nprueba')
        indexar_pdf()
        self.url = reverse('dte_pdf:pdf_nc')
        self.usuario = get_user_model().objects.create_user(username='lector-token', password='clave-de-prueba')
        self.registro, self.secreto = TokenConsultaPdf.emitir('Integración externa')

    def test_bearer_descarga_sin_sesion_y_no_da_acceso_a_pedidos(self) -> None:
        cabecera = {'HTTP_AUTHORIZATION': f'Bearer {self.secreto}'}
        respuesta = self.client.get(self.url, {'tipo_doc': '33', 'folio': '501'}, **cabecera)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b''.join(respuesta.streaming_content), b'%PDF-1.4\nprueba')
        self.assertEqual(self.client.get(
            reverse('pedido_factura_pdf', args=[self.registro.uuid]), **cabecera,
        ).status_code, 401)
        self.assertNotEqual(self.registro.token_hash, self.secreto)

    def test_invalido_revocado_vencido_y_sesion_no_eluden_bearer(self) -> None:
        consulta = {'tipo_doc': '33', 'folio': '501'}
        self.assertEqual(self.client.get(
            self.url, consulta, HTTP_AUTHORIZATION='Bearer ' + 'x' * 64,
        ).status_code, 401)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(
            self.url, consulta, HTTP_AUTHORIZATION='Bearer inválido',
        ).status_code, 401)
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_documentopdf'))
        self.assertEqual(self.client.get(self.url, consulta).status_code, 200)
        TokenConsultaPdf.objects.filter(pk=self.registro.pk).update(expira_en=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(
            self.url, consulta, HTTP_AUTHORIZATION=f'Bearer {self.secreto}',
        ).status_code, 401)
        self.registro.expira_en = timezone.now() + timedelta(days=1)
        self.registro.save(update_fields=['expira_en'])
        call_command('revocar_token_pdf', str(self.registro.uuid), stdout=StringIO())
        self.assertEqual(self.client.get(
            self.url, consulta, HTTP_AUTHORIZATION=f'Bearer {self.secreto}',
        ).status_code, 401)

    def test_limite_compartido_por_token_y_por_ip(self) -> None:
        consulta = {'tipo_doc': '33', 'folio': '501'}
        cabecera = {'HTTP_AUTHORIZATION': f'Bearer {self.secreto}'}
        for _ in range(60):
            respuesta = self.client.get(self.url, consulta, **cabecera)
            self.assertEqual(respuesta.status_code, 200)
            b''.join(respuesta.streaming_content)
        self.assertEqual(self.client.get(self.url, consulta, **cabecera).status_code, 429)

    @patch('modulo.dte_pdf.services.autenticacion._limitar', side_effect=RedisError('indisponible'))
    def test_sin_cache_denega_bearer(self, limitar: MagicMock) -> None:
        respuesta = self.client.get(
            self.url, {'tipo_doc': '33', 'folio': '501'},
            HTTP_AUTHORIZATION=f'Bearer {self.secreto}',
        )
        self.assertEqual(respuesta.status_code, 503)
        self.assertNotIn(self.secreto, respuesta.content.decode())

    def test_comando_muestra_secreto_una_vez_y_valida_vigencia(self) -> None:
        salida = StringIO()
        call_command('crear_token_pdf', nombre='Otro servicio', dias=30, stdout=salida)
        self.assertIn('Token (se muestra una sola vez):', salida.getvalue())
        self.assertEqual(TokenConsultaPdf.objects.count(), 2)
        self.assertNotIn(self.secreto, salida.getvalue())

    def test_token_sin_vencimiento_sigue_autorizado_y_puede_revocarse(self) -> None:
        salida = StringIO()
        call_command('crear_token_pdf', nombre='Servicio permanente',
                     sin_vencimiento=True, stdout=salida)
        self.assertIn('Vence: Sin vencimiento', salida.getvalue())
        permanente = TokenConsultaPdf.objects.get(nombre='Servicio permanente')
        self.assertIsNone(permanente.expira_en)
        self.assertIsNotNone(self.registro.expira_en)
        secreto = salida.getvalue().split('Token (se muestra una sola vez): ')[1].strip()
        consulta = {'tipo_doc': '33', 'folio': '501'}
        cabecera = {'HTTP_AUTHORIZATION': f'Bearer {secreto}'}
        respuesta = self.client.get(self.url, consulta, **cabecera)
        self.assertEqual(respuesta.status_code, 200)
        b''.join(respuesta.streaming_content)
        call_command('revocar_token_pdf', str(permanente.uuid), stdout=StringIO())
        self.assertEqual(self.client.get(self.url, consulta, **cabecera).status_code, 401)
