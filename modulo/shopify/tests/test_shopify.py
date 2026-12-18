import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.core import signing
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings

from modulo.shopify.models import Tienda
from modulo.shopify.services.cliente import ShopifyClient, ShopifyError, validar_gid
from modulo.shopify.views import api


@override_settings(SHOPIFY_CREDENTIAL_KEY='AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=')
class ShopifyTests(SimpleTestCase):
    def setUp(self) -> None:
        self.factory = RequestFactory()
        self.tienda = Tienda(uuid=uuid4(), nombre='Yaku', dominio='yaku.myshopify.com',
                             namespace_entrega='shopify_yaku')
        self.tienda.guardar_secreto('token-secreto')

    def test_cifrado_y_validacion_de_dominio(self) -> None:
        self.assertNotIn('token-secreto', self.tienda.secreto_cifrado)
        self.assertEqual(self.tienda.secreto(), 'token-secreto')
        self.tienda.dominio = 'yaku.myshopify.com.ejemplo.com'
        with self.assertRaises(Exception):
            self.tienda.clean()

    def test_identificador_shopify_no_se_admite_como_url_publica(self) -> None:
        self.assertTrue(validar_gid('gid://shopify/Order/123', 'Order'))
        self.assertFalse(validar_gid('gid://shopify/Order/123/otra', 'Order'))
        self.assertFalse(validar_gid('gid://shopify/Fulfillment/123', 'Order'))

    def test_cliente_no_sigue_redirecciones_y_no_revela_token(self) -> None:
        sesion = Mock()
        sesion.post.return_value.status_code = 302
        with self.assertRaisesMessage(ShopifyError, 'HTTP 302'):
            ShopifyClient(self.tienda, sesion).graphql('query { shop { name } }')
        self.assertFalse(sesion.post.call_args.kwargs['allow_redirects'])
        self.assertNotIn('token-secreto', str(sesion.post.call_args.args[0]))

    def test_listado_usa_query_como_variable_graphql_sin_colisionar_con_documento(self) -> None:
        sesion = Mock()
        sesion.post.return_value = Mock(
            status_code=200,
            json=Mock(return_value={'data': {'orders': {
                'nodes': [], 'pageInfo': {'hasNextPage': False},
            }}}),
        )
        pagina = ShopifyClient(self.tienda, sesion).listado(
            after=None, before=None, busqueda='name:"#1024"',
        )
        self.assertEqual(pagina['nodes'], [])
        peticion = sesion.post.call_args.kwargs['json']
        self.assertIn('orders(', peticion['query'])
        self.assertEqual(peticion['variables']['query'], 'name:"#1024"')

    def test_mensaje_de_autenticacion_distingue_client_secret_y_token(self) -> None:
        sesion = Mock()
        sesion.post.return_value = Mock(status_code=400)
        self.tienda.client_id = 'a' * 32
        with self.assertRaisesMessage(ShopifyError, 'deja Client ID vacío'):
            ShopifyClient(self.tienda, sesion).listado(after=None, before=None, busqueda='')
        sesion.post.return_value = Mock(status_code=401)
        self.tienda.client_id = ''
        with self.assertRaisesMessage(ShopifyError, 'rechazó el token de Admin API'):
            ShopifyClient(self.tienda, sesion).listado(after=None, before=None, busqueda='')

    def test_anonimo_y_permiso_denegado_antes_de_consultar_tienda(self) -> None:
        request = self.factory.get('/api/v1/shopify/tiendas/')
        request.user = AnonymousUser()
        self.assertEqual(api.tiendas(request).status_code, 401)
        request.user = Mock(is_authenticated=True, has_perm=Mock(return_value=False))
        self.assertEqual(api.tiendas(request).status_code, 403)

    def test_accion_exige_confirmacion_y_tienda_autorizada(self) -> None:
        url = f'/api/v1/shopify/tiendas/{self.tienda.uuid}/pedidos/{uuid4()}/entrega/'
        request = self.factory.post(url, {'accion': 'entregado'})
        request.user = Mock(is_authenticated=True, has_perm=Mock(return_value=True))
        with patch.object(api, '_pedido_autorizado', return_value=(self.tienda, SimpleNamespace(gid='gid://shopify/Order/1'))):
            self.assertEqual(api.entrega(request, self.tienda.uuid, uuid4()).status_code, 400)
        with patch.object(api, '_pedido_autorizado', return_value=(None, None)):
            self.assertEqual(api.entrega(request, self.tienda.uuid, uuid4()).status_code, 404)

    def test_listado_expone_uuid_y_no_id_shopify(self) -> None:
        request = self.factory.get(f'/api/v1/shopify/tiendas/{self.tienda.uuid}/pedidos/')
        request.user = Mock(is_authenticated=True, has_perm=Mock(return_value=True))
        referencia = SimpleNamespace(uuid=uuid4())
        pagina = {'nodes': [{'id': 'gid://shopify/Order/123', 'name': '#123'}],
                  'pageInfo': {'hasNextPage': False}}
        with patch.object(api, '_tienda', return_value=self.tienda), \
             patch.object(api, '_cliente') as cliente, \
             patch.object(api, '_referencia', return_value=referencia):
            cliente.return_value.__enter__.return_value.listado.return_value = pagina
            response = api.pedidos(request, self.tienda.uuid)
        fila = json.loads(response.content)['pedidos'][0]
        self.assertEqual(fila, {'uuid': str(referencia.uuid), 'name': '#123'})

    @patch('modulo.shopify.views.api.timezone.localdate', return_value=date(2026, 12, 18))
    def test_listado_por_defecto_filtra_ultimos_siete_dias(self, localdate: Mock) -> None:
        request = self.factory.get(f'/api/v1/shopify/tiendas/{self.tienda.uuid}/pedidos/')
        request.user = Mock(is_authenticated=True, has_perm=Mock(return_value=True))
        with patch.object(api, '_tienda', return_value=self.tienda), \
             patch.object(api, '_cliente') as cliente:
            cliente.return_value.__enter__.return_value.listado.return_value = {
                'nodes': [], 'pageInfo': {'hasNextPage': False},
            }
            response = api.pedidos(request, self.tienda.uuid)
            busqueda = cliente.return_value.__enter__.return_value.listado.call_args.kwargs['busqueda']
        self.assertEqual(response.status_code, 200)
        self.assertEqual(busqueda, 'created_at:>=2026-12-12 AND created_at:<2026-12-19')

    def test_rango_se_combina_con_otros_filtros_y_rechaza_fechas_invalidas(self) -> None:
        form = api.FiltrosForm({
            'desde': '2026-11-01', 'hasta': '2026-11-30', 'pago': 'paid',
            'after': 'cursor',
        })
        self.assertTrue(form.is_valid(), form.errors)
        request = self.factory.get(f'/api/v1/shopify/tiendas/{self.tienda.uuid}/pedidos/', {
            'desde': '2026-11-01', 'hasta': '2026-11-30', 'pago': 'paid', 'after': 'cursor',
        })
        request.user = Mock(is_authenticated=True, has_perm=Mock(return_value=True))
        with patch.object(api, '_tienda', return_value=self.tienda), \
             patch.object(api, '_cliente') as cliente:
            cliente.return_value.__enter__.return_value.listado.return_value = {
                'nodes': [], 'pageInfo': {'hasNextPage': False},
            }
            self.assertEqual(api.pedidos(request, self.tienda.uuid).status_code, 200)
            cliente.return_value.__enter__.return_value.listado.assert_called_once_with(
                after='cursor', before=None,
                busqueda='created_at:>=2026-11-01 AND created_at:<2026-12-01 AND financial_status:paid',
            )
        for valores in (
            {'desde': '2026-11-20'},
            {'desde': '2026-12-01', 'hasta': '2026-11-01'},
            {'desde': 'fecha', 'hasta': '2026-11-30'},
            {'desde': '2026-11-01', 'hasta': '2026-02-30'},
            {'desde': '2026-11-01', 'hasta': '9999-12-31'},
            {'desde': '2026-11-01', 'hasta': '2026-11-30', 'before': 'prev', 'after': 'next'},
        ):
            with self.subTest(valores=valores):
                request = self.factory.get('/api/v1/shopify/tiendas/', valores)
                request.user = Mock(is_authenticated=True, has_perm=Mock(return_value=True))
                with patch.object(api, '_tienda', return_value=self.tienda), \
                     patch.object(api, '_cliente') as cliente:
                    self.assertEqual(api.pedidos(request, self.tienda.uuid).status_code, 400)
                    cliente.assert_not_called()

    def test_token_de_entrega_vinculado_a_tienda_y_pedido(self) -> None:
        destino = 'gid://shopify/Fulfillment/123'
        token = signing.dumps(destino, salt=f'shopify:{self.tienda.uuid}:{uuid4()}')
        with self.assertRaises(signing.BadSignature):
            signing.loads(token, salt=f'shopify:{self.tienda.uuid}:{uuid4()}', max_age=3600)

    def test_registro_de_entrega_conserva_namespace_y_version(self) -> None:
        sesion = Mock()
        sesion.post.side_effect = [
            Mock(status_code=200, json=Mock(return_value={'data': {'order': {
                'metafield': {'value': json.dumps({'previo': {'recibido_por': 'A'}}),
                              'compareDigest': 'digest'}
            }}})),
            Mock(status_code=200, json=Mock(return_value={'data': {'metafieldsSet': {
                'metafields': [{'id': 'ok'}], 'userErrors': []
            }}})),
        ]
        ShopifyClient(self.tienda, sesion).guardar_registro('gid://shopify/Order/1',
                                                              'gid://shopify/Fulfillment/2',
                                                              {'recibido_por': 'B'})
        campo = sesion.post.call_args.kwargs['json']['variables']['metafields'][0]
        self.assertEqual(campo['namespace'], 'shopify_yaku')
        self.assertEqual(campo['compareDigest'], 'digest')
        self.assertIn('previo', json.loads(campo['value']))


