from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings

from modulo.anymarket.models import ConfiguracionCanalInet
from modulo.anymarket.services.resumen_logistico import consultar_resumen, clasificar_despacho


class ResumenLogisticoTests(TestCase):
    def test_despacho_normal_y_retiro_en_tienda(self) -> None:
        self.assertEqual(
            clasificar_despacho('Av. Pedro Fontova 6350 | Huechuraba | Santiago', ''),
            'Retiro en tienda',
        )
        self.assertEqual(clasificar_despacho('PEDRO FONTOVA #6350', ''), 'Retiro en tienda')
        self.assertEqual(clasificar_despacho('Calle 123', 'RETIRO EN TIENDA'), 'Retiro en tienda')
        self.assertEqual(clasificar_despacho('Calle 123 | Temuco', ''), 'Normal')
        self.assertEqual(clasificar_despacho(None, 'Calle 123'), 'Normal')

    def setUp(self) -> None:
        self.usuario = get_user_model().objects.create_user(username='logistica', password='prueba')
        self.url = '/api/v1/ecommerce/resumen-logistico/'

    def test_permisos_y_validacion(self) -> None:
        filtros = {'desde': '2026-12-01', 'hasta': '2026-12-15'}
        self.assertEqual(self.client.get(self.url, filtros).status_code, 401)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url, filtros).status_code, 403)
        self.assertEqual(self.client.get('/ecommerce/resumen-logistico/').status_code, 403)
        self.usuario.user_permissions.add(Permission.objects.get(
            content_type__app_label='anymarket', codename='ver_resumen_logistico',
        ))
        self.assertEqual(self.client.get(self.url, {'desde': '2026-01-01', 'hasta': '2026-12-31'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'desde': '2026-12-20', 'hasta': '2026-12-01'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {**filtros, 'pagina': '-1'}).status_code, 400)

    @patch('modulo.anymarket.views.resumen_logistico.consultar_resumen')
    def test_listado_y_excel_usan_mismo_permiso(self, consultar: object) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(
            content_type__app_label='anymarket', codename='ver_resumen_logistico',
        ))
        consultar.return_value = {'resultados': [{
            'fecha': '2026-12-15', 'canal': 'Canal', 'cliente': '=2+2', 'oc': 'OC',
            'documento': 'Boleta', 'folio_sii': 501, 'atencion': 10, 'tipo_sii': 39,
            'despacho': 'Normal',
            'direccion': 'Calle 123 | Temuco | Temuco', 'telefono': '', 'items': 2,
            'pdf_url': '/api/v1/ecommerce/resumen-logistico/00000000-0000-4000-8000-000000000001/pdf/',
        }], 'pagina': 1, 'paginas': 1, 'total': 1, 'hay_mas': False}
        self.client.force_login(self.usuario)
        filtros = {'desde': '2026-12-01', 'hasta': '2026-12-15'}
        self.assertEqual(self.client.get(self.url, filtros).json()['resultados'][0]['folio_sii'], 501)
        respuesta = self.client.get(self.url + 'exportar/', filtros)
        self.assertEqual(respuesta.status_code, 200)
        from io import BytesIO
        from openpyxl import load_workbook
        libro = load_workbook(BytesIO(b''.join(respuesta.streaming_content)))
        self.assertEqual(libro.active['C2'].value, '=2+2')
        self.assertEqual(libro.active['C2'].data_type, 's')
        self.assertEqual([libro.active[f'{columna}1'].value for columna in 'EFG'],
                         ['Atención', 'Folio SII', 'Tipo doc.'])
        self.assertEqual(libro.active['E2'].value, 10)
        self.assertEqual(libro.active['F2'].value, 501)
        self.assertEqual(libro.active['G2'].value, 'Boleta')
        self.assertEqual(libro.active['H2'].value, 'Normal')
        self.assertEqual(libro.active['J2'].value, 'Calle 123 | Temuco | Temuco')
        self.assertEqual(
            libro.active['M2'].value,
            'http://testserver/api/v1/ecommerce/resumen-logistico/00000000-0000-4000-8000-000000000001/pdf/',
        )

    @patch('modulo.anymarket.services.resumen_logistico.Pedido.objects.filter')
    @patch('modulo.anymarket.services.resumen_logistico.connections')
    def test_consulta_acota_erp_y_no_publica_ids(
        self, conexiones: object, filtrar: object,
    ) -> None:
        cursor = conexiones.__getitem__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (42,)
        cursor.fetchall.return_value = [(
            datetime(2026, 12, 15), 'ANYMARKET-8', 'OC-1', 'Cliente', 'Calle',
            'Comuna ERP', 'Ciudad ERP', '123', 'Calle de despacho | Ñuñoa | Santiago ',
            501, 501, 39, 'Boleta', 2, 10, 1, 3, 0,
        ), (
            datetime(2026, 12, 14), 'ANYMARKET-9', 'OC-2', 'Cliente', '',
            '', '', '123', 'Av. Pedro Fontova 6350 | Huechuraba | Santiago',
            502, 502, 39, 'Boleta', 2, 11, 1, 1, 0,
        )]
        filtrar.return_value = []
        datos = consultar_resumen(date(2026, 12, 1), date(2026, 12, 15), 1)
        sql, parametros = cursor.execute.call_args.args
        self.assertIn('a.AteRefKey LIKE %s', sql)
        self.assertEqual(parametros[2], 'ANYMARKET-%')
        self.assertIn('a.AteRefKey LIKE ?', sql % tuple('?' * len(parametros)))
        self.assertIn('a.AteNum > 0 AND a.AteNumFel > 0', sql)
        self.assertIn('a.AteCoVCod', sql)
        self.assertEqual(parametros[-2:], [0, 20])
        consulta_total, parametros_total = cursor.execute.call_args_list[0].args
        self.assertIn('COUNT_BIG(*)', consulta_total)
        self.assertEqual(parametros_total, [date(2026, 12, 1), date(2026, 12, 16), 'ANYMARKET-%'])
        self.assertEqual((datos['total'], datos['paginas'], datos['hay_mas']), (42, 3, True))
        self.assertEqual(datos['resultados'][0]['folio_sii'], 501)
        self.assertEqual(datos['resultados'][0]['direccion'], 'Calle de despacho | Ñuñoa | Santiago ')
        self.assertEqual(datos['resultados'][0]['despacho'], 'Normal')
        self.assertEqual(datos['resultados'][1]['despacho'], 'Retiro en tienda')
        self.assertEqual(
            datos['resultados'][1]['direccion'],
            'Av. Pedro Fontova 6350 | Huechuraba | Santiago',
        )
        self.assertEqual(datos['resultados'][0]['atencion'], 10)
        self.assertNotIn('comuna', datos['resultados'][0])
        self.assertNotIn('ciudad', datos['resultados'][0])
        self.assertIn('/pdf/', datos['resultados'][0]['pdf_url'])
        self.assertNotIn('caja', datos['resultados'][0])

    @override_settings(INET_PEDIDO_CONDICION='0')
    @patch('modulo.anymarket.services.resumen_logistico.Pedido.objects.filter')
    @patch('modulo.anymarket.services.resumen_logistico.connections')
    def test_canales_se_resuelven_por_referencia_aun_sin_estado_inet_creado(
        self, conexiones: object, filtrar: object,
    ) -> None:
        ConfiguracionCanalInet.objects.create(canal='portomenaje', forma_pago=0, condicion_venta=22)
        ConfiguracionCanalInet.objects.create(canal='canal_a', forma_pago=0, condicion_venta=44)
        ConfiguracionCanalInet.objects.create(canal='canal_b', forma_pago=0, condicion_venta=44)

        def fila(identificador: int, oc: str, condicion: int = 0) -> tuple[object, ...]:
            return (datetime(2026, 12, 15), f'ANYMARKET-{identificador}', oc,
                    'Cliente', '', '', '', '', '', 500, 501, 39, 'Boleta',
                    2, identificador, 1, 1, condicion)

        cursor = conexiones.__getitem__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (8,)
        cursor.fetchall.return_value = [
            fila(8, 'Y_100'), fila(9, 'P_101'), fila(10, 'W_102'),
            fila(11, '103'), fila(12, 'Y_104'), fila(13, 'P_105', 22),
            fila(14, 'P_106', 44), fila(15, 'P_107', 0),
        ]
        filtrar.return_value = [
            SimpleNamespace(anymarket_id=8, inet_estado='pendiente',
                            datos={'marketPlace': 'shopify', 'accountName': 'c52434-09'}),
            SimpleNamespace(anymarket_id=9, inet_estado='revision',
                            datos={'marketPlace': 'shopify', 'accountName': 'portomenaje'}),
            SimpleNamespace(anymarket_id=10, inet_estado='creado',
                            datos={'marketPlace': 'shopify', 'accountName': 'www-wens-cl'}),
            SimpleNamespace(anymarket_id=11, inet_estado='creado',
                            datos={'marketPlace': 'mercado_livre'}),
        ]
        resultado = consultar_resumen(date(2026, 12, 1), date(2026, 12, 15), 1)
        self.assertEqual([fila['canal'] for fila in resultado['resultados']], [
            'YAKU', 'PORTOMENAJE', 'WENS', 'MERCADO LIBRE', 'YAKU',
            'PORTOMENAJE', 'Sin canal identificado', 'Sin canal identificado',
        ])
        self.assertEqual((resultado['paginas'], resultado['hay_mas']), (1, False))
