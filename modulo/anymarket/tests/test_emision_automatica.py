from datetime import datetime, timedelta, timezone
from threading import Event, Thread
from unittest.mock import patch
from io import StringIO

from django.core.management import call_command
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone as django_timezone

from modulo.informat.services.comercial import ResultadoComercial

from ..models import ConfiguracionCanalInet, ControlTareas, IntentoInet, Pedido, ReglaDocumentoInet
from ..services.emision_automatica import crear_documentos_nuevos, reintentar_documentos_sin_envio
from ..services.inet import crear_pedido
from ..services.sincronizacion_pedidos import guardar_pedido

INICIO = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)


def datos_pedido(identificador: int, *, fecha: str = '2026-12-14T13:00:00Z',
                 tipo: str = 'factura') -> dict:
    return {
        'id': identificador, 'status': 'PAID_WAITING_SHIP', 'createdAt': fecha,
        'marketPlace': 'PRUEBA', 'marketPlaceNumber': str(identificador),
        'metadata': {'invoiceRequired': tipo, 'buyerDNI': '76.123.456-7',
                     'razon': 'Empresa de prueba', 'giro': 'Comercio'},
        'billingAddress': {'address': 'Calle ficticia', 'neighborhood': 'Comuna', 'city': 'Ciudad'},
        'items': [{'sku': {'partnerId': 'SKU-PRUEBA'}, 'amount': 1, 'total': 1190}],
        'freight': 0, 'total': 1190,
        'payments': [{'method': 'TC', 'status': 'APPROVED', 'value': 1190}],
    }


@override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=True,
                   ANYMARKET_AUTO_DOCUMENTOS_DESDE=INICIO)
