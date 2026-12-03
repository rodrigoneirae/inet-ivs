from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, connections
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from modulo.informat.services.comercial import ResultadoComercial

from ..models import DetPedidoApi, EncPedidoApi, IntentoEnvioInet
from ..services.auditoria import AuditoriaNoDisponible, cifrar, descifrar
from ..services.cola import procesar_pedido, procesar_pendientes
from ..services.documento import preparar_documento
from ..services.reintentos import error_seguro, rechazo_confirmado, revision_reintento


def crear_rechazado() -> EncPedidoApi:
    pedido = EncPedidoApi.objects.create(
        documento_a_generar=771, documento_origen=2, estado=0, estado_envio='ER',
        cliente_codigo='12345678', cliente_referencia='PRUEBA-FICTICIA',
        concepto_codigo_100=600, concepto_codigo_160=600, concepto_codigo_170=114, concepto_codigo_200=714,
        solicitud_cifrada=cifrar({'documento_anterior': 'ficticio'}),
        respuesta_cifrada=cifrar({'RespuestaProceso': {'Tipo': 1, 'Errores': [
            {'ErrorCodigo': 1, 'ErrorDescripcion': 'Linea Nro.(4). Nro Item no es Correlativo.'},
        ]}}),
        api_documento_error='I-NET rechazó el documento.',
    )
    DetPedidoApi.objects.bulk_create([DetPedidoApi(
        enc_pedido=pedido, nro_linea=numero, producto_ventas=f'SKU-FICTICIO-{numero}',
        cantidad=1, precio_lista=100, precio_neto=100, total_linea=100,
    ) for numero in (1, 2, 3, 5, 6, 7)])
    return pedido


class ClasificarRechazoTests(SimpleTestCase):
    def pedido(self, respuesta: dict) -> EncPedidoApi:
        return EncPedidoApi(estado_envio='ER', solicitud_cifrada=cifrar({'prueba': True}),
                            respuesta_cifrada=cifrar(respuesta))

    def test_rechazos_conocidos_son_reintentables(self) -> None:
        for codigo in (1, 2, 3):
            self.assertTrue(rechazo_confirmado(self.pedido({'RespuestaProceso': {
                'Tipo': 1, 'Errores': [{'ErrorCodigo': codigo, 'ErrorDescripcion': 'Dato rechazado.'}],
            }})))

    def test_respuestas_ambiguas_y_excepciones_no_son_reintentables(self) -> None:
        for respuesta in (
            {}, {'RespuestaProceso': None},
            {'RespuestaProceso': {'Tipo': 0, 'Datos': []}},
            {'RespuestaProceso': {'Tipo': True, 'Errores': []}},
            {'RespuestaProceso': {'Tipo': 1, 'Errores': []}},
            {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 999, 'ErrorDescripcion': 'Excepción'}]}},
            {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 4, 'ErrorDescripcion': 'Desconocido'}]}},
            {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 1}]}},
            {'RespuestaProceso': {'Tipo': 1, 'Datos': [{'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '0'}],
                                 'Errores': [{'ErrorCodigo': 1, 'ErrorDescripcion': 'Error'}]}},
            {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 3, 'ErrorDescripcion': 'La referencia ya existe.'}]}},
            {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 3, 'ErrorDescripcion': 'El documento ya fue creado.'}]}},
            {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 3, 'ErrorDescripcion': 'Tiempo de espera agotado.'}]}},
        ):
            with self.subTest(respuesta=respuesta):
                self.assertFalse(rechazo_confirmado(self.pedido(respuesta)))

    def test_auditoria_corrupta_o_clave_distinta_bloquea(self) -> None:
        pedido = self.pedido({'RespuestaProceso': {'Tipo': 1, 'Errores': [
            {'ErrorCodigo': 1, 'ErrorDescripcion': 'Error de datos'},
        ]}})
        with override_settings(SECRET_KEY='clave-distinta-de-prueba'):
            self.assertFalse(rechazo_confirmado(pedido))
        pedido.respuesta_cifrada = 'corrupto'
        self.assertFalse(rechazo_confirmado(pedido))
        with self.assertRaises(AuditoriaNoDisponible):
            descifrar(pedido.respuesta_cifrada)

    def test_errores_no_revelan_identidad_ni_secreto(self) -> None:
        pedido = EncPedidoApi(cliente_nombre='Cliente ficticio', cliente_codigo='12345678')
        mensaje = error_seguro(pedido, 'Cliente ficticio 12345678 prueba@example.invalid ' + 'a' * 64)
        self.assertNotIn('Cliente ficticio', mensaje)
        self.assertNotIn('12345678', mensaje)
        self.assertNotIn('prueba@example.invalid', mensaje)
        self.assertNotIn('a' * 64, mensaje)


