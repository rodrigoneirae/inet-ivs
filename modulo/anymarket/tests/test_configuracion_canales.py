from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from ..models import ConfiguracionCanalInet, Pedido, ReglaDocumentoInet
from ..services.auditoria_inet import descifrar_mensaje
from ..services.configuracion_canales import resolver_parametros_canal
from ..services.inet import crear_pedido, preparar_documento, preparar_venta


@override_settings(INET_PEDIDO_LISTA='1', INET_RECAUDACION_FORMA_PAGO='0')
class ConfiguracionCanalesTests(TestCase):
    def setUp(self) -> None:
        self.url = '/api/v1/configuracion/canales-inet/'
        self.usuario = get_user_model().objects.create_user(username='configurador-ficticio')
        self.permiso = Permission.objects.get(content_type__app_label='anymarket', codename='administrar_canales_inet')
        self.usuario.user_permissions.add(self.permiso)
        self.client.force_login(self.usuario)
        self.datos = {'canal': ' SHOPIFY ', 'lista_precio': '1', 'forma_pago': '7', 'activa': 'true'}

    def test_crea_edita_y_lista_con_uuid_sin_ids_internos(self) -> None:
        respuesta = self.client.post(self.url, self.datos)
        self.assertEqual(respuesta.status_code, 201)
        uuid = respuesta.json()['uuid']
        config = ConfiguracionCanalInet.objects.get(uuid=uuid)
        self.assertEqual((config.canal, config.lista_precio, config.forma_pago), ('shopify', 1, 7))
        self.assertEqual(self.client.post(f'{self.url}{uuid}/', {**self.datos, 'lista_precio': '60', 'activa': ''}).status_code, 200)
        config.refresh_from_db()
        self.assertFalse(config.activa)
        listado = self.client.get(self.url)
        self.assertIn('no-store', listado['Cache-Control'])
        self.assertEqual(listado.json()['generales'], {'lista_precio': 1, 'forma_pago': 0})
        self.assertEqual(listado.json()['resultados'][0]['uuid'], uuid)
        self.assertNotIn('id', listado.json()['resultados'][0])
        self.assertEqual(self.client.post(f'{self.url}1/', self.datos).status_code, 404)
        self.assertEqual(self.client.post(f'{self.url}{uuid4()}/', self.datos).status_code, 404)
        self.assertEqual(self.client.get(f'{self.url}{uuid}/').status_code, 405)

    def test_permisos_y_csrf_no_se_confunden_con_enviar_pedidos(self) -> None:
        self.assertEqual(self.client.get('/configuracion/').status_code, 200)
        self.assertTrue(self.client.get('/api/v1/sesion/').json()['puede_configurar_canales_inet'])
        self.usuario.user_permissions.clear()
        self.usuario.user_permissions.add(Permission.objects.get(content_type__app_label='anymarket', codename='change_pedido'))
        self.client.force_login(self.usuario)
        for metodo in (self.client.get, self.client.post):
            self.assertEqual(metodo(self.url).status_code, 403)
        self.assertEqual(self.client.get('/configuracion/').status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        csrf = Client(enforce_csrf_checks=True)
        self.usuario.user_permissions.add(self.permiso)
        csrf.force_login(self.usuario)
        self.assertEqual(csrf.post(self.url, self.datos).status_code, 403)

    def test_no_admite_duplicados_incluso_con_mayusculas_y_espacios(self) -> None:
        self.client.post(self.url, self.datos)
        self.assertEqual(self.client.post(self.url, {**self.datos, 'canal': 'shopify'}).status_code, 400)
        self.assertEqual(ConfiguracionCanalInet.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConfiguracionCanalInet.objects.create(canal='SHOPIFY', lista_precio=1, forma_pago=0)

    def test_valida_codigos_y_canal_en_servidor(self) -> None:
        for campos in ({'lista_precio': '0'}, {'lista_precio': '10000'}, {'lista_precio': '1.5'},
                       {'forma_pago': '-1'}, {'forma_pago': '10000'}, {'forma_pago': 'abc'},
                       {'canal': ' '}, {'canal': 'x' * 101}):
            with self.subTest(campos=campos):
                self.assertEqual(self.client.post(self.url, {**self.datos, **campos}).status_code, 400)
        self.assertEqual(ConfiguracionCanalInet.objects.count(), 0)

    def test_restricciones_de_codigos_en_base_de_datos(self) -> None:
        for datos in ({'lista_precio': 0, 'forma_pago': 0}, {'lista_precio': 1, 'forma_pago': 10000}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                ConfiguracionCanalInet.objects.create(canal='prueba', **datos)

    def test_resolucion_aislada_por_canal_e_inactivas_usan_generales(self) -> None:
        config = ConfiguracionCanalInet.objects.create(canal='shopify', lista_precio=60, forma_pago=7)
        otro = ConfiguracionCanalInet.objects.create(canal='mercado_livre', lista_precio=80, forma_pago=8)
        self.assertEqual(resolver_parametros_canal(' SHOPIFY ').forma_pago, 7)
        self.assertEqual(resolver_parametros_canal('mercado_livre').lista_precio, otro.lista_precio)
        for canal in ('OTRO', '', None, {}):
            self.assertEqual(resolver_parametros_canal(canal).lista_precio, 1)
            self.assertEqual(resolver_parametros_canal(canal).forma_pago, 0)
        config.activa = False
        config.save(update_fields=['activa'])
        self.assertEqual(resolver_parametros_canal('shopify').lista_precio, 1)

    def test_paginacion_y_canales_originales(self) -> None:
        ConfiguracionCanalInet.objects.bulk_create([
            ConfiguracionCanalInet(canal=f'canal-{i:03}', lista_precio=1, forma_pago=0) for i in range(51)
        ])
        Pedido.objects.create(anymarket_id=1, creado_en=timezone.now(), estado='PAID_WAITING_SHIP', datos={'marketPlace': 'SHOPIFY'})
        datos = self.client.get(self.url + '?pagina=2').json()
        self.assertEqual((datos['pagina'], datos['paginas'], len(datos['resultados'])), (2, 2, 1))
        self.assertEqual(datos['canales'], ['SHOPIFY'])


@override_settings(INET_PEDIDO_LISTA='1', INET_RECAUDACION_FORMA_PAGO='0',
                   INET_RECAUDACION_EQUIPO='1', INET_RECAUDACION_CAJERO='0')
class EnviosPorCanalTests(TestCase):
    def setUp(self) -> None:
        self.config = ConfiguracionCanalInet.objects.create(canal='shopify', lista_precio=60, forma_pago=7)
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=758, descripcion='Prueba')
        self.pedido = Pedido.objects.create(anymarket_id=12, creado_en=timezone.now(), estado='PAID_WAITING_SHIP', datos={
            'marketPlace': 'SHOPIFY', 'metadata': {'invoiceRequired': 'boleta'},
            'items': [{'sku': {'partnerId': 'SKU-FICTICIO'}, 'amount': 1, 'total': 1190}],
            'freight': 0, 'total': 1190,
        })

    def test_usa_lista_y_forma_de_pago_del_canal_sin_cambiar_importes(self) -> None:
        documento = preparar_venta(self.pedido)
        self.assertEqual(documento['Encabezado']['Facturacion']['ListaPrecio'], 60)
        self.assertEqual(documento['Recaudacion']['Detalle'][0]['RDCodigo'], 7)
        self.assertEqual(documento['Detalle']['LineasDetalle'][0]['TotalLinea'], 1190)
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Facturacion']['ListaPrecio'], 60)
        self.pedido.datos['marketPlace'] = 'OTRO'
        generales = preparar_venta(self.pedido)
        self.assertEqual(generales['Encabezado']['Facturacion']['ListaPrecio'], 1)
        self.assertEqual(generales['Recaudacion']['Detalle'][0]['RDCodigo'], 0)

    def test_cambiar_configuracion_no_reescribe_solicitud_guardada(self) -> None:
        with patch('modulo.anymarket.services.inet.validar_cliente_documento'), patch(
            'modulo.informat.services.comercial.insertar_documento',
            return_value={'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 3, 'ErrorDescripcion': 'Rechazo ficticio'}]}},
        ):
            crear_pedido(self.pedido.uuid, venta=True)
        intento = self.pedido.intentos_inet.get()
        original = intento.solicitud_cifrada
        self.config.lista_precio, self.config.forma_pago = 80, 8
        self.config.save(update_fields=['lista_precio', 'forma_pago'])
        intento.refresh_from_db()
        self.assertEqual(intento.solicitud_cifrada, original)
        documento = descifrar_mensaje(original)['DocumentoComercial']
        self.assertEqual(documento['Encabezado']['Facturacion']['ListaPrecio'], 60)
        self.assertEqual(documento['Recaudacion']['Detalle'][0]['RDCodigo'], 7)
        self.assertEqual(preparar_venta(self.pedido)['Recaudacion']['Detalle'][0]['RDCodigo'], 8)