@override_settings(SHOPIFY_CREDENTIAL_KEY='AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=')
class AccesoTiendasTests(TestCase):
    def setUp(self) -> None:
        self.usuario = get_user_model().objects.create_user(username='shopify_operador', password='prueba-segura')
        self.grupo = Group.objects.create(name='Tienda Yaku')
        self.usuario.groups.add(self.grupo)
        self.grupo.permissions.add(
            Permission.objects.get(content_type__app_label='shopify', codename='consultar_shopify'),
        )
        self.tiendas = []
        for nombre in ('yaku', 'wens'):
            tienda = Tienda(nombre=nombre, dominio=f'{nombre}.myshopify.com',
                            namespace_entrega=f'shopify_{nombre}')
            tienda.guardar_secreto('token')
            tienda.save()
            self.tiendas.append(tienda)
        self.tiendas[0].grupos_consulta.add(self.grupo)
        self.client.force_login(self.usuario)

    def test_tienda_ajena_no_aparece_ni_puede_consultarse(self) -> None:
        disponibles = self.client.get('/api/v1/shopify/tiendas/').json()['tiendas']
        self.assertEqual([item['uuid'] for item in disponibles], [str(self.tiendas[0].uuid)])
        ruta = f'/api/v1/shopify/tiendas/{self.tiendas[1].uuid}/pedidos/'
        self.assertEqual(self.client.get(ruta).status_code, 404)
        self.assertEqual(self.client.post(ruta + f'{uuid4()}/direccion/').status_code, 403)

    def test_publicacion_de_detalle_exige_referencia_de_la_tienda(self) -> None:
        from modulo.shopify.models import ReferenciaPedido

        referencia = ReferenciaPedido.objects.create(tienda=self.tiendas[1], gid='gid://shopify/Order/7')
        ruta = f'/api/v1/shopify/tiendas/{self.tiendas[0].uuid}/pedidos/{referencia.uuid}/'
        self.assertEqual(self.client.get(ruta).status_code, 404)

    def test_cambio_sin_csrf_no_se_procesa(self) -> None:
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        ruta = f'/api/v1/shopify/tiendas/{self.tiendas[0].uuid}/pedidos/{uuid4()}/direccion/'
        self.assertEqual(cliente.post(ruta).status_code, 403)