@override_settings(PEDIDOS_INET_ENABLED=True, PEDIDOS_INET_DOCUMENTOS_PERMITIDOS={'771'})
class ReintentosApiTests(TestCase):
    def setUp(self) -> None:
        self.pedido = crear_rechazado()
        self.usuario = get_user_model().objects.create_user(username='reintentador-ficticio')
        self.usuario.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='pedidos_inet',
            codename__in=('view_encpedidoapi', 'view_detpedidoapi', 'change_encpedidoapi'),
        ))
        self.client.force_login(self.usuario)
        self.url = reverse('pedidos_inet:reintentar', args=[self.pedido.uuid])
        self.detalle = reverse('pedidos_inet:detalle', args=[self.pedido.uuid])
        self.datos = {'confirmar': 'true', 'verificado_en_inet': 'true', 'revision': revision_reintento(self.pedido)}
        cliente = patch('modulo.pedidos_inet.services.cola.validar_cliente_documento')
        self.validar = cliente.start()
        self.addCleanup(cliente.stop)
        envio = patch('modulo.pedidos_inet.services.cola.crear_documento', return_value=ResultadoComercial(
            'creado', numero='42', tipo_documento='771', respuesta={'RespuestaProceso': {'Tipo': 0, 'Datos': [
                {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '42'}, {'NOMBRE': 'DOCUMENTO_ATENCION', 'DATO': '100'},
            ]}},
        ))
        self.enviar = envio.start()
        self.addCleanup(envio.stop)

    def test_preserva_intento_legacy_y_crea_nuevo_sin_cambiar_lineas_origen(self) -> None:
        solicitud_anterior = self.pedido.solicitud_cifrada
        respuesta_anterior = self.pedido.respuesta_cifrada
        self.assertTrue(self.client.get(self.detalle).json()['documento']['puede_reintentar'])
        respuesta = self.client.post(self.url, self.datos)
        self.assertEqual(respuesta.status_code, 200)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado_envio, 'E')
        self.assertEqual(self.pedido.cliente_referencia, 'PRUEBA-FICTICIA')
        intentos = list(self.pedido.intentos_envio.all())
        self.assertEqual(len(intentos), 2)
        self.assertTrue(intentos[0].historico)
        self.assertEqual(intentos[0].estado, 'ER')
        self.assertEqual(intentos[0].solicitud_cifrada, solicitud_anterior)
        self.assertEqual(intentos[0].respuesta_cifrada, respuesta_anterior)
        self.assertEqual(intentos[1].estado, 'E')
        self.assertEqual(intentos[1].solicitado_por, self.usuario)
        self.assertEqual(intentos[1].solicitud_cifrada, self.pedido.solicitud_cifrada)
        enviado = self.enviar.call_args.args[0]['Detalle']['LineasDetalle']
        self.assertEqual([linea['NroLinea'] for linea in enviado], [1, 2, 3, 4, 5, 6])
        self.assertEqual([linea['PrecioNeto'] for linea in enviado], [100] * 6)
        self.assertEqual(list(self.pedido.detalles.values_list('nro_linea', flat=True)), [1, 2, 3, 5, 6, 7])
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 409)
        self.enviar.assert_called_once()

    def test_no_reintenta_por_ruta_normal_ni_automaticamente(self) -> None:
        url_normal = reverse('pedidos_inet:enviar', args=[self.pedido.uuid])
        self.assertEqual(self.client.post(url_normal, {'confirmar': 'true'}).status_code, 409)
        self.assertEqual(procesar_pendientes(), 0)
        self.enviar.assert_not_called()

    def test_exige_confirmacion_revision_y_csrf(self) -> None:
        self.assertEqual(self.client.get(self.url).status_code, 405)
        for datos in ({}, {'confirmar': 'true'}, {**self.datos, 'verificado_en_inet': ''},
                      {**self.datos, 'revision': 'incorrecta'}):
            self.assertEqual(self.client.post(self.url, datos).status_code, 400)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.usuario)
        self.assertEqual(csrf.post(self.url, self.datos).status_code, 403)
        self.enviar.assert_not_called()

    def test_sin_permiso_de_modificar_no_reintenta(self) -> None:
        self.usuario.user_permissions.remove(Permission.objects.get(
            content_type__app_label='pedidos_inet', codename='change_encpedidoapi'))
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 403)
        self.assertFalse(self.client.get(self.detalle).json()['documento']['puede_reintentar'])
        self.client.logout()
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 401)
        self.enviar.assert_not_called()

    def test_revision_vieja_no_repite_si_el_nuevo_intento_tambien_falla(self) -> None:
        self.enviar.return_value = ResultadoComercial('error', 'Otro rechazo.', respuesta={
            'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 2, 'ErrorDescripcion': 'Dato inexistente.'}]},
        })
        primera = self.client.post(self.url, self.datos)
        self.assertEqual(primera.status_code, 409)
        self.assertTrue(primera.json()['documento']['puede_reintentar'])
        self.assertNotEqual(primera.json()['documento']['revision_reintento'], self.datos['revision'])
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 409)
        self.enviar.assert_called_once()
        self.assertEqual(self.pedido.intentos_envio.count(), 2)

    def test_cada_rechazo_conserva_su_respuesta_sin_duplicar_el_historico(self) -> None:
        self.enviar.return_value = ResultadoComercial('error', 'Rechazo confirmado.', respuesta={
            'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 1, 'ErrorDescripcion': 'Dato incorrecto.'}]},
        })
        primera = self.client.post(self.url, self.datos)
        nuevos_datos = {**self.datos, 'revision': primera.json()['documento']['revision_reintento']}
        self.client.post(self.url, nuevos_datos)
        self.assertEqual(list(self.pedido.intentos_envio.values_list('numero', flat=True)), [1, 2, 3])
        self.assertEqual(self.pedido.intentos_envio.filter(historico=True).count(), 1)
        self.assertTrue(all(self.pedido.intentos_envio.values_list('respuesta_cifrada', flat=True)))

    def test_respuesta_incierta_no_permite_otro_intento(self) -> None:
        self.enviar.return_value = ResultadoComercial('revision', 'No se recibió una respuesta confirmada.')
        resultado = self.client.post(self.url, self.datos)
        self.assertEqual(resultado.status_code, 409)
        self.assertEqual(resultado.json()['documento']['estado'], 'RV')
        self.assertFalse(resultado.json()['documento']['puede_reintentar'])
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 409)
        self.assertEqual(self.pedido.intentos_envio.last().estado, 'RV')
        self.enviar.assert_called_once()

    def test_errores_detallados_e_historial_no_exponen_cifrado_ni_ids(self) -> None:
        antes = self.client.get(self.detalle).json()
        self.assertIn('Correlativo', antes['errores_inet'][0]['descripcion'])
        self.assertEqual([fila['nro_linea_envio'] for fila in antes['lineas']], [1, 2, 3, 4, 5, 6])
        self.client.post(self.url, self.datos)
        historial = self.client.get(self.detalle).json()['historial']
        self.assertEqual(len(historial), 2)
        for intento in historial:
            for campo in ('id', 'pedido_id', 'solicitado_por_id', 'solicitud_cifrada', 'respuesta_cifrada'):
                self.assertNotIn(campo, intento)

    def test_evidencia_de_creacion_y_estados_bloqueados(self) -> None:
        for estado in ('E', 'RV', 'PR', 'R', 'P', 'RS'):
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(estado_envio=estado)
            self.assertEqual(self.client.post(self.url, self.datos).status_code, 409)
        EncPedidoApi.objects.filter(pk=self.pedido.pk).update(estado_envio='ER')
        for campo in ('api_documento_atencion', 'api_documento_numero', 'api_documento_codigo', 'api_documento_estado'):
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(**{campo: '42'})
            self.assertEqual(self.client.post(self.url, self.datos).status_code, 409)
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(**{campo: None})
        self.enviar.assert_not_called()

    def test_validacion_local_fallida_no_borra_respuesta_anterior(self) -> None:
        anterior = self.pedido.respuesta_cifrada
        self.pedido.detalles.all().delete()
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 409)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.respuesta_cifrada, anterior)
        self.assertEqual(self.pedido.intentos_envio.count(), 0)
        self.enviar.assert_not_called()

    def test_auditoria_falla_antes_del_envio_y_no_pierde_mensajes(self) -> None:
        anterior = self.pedido.respuesta_cifrada
        with patch.object(IntentoEnvioInet.objects, 'create', side_effect=IntegrityError('fallo simulado')):
            respuesta = self.client.post(self.url, self.datos)
        self.assertEqual(respuesta.status_code, 503)
        self.enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.respuesta_cifrada, anterior)
        self.assertEqual(self.pedido.intentos_envio.count(), 0)
        self.assertFalse(rechazo_confirmado(self.pedido))

    def test_fuera_de_orden_y_huecos_solo_se_normalizan_en_el_json(self) -> None:
        detalles = list(self.pedido.detalles.order_by('-nro_linea'))
        documento = preparar_documento(self.pedido, detalles)
        lineas = documento['Detalle']['LineasDetalle']
        self.assertEqual([linea['NroLinea'] for linea in lineas], [1, 2, 3, 4, 5, 6])
        self.assertEqual([linea['ProductoVentas'] for linea in lineas], [
            f'SKU-FICTICIO-{n}' for n in (1, 2, 3, 5, 6, 7)
        ])


