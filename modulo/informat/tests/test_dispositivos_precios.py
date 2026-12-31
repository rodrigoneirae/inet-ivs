import json
from unittest.mock import Mock, patch

from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse

from modulo.informat.views.dispositivos_precios import crear_dispositivo


@override_settings(DATABASES={
    'default': {'ENGINE': 'django.db.backends.sqlite3'},
    'sqlserver': {'ENGINE': 'django.db.backends.sqlite3'},
})
class DispositivosPreciosTests(SimpleTestCase):
    def setUp(self) -> None:
        self.factory = RequestFactory()
        self.ruta = reverse('informat_crear_dispositivo_precios')

    def solicitud(self, *, superuser: bool = True, datos: dict[str, str] | None = None) -> object:
        request = self.factory.post(self.ruta, datos or {'nombre': 'Lector 1', 'lista': '1'})
        request.user = Mock(is_authenticated=True, is_superuser=superuser)
        return request

    @patch('modulo.informat.views.dispositivos_precios.lista_existe')
    def test_solo_superusuario_puede_crear(self, lista_existe: Mock) -> None:
        self.assertEqual(crear_dispositivo(self.solicitud(superuser=False)).status_code, 403)
        request = self.solicitud()
        request.user = Mock(is_authenticated=False, is_superuser=False)
        self.assertEqual(crear_dispositivo(request).status_code, 401)
        lista_existe.assert_not_called()

    @patch('modulo.informat.views.dispositivos_precios.lista_existe')
    def test_valida_entrada_y_lista_existente(self, lista_existe: Mock) -> None:
        self.assertEqual(crear_dispositivo(self.solicitud(datos={'nombre': '', 'lista': '1'})).status_code, 400)
        self.assertEqual(crear_dispositivo(self.solicitud(datos={'nombre': 'Lector', 'lista': '32768'})).status_code, 400)
        lista_existe.assert_not_called()
        lista_existe.return_value = False
        self.assertEqual(crear_dispositivo(self.solicitud()).status_code, 400)

    @patch('modulo.informat.views.dispositivos_precios.DispositivoPrecios.crear_con_token')
    @patch('modulo.informat.views.dispositivos_precios.lista_existe', return_value=True)
    def test_entrega_token_solo_al_crear(self, lista_existe: Mock, crear: Mock) -> None:
        crear.return_value = (Mock(public_id='00000000-0000-4000-8000-000000000001'), 'A' * 43)
        respuesta = crear_dispositivo(self.solicitud())
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta['Cache-Control'], 'max-age=0, no-cache, no-store, must-revalidate, private')
        self.assertEqual(json.loads(respuesta.content)['token'], 'A' * 43)
        self.assertEqual(json.loads(respuesta.content)['lista'], 1)
        crear.assert_called_once_with('Lector 1', 1)

    @patch('modulo.informat.views.dispositivos_precios.lista_existe', side_effect=DatabaseError())
    def test_error_externo_no_expone_detalles(self, lista_existe: Mock) -> None:
        self.assertEqual(crear_dispositivo(self.solicitud()).status_code, 503)
