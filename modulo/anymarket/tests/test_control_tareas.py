from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from modulo.anymarket.models import ControlTareas


class ControlTareasApiTests(TestCase):
    url = '/api/v1/pedidos/control-tareas/'
    guardar = '/api/v1/pedidos/control-tareas/actualizar/'

    def setUp(self) -> None:
        self.operador = get_user_model().objects.create_user(username='operador')
        self.administrador = get_user_model().objects.create_superuser(
            username='administrador', password='prueba',
        )

    def test_acceso_denegado_sin_superusuario(self) -> None:
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.post(self.guardar).status_code, 401)
        self.client.force_login(self.operador)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.guardar).status_code, 403)

    @override_settings(ANYMARKET_ENABLED=True, ANYMARKET_AUTO_DOCUMENTOS_ENABLED=True)
    def test_guardar_pausas_y_fecha_validada(self) -> None:
        self.client.force_login(self.administrador)
        self.assertEqual(self.client.get(self.url).json()['importar_desde'], '2026-10-27')
        datos = {
            'importacion_pausada': 'on', 'emision_pausada': 'on',
            'importar_desde': '2026-11-01',
        }
        self.assertEqual(self.client.post(self.guardar, datos).status_code, 200)
        control = ControlTareas.objects.get(clave='anymarket')
        self.assertTrue(control.importacion_pausada)
        self.assertTrue(control.emision_pausada)
        self.assertEqual(control.importar_desde, date(2026, 11, 1))
        self.assertEqual(self.client.post(self.guardar, {
            'importacion_pausada': '', 'emision_pausada': '', 'importar_desde': '2026-11-01',
        }).status_code, 200)
        control.refresh_from_db()
        self.assertFalse(control.importacion_pausada)
        self.assertFalse(control.emision_pausada)
        for fecha in ('no-es-fecha', '2026-10-26', '2999-01-01'):
            with self.subTest(fecha=fecha):
                self.assertEqual(
                    self.client.post(self.guardar, {**datos, 'importar_desde': fecha}).status_code, 400,
                )
        self.assertEqual(self.client.post(self.guardar, {'importar_desde': '2026-11-01'}).status_code, 400)
        control.refresh_from_db()
        self.assertEqual(control.importar_desde, date(2026, 11, 1))

    def test_csrf_en_escritura(self) -> None:
        from django.test import Client

        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.administrador)
        self.assertEqual(cliente.post(self.guardar, {
            'importacion_pausada': '', 'emision_pausada': '', 'importar_desde': '2026-11-01',
        }).status_code, 403)

    @patch('modulo.anymarket.forms.control_tareas.timezone.localdate', return_value=date(2026, 12, 29))
    def test_fecha_futura_programada_permite_guardar_pausas(self, _fecha_actual: object) -> None:
        ControlTareas.objects.create(
            importacion_pausada=True, emision_pausada=True, importar_desde=date(2027, 1, 1),
        )
        self.client.force_login(self.administrador)
        datos = {
            'importacion_pausada': 'on', 'emision_pausada': 'on', 'importar_desde': '2027-01-01',
        }
        self.assertEqual(self.client.post(self.guardar, datos).status_code, 200)
        control = ControlTareas.objects.get(clave='anymarket')
        self.assertEqual(control.importar_desde, date(2027, 1, 1))
        self.assertTrue(control.importacion_pausada)
        self.assertTrue(control.emision_pausada)

        respuesta = self.client.post(self.guardar, {**datos, 'importar_desde': '2028-01-01'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('un año', respuesta.json()['error'])
        control.refresh_from_db()
        self.assertEqual(control.importar_desde, date(2027, 1, 1))

    def test_pausa_rechaza_sincronizacion_manual(self) -> None:
        ControlTareas.objects.create(importacion_pausada=True)
        self.client.force_login(self.administrador)
        with patch('modulo.anymarket.views.pedidos.sincronizar_pedidos.apply_async') as encolar:
            respuesta = self.client.post('/api/v1/pedidos/sincronizar/')
        self.assertEqual(respuesta.status_code, 503)
        self.assertIn('pausada', respuesta.json()['error'])
        encolar.assert_not_called()