class AdminTiendaTests(TestCase):
    def setUp(self) -> None:
        self.usuario = get_user_model().objects.create_superuser(
            username='admin_shopify', password='prueba-segura',
        )
        self.client.force_login(self.usuario)
        self.ruta = '/admin/shopify/tienda/add/'
        self.datos = {
            'nombre': 'Nueva tienda', 'dominio': 'nueva.myshopify.com',
            'namespace_entrega': 'shopify_nueva', 'client_id': '',
            'credencial': 'token-prueba', 'activa': 'on',
        }

    @override_settings(SHOPIFY_CREDENTIAL_KEY='')
    def test_falta_clave_muestra_error_y_no_persiste_token(self) -> None:
        response = self.client.post(self.ruta, self.datos)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Configura SHOPIFY_CREDENTIAL_KEY')
        self.assertFalse(Tienda.objects.filter(dominio='nueva.myshopify.com').exists())

    @override_settings(SHOPIFY_CREDENTIAL_KEY='AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=')
    def test_guarda_tienda_y_abre_edicion_con_uuid(self) -> None:
        response = self.client.post(self.ruta, self.datos)
        self.assertEqual(response.status_code, 302)
        tienda = Tienda.objects.get(dominio='nueva.myshopify.com')
        self.assertEqual(tienda.secreto(), 'token-prueba')
        self.assertEqual(self.client.get(f'/admin/shopify/tienda/{tienda.uuid}/change/').status_code, 200)
        self.assertNotContains(self.client.get(f'/admin/shopify/tienda/{tienda.uuid}/change/'), 'token-prueba')