class EmisionAutomaticaTests(TestCase):
    @override_settings(ANYMARKET_IMPORTAR_DESPUES_ID=417421)
    def test_corte_lanix_no_emite_pedidos_anteriores_ya_guardados(self) -> None:
        for identificador in (417421, 417422):
            Pedido.objects.create(
                anymarket_id=identificador, creado_en=INICIO,
                estado='PAID_WAITING_SHIP', datos=datos_pedido(identificador),
                auto_inet_elegible=True, auto_inet_revisable=True,
            )
        with patch('modulo.anymarket.services.emision_automatica.crear_pedido') as emitir:
            self.assertEqual(crear_documentos_nuevos(), 1)
        self.assertEqual(emitir.call_args.args[0], Pedido.objects.get(anymarket_id=417422).uuid)
        self.assertFalse(Pedido.objects.get(anymarket_id=417421).auto_inet_reservado)

    def test_pausa_emision_y_reintentos_no_reserva_pedidos(self) -> None:
        guardar_pedido(datos_pedido(1), datetime(2026, 10, 27, tzinfo=timezone.utc))
        ControlTareas.objects.create(emision_pausada=True)
        with patch('modulo.anymarket.services.emision_automatica.crear_pedido') as emitir:
            self.assertEqual(crear_documentos_nuevos(), 0)
            with override_settings(ANYMARKET_AUTO_REINTENTOS_ENABLED=True):
                self.assertEqual(reintentar_documentos_sin_envio(), 0)
            emitir.assert_not_called()
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_reservado)

    def setUp(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='factura', codigo=775, descripcion='Factura')
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        ConfiguracionCanalInet.objects.create(
            canal='prueba', lista_precio=1, forma_pago=7, formas_pago={'tc': 7},
        )

    def test_solo_nuevos_pagados_con_documento_claro_son_elegibles(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        guardar_pedido(datos_pedido(1), inicio_sync)
        guardar_pedido(datos_pedido(2, fecha='2026-12-14T11:59:59Z'), inicio_sync)
        guardar_pedido(datos_pedido(3, tipo='boleta'), inicio_sync)
        ambiguo = datos_pedido(4)
        ambiguo['metadata']['invoiceRequired'] = 'desconocido'
        guardar_pedido(ambiguo, inicio_sync)
        fulfillment = datos_pedido(5)
        fulfillment['fulfillment'] = True
        guardar_pedido(fulfillment, inicio_sync)
        self.assertEqual(set(Pedido.objects.filter(auto_inet_elegible=True)
                             .values_list('anymarket_id', flat=True)), {1, 3})
        cambiado = datos_pedido(1)
        cambiado['status'] = 'CANCELED'
        guardar_pedido(cambiado, inicio_sync)
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)
        self.assertEqual(Pedido.objects.get(anymarket_id=1).estado, 'CANCELED')
        guardar_pedido(datos_pedido(1), inicio_sync)
        self.assertTrue(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)

    def test_no_revalua_registros_historicos_sin_revision(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        with override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=False):
            guardar_pedido(datos_pedido(1), inicio_sync)
        guardar_pedido(datos_pedido(1), inicio_sync)
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)

    def test_sincronizador_sin_emision_no_revoca_elegibilidad_compartida(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        guardar_pedido(datos_pedido(1), inicio_sync)
        actualizado = datos_pedido(1)
        actualizado['status'] = 'CANCELED'
        with override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=False):
            guardar_pedido(actualizado, inicio_sync)
        pedido = Pedido.objects.get(anymarket_id=1)
        self.assertEqual(pedido.estado, 'CANCELED')
        self.assertTrue(pedido.auto_inet_elegible)
        self.assertTrue(pedido.auto_inet_revisable)
        # El emisor comprueba el estado actual, no solo la bandera.
        with patch('modulo.anymarket.services.emision_automatica.crear_pedido') as emitir:
            self.assertEqual(crear_documentos_nuevos(), 0)
            emitir.assert_not_called()
        guardar_pedido(actualizado, inicio_sync)
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)

    def test_tipo_documento_que_llega_despues_habilita_emision(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        sin_tipo = datos_pedido(1)
        sin_tipo['metadata'].pop('invoiceRequired')
        guardar_pedido(sin_tipo, inicio_sync)
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)
        guardar_pedido(datos_pedido(1), inicio_sync)
        self.assertTrue(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)

    def test_no_reactiva_reserva_ni_intento_al_sincronizar(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        guardar_pedido(datos_pedido(1), inicio_sync)
        guardar_pedido(datos_pedido(2), inicio_sync)
        reservado = Pedido.objects.get(anymarket_id=1)
        reservado.auto_inet_elegible = False
        reservado.auto_inet_reservado = True
        reservado.save(update_fields=['auto_inet_elegible', 'auto_inet_reservado'])
        IntentoInet.objects.create(pedido=Pedido.objects.get(anymarket_id=2), resultado='error')
        guardar_pedido(datos_pedido(1), inicio_sync)
        guardar_pedido(datos_pedido(2), inicio_sync)
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)
        self.assertFalse(Pedido.objects.get(anymarket_id=2).auto_inet_elegible)

    def test_revision_historica_previsualiza_y_aplica_sin_habilitar_cancelados(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        with override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=False):
            guardar_pedido(datos_pedido(1), inicio_sync)
            cancelado = datos_pedido(2)
            cancelado['status'] = 'CANCELED'
            guardar_pedido(datos_pedido(2), inicio_sync)
            guardar_pedido(cancelado, inicio_sync)
        salida = StringIO()
        call_command('revisar_elegibilidad_inet', stdout=salida)
        self.assertIn('Pedidos que se habilitarían ahora: 1', salida.getvalue())
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)
        call_command('revisar_elegibilidad_inet', '--aplicar', stdout=StringIO())
        self.assertTrue(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)
        self.assertFalse(Pedido.objects.get(anymarket_id=2).auto_inet_elegible)
        self.assertTrue(Pedido.objects.get(anymarket_id=2).auto_inet_revisable)
        guardar_pedido(datos_pedido(2), inicio_sync)
        self.assertTrue(Pedido.objects.get(anymarket_id=2).auto_inet_elegible)

    def test_boleta_por_canal_habilita_solo_nuevos_sin_tipo(self) -> None:
        ConfiguracionCanalInet.objects.filter(canal='prueba').update(boleta_si_falta_tipo=True)
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        sin_tipo = datos_pedido(1)
        sin_tipo['metadata'].pop('invoiceRequired')
        guardar_pedido(sin_tipo, inicio_sync)
        invalido = datos_pedido(2)
        invalido['metadata']['invoiceRequired'] = 'desconocido'
        guardar_pedido(invalido, inicio_sync)
        self.assertTrue(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)
        self.assertFalse(Pedido.objects.get(anymarket_id=2).auto_inet_elegible)
        with patch('modulo.anymarket.services.inet.validar_cliente_documento'), patch(
            'modulo.anymarket.services.inet.crear_documento',
            return_value=ResultadoComercial('creado', numero='13'),
        ) as enviar:
            self.assertEqual(crear_documentos_nuevos(), 1)
        self.assertEqual(enviar.call_args.args[0]['Encabezado']['Facturacion']['DocumentoaGenerar'], 756)

    def test_emite_factura_y_boleta_una_sola_vez_sin_reintentos_automaticos(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        guardar_pedido(datos_pedido(1), inicio_sync)
        guardar_pedido(datos_pedido(2, tipo='boleta'), inicio_sync)
        with patch('modulo.anymarket.services.inet.validar_cliente_documento'), patch(
            'modulo.anymarket.services.inet.crear_documento',
            return_value=ResultadoComercial('creado', numero='13'),
        ) as enviar:
            self.assertEqual(crear_documentos_nuevos(), 2)
            self.assertEqual(crear_documentos_nuevos(), 0)
        self.assertEqual(enviar.call_count, 2, list(Pedido.objects.values_list('inet_error', flat=True)))
        self.assertEqual(set(Pedido.objects.values_list('inet_estado', flat=True)), {'creado'})
        self.assertFalse(Pedido.objects.filter(auto_inet_elegible=True).exists())
        self.assertTrue(all(p.intentos_inet.count() == 1 for p in Pedido.objects.all()))

    def test_errores_e_intentos_previos_no_se_reenvian(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        guardar_pedido(datos_pedido(1), inicio_sync)
        guardar_pedido(datos_pedido(2), inicio_sync)
        previo = Pedido.objects.get(anymarket_id=2)
        IntentoInet.objects.create(pedido=previo, resultado='error', detalle='Revisión manual')
        with patch('modulo.anymarket.services.inet.crear_documento',
                   return_value=ResultadoComercial('error', 'Rechazado')) as enviar:
            self.assertEqual(crear_documentos_nuevos(), 1)
            self.assertEqual(crear_documentos_nuevos(), 0)
        self.assertEqual(enviar.call_count, 1)
        self.assertEqual(Pedido.objects.get(anymarket_id=1).inet_estado, 'error')
        self.assertEqual(previo.intentos_inet.count(), 1)

    def test_bandera_desactivada_no_emite_aunque_existan_elegibles(self) -> None:
        guardar_pedido(datos_pedido(1), datetime(2026, 10, 27, tzinfo=timezone.utc))
        with override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=False), patch(
            'modulo.anymarket.services.emision_automatica.crear_pedido',
        ) as emitir:
            self.assertEqual(crear_documentos_nuevos(), 0)
            emitir.assert_not_called()

    def test_diagnostico_oc_es_solo_lectura_y_explica_elegibilidad(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        ambiguo = datos_pedido(3271569893)
        ambiguo['metadata']['invoiceRequired'] = 'desconocido'
        ambiguo['marketPlace'] = 'FALABELLA'
        guardar_pedido(ambiguo, inicio_sync)
        salida = StringIO()
        call_command('diagnosticar_emision_inet', '3271569893', stdout=salida)
        self.assertIn('Tipo interpretado: por confirmar', salida.getvalue())
        self.assertIn('El tipo de documento solicitado no es inequívoco.', salida.getvalue())
        self.assertIn('Elegible: False', salida.getvalue())
        self.assertNotIn('Empresa de prueba', salida.getvalue())
        self.assertEqual(Pedido.objects.get(anymarket_id=3271569893).intentos_inet.count(), 0)

    def test_diagnostico_reserva_no_sugiere_reenvio(self) -> None:
        inicio_sync = datetime(2026, 10, 27, tzinfo=timezone.utc)
        guardar_pedido(datos_pedido(1), inicio_sync)
        pedido = Pedido.objects.get(anymarket_id=1)
        pedido.auto_inet_elegible = False
        pedido.auto_inet_reservado = True
        pedido.save(update_fields=['auto_inet_elegible', 'auto_inet_reservado'])
        salida = StringIO()
        call_command('diagnosticar_emision_inet', '--uuid', str(pedido.uuid), stdout=salida)
        self.assertIn('Tiene una reserva previa; requiere revisar si hubo envío', salida.getvalue())
        self.assertEqual(Pedido.objects.get(pk=pedido.pk).auto_inet_reservado, True)


@override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=True,
                   ANYMARKET_AUTO_DOCUMENTOS_DESDE=INICIO)
class ReservaAutomaticaTests(TransactionTestCase):
    def test_dos_ejecuciones_no_reservan_el_mismo_pedido(self) -> None:
        guardar_pedido(datos_pedido(1), datetime(2026, 10, 27, tzinfo=timezone.utc))
        reservado, continuar = Event(), Event()
        resultados: list[int] = []

        def envio(_uuid: object, *, venta: bool) -> None:
            reservado.set()
            continuar.wait(timeout=5)

        def ejecutar() -> None:
            try:
                resultados.append(crear_documentos_nuevos())
            finally:
                close_old_connections()

        with patch('modulo.anymarket.services.emision_automatica.crear_pedido', side_effect=envio) as enviar:
            hilo = Thread(target=ejecutar)
            hilo.start()
            try:
                self.assertTrue(reservado.wait(timeout=5))
                self.assertEqual(crear_documentos_nuevos(), 0)
            finally:
                continuar.set()
                hilo.join(timeout=5)
        self.assertEqual(resultados, [1])
        enviar.assert_called_once()
        self.assertFalse(Pedido.objects.get(anymarket_id=1).auto_inet_elegible)


@override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=True, ANYMARKET_AUTO_REINTENTOS_ENABLED=True,
                   ANYMARKET_AUTO_DOCUMENTOS_DESDE=INICIO)
