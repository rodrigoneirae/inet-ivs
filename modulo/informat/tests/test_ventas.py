from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from django.contrib.auth.models import AnonymousUser
from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from ..models import ReferenciaVentaInet
from ..services.detalle_venta import consultar_detalle_venta
from ..services.pdf_pedido import generar_pdf_pedido
from ..services.referencias_ventas import referencias_publicas
from ..services.ventas import consultar_documentos_venta, consultar_ventas
from ..views.ventas import detalle_venta, documentos_venta, pdf_pedido, ventas


class VentasTests(SimpleTestCase):
    def setUp(self) -> None:
        self.factory = RequestFactory()

    def request(self, params: dict[str, str] | None = None, autorizado: bool = True) -> Mock:
        request = self.factory.get('/api/v1/informat/ventas/', params or {})
        request.user = Mock(is_authenticated=True)
        request.user.has_perm.return_value = autorizado
        return request

    def test_requiere_sesion_y_permiso(self) -> None:
        request = self.request()
        request.user = AnonymousUser()
        self.assertEqual(ventas(request).status_code, 401)
        self.assertEqual(ventas(self.request(autorizado=False)).status_code, 403)

    def test_valida_fechas_y_paginacion_antes_de_acceder_al_erp(self) -> None:
        for params in (
            {'desde': '2026-02-30'},
            {'desde': '2026-12-01', 'hasta': '2026-01-01'},
            {'desde': '2025-01-01', 'hasta': '2026-12-01'},
            {'pagina': '0'}, {'tamano': '101'}, {'busqueda': 'x' * 81},
            {'documento': 'Factura'}, {'documento': '0'}, {'documento': '32768'},
        ):
            with self.subTest(params=params), patch('modulo.informat.views.ventas.consultar_ventas') as servicio:
                self.assertEqual(ventas(self.request(params)).status_code, 400)
                servicio.assert_not_called()

    @override_settings(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3'}})
    def test_sin_conexion_erp(self) -> None:
        self.assertEqual(ventas(self.request()).status_code, 503)

    def test_pagina_y_filtros_se_aplican_en_sqlserver(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            (186, Decimal('501'), ' OC ', 744, ' Pedido ', 33, 3, datetime(2026, 12, 20), ' Web ', 123, 0,
             ' Cliente ', ' Vendedor ', 200, 0, 0, 0, 2),
            (0, Decimal('0'), '', 744, None, 33, 9, None, None, None, None, None, None, 201, 1, 0, 0, 2),
        ]
        with patch('modulo.informat.services.ventas.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            datos = consultar_ventas(date(2026, 12, 1), date(2026, 12, 28), 'OC', 2, 1)
        sql, parametros = cursor.execute.call_args.args
        self.assertIn('a.AteOri = 0 AND a.AteFchAte >= %s', sql)
        self.assertIn('a.AteOri = 2 AND a.AteFchCPe >= %s', sql)
        self.assertIn('SELECT TOP (%s)', sql)
        self.assertIn('UNION ALL SELECT * FROM origen_dos', sql)
        self.assertIn('OFFSET %s ROWS FETCH NEXT %s ROWS ONLY', sql)
        self.assertEqual(parametros, [
            3, date(2026, 12, 1), date(2026, 12, 29), *(['%OC%'] * 3),
            3, date(2026, 12, 1), date(2026, 12, 29), *(['%OC%'] * 3), 1, 2,
        ])
        self.assertTrue(datos['hay_mas'])
        self.assertEqual(datos['ventas'][0]['estado'], 'Cumplido')
        self.assertIn('a.AteNumFel', sql)
        self.assertEqual(datos['ventas'][0]['folio_sii'], 501)
        self.assertEqual(datos['ventas'][0]['pedido'], 186)
        self.assertIsNone(datos['ventas'][0]['atencion'])
        self.assertEqual(datos['ventas'][0]['_caja'], 0)
        self.assertEqual(datos['ventas'][0]['cliente'], 'Cliente')

    def test_pedido_186_atencion_1242_sin_folio_sii(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            (186, Decimal('0'), '', 744, 'DTE FACT C/Exi de Ped', 33, 0,
              datetime(2026, 12, 20), '', None, None, '', '', 1242, 0, 0, 0, 2),
        ]
        with patch('modulo.informat.services.ventas.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            venta = consultar_ventas(date(2026, 12, 1), date(2026, 12, 28), '', 1, 20)['ventas'][0]
        self.assertEqual(venta['pedido'], 186)
        self.assertIsNone(venta['atencion'])
        self.assertIsNone(venta['folio_sii'])

    def test_documento_724_origen_cero_usa_fecha_atencion(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            (None, None, '', 724, 'Documento 724', None, 0,
             datetime(2026, 12, 28), '', None, None, '', '', 1242, 0, 0, 0, 0),
        ]
        with patch('modulo.informat.services.ventas.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            venta = consultar_ventas(date(2026, 12, 1), date(2026, 12, 28), '', 1, 20, 724)['ventas'][0]
        sql, parametros = cursor.execute.call_args.args
        self.assertIn('a.AteOri = 0 AND a.AteFchAte >= %s', sql)
        self.assertIn('a.AteOri = 2 AND a.AteFchCPe >= %s', sql)
        self.assertIn('a.DocCod = %s', sql)
        self.assertIn(724, parametros)
        self.assertEqual(venta['fecha'], '2026-12-28')
        self.assertEqual(venta['atencion'], 1242)
        self.assertIsNone(venta['pedido'])

    def test_documento_pendiente_no_muestra_folio_reservado_y_expone_referencia(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            (0, Decimal('90'), '', 746, 'DTE FACT', 33, 2,
             datetime(2026, 12, 28), '', None, None, '', '', 1628, 0, 107, 746, 0),
        ]
        with patch('modulo.informat.services.ventas.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            venta = consultar_ventas(date(2026, 12, 1), date(2026, 12, 28), '107', 1, 20, 746)['ventas'][0]
        sql, parametros = cursor.execute.call_args.args
        self.assertIn('a.AteNum = %s', sql)
        self.assertIn('a.AteRefNum = %s', sql)
        self.assertEqual(parametros.count(107), 6)
        self.assertIsNone(venta['pedido'])
        self.assertIsNone(venta['folio_sii'])
        self.assertEqual(venta['documento_referencia'], 107)
        self.assertEqual(venta['tipo_referencia'], 746)

    def test_documento_generado_no_confunde_numero_con_pedido(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            (505, Decimal('505'), '', 720, 'Boleta', 39, 0,
             datetime(2026, 12, 14), '', None, None, '', '', 12, 0, 0, 0, 0),
        ]
        with patch('modulo.informat.services.ventas.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            venta = consultar_ventas(date(2026, 12, 1), date(2026, 12, 28), '', 1, 20, 720)['ventas'][0]
        self.assertIsNone(venta['pedido'])
        self.assertEqual(venta['numero_documento'], 505)
        self.assertEqual(venta['atencion'], 12)

    def test_filtro_documento_por_codigo_parametrizado(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.return_value = []
        with patch('modulo.informat.services.ventas.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            consultar_ventas(date(2026, 12, 1), date(2026, 12, 28), '', 1, 20, 33)
            sql, parametros = cursor.execute.call_args.args
            self.assertIn('a.DocCod = %s', sql)
            self.assertEqual(parametros.count(33), 2)

    def test_documentos_del_selector_y_permisos(self) -> None:
        cursor = MagicMock()
        cursor.fetchall.return_value = [(1, ' Factura '), (2, None)]
        with patch('modulo.informat.services.ventas.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            self.assertEqual(consultar_documentos_venta(), [
                {'codigo': 1, 'nombre': 'Factura'}, {'codigo': 2, 'nombre': 'Documento 2'},
            ])
            self.assertIn('dbo.TIPDOC', cursor.execute.call_args.args[0])
        solicitud = self.request()
        solicitud.user = AnonymousUser()
        self.assertEqual(documentos_venta(solicitud).status_code, 401)
        self.assertEqual(documentos_venta(self.request(autorizado=False)).status_code, 403)
        with patch('modulo.informat.views.ventas.consultar_documentos_venta',
                   return_value=[{'codigo': 1, 'nombre': 'Factura'}]):
            self.assertIn(b'Factura', documentos_venta(self.request()).content)
        with patch('modulo.informat.views.ventas.consultar_documentos_venta',
                   side_effect=DatabaseError('secreto')):
            respuesta = documentos_venta(self.request())
            self.assertEqual(respuesta.status_code, 503)
            self.assertNotIn(b'secreto', respuesta.content)

    def test_excepcion_del_erp_no_filtra_detalles(self) -> None:
        with patch('modulo.informat.views.ventas.consultar_ventas', side_effect=DatabaseError('secreto')):
            respuesta = ventas(self.request())
        self.assertEqual(respuesta.status_code, 503)
        self.assertNotIn(b'secreto', respuesta.content)

    def test_api_responde_solo_a_usuarios_autorizados_y_con_filtros_validos(self) -> None:
        datos = {'ventas': [], 'pagina': 3, 'tamano': 10, 'hay_mas': False}
        with patch('modulo.informat.views.ventas.consultar_ventas', return_value=datos) as servicio:
            respuesta = ventas(self.request({
                'desde': '2026-12-01', 'hasta': '2026-12-20',
                'busqueda': 'OC', 'documento': '33', 'pagina': '3', 'tamano': '10',
            }))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b'"ventas": []', respuesta.content)
        servicio.assert_called_once_with(date(2026, 12, 1), date(2026, 12, 20), 'OC', 3, 10, 33)

    def test_listado_no_depende_del_indice_pdf_ni_del_permiso_de_descarga(self) -> None:
        public_id = uuid4()
        datos = {'ventas': [{'tipo_sii': 33, 'folio_sii': 501, 'tipo': 744,
                             'atencion': 1242, '_caja': 0}],
                 'pagina': 1, 'tamano': 20, 'hay_mas': False}
        with patch('modulo.informat.views.ventas.consultar_ventas', return_value=datos), patch(
            'modulo.informat.views.ventas.referencias_publicas', return_value={(0, 744, 1242): public_id},
        ):
            request = self.request()
            request.user.has_perm.side_effect = lambda permiso: permiso == 'informat.consultar_ventas'
            respuesta = ventas(request)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b'"folio_sii": 501', respuesta.content)
        self.assertIn(b'"tipo_sii": 33', respuesta.content)
        self.assertIn(str(public_id).encode(), respuesta.content)
        self.assertNotIn(b'_caja', respuesta.content)

    def test_pedido_sin_atencion_generada_no_recibe_enlace_de_detalle(self) -> None:
        datos = {'ventas': [{'tipo': 746, 'pedido': 98, 'atencion': None, '_caja': 0}],
                 'pagina': 1, 'tamano': 20, 'hay_mas': False}
        with patch('modulo.informat.views.ventas.consultar_ventas', return_value=datos), patch(
            'modulo.informat.views.ventas.referencias_publicas',
        ) as referencias:
            respuesta = ventas(self.request())
        self.assertEqual(respuesta.status_code, 200)
        referencias.assert_called_once_with([])
        self.assertIn(b'"atencion": null', respuesta.content)
        self.assertIn(b'"public_id": null', respuesta.content)

    def test_detalle_erp_filtra_por_clave_compuesta_y_no_inventa_fechas(self) -> None:
        fila = [None] * 69
        fila[:9] = [186, 1242, 744, 'Factura', 'OC', 0, datetime(2026, 12, 24),
                    Decimal('0'), 33]
        fila[36:39] = [0, Decimal('0'), Decimal('0')]
        fila[61:69] = [3431611, '2', 'MENAJE', '123456789', None, 107, 746, 0]
        cursor = MagicMock()
        cursor.fetchone.return_value = fila
        cursor.fetchall.side_effect = [
            [(1, 'SKU', 'Producto', Decimal('1'), Decimal('6210'), Decimal('6210'),
              Decimal('6210'), Decimal('6210'), Decimal('0'), Decimal('19'),
              Decimal('0'), Decimal('0'), Decimal('1'), None, '', 0,
              Decimal('0'), Decimal('0'))],
            [(1, 100, 'Neto', Decimal('6210'))],
        ]
        with patch('modulo.informat.services.detalle_venta.connections') as conexiones:
            conexiones['sqlserver'].cursor.return_value.__enter__.return_value = cursor
            datos = consultar_detalle_venta(0, 744, 1242)
        self.assertEqual(datos['atencion'], 1242)
        self.assertIsNone(datos['folio_sii'])
        self.assertEqual(datos['documento_referencia'], 107)
        self.assertEqual(datos['tipo_referencia'], 746)
        self.assertEqual(datos['detalle'][0]['descripcion'], 'Producto')
        self.assertEqual(datos['totales'][0]['valor'], Decimal('6210'))
        self.assertEqual(datos['cliente']['rut'], '3.431.611-2')
        self.assertIn('BarDscLar', cursor.execute.call_args_list[1].args[0])
        for llamada in cursor.execute.call_args_list:
            self.assertEqual(llamada.args[1], [0, 744, 1242])
        self.assertIn('a.AteOri IN (0, 2)', cursor.execute.call_args_list[0].args[0])
        self.assertIn('CASE WHEN a.AteOri = 0 THEN a.AteFchAte ELSE a.AteFchCPe END',
                       cursor.execute.call_args_list[0].args[0])


class ReferenciasVentasTests(TestCase):
    def setUp(self) -> None:
        self.factory = RequestFactory()
        self.uuid = referencias_publicas([(0, 744, 1242)])[(0, 744, 1242)]

    def test_referencia_estable_y_clave_compuesta_unica(self) -> None:
        referencias = referencias_publicas([(0, 744, 1242), (0, 744, 1242), (1, 744, 1242)])
        self.assertEqual(referencias[(0, 744, 1242)], self.uuid)
        self.assertNotEqual(referencias[(1, 744, 1242)], self.uuid)
        self.assertEqual(ReferenciaVentaInet.objects.count(), 2)

    def test_api_detalle_requiere_sesion_permiso_y_uuid_existente(self) -> None:
        solicitud = self.factory.get(f'/api/v1/informat/ventas/{self.uuid}/')
        solicitud.user = AnonymousUser()
        self.assertEqual(detalle_venta(solicitud, self.uuid).status_code, 401)
        solicitud.user = Mock(is_authenticated=True)
        solicitud.user.has_perm.return_value = False
        self.assertEqual(detalle_venta(solicitud, self.uuid).status_code, 403)
        solicitud.user.has_perm.return_value = True
        self.assertEqual(detalle_venta(solicitud, uuid4()).status_code, 404)
        with patch('modulo.informat.views.ventas.consultar_detalle_venta', return_value=None) as servicio:
            self.assertEqual(detalle_venta(solicitud, self.uuid).status_code, 404)
            servicio.assert_called_once_with(0, 744, 1242)
        with patch('modulo.informat.views.ventas.consultar_detalle_venta',
                   return_value={'atencion': 1242, 'detalle': []}):
            self.assertEqual(detalle_venta(solicitud, self.uuid).status_code, 200)
        with patch('modulo.informat.views.ventas.consultar_detalle_venta',
                   side_effect=DatabaseError('secreto')):
            respuesta = detalle_venta(solicitud, self.uuid)
            self.assertEqual(respuesta.status_code, 503)
            self.assertNotIn(b'secreto', respuesta.content)

    def test_pdf_pedido_requiere_permiso_y_reconsulta_erp(self) -> None:
        solicitud = self.factory.get(f'/api/v1/informat/ventas/{self.uuid}/pedido/pdf/')
        solicitud.user = AnonymousUser()
        self.assertEqual(pdf_pedido(solicitud, self.uuid).status_code, 401)
        solicitud.user = Mock(is_authenticated=True)
        solicitud.user.has_perm.return_value = False
        self.assertEqual(pdf_pedido(solicitud, self.uuid).status_code, 403)
        solicitud.user.has_perm.return_value = True
        self.assertEqual(pdf_pedido(solicitud, uuid4()).status_code, 404)
        with patch('modulo.informat.views.ventas.consultar_detalle_venta', return_value=None):
            self.assertEqual(pdf_pedido(solicitud, self.uuid).status_code, 404)
        with patch('modulo.informat.views.ventas.consultar_detalle_venta',
                   side_effect=DatabaseError('secreto')):
            respuesta = pdf_pedido(solicitud, self.uuid)
            self.assertEqual(respuesta.status_code, 503)
            self.assertNotIn(b'secreto', respuesta.content)
        with patch('modulo.informat.views.ventas.consultar_detalle_venta',
                    return_value={'pedido': 186}), patch(
            'modulo.informat.views.ventas.generar_pdf_pedido', return_value=b'%PDF-1.4\n',
        ) as generador:
            respuesta = pdf_pedido(solicitud, self.uuid)
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta['Content-Type'], 'application/pdf')
            self.assertIn('Pedido_186.pdf', respuesta['Content-Disposition'])
            generador.assert_called_once()
        referencia_724 = referencias_publicas([(0, 724, 1647)])[(0, 724, 1647)]
        with patch('modulo.informat.views.ventas.consultar_detalle_venta',
                   return_value={'pedido': None, 'atencion': 1647, 'tipo': 724}) as detalle, patch(
            'modulo.informat.views.ventas.generar_pdf_pedido', return_value=b'%PDF-1.4\n',
        ):
            respuesta = pdf_pedido(solicitud, referencia_724)
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('Atencion_1647_724.pdf', respuesta['Content-Disposition'])
            detalle.assert_called_once_with(0, 724, 1647)
        with patch('modulo.informat.views.ventas.consultar_detalle_venta',
                   return_value={'pedido': 186}), patch(
            'modulo.informat.views.ventas.generar_pdf_pedido', side_effect=ValueError('límite'),
        ):
            self.assertEqual(pdf_pedido(solicitud, self.uuid).status_code, 409)

    def test_generador_pdf_no_admite_documento_truncado(self) -> None:
        with self.assertRaises(ValueError):
            generar_pdf_pedido({'detalle_truncado': True, 'totales_truncados': False})

    @override_settings(PEDIDO_PDF_RAZON_SOCIAL='Empresa prueba', PEDIDO_PDF_RUT='00.000.000-0')
    def test_generador_pdf_pedido_usa_datos_sin_folio_sii(self) -> None:
        datos = {
            'pedido': 186, 'detalle_truncado': False, 'totales_truncados': False,
            'fecha_ingreso': '2026-12-24T12:13:42', 'fecha_vencimiento': None,
            'cliente': {'nombre': '<Cliente>', 'rut': '123-4', 'giro': '', 'telefono': '',
                        'secuencia': 0, 'direccion': 'Calle 2', 'comuna': '', 'ciudad': ''},
            'despacho': {'direccion': 'Calle 1', 'comuna': '', 'ciudad': ''},
            'condicion': {'nombre': 'Contado'}, 'vendedor': {'nombre': 'Vendedor'},
            'oc': '', 'otros': {'glosa': '', 'observacion_uno': '', 'observacion_dos': ''},
            'detalle': [{
                'producto': 'SKU', 'descripcion': 'Producto & prueba',
                'cantidad': Decimal('1'), 'precio': Decimal('6210'),
                'descuento_uno': Decimal('0'), 'descuento_dos': Decimal('0'),
                'total': Decimal('6210'), 'fecha_entrega': '2026-12-27T00:00:00',
            }],
            'totales': [{'descripcion': 'Total Documento', 'valor': Decimal('7390')}],
        }
        self.assertTrue(generar_pdf_pedido(datos).startswith(b'%PDF-'))
        datos.update(pedido=None, atencion=1647, tipo=724)
        self.assertTrue(generar_pdf_pedido(datos).startswith(b'%PDF-'))
