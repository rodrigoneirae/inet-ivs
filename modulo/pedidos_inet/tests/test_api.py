from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from modulo.informat.services.comercial import ResultadoComercial

from ..models import DetPedidoApi, EncPedidoApi
from ..services.cola import procesar_pedido


@override_settings(PEDIDOS_INET_ENABLED=True, PEDIDOS_INET_DOCUMENTOS_PERMITIDOS={'771'})
class DocumentosApiTests(TestCase):
    def setUp(self) -> None:
        self.usuario = get_user_model().objects.create_user(username='visor-documentos')
        self.pedido = EncPedidoApi.objects.create(
            documento_a_generar=771, documento_origen=0, estado_envio='R', estado=0,
            cliente_codigo='12345678', cliente_nombre='Cliente ficticio',
            cliente_referencia='PRUEBA-REFERENCIA', fecha_atencion=date(2026, 11, 1),
            concepto_codigo_100=100, concepto_codigo_160=100,
            concepto_codigo_170=19, concepto_codigo_200=119,
        )
        DetPedidoApi.objects.create(
            enc_pedido=self.pedido, nro_linea=1, producto_ventas='SKU-FICTICIO',
            cantidad=1, precio_lista=100, precio_neto=100, total_linea=100,
        )
        self.lista = reverse('pedidos_inet:documentos')
        self.detalle = reverse('pedidos_inet:detalle', args=[self.pedido.uuid])
        self.envio = reverse('pedidos_inet:enviar', args=[self.pedido.uuid])
        self.validador = patch('modulo.pedidos_inet.services.cola.validar_cliente_documento').start()
        self.enviar = patch('modulo.pedidos_inet.services.cola.crear_documento', return_value=ResultadoComercial(
            'creado', numero='0', tipo_documento='771', respuesta={'RespuestaProceso': {'Datos': [
                {'NOMBRE': 'DOCUMENTO_ATENCION', 'DATO': '123'},
            ]}},
        )).start()
        self.addCleanup(patch.stopall)

    def autorizar(self, *, envio: bool = False) -> None:
        permisos = ['view_encpedidoapi', 'view_detpedidoapi']
        if envio:
            permisos.append('change_encpedidoapi')
        self.usuario.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='pedidos_inet', codename__in=permisos,
        ))
        self.client.force_login(self.usuario)

    def test_anonimo_y_sin_permisos_no_consultan_ni_envian(self) -> None:
        for url in (self.lista, self.detalle):
            self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 401)
        self.client.force_login(self.usuario)
        for url in (self.lista, self.detalle):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 403)
        self.enviar.assert_not_called()

    def test_listado_y_detalle_sin_id_interno_ni_auditoria(self) -> None:
        self.autorizar()
        datos = self.client.get(self.lista).json()
        self.assertEqual(datos['total'], 1)
        documento = datos['resultados'][0]
        self.assertEqual(documento['uuid'], str(self.pedido.uuid))
        self.assertEqual(documento['tipo'], 'Atención')
        self.assertEqual(documento['items'], 1)
        self.assertIsNone(documento['tipo_creado'])
        self.assertFalse(documento['puede_enviar'])
        detalle = self.client.get(self.detalle).json()
        self.assertEqual(detalle['lineas'][0]['producto_ventas'], 'SKU-FICTICIO')
        for registro in (documento, detalle['documento'], detalle['lineas'][0]):
            for campo in ('id', 'enc_pedido_id', 'api_json', 'solicitud_cifrada', 'respuesta_cifrada'):
                self.assertNotIn(campo, registro)

    def test_permiso_cabecera_no_concede_detalle(self) -> None:
        self.usuario.user_permissions.add(Permission.objects.get(
            content_type__app_label='pedidos_inet', codename='view_encpedidoapi'))
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.detalle).status_code, 403)

    def test_filtros_y_fechas(self) -> None:
        self.autorizar()
        for filtros in ({'origen': '2'}, {'documento': '759'}, {'estado': 'E'},
                        {'busqueda': 'inexistente'}, {'desde': '2026-11-02'}):
            self.assertEqual(self.client.get(self.lista, filtros).json()['total'], 0)
        self.assertEqual(self.client.get(self.lista, {
            'origen': '0', 'documento': '771', 'estado': 'R',
            'busqueda': 'ficticio', 'desde': '2026-11-01', 'hasta': '2026-11-01',
        }).json()['total'], 1)

    def test_entradas_invalidas(self) -> None:
        self.autorizar()
        for filtros in ({'documento': 'abc'}, {'pagina': '-1'}, {'origen': '3'},
                        {'estado': 'XXX'}, {'busqueda': 'x' * 101},
                        {'desde': '2026-12-01', 'hasta': '2026-11-01'}, {'desde': 'ayer'}):
            self.assertEqual(self.client.get(self.lista, filtros).status_code, 400)

    def test_pagina_acotada(self) -> None:
        self.autorizar()
        EncPedidoApi.objects.bulk_create([EncPedidoApi(documento_a_generar=771) for _ in range(21)])
        pagina = self.client.get(self.lista).json()
        self.assertEqual(len(pagina['resultados']), 20)
        self.assertEqual(pagina['paginas'], 2)
        self.assertEqual(len(self.client.get(self.lista, {'pagina': 2}).json()['resultados']), 2)

    def test_solo_consulta_no_envia(self) -> None:
        self.autorizar()
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 403)
        self.enviar.assert_not_called()

    def test_csrf_y_confirmacion_obligatorios(self) -> None:
        self.autorizar(envio=True)
        self.assertEqual(self.client.get(self.envio).status_code, 405)
        self.assertEqual(self.client.post(self.envio).status_code, 400)
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        self.assertEqual(cliente.post(self.envio, {'confirmar': 'true'}).status_code, 403)
        self.enviar.assert_not_called()

    def test_envio_individual_retenido_y_no_repite(self) -> None:
        self.autorizar(envio=True)
        self.assertTrue(self.client.get(self.lista).json()['resultados'][0]['puede_enviar'])
        resultado = self.client.post(self.envio, {'confirmar': 'true'})
        self.assertEqual(resultado.status_code, 200)
        self.assertEqual(resultado.json()['documento']['atencion'], '123')
        self.assertEqual(resultado.json()['documento']['tipo_creado'], '771')
        self.assertFalse(resultado.json()['documento']['puede_enviar'])
        documento = self.enviar.call_args.args[0]
        self.assertEqual(documento['Encabezado']['Facturacion']['DocumentoOrigen'], 0)
        self.assertEqual(documento['Encabezado']['Facturacion']['Estado'], 0)
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 409)
        self.enviar.assert_called_once()

    def test_envia_pedido_sin_convertir_en_atencion(self) -> None:
        self.autorizar(envio=True)
        self.pedido.documento_origen = 2
        self.pedido.save(update_fields=['documento_origen'])
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 200)
        self.assertEqual(self.enviar.call_args.args[0]['Encabezado']['Facturacion']['DocumentoOrigen'], 2)

    def test_estados_e_historial_no_reenviables(self) -> None:
        self.autorizar(envio=True)
        for estado in ('PR', 'E', 'RV', 'RS'):
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(estado_envio=estado)
            self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 409)
        for campo in ('solicitud_cifrada', 'respuesta_cifrada', 'api_documento_numero',
                      'api_documento_atencion', 'api_documento_codigo', 'api_documento_estado',
                      'api_json', 'api_json_response'):
            valor = {'historial': 'ficticio'} if campo in ('api_json', 'api_json_response') else 'existente'
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(estado_envio='R', **{campo: valor})
            self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 409)
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(**{campo: None if campo.startswith('api_') else ''})
        self.enviar.assert_not_called()

    def test_error_validacion_no_envia_y_expone_resultado(self) -> None:
        self.autorizar(envio=True)
        self.pedido.detalles.all().delete()
        respuesta = self.client.post(self.envio, {'confirmar': 'true'})
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()['documento']['estado'], 'ER')
        self.assertIn('líneas', respuesta.json()['error'])
        self.enviar.assert_not_called()

    def test_resultado_incierto_bloquea_reenvio(self) -> None:
        self.autorizar(envio=True)
        self.enviar.return_value = ResultadoComercial('revision', 'Revisar en I-NET')
        respuesta = self.client.post(self.envio, {'confirmar': 'true'})
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()['documento']['estado'], 'RV')
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 409)
        self.enviar.assert_called_once()

    def test_otro_usuario_no_hereda_permiso_de_envio(self) -> None:
        self.autorizar(envio=True)
        otro = get_user_model().objects.create_user(username='sin-autorizacion')
        self.client.force_login(otro)
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 403)
        self.assertEqual(self.client.get(self.detalle).status_code, 403)
        self.enviar.assert_not_called()

    def test_uuid_desconocido_y_rutas_enteras(self) -> None:
        self.autorizar(envio=True)
        self.assertEqual(self.client.get(reverse('pedidos_inet:detalle', args=[uuid4()])).status_code, 404)
        self.assertEqual(self.client.get('/api/v1/documentos-inet/1/').status_code, 404)
        self.assertEqual(self.client.post('/api/v1/documentos-inet/1/enviar/').status_code, 404)

    @override_settings(PEDIDOS_INET_ENABLED=False)
    def test_cola_apagada_no_publica_retenido(self) -> None:
        self.autorizar(envio=True)
        self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 409)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado_envio, 'R')
        self.enviar.assert_not_called()

    def test_no_emite_ni_usa_codigos_no_permitidos(self) -> None:
        self.autorizar(envio=True)
        for cambios in ({'estado': 2}, {'documento_a_generar': 759}, {'documento_origen': 1}):
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(**cambios)
            self.assertEqual(self.client.post(self.envio, {'confirmar': 'true'}).status_code, 409)
            EncPedidoApi.objects.filter(pk=self.pedido.pk).update(estado=0, documento_a_generar=771, documento_origen=0)
        self.enviar.assert_not_called()