class ReintentosSegurosTests(TestCase):
    def setUp(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='factura', codigo=775, descripcion='Factura')
        self.config = ConfiguracionCanalInet.objects.create(
            canal='prueba', lista_precio=1, forma_pago=7, formas_pago={},
        )
        guardar_pedido(datos_pedido(1), datetime(2026, 10, 27, tzinfo=timezone.utc))
        self.pedido = Pedido.objects.get(anymarket_id=1)

    def _envejecer_intentos(self) -> None:
        IntentoInet.objects.filter(pedido=self.pedido).update(fecha=django_timezone.now() - timedelta(minutes=11))

    def test_reintenta_error_previo_al_envio_tras_corregir_configuracion(self) -> None:
        self.assertEqual(crear_documentos_nuevos(), 1)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'error')
        self.assertFalse(self.pedido.intentos_inet.first().solicitud_cifrada)
        self.config.formas_pago = {'tc': 7}
        self.config.save(update_fields=['formas_pago'])
        self._envejecer_intentos()
        with patch('modulo.anymarket.services.inet.crear_documento',
                   return_value=ResultadoComercial('creado', numero='13')) as enviar:
            self.assertEqual(reintentar_documentos_sin_envio(), 1)
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
        enviar.assert_called_once()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'creado')
        self.assertFalse(self.pedido.auto_inet_reintento_reservado)

    def test_rechazo_erp_no_se_reenvia(self) -> None:
        self.config.formas_pago = {'tc': 7}
        self.config.save(update_fields=['formas_pago'])
        with patch('modulo.anymarket.services.inet.crear_documento',
                   return_value=ResultadoComercial(
                       'error', 'Rechazado',
                       respuesta={'RespuestaProceso': {'Tipo': 1, 'Errores': []}},
                   )) as enviar:
            crear_documentos_nuevos()
            self._envejecer_intentos()
            with self.assertLogs('modulo.anymarket.services.emision_automatica', level='INFO') as logs:
                self.assertEqual(reintentar_documentos_sin_envio(), 0)
            self.assertIn(str(self.pedido.uuid), logs.output[0])
            self.assertIn('La solicitud no cambió', logs.output[0])
            self.assertNotIn('Empresa de prueba', '\n'.join(logs.output))
        enviar.assert_called_once()

    def test_rechazo_por_lista_y_sucursal_se_reintenta_al_cambiar_configuracion(self) -> None:
        self.config.formas_pago = {'tc': 7}
        self.config.save(update_fields=['formas_pago'])
        rechazo = ResultadoComercial('error', 'Lista incompatible',
                                      respuesta={'RespuestaProceso': {'Tipo': 1, 'Errores': []}})
        with patch('modulo.anymarket.services.inet.crear_documento', return_value=rechazo) as enviar:
            crear_documentos_nuevos()
            self._envejecer_intentos()
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
            self.config.lista_precio = 2
            self.config.save(update_fields=['lista_precio'])
            self.assertEqual(reintentar_documentos_sin_envio(), 1)
            self._envejecer_intentos()
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
            self.config.lista_precio = 3
            self.config.save(update_fields=['lista_precio'])
            self.assertEqual(reintentar_documentos_sin_envio(), 1)
        self.assertEqual(enviar.call_count, 3)
        self.assertEqual(self.pedido.intentos_inet.count(), 3)

    def test_respuesta_incierta_no_se_reenvia_aunque_cambie_configuracion(self) -> None:
        self.config.formas_pago = {'tc': 7}
        self.config.save(update_fields=['formas_pago'])
        with patch('modulo.anymarket.services.inet.crear_documento',
                   return_value=ResultadoComercial('revision', 'Sin respuesta')) as enviar:
            crear_documentos_nuevos()
            self._envejecer_intentos()
            self.config.lista_precio = 2
            self.config.save(update_fields=['lista_precio'])
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
        enviar.assert_called_once()

    def test_rechazos_manuales_despachados_y_cancelados_con_solicitud_corregida(self) -> None:
        self.config.formas_pago = {'tc': 7}
        self.config.save(update_fields=['formas_pago'])
        rechazo = ResultadoComercial('error', 'Lista incompatible',
                                      respuesta={'RespuestaProceso': {'Tipo': 1, 'Errores': []}})
        for identificador, estado in enumerate(
            ('CONCLUDED', 'PAID_WAITING_DELIVERY', 'CANCELED', 'PAID_WAITING_SHIP'), 2,
        ):
            with self.subTest(estado=estado):
                guardar_pedido(datos_pedido(identificador, fecha='2026-12-13T13:00:00Z'),
                               datetime(2026, 10, 27, tzinfo=timezone.utc))
                pedido = Pedido.objects.get(anymarket_id=identificador)
                with patch('modulo.anymarket.services.inet.crear_documento', return_value=rechazo):
                    crear_pedido(pedido.uuid, venta=True, manual=True)
                pedido.refresh_from_db()
                self.assertFalse(pedido.auto_inet_reservado)
                self.assertEqual(pedido.inet_estado, 'error')
                pedido.estado = estado
                pedido.save(update_fields=['estado'])
                IntentoInet.objects.filter(pedido=pedido).update(
                    fecha=django_timezone.now() - timedelta(minutes=11),
                )
                self.config.lista_precio += 1
                self.config.save(update_fields=['lista_precio'])
                with patch('modulo.anymarket.services.inet.crear_documento',
                           return_value=ResultadoComercial('creado', numero='13')) as enviar:
                    self.assertEqual(reintentar_documentos_sin_envio(), 1)
                enviar.assert_called_once()
                pedido.refresh_from_db()
                self.assertEqual(pedido.inet_estado, 'creado')

    def test_cancelado_sin_rechazo_confirmado_no_se_envia(self) -> None:
        crear_documentos_nuevos()
        self._envejecer_intentos()
        self.pedido.estado = 'CANCELED'
        self.pedido.save(update_fields=['estado'])
        with patch('modulo.anymarket.services.inet.crear_documento') as enviar:
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
        enviar.assert_not_called()

    def test_maximo_dos_reintentos_y_reserva_interrumpida(self) -> None:
        crear_documentos_nuevos()
        self._envejecer_intentos()
        self.assertEqual(reintentar_documentos_sin_envio(), 1)
        self._envejecer_intentos()
        self.assertEqual(reintentar_documentos_sin_envio(), 1)
        self._envejecer_intentos()
        self.assertEqual(reintentar_documentos_sin_envio(), 0)
        self.assertEqual(self.pedido.intentos_inet.count(), 3)
        self.pedido.auto_inet_reintento_reservado = True
        self.pedido.save(update_fields=['auto_inet_reintento_reservado'])
        self.assertEqual(reintentar_documentos_sin_envio(), 0)

    def test_no_reintenta_si_desactivado_o_cancelado(self) -> None:
        crear_documentos_nuevos()
        self._envejecer_intentos()
        with override_settings(ANYMARKET_AUTO_REINTENTOS_ENABLED=False):
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
        self.pedido.estado = 'CANCELED'
        self.pedido.save(update_fields=['estado'])
        self.assertEqual(reintentar_documentos_sin_envio(), 0)

    def test_interrupcion_conserva_reserva_y_no_reenvia(self) -> None:
        crear_documentos_nuevos()
        self._envejecer_intentos()
        with patch('modulo.anymarket.services.emision_automatica.crear_pedido',
                   side_effect=RuntimeError('Interrupción simulada')), patch(
                       'modulo.anymarket.services.emision_automatica.logger.exception',
                   ):
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
        self.pedido.refresh_from_db()
        self.assertTrue(self.pedido.auto_inet_reintento_reservado)
        self.assertEqual(reintentar_documentos_sin_envio(), 0)
