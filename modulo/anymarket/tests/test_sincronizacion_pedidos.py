import json
from datetime import datetime, timedelta, timezone as dt_timezone
from io import BytesIO
from threading import Event, Thread
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from ..models import ConfiguracionCanalInet, ControlTareas, Pedido, Sincronizacion
from ..services import AnyMarketError, consultar_pedidos, guardar_pedido, reconciliar, sincronizar


def pedido(identificador: int, estado: str, fecha: str = '2026-10-27T12:00:00Z') -> dict:
    return {'id': identificador, 'status': estado, 'createdAt': fecha, 'items': []}


class ImportacionTests(TestCase):
    def test_pausa_no_contacta_anymarket_y_reanuda_desde_fecha_configurada(self) -> None:
        ahora = datetime(2026, 12, 20, tzinfo=dt_timezone.utc)
        control = ControlTareas.objects.create(
            importacion_pausada=True, importar_desde=datetime(2026, 12, 15).date(),
        )
        with patch('modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos') as consulta:
            sincronizar()
            reconciliar()
            consulta.assert_not_called()
        self.assertEqual(Sincronizacion.objects.count(), 0)
        control.importacion_pausada = False
        control.save(update_fields=['importacion_pausada'])
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', return_value=[],
        ) as consulta:
            sincronizar()
        self.assertEqual(
            consulta.call_args_list[0].args[0]['createdAfter'],
            '2026-12-15T00:00:00-03:00',
        )

    def test_fecha_nueva_adelanta_cursor_sin_reimportar_historia(self) -> None:
        ahora = datetime(2026, 12, 20, tzinfo=dt_timezone.utc)
        ControlTareas.objects.create(importar_desde=datetime(2026, 12, 19).date())
        Sincronizacion.objects.create(clave='pedidos', actualizado_hasta=ahora - timedelta(days=12))
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', return_value=[],
        ) as consulta:
            sincronizar()
        self.assertGreaterEqual(
            datetime.fromisoformat(consulta.call_args.args[0]['updatedAfter']),
            datetime(2026, 12, 19, tzinfo=dt_timezone(timedelta(hours=-3))),
        )

    def test_importa_pagados_y_actualiza_cancelados_sin_importar_pendientes(self) -> None:
        inicio = datetime(2026, 10, 27, tzinfo=dt_timezone.utc)
        guardar_pedido(pedido(1, 'PENDING'), inicio)
        guardar_pedido(pedido(2, 'PAID_WAITING_SHIP', '2026-10-26T12:00:00Z'), inicio)
        guardar_pedido(pedido(3, 'PAID_WAITING_SHIP'), inicio)
        guardar_pedido(pedido(3, 'PAID_WAITING_SHIP'), inicio)
        guardar_pedido(pedido(3, 'CANCELED'), inicio)
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(Pedido.objects.get().estado, 'CANCELED')

    @override_settings(ANYMARKET_IMPORTAR_DESPUES_ID=417421)
    def test_corte_lanix_excluye_id_inclusivo_sin_perder_pedidos_posteriores(self) -> None:
        inicio = datetime(2026, 12, 31, tzinfo=dt_timezone.utc)
        for identificador in (417420, 417421, 417422, 417423):
            guardar_pedido(pedido(
                identificador, 'PAID_WAITING_SHIP', '2026-12-31T10:35:06Z',
            ), inicio)
        self.assertEqual(
            set(Pedido.objects.values_list('anymarket_id', flat=True)),
            {417422, 417423},
        )
        guardar_pedido(pedido(417421, 'CANCELED', '2026-12-31T10:35:06Z'), inicio)
        guardar_pedido(pedido(417422, 'CANCELED', '2026-12-31T10:35:06Z'), inicio)
        self.assertEqual(Pedido.objects.get(anymarket_id=417422).estado, 'CANCELED')
        self.assertFalse(Pedido.objects.filter(anymarket_id=417421).exists())

    @override_settings(ANYMARKET_IMPORTAR_DESPUES_ID=417421)
    def test_carga_inicial_posterior_al_corte_importa_todos_los_estados(self) -> None:
        ahora = datetime(2027, 1, 1, tzinfo=dt_timezone.utc)
        ControlTareas.objects.create(importar_desde=datetime(2026, 12, 31).date())
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos',
            return_value=[
                pedido(417421, 'PAID_WAITING_SHIP', '2026-12-31T10:35:06Z'),
                pedido(417422, 'PENDING', '2026-12-31T10:35:07Z'),
                pedido(417423, 'CANCELED', '2026-12-31T10:35:08Z'),
            ],
        ) as consulta:
            sincronizar()
        self.assertNotIn('status', consulta.call_args_list[0].args[0])
        self.assertEqual(
            dict(Pedido.objects.values_list('anymarket_id', 'estado')),
            {417422: 'PENDING', 417423: 'CANCELED'},
        )
        self.assertFalse(Pedido.objects.filter(auto_inet_elegible=True).exists())

    @override_settings(ANYMARKET_IMPORTAR_DESPUES_ID=417421)
    def test_corte_se_respeta_tambien_en_reconciliacion(self) -> None:
        ahora = datetime(2027, 1, 1, tzinfo=dt_timezone.utc)
        ControlTareas.objects.create(importar_desde=datetime(2026, 12, 31).date())
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos',
            return_value=[pedido(417421, 'PAID_WAITING_SHIP', '2026-12-31T10:35:06Z'),
                          pedido(417422, 'PAID_WAITING_SHIP', '2026-12-31T10:35:07Z')],
        ):
            reconciliar()
        self.assertEqual(
            list(Pedido.objects.values_list('anymarket_id', flat=True)), [417422],
        )

    def test_error_no_avanza_checkpoint_ni_guarda_pedidos_parciales(self) -> None:
        ahora = datetime(2026, 10, 28, tzinfo=dt_timezone.utc)

        def consulta(_filtros: dict):
            yield pedido(1, 'PAID_WAITING_SHIP')
            raise AnyMarketError('error')

        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', side_effect=consulta
        ), self.assertRaises(AnyMarketError):
            sincronizar()
        self.assertEqual(Pedido.objects.count(), 0)
        self.assertIsNone(Sincronizacion.objects.get().actualizado_hasta)

    def test_sincronizacion_incremental_divide_intervalos_y_actualiza_estado(self) -> None:
        ahora = datetime(2026, 11, 20, tzinfo=dt_timezone.utc)
        Sincronizacion.objects.create(clave='pedidos', actualizado_hasta=ahora - timedelta(days=14))
        Pedido.objects.create(anymarket_id=1, creado_en=ahora, estado='PAID_WAITING_SHIP', datos={})
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', return_value=[pedido(1, 'CANCELED')]
        ) as consulta:
            sincronizar()
        self.assertEqual(consulta.call_count, 3)
        self.assertEqual(Pedido.objects.get().estado, 'CANCELED')
        self.assertEqual(Sincronizacion.objects.get().actualizado_hasta, ahora)

    def test_lotes_confirmados_se_reprocesan_sin_duplicados_tras_error(self) -> None:
        ahora = datetime(2026, 10, 28, tzinfo=dt_timezone.utc)
        inicio = ahora - timedelta(hours=1)
        Sincronizacion.objects.create(clave='pedidos', actualizado_hasta=inicio)

        def fallar(_filtros: dict):
            for identificador in range(1, 101):
                yield pedido(identificador, 'PAID_WAITING_SHIP')
            raise AnyMarketError('fallo de prueba')

        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', side_effect=fallar
        ), self.assertRaises(AnyMarketError):
            sincronizar()
        control = Sincronizacion.objects.get(clave='pedidos')
        self.assertEqual(control.actualizado_hasta, inicio)
        self.assertTrue(control.ultimo_error)
        self.assertEqual(Pedido.objects.count(), 100)
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', return_value=[pedido(i, 'PAID_WAITING_SHIP') for i in range(1, 101)]
        ):
            sincronizar()
        control.refresh_from_db()
        self.assertEqual(Pedido.objects.count(), 100)
        self.assertEqual(control.actualizado_hasta, ahora)
        self.assertEqual(control.ultimo_error, '')
        self.assertEqual(control.ultimo_exito, ahora)

    def test_reconciliacion_actualiza_pedidos_antiguos_sin_avanzar_checkpoint(self) -> None:
        ahora = datetime(2026, 11, 20, tzinfo=dt_timezone.utc)
        previo = ahora - timedelta(hours=2)
        Sincronizacion.objects.create(clave='pedidos', actualizado_hasta=previo)
        Pedido.objects.create(anymarket_id=1, creado_en=ahora, estado='PAID_WAITING_SHIP', datos={})
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', return_value=[pedido(1, 'CANCELED')]
        ) as consulta:
            reconciliar()
        self.assertEqual(consulta.call_count, 2)
        self.assertIn('updatedAfter', consulta.call_args_list[0].args[0])
        self.assertEqual(Pedido.objects.get().estado, 'CANCELED')
        self.assertEqual(Sincronizacion.objects.get(clave='pedidos').actualizado_hasta, previo)
        self.assertEqual(Sincronizacion.objects.get(clave='reconciliacion').ultimo_exito, ahora)

    def test_carga_inicial_reanuda_intervalo_completado(self) -> None:
        ahora = datetime(2027, 5, 1, tzinfo=dt_timezone.utc)
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', side_effect=[[], AnyMarketError('error')]
        ), self.assertRaises(AnyMarketError):
            sincronizar()
        control = Sincronizacion.objects.get(clave='pedidos')
        self.assertIsNone(control.actualizado_hasta)
        self.assertIsNotNone(control.carga_inicial_hasta)
        cursor = control.carga_inicial_hasta
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos', return_value=[]
        ) as consulta:
            sincronizar()
        self.assertEqual(consulta.call_args_list[0].args[0]['createdAfter'], cursor.isoformat())
        control.refresh_from_db()
        self.assertEqual(control.actualizado_hasta, ahora)

    def test_error_http_conserva_codigo_y_no_expone_detalles_externos(self) -> None:
        ahora = datetime(2026, 12, 18, tzinfo=dt_timezone.utc)
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.build_opener'
        ) as opener, patch('modulo.anymarket.services.sincronizacion_pedidos.reloj.sleep') as espera:
            opener.return_value.open.side_effect = HTTPError('https://secreto.invalid', 429, 'privado', {}, None)
            with self.assertRaisesMessage(AnyMarketError, 'AnyMarket respondió HTTP 429.'):
                reconciliar()
        self.assertEqual(opener.return_value.open.call_count, 3)
        self.assertEqual([call.args[0] for call in espera.call_args_list], [5, 15])
        control = Sincronizacion.objects.get(clave='reconciliacion')
        self.assertEqual(control.ultimo_error, 'AnyMarket respondió HTTP 429.')
        self.assertEqual(control.ultimo_error_en, ahora)

    @override_settings(ANYMARKET_TOKEN='test', ANYMARKET_PLATFORM='INET', ANYMARKET_ENVIRONMENT='sandbox')
    def test_429_respeta_retry_after_antes_de_reintentar(self) -> None:
        pagina = {'content': [], 'links': []}
        limite = HTTPError('https://secreto.invalid', 429, 'privado', {'Retry-After': '45'}, None)
        with patch('modulo.anymarket.services.sincronizacion_pedidos.build_opener') as opener, patch(
            'modulo.anymarket.services.sincronizacion_pedidos.reloj.sleep'
        ) as espera:
            opener.return_value.open.side_effect = [limite, BytesIO(json.dumps(pagina).encode())]
            self.assertEqual(list(consultar_pedidos({})), [])
        espera.assert_called_once_with(45)

    @override_settings(ANYMARKET_TOKEN='test', ANYMARKET_PLATFORM='INET', ANYMARKET_ENVIRONMENT='sandbox')
    def test_error_de_red_transitorio_reintenta_misma_pagina(self) -> None:
        pagina = {'content': [pedido(1, 'PAID_WAITING_SHIP')], 'links': []}
        with patch('modulo.anymarket.services.sincronizacion_pedidos.build_opener') as opener, patch(
            'modulo.anymarket.services.sincronizacion_pedidos.reloj.sleep'
        ) as espera:
            opener.return_value.open.side_effect = [URLError('fallo temporal'), BytesIO(json.dumps(pagina).encode())]
            self.assertEqual(len(list(consultar_pedidos({}))), 1)
        espera.assert_called_once_with(1)
        self.assertEqual(opener.return_value.open.call_count, 2)

    @override_settings(ANYMARKET_TOKEN='test', ANYMARKET_PLATFORM='INET', ANYMARKET_ENVIRONMENT='sandbox')
    def test_error_de_autorizacion_no_reintenta(self) -> None:
        with patch('modulo.anymarket.services.sincronizacion_pedidos.build_opener') as opener, patch(
            'modulo.anymarket.services.sincronizacion_pedidos.reloj.sleep'
        ) as espera:
            opener.return_value.open.side_effect = HTTPError('https://secreto.invalid', 401, 'privado', {}, None)
            with self.assertRaisesMessage(AnyMarketError, 'AnyMarket respondió HTTP 401.'):
                list(consultar_pedidos({}))
        opener.return_value.open.assert_called_once()
        espera.assert_not_called()

    def test_error_inesperado_no_expone_detalle_en_estado_ni_log(self) -> None:
        ahora = datetime(2026, 12, 18, tzinfo=dt_timezone.utc)
        with patch('modulo.anymarket.services.sincronizacion_pedidos.timezone.now', return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos',
            side_effect=RuntimeError('dato privado'),
        ), patch('modulo.anymarket.services.sincronizacion_pedidos.logger.error') as registrar:
            with self.assertRaises(RuntimeError):
                reconciliar()
        self.assertNotIn('dato privado', Sincronizacion.objects.get(clave='reconciliacion').ultimo_error)
        self.assertNotIn('dato privado', str(registrar.call_args))

    @override_settings(ANYMARKET_TOKEN='test', ANYMARKET_PLATFORM='INET', ANYMARKET_ENVIRONMENT='sandbox')
    def test_paginacion_y_cabeceras(self) -> None:
        paginas = [
            {'content': [pedido(1, 'PAID_WAITING_SHIP')], 'links': [{'rel': 'next', 'href': 'https://evil.invalid'}]},
            {'content': [pedido(2, 'PAID_WAITING_SHIP')], 'links': []},
        ]
        with patch('modulo.anymarket.services.sincronizacion_pedidos.build_opener') as opener:
            opener.return_value.open.side_effect = [BytesIO(json.dumps(p).encode()) for p in paginas]
            resultados = list(consultar_pedidos({'status': 'PAID_WAITING_SHIP'}))
        self.assertEqual(len(resultados), 2)
        request = opener.return_value.open.call_args_list[1].args[0]
        self.assertTrue(request.full_url.startswith('https://sandbox-api.anymarket.com.br/v2/orders?'))
        self.assertIn('offset=1', request.full_url)
        self.assertEqual(request.get_header('Gumgatoken'), 'test')

    @override_settings(ANYMARKET_TOKEN='test', ANYMARKET_PLATFORM='INET', ANYMARKET_ENVIRONMENT='sandbox')
    def test_ignora_enlace_next_incorrecto_en_ultima_pagina(self) -> None:
        pagina = {'content': [pedido(1, 'PAID_WAITING_SHIP')],
                  'page': {'number': 1, 'totalPages': 1}, 'links': [{'rel': 'next'}]}
        with patch('modulo.anymarket.services.sincronizacion_pedidos.build_opener') as opener:
            opener.return_value.open.return_value = BytesIO(json.dumps(pagina).encode())
            self.assertEqual(len(list(consultar_pedidos({}))), 1)
            self.assertEqual(opener.return_value.open.call_count, 1)