@override_settings(PEDIDOS_INET_ENABLED=True, PEDIDOS_INET_DOCUMENTOS_PERMITIDOS={'771'})
class EnvioManualConcurrenciaTests(TransactionTestCase):
    def test_dos_envios_manuales_reclaman_retenido_una_vez(self) -> None:
        pedido = EncPedidoApi.objects.create(
            estado_envio='R', documento_a_generar=771, cliente_codigo='12345678',
            concepto_codigo_100=100, concepto_codigo_160=100, concepto_codigo_170=19, concepto_codigo_200=119,
        )
        DetPedidoApi.objects.create(enc_pedido=pedido, nro_linea=1, producto_ventas='SKU-FICTICIO',
                                    cantidad=1, precio_neto=100, total_linea=100)
        barrera = Barrier(2)

        def ejecutar() -> bool:
            try:
                barrera.wait(timeout=5)
                return procesar_pedido(pedido.uuid, manual=True)
            finally:
                connections.close_all()

        with patch('modulo.pedidos_inet.services.cola.validar_cliente_documento'), patch(
            'modulo.pedidos_inet.services.cola.crear_documento',
            return_value=ResultadoComercial('creado', numero='42', tipo_documento='771'),
        ) as enviar, ThreadPoolExecutor(max_workers=2) as pool:
            futuros = [pool.submit(ejecutar), pool.submit(ejecutar)]
            resultados = [f.result(timeout=15) for f in futuros]
        self.assertEqual(sorted(resultados), [False, True])
        enviar.assert_called_once()
