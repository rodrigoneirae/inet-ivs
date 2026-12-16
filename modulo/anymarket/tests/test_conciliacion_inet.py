from datetime import datetime, timezone
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import Client, TestCase

from ..models import IntentoInet, Pedido


class ConciliacionInetTests(TestCase):
    def setUp(self) -> None:
        self.pedido = Pedido.objects.create(
            anymarket_id=450401773,
            creado_en=datetime(2026, 12, 16, tzinfo=timezone.utc),
            estado='PAID_WAITING_SHIP',
            datos={'marketPlace': 'SHOPIFY', 'accountName': 'portomenaje',
                   'marketPlaceNumber': '32027'},
            inet_estado='revision',
            inet_error='No se recibió una respuesta confirmada.',
        )
        IntentoInet.objects.create(
            pedido=self.pedido, resultado='revision', solicitud_cifrada='solicitud-cifrada',
        )
        parche = patch(
            'modulo.anymarket.services.conciliacion_inet.buscar_atenciones',
            return_value=[(272, 722, 0, 'P_32027', 0)],
        )
        self.buscar = parche.start()
        self.addCleanup(parche.stop)

    def test_previsualiza_sin_modificar_y_luego_concilia(self) -> None:
        call_command('conciliar_documentos_inet', stdout=StringIO())
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'revision')
        self.assertEqual(self.pedido.intentos_inet.count(), 1)
        salida = StringIO()
        call_command('conciliar_documentos_inet', '--aplicar', stdout=salida)
        self.pedido.refresh_from_db()
        self.assertEqual(
            (self.pedido.inet_estado, self.pedido.inet_numero, self.pedido.inet_tipo_documento,
             self.pedido.inet_error), ('creado', '272', '722', ''),
        )
        self.assertEqual(self.pedido.intentos_inet.count(), 2)
        self.assertIn('sin reenvío', self.pedido.intentos_inet.latest('fecha').detalle)
        self.assertIn('conciliados: 1', salida.getvalue())
        call_command('conciliar_documentos_inet', '--aplicar', stdout=StringIO())
        self.assertEqual(self.pedido.intentos_inet.count(), 2)

    def test_no_concilia_si_es_ambiguo_o_no_coincide_la_oc(self) -> None:
        for filas in (
            [], [(272, 722, 0, 'P_32027', 0), (273, 722, 0, 'P_32027', 0)],
            [(272, 722, 0, 'P_32026', 0)], [(272, 722, 0, 'P_32027', 9)],
            [(0, 722, 0, 'P_32027', 0)],
        ):
            with self.subTest(filas=filas):
                self.buscar.return_value = filas
                call_command('conciliar_documentos_inet', '--aplicar', stdout=StringIO())
                self.pedido.refresh_from_db()
                self.assertEqual(self.pedido.inet_estado, 'revision')
                self.assertEqual(self.pedido.intentos_inet.count(), 1)

    def test_exige_intento_con_solicitud_en_revision(self) -> None:
        self.pedido.intentos_inet.update(solicitud_cifrada='')
        call_command('conciliar_documentos_inet', '--aplicar', stdout=StringIO())
        self.buscar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'revision')

    def test_boton_api_requiere_permiso_y_no_reenvia(self) -> None:
        url = f'/api/v1/pedidos/{self.pedido.uuid}/inet/conciliar/'
        self.assertEqual(self.client.post(url).status_code, 401)
        usuario = get_user_model().objects.create_user(username='operador_conciliacion')
        self.client.force_login(usuario)
        self.assertEqual(self.client.post(url).status_code, 403)
        usuario.user_permissions.add(Permission.objects.get(
            codename='change_pedido', content_type__app_label='anymarket',
        ))
        self.client.force_login(get_user_model().objects.get(pk=usuario.pk))
        with patch('modulo.informat.services.comercial.insertar_documento') as enviar:
            respuesta = self.client.post(url)
            enviar.assert_not_called()
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['numero'], '272')
        self.assertEqual(self.client.post(url).status_code, 409)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'creado')

    def test_api_requiere_csrf_y_conserva_revision_ambigua(self) -> None:
        usuario = get_user_model().objects.create_user(username='csrf_conciliacion')
        usuario.user_permissions.add(Permission.objects.get(
            codename='change_pedido', content_type__app_label='anymarket',
        ))
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(usuario)
        url = f'/api/v1/pedidos/{self.pedido.uuid}/inet/conciliar/'
        self.assertEqual(cliente.post(url).status_code, 403)
        self.buscar.return_value = [(272, 722, 0, 'P_32027', 0), (273, 722, 0, 'P_32027', 0)]
        self.client.force_login(usuario)
        self.assertEqual(self.client.post(url).status_code, 409)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'revision')
