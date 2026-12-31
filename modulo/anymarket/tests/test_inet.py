from datetime import datetime, timezone
from typing import Any
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings

from modulo.informat.services import ServicioInformatTimeout
from modulo.informat.services.clientes import ConsultaClienteError
from modulo.informat.services.comercial import ResultadoComercial

from ..services.inet import crear_pedido, preparar_documento, preparar_venta
from ..services.importes_inet import ImportePedidoError
from ..models import ConfiguracionCanalInet, Pedido, ReglaDocumentoInet
from ..services.auditoria_inet import descifrar_mensaje


class CrearPedidoInetTests(TestCase):
    def setUp(self) -> None:
        patcher = patch('modulo.informat.services.comercial.existe_cliente', return_value=True)
        self.cliente_existe = patcher.start()
        self.addCleanup(patcher.stop)
        self.config = ConfiguracionCanalInet.objects.create(
            canal='shopify', lista_precio=1, forma_pago=0, formas_pago={'tarjeta': 0},
        )
        self.datos_base = {
            'marketPlace': 'SHOPIFY', 'accountName': 'shopify', 'marketPlaceNumber': '123',
            'items': [{'sku': {'partnerId': '001'}, 'amount': 1, 'total': 1190}],
            'freight': 119, 'total': 1309,
            'payments': [{'method': 'tarjeta', 'status': 'approved', 'value': 1309}],
        }
        self.pedido = Pedido.objects.create(anymarket_id=123, creado_en=datetime(2026, 10, 27, tzinfo=timezone.utc),
            estado='PAID_WAITING_SHIP', datos=self.datos_base.copy())

    @override_settings(ANYMARKET_TIME_ZONE='America/Santiago')
    def test_cierre_2026_fecha_inet_para_venta_y_pedido_sin_modificar_origen(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos['metadata'] = {'invoiceRequired': 'boleta'}
        for fecha_utc, esperada_pedido, esperada_venta in (
            (datetime(2026, 12, 31, 2, 59, tzinfo=timezone.utc), '2026-12-30', '2027-01-02'),
            (datetime(2026, 12, 31, 3, 0, tzinfo=timezone.utc), '2027-01-01', '2027-01-01'),
            (datetime(2027, 1, 1, 2, 59, tzinfo=timezone.utc), '2027-01-01', '2027-01-01'),
            (datetime(2027, 1, 1, 3, 0, tzinfo=timezone.utc), '2027-01-01', '2027-01-02'),
        ):
            with self.subTest(fecha=fecha_utc):
                self.pedido.creado_en = fecha_utc
                with patch('modulo.anymarket.services.inet.timezone.now',
                           return_value=datetime(2027, 1, 2, 12, tzinfo=timezone.utc)):
                    venta = preparar_venta(self.pedido)
                documento = preparar_documento(self.pedido)
                facturacion = venta['Encabezado']['Facturacion']
                self.assertEqual(facturacion['FechaEmision'], esperada_venta)
                self.assertEqual(facturacion['FechaAtencion'], esperada_venta)
                self.assertEqual(documento['Encabezado']['Facturacion']['FechaAtencion'], esperada_pedido)
                self.assertTrue(all(
                    linea['FechaEntrega'] == esperada_pedido
                    for linea in documento['Detalle']['LineasDetalle']
                ))
                self.assertEqual(self.pedido.creado_en, fecha_utc)

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_creacion_registra_numero_y_no_repite(self, enviar: object) -> None:
        enviar.return_value = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '12345'},
            {'NOMBRE': 'DOCUMENTO_CODIGO', 'DATO': '771'},
        ]}}
        crear_pedido(self.pedido.uuid)
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.inet_estado, self.pedido.inet_numero), ('creado', '12345'))
        self.assertEqual(self.pedido.inet_tipo_documento, '771')
        documento = enviar.call_args.args[0]
        self.assertEqual(documento['Encabezado']['Referencias']['ClienteReferencia'], 'ANYMARKET-123')
        self.assertEqual(documento['Detalle']['LineasDetalle'][1]['ProductoVentas'], '8030001')
        with self.assertRaises(ValueError):
            crear_pedido(self.pedido.uuid)
        self.assertEqual(enviar.call_count, 1)

    def test_portomenaje_usa_oc_sin_cambiar_referencia_en_pedido_y_venta(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos.update({'marketPlace': 'SHOPIFY', 'marketPlaceNumber': '31872',
                                  'metadata': {'invoiceRequired': 'boleta'}})
        for preparar in (preparar_documento, preparar_venta):
            with self.subTest(preparar=preparar.__name__):
                referencias = preparar(self.pedido)['Encabezado']['Referencias']
                self.assertEqual(referencias['ClienteReferencia'], 'ANYMARKET-123')
                self.assertEqual(referencias['NroOrdenCompra'], 'P_31872')

    def test_reintento_portomenaje_conserva_referencia_original(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos.update({'marketPlace': 'SHOPIFY', 'marketPlaceNumber': '31872',
                                  'metadata': {'invoiceRequired': 'boleta'}})
        self.pedido.save(update_fields=['datos'])
        with patch('modulo.informat.services.comercial.insertar_documento',
                   return_value={'RespuestaProceso': {'Tipo': 1, 'Errores': [
                       {'ErrorDescripcion': 'Documento rechazado'}]}}):
            crear_pedido(self.pedido.uuid, venta=True)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'error')
        self.pedido.datos['marketPlaceNumber'] = '31873'
        self.pedido.save(update_fields=['datos'])
        referencias = preparar_venta(self.pedido)['Encabezado']['Referencias']
        self.assertEqual(referencias['ClienteReferencia'], 'ANYMARKET-123')
        self.assertEqual(referencias['NroOrdenCompra'], 'P_31873')

    def test_reintento_antiguo_conserva_referencia_ya_enviada(self) -> None:
        from ..services.auditoria_inet import cifrar_mensaje
        from ..models import IntentoInet

        self.pedido.datos.update({'marketPlace': 'SHOPIFY', 'marketPlaceNumber': '31872',
                                  'metadata': {'invoiceRequired': 'boleta'}})
        IntentoInet.objects.create(
            pedido=self.pedido, resultado='error',
            solicitud_cifrada=cifrar_mensaje({'DocumentoComercial': {
                'Encabezado': {'Referencias': {'ClienteReferencia': 'ANYMARKET-123'}}}}),
        )
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        referencias = preparar_venta(self.pedido)['Encabezado']['Referencias']
        self.assertEqual(referencias['ClienteReferencia'], 'ANYMARKET-123')
        self.assertEqual(referencias['NroOrdenCompra'], 'P_31872')

    def test_portomenaje_rechaza_oc_invalida(self) -> None:
        self.pedido.datos.pop('marketPlaceNumber')
        self.pedido.datos.update({'marketPlace': 'SHOPIFY'})
        with self.assertRaisesMessage(ImportePedidoError, 'no tiene número de OC'):
            preparar_documento(self.pedido)
        self.pedido.datos.update({'marketPlace': 'SHOPIFY', 'marketPlaceNumber': 'x' * 17})
        with self.assertRaises(ImportePedidoError):
            preparar_documento(self.pedido)

    def test_configuracion_de_canal_resuelve_boleta_si_falta_tipo(self) -> None:
        self.config.boleta_si_falta_tipo = True
        self.config.save(update_fields=['boleta_si_falta_tipo'])
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos.update({'marketPlace': 'SHOPIFY', 'marketPlaceNumber': '123',
                                  'metadata': {'needInvoiceXML': 'false'}})
        self.pedido.save(update_fields=['datos'])
        self.assertEqual(preparar_venta(self.pedido)['Encabezado']['Facturacion']['DocumentoaGenerar'], 756)
        with patch('modulo.anymarket.services.inet.validar_cliente_documento') as validar, patch(
            'modulo.anymarket.services.inet.crear_documento',
            return_value=ResultadoComercial('creado', numero='13'),
        ) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        validar.assert_called_once()
        self.assertEqual(enviar.call_args.args[0]['Encabezado']['Facturacion']['DocumentoaGenerar'], 756)
        self.pedido.datos['metadata']['invoiceRequired'] = 'factura'
        ReglaDocumentoInet.objects.create(tipo='factura', codigo=775, descripcion='Factura')
        with self.assertRaisesMessage(ImportePedidoError, 'RUT'):
            preparar_venta(self.pedido)

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_respuesta_sin_tipo_conserva_numero_sin_inventar_tipo(self, enviar: object) -> None:
        enviar.return_value = {'RespuestaProceso': {'Tipo': 0, 'Datos': [{'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '42'}]}}
        crear_pedido(self.pedido.uuid)
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.inet_estado, self.pedido.inet_numero, self.pedido.inet_tipo_documento),
                         ('creado', '42', ''))

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_factura_pendiente_guarda_atencion_en_lugar_de_folio_cero(self, enviar: object) -> None:
        self._preparar_factura_para_envio()
        enviar.return_value = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_CODIGO', 'DATO': '777'},
            {'NOMBRE': 'DOCUMENTO_ATENCION', 'DATO': '13'},
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '0'},
        ]}}
        crear_pedido(self.pedido.uuid, venta=True)
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.inet_estado, self.pedido.inet_tipo_documento, self.pedido.inet_numero),
                         ('creado', '777', '13'))
        self.assertEqual(enviar.call_count, 1)

    def test_linea_con_descuento_concilia_en_pesos(self) -> None:
        self.pedido.datos = {**self.datos_base, 'items': [{'sku': {'partnerId': '32001210'}, 'amount': 1,
                                      'unit': 59990, 'discount': 5000, 'total': 54990}],
                             'freight': 0, 'total': 54990,
                             'payments': [{'method': 'tarjeta', 'value': 54990}]}
        documento = preparar_documento(self.pedido)
        linea = documento['Detalle']['LineasDetalle'][0]
        self.assertEqual(linea['PrecioLista'], 46210)
        self.assertEqual(linea['TotalLinea'], 46210)
        self.assertEqual({c['ConceptoCodigo']: c['ConceptoValor'] for c in documento['Totales']['ConceptosTotales']}[170], 8780)

    def test_linea_con_multiples_unidades_concilia_al_redondear(self) -> None:
        self.pedido.datos = {**self.datos_base, 'items': [{'sku': {'partnerId': '001'}, 'amount': 3, 'total': 1190}],
                             'freight': 0, 'total': 1190,
                             'payments': [{'method': 'tarjeta', 'value': 1190}]}
        linea = preparar_documento(self.pedido)['Detalle']['LineasDetalle'][0]
        self.assertEqual(linea['PrecioLista'], 333.3333)
        self.assertEqual(linea['TotalLinea'], 1000)

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_error_registra_historial_y_permite_reintento(self, enviar: object) -> None:
        enviar.return_value = {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorDescripcion': 'Producto inexistente'}]}}
        crear_pedido(self.pedido.uuid)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'error')
        self.assertEqual(self.pedido.intentos_inet.get().detalle, 'Producto inexistente')
        crear_pedido(self.pedido.uuid)
        self.assertEqual(enviar.call_count, 2)

    @patch('modulo.informat.services.comercial.insertar_documento', side_effect=ServicioInformatTimeout('timeout'))
    def test_timeout_bloquea_reintento(self, enviar: object) -> None:
        crear_pedido(self.pedido.uuid)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'revision')
        with self.assertRaises(ValueError):
            crear_pedido(self.pedido.uuid)

    def test_api_exige_sesion_y_permiso(self) -> None:
        url = f'/api/v1/pedidos/{self.pedido.uuid}/inet/'
        self.assertEqual(self.client.post(url).status_code, 401)
        usuario = get_user_model().objects.create_user(username='operador')
        self.client.force_login(usuario)
        self.assertEqual(self.client.post(url).status_code, 403)
        usuario.user_permissions.add(Permission.objects.get(codename='change_pedido', content_type__app_label='anymarket'))
        self.client.force_login(get_user_model().objects.get(pk=usuario.pk))
        with patch('modulo.informat.services.comercial.insertar_documento') as enviar:
            respuesta = self.client.post(url)
            self.assertEqual(respuesta.status_code, 409)
            self.assertIn('No se puede determinar', respuesta.json()['error'])
            enviar.assert_not_called()

    def test_fulfillment_no_envia_por_servicio_ni_api(self) -> None:
        self.pedido.datos['fulfillment'] = True
        self.pedido.save(update_fields=['datos'])
        usuario = get_user_model().objects.create_user(username='emisor_full')
        usuario.user_permissions.add(Permission.objects.get(codename='change_pedido', content_type__app_label='anymarket'))
        self.client.force_login(usuario)
        with patch('modulo.informat.services.comercial.insertar_documento') as enviar:
            for venta in (False, True):
                with self.subTest(venta=venta), self.assertRaisesMessage(ValueError, 'fulfillment'):
                    crear_pedido(self.pedido.uuid, venta=venta)
            respuesta = self.client.post(f'/api/v1/pedidos/{self.pedido.uuid}/inet/')
            self.assertEqual(respuesta.status_code, 409)
            self.assertIn('fulfillment', respuesta.json()['error'])
            enviar.assert_not_called()
        self.cliente_existe.assert_not_called()
        self.assertEqual(self.pedido.intentos_inet.count(), 0)

    def test_estado_no_pagado_solo_puede_enviarse_con_debug(self) -> None:
        self.pedido.estado = 'PENDING'
        self.pedido.save(update_fields=['estado'])
        with self.settings(DEBUG=False), patch('modulo.informat.services.comercial.insertar_documento') as enviar:
            with self.assertRaisesMessage(ValueError, 'pedidos pagados pendientes de despacho'):
                crear_pedido(self.pedido.uuid)
            enviar.assert_not_called()
        self.assertEqual(self.pedido.intentos_inet.count(), 0)
        respuesta = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '12345'},
        ]}}
        with self.settings(DEBUG=True), patch(
            'modulo.informat.services.comercial.insertar_documento', return_value=respuesta,
        ) as enviar:
            crear_pedido(self.pedido.uuid)
            enviar.assert_called_once()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'creado')

    def test_api_manual_permite_estado_desactualizado_con_pago_conciliado(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='tienda-prueba', lista_precio=1, forma_pago=7,
            formas_pago={'tarjeta': 7},
        )
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.estado = 'CONNECTION_ERROR'
        self.pedido.datos.update({
            'marketPlace': 'SHOPIFY', 'accountName': 'tienda-prueba', 'marketPlaceNumber': '123',
            'metadata': {'invoiceRequired': 'boleta'},
            'payments': [{'method': 'tarjeta', 'status': 'approved', 'value': 1309}],
        })
        self.pedido.save(update_fields=['estado', 'datos'])
        usuario = get_user_model().objects.create_user(username='emisor_manual')
        usuario.user_permissions.add(Permission.objects.get(
            codename='change_pedido', content_type__app_label='anymarket',
        ))
        self.client.force_login(usuario)
        with self.settings(DEBUG=False), self.assertRaisesMessage(ValueError, 'pagados pendientes de despacho'):
            crear_pedido(self.pedido.uuid, venta=True)
        with self.settings(DEBUG=False), patch(
            'modulo.anymarket.services.inet.validar_cliente_documento',
        ), patch(
            'modulo.anymarket.services.inet.crear_documento',
            return_value=ResultadoComercial('creado', numero='123'),
        ) as enviar:
            respuesta = self.client.post(f'/api/v1/pedidos/{self.pedido.uuid}/inet/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(enviar.call_count, 1)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'creado')

    def test_manual_no_omite_validacion_de_pago_ni_permite_cancelados(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='tienda-prueba', lista_precio=1, forma_pago=7,
            formas_pago={'tarjeta': 7},
        )
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.estado = 'CONNECTION_ERROR'
        self.pedido.datos.update({
            'marketPlace': 'SHOPIFY', 'accountName': 'tienda-prueba', 'marketPlaceNumber': '123',
            'metadata': {'invoiceRequired': 'boleta'},
            'payments': [{'method': 'tarjeta', 'status': 'rejected', 'value': 1309}],
        })
        self.pedido.save(update_fields=['estado', 'datos'])
        with self.settings(DEBUG=False), patch('modulo.anymarket.services.inet.crear_documento') as enviar:
            crear_pedido(self.pedido.uuid, venta=True, manual=True)
            enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'error')
        self.assertIn('pagos', self.pedido.inet_error)
        self.pedido.estado = 'CANCELED'
        self.pedido.save(update_fields=['estado'])
        with self.assertRaisesMessage(ValueError, 'cancelados'):
            crear_pedido(self.pedido.uuid, venta=True, manual=True)
        self.assertEqual(self.pedido.intentos_inet.count(), 1)

    @override_settings(INET_RECAUDACION_EQUIPO='1', INET_RECAUDACION_CAJERO='0', INET_RECAUDACION_FORMA_PAGO='0')
    def test_boleta_usa_maestro_precio_bruto_y_recaudacion(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos.update({'marketPlace': 'SHOPIFY', 'marketPlaceNumber': '123',
                                  'metadata': {'invoiceRequired': 'boleta'}})
        documento = preparar_venta(self.pedido)
        facturacion = documento['Encabezado']['Facturacion']
        self.assertEqual((facturacion['DocumentoOrigen'], facturacion['DocumentoaGenerar']), (0, 756))
        self.assertEqual(facturacion['Equipo'], 1)
        recaudacion = documento['Recaudacion']
        self.assertEqual(recaudacion['Encabezado']['RETotalRecaudacion'], '1309.00')
        self.assertEqual(recaudacion['Encabezado']['REClienteCodigo'], documento['Encabezado']['Cliente']['ClienteCodigo'])
        self.assertEqual(documento['Encabezado']['Cliente']['ClienteCodigo'], '66666666')
        self.assertEqual(documento['Encabezado']['Cliente']['ClienteSecuencia'], 0)
        self.assertEqual(recaudacion['Encabezado']['REClienteCodigo'], '66666666')
        self.assertEqual(recaudacion['Encabezado']['REClienteSecuencia'], 0)
        self.assertEqual(recaudacion['Detalle'][0]['RDCodigo'], 0)
        self.assertEqual(recaudacion['Detalle'][0]['RDMonto'], '1309.00')
        self.assertEqual(documento['Detalle']['LineasDetalle'][0]['TotalLinea'], 1190)
        self.assertEqual(documento['Detalle']['LineasDetalle'][0]['PrecioBruto'], 1190)

    def test_precision_neto_e_iva_de_la_respuesta_inet(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos = {**self.datos_base, 'metadata': {'invoiceRequired': 'boleta'},
                             'marketPlaceNumber': '123',
                             'items': [{'sku': {'partnerId': '32001202'}, 'amount': 1, 'total': 54990}],
                             'freight': 3990, 'total': 58980,
                             'payments': [{'method': 'tarjeta', 'value': 58980}]}
        documento = preparar_venta(self.pedido)
        producto, envio = documento['Detalle']['LineasDetalle']
        self.assertEqual((producto['PrecioNeto'], producto['Iva']), (46210.084, 8779.92))
        self.assertEqual((envio['PrecioNeto'], envio['Iva']), (3352.9412, 637.06))
        totales = {c['ConceptoCodigo']: c['ConceptoValor'] for c in documento['Totales']['ConceptosTotales']}
        self.assertEqual(totales[100], 49563)
        self.assertEqual(totales[160], 49563)
        self.assertEqual(totales[170], 9417)
        self.assertEqual(totales[200], 58980)
        self.assertNotIn(180, totales)

    def test_cupon_agrega_segunda_recaudacion_y_documento_bruto(self) -> None:
        for canal, descuento, bruto, pagado in (
            ('FALABELLA', 3000, 31990, 28990),
            ('MERCADO_LIVRE', 1649, 34639, 32990),
        ):
            with self.subTest(canal=canal):
                ConfiguracionCanalInet.objects.create(
                    canal=canal, lista_precio=1, forma_pago=7, forma_pago_cupon=8,
                    formas_pago={'tarjeta': 7},
                )
                ReglaDocumentoInet.objects.create(
                    tipo='boleta', canal=canal, codigo=756, descripcion='Boleta',
                )
                self.pedido.datos = {
                    'marketPlace': canal, 'metadata': {'invoiceRequired': 'boleta'},
                    'marketPlaceNumber': '123456',
                    'items': [{'sku': {'partnerId': 'SKU-PRUEBA'}, 'amount': 1,
                               'gross': bruto, 'discount': descuento if canal == 'FALABELLA' else 0,
                               'total': pagado if canal == 'FALABELLA' else bruto}],
                    'discount': descuento if canal == 'MERCADO_LIVRE' else 0,
                    'freight': 0, 'total': pagado,
                    'payments': [{'method': 'tarjeta', 'status': 'Pago' if canal == 'FALABELLA' else 'approved',
                                  'value': pagado}],
                }
                documento = preparar_venta(self.pedido)
                linea = documento['Detalle']['LineasDetalle'][0]
                totales = {c['ConceptoCodigo']: c['ConceptoValor']
                           for c in documento['Totales']['ConceptosTotales']}
                recaudacion = documento['Recaudacion']
                self.assertEqual(linea['TotalLinea'], bruto)
                self.assertEqual(totales[200], bruto)
                self.assertEqual(recaudacion['Encabezado']['RETotalRecaudacion'], f'{bruto:.2f}')
                self.assertEqual([(d['RDCodigo'], d['RDMonto']) for d in recaudacion['Detalle']],
                                 [(7, f'{pagado:.2f}'), (8, f'{descuento:.2f}')])

    def test_cupon_sin_configuracion_no_contacta_inet(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='falabella', lista_precio=1, forma_pago=0, formas_pago={'tarjeta': 0},
        )
        ReglaDocumentoInet.objects.create(tipo='boleta', canal='FALABELLA',
                                          codigo=756, descripcion='Boleta')
        self.pedido.datos = {
            'marketPlace': 'FALABELLA', 'metadata': {'invoiceRequired': 'boleta'},
            'marketPlaceNumber': '123',
            'items': [{'sku': {'partnerId': 'SKU'}, 'amount': 1, 'gross': 31990,
                       'discount': 3000, 'total': 28990}],
            'discount': 0, 'freight': 0, 'total': 28990,
            'payments': [{'method': 'tarjeta', 'status': 'Pago', 'value': 28990}],
        }
        self.pedido.save(update_fields=['datos'])
        with patch('modulo.anymarket.services.inet.crear_documento') as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'error')
        self.assertIn('CUPÓN', self.pedido.inet_error)

    def test_factura_redondea_neto_global_antes_de_calcular_iva(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='factura', codigo=775, descripcion='Factura')
        importes = [19990, 3990, 3990, 1990, 4490, 2990, 4490, 11980, 18990]
        self.pedido.datos = {
            **self.datos_base,
            'marketPlaceNumber': '123',
            'metadata': {'invoiceRequired': 'factura', 'buyerDNI': '76.123.456-7',
                         'razon': 'Empresa ficticia', 'giro': 'Comercio'},
            'billingAddress': {'address': 'Calle de prueba', 'neighborhood': 'Comuna',
                               'city': 'Ciudad'},
            'items': [{'sku': {'partnerId': f'PRODUCTO-{numero}'},
                       'amount': 2 if numero == 8 else 1, 'total': importe}
                      for numero, importe in enumerate(importes, 1)],
            'freight': 0, 'total': 72900,
            'payments': [{'method': 'tarjeta', 'value': 72900}],
        }
        documento = preparar_venta(self.pedido)
        lineas = documento['Detalle']['LineasDetalle']
        totales = {concepto['ConceptoCodigo']: concepto['ConceptoValor']
                   for concepto in documento['Totales']['ConceptosTotales']}
        self.assertEqual(sum(linea['TotalLinea'] for linea in lineas), 72900)
        self.assertEqual((totales[100], totales[160], totales[170], totales[200]),
                         (61261, 61261, 11639, 72900))
        self.assertEqual(documento['Encabezado']['Cliente']['ClienteCodigo'], '76123456')
        self.assertEqual(documento['Recaudacion']['Encabezado']['RETotalRecaudacion'], '72900.00')

    def test_api_crea_boleta_y_guarda_tipo_y_numero(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos['metadata'] = {'invoiceRequired': 'boleta'}
        self.pedido.save(update_fields=['datos'])
        usuario = get_user_model().objects.create_user(username='emisor')
        usuario.user_permissions.add(Permission.objects.get(codename='change_pedido', content_type__app_label='anymarket'))
        self.client.force_login(usuario)
        respuesta_inet = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_CODIGO', 'DATO': '756'},
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '123'},
        ]}}
        with patch('modulo.informat.services.comercial.insertar_documento', return_value=respuesta_inet) as enviar:
            respuesta = self.client.post(f'/api/v1/pedidos/{self.pedido.uuid}/inet/')
        self.assertEqual(respuesta.status_code, 200)
        self.cliente_existe.assert_called_once_with('66666666', 0)
        self.assertEqual(respuesta.json()['tipo_documento'], '756')
        self.assertEqual(enviar.call_args.args[0]['Encabezado']['Facturacion']['DocumentoOrigen'], 0)
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.inet_tipo_documento, self.pedido.inet_numero), ('756', '123'))
        intento = self.pedido.intentos_inet.get()
        self.assertNotIn('DocumentoComercial', intento.solicitud_cifrada)
        self.assertNotIn('DOCUMENTO_NUMERO', intento.respuesta_cifrada)
        self.assertEqual(descifrar_mensaje(intento.respuesta_cifrada), respuesta_inet)
        self.assertNotIn('Token', str(descifrar_mensaje(intento.solicitud_cifrada)))
        detalle = self.client.get(f'/api/v1/pedidos/{self.pedido.uuid}/inet/intentos/{intento.uuid}/')
        self.assertEqual(detalle.status_code, 200)
        self.assertEqual(detalle.json()['respuesta'], respuesta_inet)
        self.assertIn('no-store', detalle['Cache-Control'])
        self.client.logout()
        self.assertEqual(self.client.get(f'/api/v1/pedidos/{self.pedido.uuid}/inet/intentos/{intento.uuid}/').status_code, 401)

    def test_cliente_inexistente_permanece_pendiente_y_no_contacta_ws(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos['metadata'] = {'invoiceRequired': 'boleta'}
        self.pedido.save(update_fields=['datos'])
        self.cliente_existe.return_value = False
        with patch('modulo.informat.services.comercial.insertar_documento') as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'pendiente')
        self.assertIn('Créalo manualmente', self.pedido.inet_error)
        self.assertEqual(self.pedido.intentos_inet.get().resultado, 'pendiente')
        self.cliente_existe.return_value = True
        with patch('modulo.informat.services.comercial.insertar_documento', return_value={'RespuestaProceso': {'Tipo': 0, 'Datos': [{'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '123'}]}}) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_called_once()

    def test_fallo_del_maestro_permanece_pendiente_sin_enviar(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos['metadata'] = {'invoiceRequired': 'boleta'}
        self.pedido.save(update_fields=['datos'])
        self.cliente_existe.side_effect = ConsultaClienteError('Maestro no disponible.')
        with patch('modulo.informat.services.comercial.insertar_documento') as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.inet_estado, self.pedido.inet_error), ('pendiente', 'Maestro no disponible.'))

    def test_auditoria_retira_tokens_de_la_respuesta(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos['metadata'] = {'invoiceRequired': 'boleta'}
        self.pedido.save(update_fields=['datos'])
        respuesta = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '123'}], 'Token': 'secreto'}}
        with patch('modulo.informat.services.comercial.insertar_documento', return_value=respuesta):
            crear_pedido(self.pedido.uuid, venta=True)
        guardada = descifrar_mensaje(self.pedido.intentos_inet.get().respuesta_cifrada)
        self.assertNotIn('Token', guardada['RespuestaProceso'])

    def test_factura_usa_cliente_y_codigo_configurado(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='falabella', lista_precio=1, forma_pago=0, formas_pago={'tarjeta': 0},
        )
        ReglaDocumentoInet.objects.create(tipo='factura', codigo=777, descripcion='Factura')
        self.pedido.datos.update({'marketPlace': 'FALABELLA',
            'metadata': {'invoiceRequired': 'factura', 'buyerDNI': '76.123.456-7',
                         'razon': 'Empresa de prueba', 'giro': 'Comercio'},
            'buyer': {'email': 'prueba@example.test'},
            'billingAddress': {'address': 'Calle 123', 'neighborhood': 'Santiago', 'city': 'Santiago'}})
        documento = preparar_venta(self.pedido)
        self.assertEqual(documento['Encabezado']['Facturacion']['DocumentoaGenerar'], 777)
        self.assertEqual(documento['Encabezado']['Cliente']['ClienteCodigo'], '76123456')
        self.assertEqual(documento['Encabezado']['Cliente']['ClienteGiro'], 'Comercio')
        self.assertEqual(documento['Recaudacion']['Encabezado']['REClienteCodigo'], '76123456')

    def _preparar_factura_para_envio(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='falabella', lista_precio=1, forma_pago=0, formas_pago={'tarjeta': 0},
        )
        ReglaDocumentoInet.objects.create(tipo='factura', codigo=777, descripcion='Factura')
        self.pedido.datos.update({
            'marketPlace': 'FALABELLA',
            'metadata': {'invoiceRequired': 'factura', 'buyerDNI': '76.123.456-7',
                         'razon': 'Empresa de prueba', 'giro': 'Comercio'},
            'billingAddress': {'address': 'Calle ficticia 123', 'neighborhood': 'Prueba', 'city': 'Prueba'},
        })
        self.pedido.save(update_fields=['datos'])

    def test_factura_envia_comprador_sin_consultar_maestro(self) -> None:
        self._preparar_factura_para_envio()
        self.cliente_existe.return_value = False
        respuesta = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '123'},
            {'NOMBRE': 'DOCUMENTO_CODIGO', 'DATO': '777'},
        ]}}
        with patch('modulo.informat.services.comercial.insertar_documento', return_value=respuesta) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        self.cliente_existe.assert_not_called()
        cliente = enviar.call_args.args[0]['Encabezado']['Cliente']
        self.assertEqual((cliente['ClienteCodigo'], cliente['ClienteNombre'], cliente['ClienteGiro']),
                         ('76123456', 'Empresa de prueba', 'Comercio'))
        self.assertEqual(cliente['ClienteTelefono'], '000000000')
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'creado')

    def test_factura_contacta_ws_sin_disponibilidad_del_maestro(self) -> None:
        self._preparar_factura_para_envio()
        self.cliente_existe.side_effect = ConsultaClienteError('Maestro no disponible.')
        respuesta = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '123'},
            {'NOMBRE': 'DOCUMENTO_CODIGO', 'DATO': '777'},
        ]}}

        def enviar_sin_validacion(documento: dict[str, Any]) -> dict[str, Any]:
            self.cliente_existe.assert_not_called()
            self.assertEqual(documento['Encabezado']['Cliente']['ClienteCodigo'], '76123456')
            return respuesta

        with patch('modulo.informat.services.comercial.insertar_documento', side_effect=enviar_sin_validacion) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        enviar.assert_called_once()
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.inet_estado, self.pedido.inet_tipo_documento), ('creado', '777'))

    def test_boleta_y_pedido_incluyen_nombre_y_direccion_del_comprador(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos.update({
            'metadata': {'invoiceRequired': 'boleta'},
            'buyer': {'name': 'Cliente ficticio', 'email': 'prueba@example.test'},
            'billingAddress': {'address': 'Calle ficticia 123', 'city': 'Prueba'},
        })
        for preparar in (preparar_venta, preparar_documento):
            with self.subTest(preparar=preparar.__name__):
                cliente = preparar(self.pedido)['Encabezado']['Cliente']
                self.assertEqual(cliente['ClienteCodigo'], '66666666' if preparar == preparar_venta else '85644700')
                self.assertEqual(cliente['ClienteNombre'], 'Cliente ficticio')
                self.assertEqual(cliente['ClienteDireccion'], 'Calle ficticia 123')
                self.assertEqual(cliente['ClienteEmail'], 'prueba@example.test')
                referencias = preparar(self.pedido)['Encabezado']['Referencias']
                resumen = referencias['ObservacionUno']
                self.assertIn('Cliente: Cliente ficticio', resumen)
                self.assertEqual(referencias['ObservacionDos'], 'Calle ficticia 123')
                self.assertEqual(referencias['ClienteReferencia'], f'ANYMARKET-{self.pedido.anymarket_id}')

    @override_settings(INET_RECAUDACION_EQUIPO='invalido', INET_RECAUDACION_CAJERO='0')
    def test_rechaza_configuracion_invalida_de_recaudacion(self) -> None:
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=756, descripcion='Boleta')
        self.pedido.datos['metadata'] = {'invoiceRequired': 'boleta'}
        with self.assertRaises(ImportePedidoError):
            preparar_venta(self.pedido)

    def test_venta_sin_regla_o_factura_incompleta_no_se_envia(self) -> None:
        self.pedido.datos['metadata'] = {'invoiceRequired': 'factura'}
        with self.assertRaises(ImportePedidoError):
            preparar_venta(self.pedido)
        ReglaDocumentoInet.objects.create(tipo='factura', codigo=777, descripcion='Factura')
        with self.assertRaises(ImportePedidoError):
            preparar_venta(self.pedido)