class BloqueoSincronizacionTests(TransactionTestCase):
    def test_otro_proceso_impide_sincronizacion_y_reconciliacion_reintenta(self) -> None:
        listo, liberar = Event(), Event()

        def mantener_bloqueo() -> None:
            conexion = connections['default']
            try:
                with conexion.cursor() as cursor:
                    cursor.execute('SELECT pg_advisory_lock(%s)', [731984601241])
                    listo.set()
                    liberar.wait(timeout=10)
                    cursor.execute('SELECT pg_advisory_unlock(%s)', [731984601241])
            finally:
                conexion.close()

        hilo = Thread(target=mantener_bloqueo)
        hilo.start()
        try:
            self.assertTrue(listo.wait(timeout=5))
            with patch('modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos') as consulta:
                sincronizar()
                with self.assertRaises(AnyMarketError):
                    reconciliar()
                consulta.assert_not_called()
        finally:
            liberar.set()
            hilo.join(timeout=10)


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}, ANYMARKET_TIME_ZONE='America/Santiago')
class PedidosVistaTests(TestCase):
    def setUp(self) -> None:
        self.usuario = get_user_model().objects.create_user(username='operador')
        self.url = '/api/v1/pedidos/'

    def test_requiere_login_y_permiso(self) -> None:
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertFalse(self.client.get('/api/v1/sesion/').json()['puede_ver_pedidos'])

    def test_listado_paginado_escapa_datos_y_muestra_fecha_chilena(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        for identificador in range(26):
            Pedido.objects.create(
                anymarket_id=identificador + 1,
                creado_en=datetime(2026, 10, 27, 4, 0, tzinfo=dt_timezone.utc),
                estado='PAID_WAITING_SHIP',
                datos={'marketPlaceNumber': '<script>malicioso</script>', 'marketPlace': 'TIENDA', 'total': 0,
                       'buyer': {'name': 'Cliente', 'email': 'NO EXPONER'}},
            )
        respuesta = self.client.get(self.url)
        contenido = respuesta.json()
        self.assertEqual(len(contenido['resultados']), 20)
        self.assertEqual(contenido['resultados'][0]['fecha_local'], '27/10/2026 01:00:00')
        self.assertEqual(contenido['resultados'][0]['numero'], '<script>malicioso</script>')
        self.assertNotContains(respuesta, 'NO EXPONER')
        self.assertEqual(len(self.client.get(self.url, {'page': 2}).json()['resultados']), 6)
        self.assertTrue(self.client.get('/api/v1/sesion/').json()['puede_ver_pedidos'])
        self.assertIn('no-store', respuesta['Cache-Control'])

    def test_sin_pedidos(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url).json()['resultados'], [])

    @patch('modulo.anymarket.views.api.folios_pedidos_inet')
    def test_listado_muestra_folio_sii_o_cero(self, consultar_folios: MagicMock) -> None:
        self.usuario.user_permissions.add(
            Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'),
        )
        self.client.force_login(self.usuario)
        creado = Pedido.objects.create(
            anymarket_id=1, creado_en=timezone.now(), estado='PAID_WAITING_SHIP',
            datos={'marketPlaceNumber': '2619'}, inet_estado='creado',
            inet_numero='239', inet_tipo_documento='726',
        )
        Pedido.objects.create(
            anymarket_id=2, creado_en=timezone.now(), estado='PAID_WAITING_SHIP',
            datos={'marketPlaceNumber': 'otro'},
        )
        consultar_folios.return_value = {creado.pk: 12}
        filas = self.client.get(self.url).json()['resultados']
        self.assertEqual({fila['numero']: fila['folio_sii'] for fila in filas},
                         {'2619': 12, 'otro': 0})
        consultar_folios.assert_called_once()

    def test_estado_sincronizacion_en_api(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        fecha = datetime(2026, 10, 27, 4, tzinfo=dt_timezone.utc)
        Sincronizacion.objects.create(clave='pedidos', ultimo_exito=fecha)
        Sincronizacion.objects.create(clave='reconciliacion', ultimo_error='Error de prueba', ultimo_error_en=fecha)
        resultado = self.client.get(self.url).json()
        self.assertEqual(resultado['zona_horaria'], 'America/Santiago')
        self.assertEqual(resultado['sincronizaciones']['pedidos']['ultimo_exito'], fecha.isoformat())
        self.assertEqual(resultado['sincronizaciones']['reconciliacion']['ultimo_error'], 'Error de prueba')

    def test_estado_fullfillment_en_listado_y_excel(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        for numero, valor in enumerate((True, False, None, 'true'), start=1):
            Pedido.objects.create(anymarket_id=numero, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                                  estado='PAID_WAITING_SHIP', datos={'fulfillment': valor})
        respuesta = self.client.get(self.url)
        self.assertEqual(sum(p['fulfillment'] for p in respuesta.json()['resultados']), 1)
        exportacion = self.client.get(reverse('anymarket:exportar_pedidos'))
        libro = load_workbook(BytesIO(b''.join(exportacion.streaming_content)), read_only=True)
        valores = [fila[7] for fila in list(libro.active.values)[1:]]
        self.assertEqual(valores.count('FullFillment'), 1)
        self.assertTrue(all(valor in ('FullFillment', None) for valor in valores))

    def test_listado_expone_estado_real_para_destacar_cancelados(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        Pedido.objects.create(
            anymarket_id=45, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
            estado='CANCELED', datos={'marketPlaceStatus': 'En espera'},
        )
        fila = self.client.get(self.url).json()['resultados'][0]
        self.assertEqual(fila['estado_anymarket'], 'CANCELED')

    @patch('modulo.anymarket.views.api.folios_pedidos_inet', return_value={})
    def test_filtro_inet_y_detalle_error_respetan_permiso(self, _folios: MagicMock) -> None:
        self.usuario.user_permissions.add(
            Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'),
        )
        self.client.force_login(self.usuario)
        for numero, estado_inet in enumerate(('pendiente', 'creado', 'error', 'revision'), start=1):
            Pedido.objects.create(
                anymarket_id=numero, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                estado='PAID_WAITING_SHIP', datos={'marketPlaceNumber': f'OC-{numero}'},
                inet_estado=estado_inet, inet_error='Error interno de prueba',
            )
        for estado_inet, numero in (('pendiente', 1), ('creado', 2), ('error', 3), ('revision', 4)):
            with self.subTest(estado=estado_inet):
                respuesta = self.client.get(self.url, {'inet_estado': estado_inet})
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(respuesta.json()['total'], 1)
                fila = respuesta.json()['resultados'][0]
                self.assertEqual(fila['numero'], f'OC-{numero}')
                self.assertEqual(fila['inet_error'], '')
        self.assertEqual(self.client.get(self.url, {'inet_estado': 'invalido'}).status_code, 400)
        self.assertEqual(self.client.get(reverse('anymarket:exportar_pedidos'),
                                         {'inet_estado': 'invalido'}).status_code, 400)
        self.usuario.user_permissions.add(
            Permission.objects.get(codename='change_pedido', content_type__app_label='anymarket'),
        )
        self.client.force_login(get_user_model().objects.get(pk=self.usuario.pk))
        self.assertEqual(self.client.get(self.url, {'inet_estado': 'error'}).json()
                         ['resultados'][0]['inet_error'], 'Error interno de prueba')
        self.assertEqual(self.client.get(self.url, {'inet_estado': 'creado'}).json()
                         ['resultados'][0]['inet_error'], '')
        exportacion = self.client.get(reverse('anymarket:exportar_pedidos'), {'inet_estado': 'error'})
        libro = load_workbook(BytesIO(b''.join(exportacion.streaming_content)), read_only=True)
        self.assertEqual(len(list(libro.active.values)), 2)

    def test_fulfillment_muestra_no_aplica_y_no_es_documento_por_confirmar(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        for numero, fulfillment, metadata in (
            (1, True, {}),
            (2, True, {'invoiceRequired': 'factura'}),
            (3, False, {}),
            (4, False, {'invoiceRequired': 'factura'}),
        ):
            Pedido.objects.create(
                anymarket_id=numero, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                estado='PAID_WAITING_SHIP',
                datos={'marketPlaceNumber': f'OC-{numero}', 'fulfillment': fulfillment,
                       'metadata': metadata},
            )
        respuesta = self.client.get(self.url).json()
        self.assertEqual({fila['numero']: fila['documento_solicitado']
                          for fila in respuesta['resultados']},
                         {'OC-1': 'no_aplica', 'OC-2': 'no_aplica',
                          'OC-3': None, 'OC-4': 'factura'})
        for filtro, esperados in (
            ('no_aplica', {'OC-1', 'OC-2'}),
            ('por_confirmar', {'OC-3'}),
            ('factura', {'OC-4'}),
        ):
            with self.subTest(filtro=filtro):
                self.assertEqual(
                    {fila['numero'] for fila in self.client.get(
                        self.url, {'documento_solicitado': filtro}).json()['resultados']},
                    esperados,
                )

    def test_boleta_por_canal_aparece_en_listado_y_filtro_sin_inventar_tipo_en_origen(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        ConfiguracionCanalInet.objects.create(
            canal='mercado_livre', lista_precio=1, forma_pago=7, boleta_si_falta_tipo=True,
        )
        for numero, metadata in ((1, {'needInvoiceXML': 'false'}),
                                 (2, {'invoiceRequired': 'factura'}),
                                 (3, {'invoiceRequired': 'desconocido'})):
            Pedido.objects.create(
                anymarket_id=numero, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                estado='PAID_WAITING_SHIP',
                datos={'marketPlaceNumber': f'OC-{numero}', 'marketPlace': 'MERCADO_LIVRE',
                       'metadata': metadata},
            )
        filas = {fila['numero']: fila for fila in self.client.get(self.url).json()['resultados']}
        self.assertEqual((filas['OC-1']['documento_solicitado'], filas['OC-1']['documento_por_canal']),
                         ('boleta', True))
        self.assertEqual((filas['OC-2']['documento_solicitado'], filas['OC-2']['documento_por_canal']),
                         ('factura', False))
        self.assertIsNone(filas['OC-3']['documento_solicitado'])
        for filtro, esperado in (('boleta', {'OC-1'}), ('factura', {'OC-2'}),
                                 ('por_confirmar', {'OC-3'})):
            self.assertEqual(
                {fila['numero'] for fila in self.client.get(
                    self.url, {'documento_solicitado': filtro}).json()['resultados']},
                esperado,
            )

    @patch('modulo.anymarket.views.pedidos.sincronizar_pedidos.apply_async')
    def test_sincronizacion_manual_requiere_permiso_y_limita_solicitudes(self, encolar: MagicMock) -> None:
        cache.clear()
        url = reverse('anymarket:ejecutar_sincronizacion')
        self.assertEqual(self.client.post(url).status_code, 302)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.usuario.user_permissions.add(Permission.objects.get(codename='change_pedido', content_type__app_label='anymarket'))
        self.client.force_login(get_user_model().objects.get(pk=self.usuario.pk))
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), '/anymarket/pedidos/', fetch_redirect_response=False)
        self.assertRedirects(self.client.post(url), '/anymarket/pedidos/', fetch_redirect_response=False)
        self.assertRedirects(self.client.get('/anymarket/pedidos/'), '/pedidos/', fetch_redirect_response=False)
        encolar.assert_called_once_with(retry=False)
        cache.clear()

    def test_filtros_fecha_chilena_busqueda_canal_y_rango_invalido(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        for identificador, fecha in enumerate((datetime(2026, 10, 27, 2, 59, tzinfo=dt_timezone.utc),
                                              datetime(2026, 10, 27, 3, 0, tzinfo=dt_timezone.utc)), start=1):
            Pedido.objects.create(anymarket_id=identificador, creado_en=fecha, estado='PAID_WAITING_SHIP',
                                  datos={'marketPlaceNumber': 'OC-123', 'marketPlace': 'Tienda',
                                         'buyer': {'name': 'Ana'}, 'items': [{}, {}], 'total': 100,
                                         'marketPlaceStatus': 'paid'})
        respuesta = self.client.get(self.url, {'desde': '2026-10-27', 'hasta': '2026-10-27',
                                              'busqueda': 'ana', 'canal': 'Tienda', 'estado': 'paid'})
        self.assertEqual(respuesta.json()['total'], 1)
        self.assertEqual(respuesta.json()['resultados'][0]['cliente'], 'Ana')
        self.assertEqual(respuesta.json()['resultados'][0]['items'], 2)
        self.assertEqual(self.client.get(self.url, {'desde': '2026-10-28', 'hasta': '2026-10-27'}).status_code, 400)

    def test_filtro_documento_solicitado_coincide_con_listado_y_exportacion(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        casos = [
            (1, {'invoiceRequired': True}, 'factura'),
            (2, {'invoice_required': ' FACTURA '}, 'factura'),
            (3, {'invoiceRequired': False}, 'boleta'),
            (4, {'invoice_required': 'BOLETA'}, 'boleta'),
            (5, {'invoiceRequired': True, 'invoice_required': 'boleta'}, 'por_confirmar'),
            (6, {'invoiceRequired': 'invalido'}, 'por_confirmar'),
            (7, {}, 'por_confirmar'),
            (8, {'invoiceRequired': True, 'invoice_required': 'desconocido'}, 'por_confirmar'),
        ]
        for numero, metadata, _ in casos:
            Pedido.objects.create(
                anymarket_id=numero, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                estado='PAID_WAITING_SHIP',
                datos={'marketPlace': 'SHOPIFY', 'marketPlaceNumber': f'OC-{numero}',
                       'metadata': metadata},
            )
        for solicitado in ('factura', 'boleta', 'por_confirmar'):
            with self.subTest(solicitado=solicitado):
                respuesta = self.client.get(self.url, {'documento_solicitado': solicitado})
                self.assertEqual(respuesta.status_code, 200)
                esperados = {f'OC-{numero}' for numero, _, tipo in casos if tipo == solicitado}
                self.assertEqual({fila['numero'] for fila in respuesta.json()['resultados']}, esperados)
                exportacion = self.client.get(
                    reverse('anymarket:exportar_pedidos'), {'documento_solicitado': solicitado},
                )
                libro = load_workbook(BytesIO(b''.join(exportacion.streaming_content)), read_only=True)
                self.assertEqual({fila[1] for fila in list(libro.active.values)[1:]}, esperados)
        self.assertEqual(self.client.get(self.url, {'documento_solicitado': 'otro'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'documento_solicitado': 'factura',
                                                  'canal': 'OTRO'}).json()['total'], 0)

    def test_orden_total_across_paginas_y_parametros_invalidos(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        for numero in range(26):
            Pedido.objects.create(anymarket_id=numero + 1, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                                  estado='PAID_WAITING_SHIP', datos={'total': numero})
        primera = self.client.get(self.url, {'orden': 'total', 'direccion': 'desc'})
        self.assertEqual(primera.json()['resultados'][0]['total'], 25)
        segunda = self.client.get(self.url, {'orden': 'total', 'direccion': 'desc', 'page': 2})
        self.assertEqual(segunda.json()['resultados'][-1]['total'], 0)
        invalida = self.client.get(self.url, {'orden': 'datos__buyer', 'direccion': 'invalida'})
        self.assertEqual(invalida.status_code, 200)

    def test_busqueda_global_abarca_columnas_y_todas_las_paginas(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        fecha = datetime(2026, 10, 27, 4, 0, tzinfo=dt_timezone.utc)
        Pedido.objects.create(anymarket_id=1, creado_en=fecha, estado='PAID_WAITING_SHIP', datos={
            'marketPlaceNumber': 'OC-ESPECIAL', 'marketPlace': 'CANAL-UNICO',
            'buyer': {'name': 'CLIENTE-UNICO'}, 'items': [{}, {}, {}],
            'total': 98765, 'marketPlaceStatus': 'ESTADO-UNICO',
        })
        for numero in range(2, 15):
            Pedido.objects.create(anymarket_id=numero, creado_en=fecha, estado='PAID_WAITING_SHIP', datos={})
        for termino in ('OC-ESPECIAL', 'CANAL-UNICO', 'CLIENTE-UNICO', 'ESTADO-UNICO', '98765', '3'):
            with self.subTest(termino=termino):
                respuesta = self.client.get(self.url, {'busqueda': termino, 'tamano': '5'})
                self.assertEqual(respuesta.json()['total'], 1)
                self.assertEqual(respuesta.json()['resultados'][0]['numero'], 'OC-ESPECIAL')
        respuesta = self.client.get(self.url, {'busqueda': '27/10/2026'})
        self.assertEqual(respuesta.json()['total'], 14)
        exportacion = self.client.get(reverse('anymarket:exportar_pedidos'), {'busqueda': 'CANAL-UNICO'})
        libro = load_workbook(BytesIO(b''.join(exportacion.streaming_content)), read_only=True)
        self.assertEqual(len(list(libro.active.rows)), 2)

    def test_nombres_de_canal_en_listado_busqueda_y_exportacion(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(self.usuario)
        for numero, (plataforma, cuenta, codigo, nombre) in enumerate((
            ('mercado_livre', None, 'mercado_livre', 'MERCADO LIBRE'),
            ('SHOPIFY', 'portomenaje', 'portomenaje', 'PORTOMENAJE'),
            ('SHOPIFY', 'c52434-09', 'c52434-09', 'YAKU'),
            ('SHOPIFY', 'www-wens-cl', 'www-wens-cl', 'WENS'),
        ), start=1):
            with self.subTest(canal=codigo):
                Pedido.objects.create(anymarket_id=numero, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                                      estado='PAID_WAITING_SHIP',
                                      datos={'marketPlace': plataforma, 'accountName': cuenta})
                respuesta = self.client.get(self.url, {'busqueda': nombre, 'canal': codigo})
                self.assertEqual(respuesta.json()['total'], 1)
                self.assertEqual(respuesta.json()['resultados'][0]['canal'], codigo)
                exportacion = self.client.get(reverse('anymarket:exportar_pedidos'),
                                              {'busqueda': nombre, 'canal': codigo})
                libro = load_workbook(BytesIO(b''.join(exportacion.streaming_content)), read_only=True)
                self.assertEqual(list(libro.active.values)[1][0], nombre)

    def test_exportacion_filtrada_protegida_y_sin_formulas(self) -> None:
        url = reverse('anymarket:exportar_pedidos')
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.usuario.user_permissions.add(Permission.objects.get(codename='view_pedido', content_type__app_label='anymarket'))
        self.client.force_login(get_user_model().objects.get(pk=self.usuario.pk))
        for numero in range(12):
            Pedido.objects.create(anymarket_id=numero + 1, creado_en=datetime(2026, 10, 27, 4, tzinfo=dt_timezone.utc),
                                  estado='PAID_WAITING_SHIP', datos={'marketPlace': 'TIENDA', 'marketPlaceStatus': 'paid',
                                  'marketPlaceNumber': '=1+1', 'buyer': {'name': 'Cliente'}, 'total': numero})
        Pedido.objects.create(anymarket_id=100, creado_en=datetime(2026, 10, 27, tzinfo=dt_timezone.utc),
                              estado='PAID_WAITING_SHIP', datos={'marketPlace': 'OTRA', 'marketPlaceStatus': 'pending'})
        respuesta = self.client.get(url, {'canal': 'TIENDA', 'estado': 'paid', 'tamano': '5'})
        self.assertEqual(respuesta.status_code, 200)
        libro = load_workbook(BytesIO(b''.join(respuesta.streaming_content)), read_only=True)
        filas = list(libro.active.rows)
        self.assertEqual(len(filas), 13)
        self.assertEqual(filas[1][1].value, '=1+1')
        self.assertEqual(filas[1][1].data_type, 's')
        self.assertEqual(filas[1][6].value, 'paid')
        self.assertEqual(self.client.get(url, {'desde': 'invalida'}).status_code, 400)