@override_settings(PEDIDOS_INET_ENABLED=True, PEDIDOS_INET_DOCUMENTOS_PERMITIDOS={'771'})
class ConcurrenciaReintentosTests(TransactionTestCase):
    def test_doble_reintento_con_misma_revision_solo_envia_una_vez(self) -> None:
        pedido = crear_rechazado()
        revision = revision_reintento(pedido)
        barrera = Barrier(2)

        def ejecutar() -> bool:
            try:
                barrera.wait(timeout=5)
                return procesar_pedido(pedido.uuid, manual=True, reintento_revision=revision)
            finally:
                connections.close_all()

        # Incluso si el primer reintento termina rápidamente en otro rechazo,
        # la revisión vieja del segundo no puede despachar otra solicitud.
        with patch('modulo.pedidos_inet.services.cola.validar_cliente_documento'), patch(
            'modulo.pedidos_inet.services.cola.crear_documento',
            return_value=ResultadoComercial('error', 'Dato rechazado', respuesta={
                'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 1, 'ErrorDescripcion': 'Error de datos'}]},
            }),
        ) as enviar, ThreadPoolExecutor(max_workers=2) as pool:
            futuros = [pool.submit(ejecutar), pool.submit(ejecutar)]
            for futuro in futuros:
                futuro.result(timeout=15)
        enviar.assert_called_once()
        self.assertEqual(pedido.intentos_envio.count(), 2)

    def test_intento_interrumpido_se_conserva_como_revision(self) -> None:
        pedido = crear_rechazado()
        pedido.estado_envio = 'PR'
        pedido.procesando_desde = timezone.now() - timedelta(minutes=11)
        pedido.save(update_fields=['estado_envio', 'procesando_desde'])
        intento = IntentoEnvioInet.objects.create(pedido=pedido, numero=1, solicitud_cifrada=pedido.solicitud_cifrada)
        self.assertEqual(procesar_pendientes(), 0)
        intento.refresh_from_db()
        self.assertEqual(intento.estado, 'RV')
        self.assertIsNotNone(intento.finalizado_en)
