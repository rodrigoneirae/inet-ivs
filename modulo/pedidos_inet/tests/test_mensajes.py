from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from modulo.informat.services.comercial import ResultadoComercial

from ..models import DetPedidoApi, EncPedidoApi, IntentoEnvioInet
from ..services.auditoria import cifrar, descifrar
from ..services.cola import procesar_pedido


class MensajesJsonTests(TestCase):
    def setUp(self) -> None:
        self.usuario = get_user_model().objects.create_user(username='auditor-ficticio')
        self.usuario.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='pedidos_inet',
            codename__in=('view_encpedidoapi', 'view_detpedidoapi', 'change_encpedidoapi'),
        ))
        self.client.force_login(self.usuario)
        self.solicitud = {'DocumentoComercial': {
            'Encabezado': {'Cliente': {'ClienteCodigo': 'CLIENTE-FICTICIO'}},
            'Detalle': {'LineasDetalle': [{'NroLinea': 1, 'ProductoVentas': 'SKU-FICTICIO'}]},
            'Seguridad': {'Token': 'token-ficticio'},
        }}
        self.respuesta = {'RespuestaProceso': {'Tipo': 1, 'Errores': [
            {'ErrorCodigo': 1, 'ErrorDescripcion': '<script>rechazo ficticio</script>'},
        ], 'Datos': [{'NOMBRE': 'Token', 'DATO': 'token-ficticio'}]},
            'Access_Token': 'access-ficticio', 'anidado': {'Password': 'password-ficticio'}}
        self.pedido = EncPedidoApi.objects.create(
            estado_envio='ER', documento_a_generar=771,
            solicitud_cifrada=cifrar(self.solicitud), respuesta_cifrada=cifrar(self.respuesta),
        )
        self.intento = IntentoEnvioInet.objects.create(
            pedido=self.pedido, numero=1, estado='ER',
            solicitud_cifrada=self.pedido.solicitud_cifrada,
            respuesta_cifrada=self.pedido.respuesta_cifrada,
        )
        self.ultimo = reverse('pedidos_inet:mensajes_documento', args=[self.pedido.uuid])
        self.historico = reverse('pedidos_inet:mensajes_intento', args=[self.pedido.uuid, self.intento.uuid])

    def test_mensajes_guardados_sin_tokens_y_sin_cache(self) -> None:
        for url in (self.ultimo, self.historico):
            respuesta = self.client.get(url)
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('no-store', respuesta['Cache-Control'])
            self.assertIn('private', respuesta['Cache-Control'])
            datos = respuesta.json()
            self.assertEqual(datos['solicitud']['DocumentoComercial']['Encabezado']['Cliente']['ClienteCodigo'], 'CLIENTE-FICTICIO')
            self.assertEqual(datos['respuesta']['RespuestaProceso']['Errores'][0]['ErrorCodigo'], 1)
            self.assertFalse(datos['envoltura_reconstruida'])
            for secreto in ('token-ficticio', 'access-ficticio', 'password-ficticio'):
                self.assertNotIn(secreto, respuesta.content.decode())
            self.assertNotIn('Seguridad', datos['solicitud']['DocumentoComercial'])
            self.assertNotIn('Access_Token', datos['respuesta'])
            self.assertEqual(datos['respuesta']['anidado'], {})
            for campo in ('id', 'pedido_id', 'solicitud_cifrada', 'respuesta_cifrada'):
                self.assertNotIn(campo, datos)

    def test_lectura_no_reconstruye_datos_actuales_ni_modifica_instantaneas(self) -> None:
        anterior = self.intento.solicitud_cifrada
        self.pedido.cliente_codigo = 'CLIENTE-NUEVO-FICTICIO'
        self.pedido.solicitud_cifrada = cifrar({'DocumentoComercial': {'nuevo': True}})
        self.pedido.save(update_fields=['cliente_codigo', 'solicitud_cifrada'])
        self.assertEqual(self.client.get(self.ultimo).json()['solicitud'], {'DocumentoComercial': {'nuevo': True}})
        guardado = self.client.get(self.historico).json()['solicitud']
        self.assertEqual(guardado['DocumentoComercial']['Encabezado']['Cliente']['ClienteCodigo'], 'CLIENTE-FICTICIO')
        self.intento.refresh_from_db()
        self.assertEqual(self.intento.solicitud_cifrada, anterior)

    def test_solicitud_legacy_muestra_envoltura_sin_reescribir_cifrado(self) -> None:
        original = {'Encabezado': {'Referencia': 'PRUEBA-FICTICIA'}, 'Detalle': {'LineasDetalle': []}}
        self.pedido.solicitud_cifrada = cifrar(original)
        self.pedido.save(update_fields=['solicitud_cifrada'])
        anterior = self.pedido.solicitud_cifrada
        datos = self.client.get(self.ultimo).json()
        self.assertTrue(datos['envoltura_reconstruida'])
        self.assertEqual(datos['solicitud'], {'DocumentoComercial': original})
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.solicitud_cifrada, anterior)

    def test_no_hay_mensajes_o_respuesta_aun_no_disponible(self) -> None:
        self.pedido.solicitud_cifrada = ''
        self.pedido.respuesta_cifrada = ''
        self.pedido.save(update_fields=['solicitud_cifrada', 'respuesta_cifrada'])
        datos = self.client.get(self.ultimo).json()
        self.assertIsNone(datos['solicitud'])
        self.assertIsNone(datos['respuesta'])
        self.pedido.solicitud_cifrada = self.intento.solicitud_cifrada
        self.pedido.save(update_fields=['solicitud_cifrada'])
        datos = self.client.get(self.ultimo).json()
        self.assertIsNotNone(datos['solicitud'])
        self.assertIsNone(datos['respuesta'])

    def test_anonimo_y_solo_lectura_no_ven_json_completo(self) -> None:
        self.usuario.user_permissions.remove(Permission.objects.get(
            content_type__app_label='pedidos_inet', codename='change_encpedidoapi'))
        for url in (self.ultimo, self.historico):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertFalse(self.client.get(reverse('pedidos_inet:detalle', args=[self.pedido.uuid])).json()['puede_ver_mensajes'])
        self.client.logout()
        for url in (self.ultimo, self.historico):
            self.assertEqual(self.client.get(url).status_code, 401)

    def test_no_se_puede_consultar_un_intento_de_otro_documento(self) -> None:
        otro = EncPedidoApi.objects.create(documento_a_generar=771)
        url = reverse('pedidos_inet:mensajes_intento', args=[otro.uuid, self.intento.uuid])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(reverse('pedidos_inet:mensajes_documento', args=[uuid4()])).status_code, 404)
        self.assertEqual(self.client.get('/api/v1/documentos-inet/1/mensajes/').status_code, 404)

    def test_corrupcion_y_clave_incorrecta_no_exponen_contenido(self) -> None:
        with override_settings(SECRET_KEY='otra-clave-ficticia'):
            self.client.force_login(self.usuario)
            self.assertEqual(self.client.get(self.historico).status_code, 503)
        self.client.force_login(self.usuario)
        self.intento.respuesta_cifrada = 'corrupta'
        self.intento.save(update_fields=['respuesta_cifrada'])
        respuesta = self.client.get(self.historico)
        self.assertEqual(respuesta.status_code, 503)
        self.assertNotIn('Traceback', respuesta.content.decode())
        self.assertNotIn('token-ficticio', respuesta.content.decode())

    def test_endpoint_es_solo_lectura(self) -> None:
        for url in (self.ultimo, self.historico):
            self.assertEqual(self.client.post(url).status_code, 405)

    @override_settings(PEDIDOS_INET_ENABLED=True, PEDIDOS_INET_DOCUMENTOS_PERMITIDOS={'771'})
    def test_guarda_json_con_envoltura_antes_del_http_y_respuesta_por_intento(self) -> None:
        pedido = EncPedidoApi.objects.create(
            documento_a_generar=771, cliente_codigo='12345678',
            concepto_codigo_100=100, concepto_codigo_160=100, concepto_codigo_170=19, concepto_codigo_200=119,
        )
        DetPedidoApi.objects.create(enc_pedido=pedido, nro_linea=1, producto_ventas='SKU-FICTICIO',
                                    cantidad=1, precio_neto=100, total_linea=100)

        def enviar(documento: dict) -> ResultadoComercial:
            intento = pedido.intentos_envio.get()
            self.assertEqual(descifrar(intento.solicitud_cifrada), {'DocumentoComercial': documento})
            self.assertEqual(intento.respuesta_cifrada, '')
            self.assertEqual(intento.estado, 'PR')
            return ResultadoComercial('creado', numero='42', tipo_documento='771', respuesta={'RespuestaProceso': {
                'Tipo': 0, 'Datos': [{'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '42'}],
            }})

        with patch('modulo.pedidos_inet.services.cola.validar_cliente_documento'), patch(
            'modulo.pedidos_inet.services.cola.crear_documento', side_effect=enviar,
        ):
            self.assertTrue(procesar_pedido(pedido.uuid))
        intento = pedido.intentos_envio.get()
        self.assertEqual(descifrar(intento.respuesta_cifrada)['RespuestaProceso']['Tipo'], 0)
        self.assertEqual(intento.estado, 'E')
