from decimal import Decimal, ROUND_HALF_UP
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


@override_settings(INET_PEDIDO_LISTA='1', INET_RECAUDACION_FORMA_PAGO='0', INET_PEDIDO_VENDEDOR='12345678',
                   INET_PEDIDO_BODEGA='10', INET_PEDIDO_SUCURSAL='1')
class ConfiguracionCanalesTests(TestCase):
    def setUp(self) -> None:
        catalogos = patch(
            'modulo.anymarket.views.configuracion_canales.consultar_catalogos_comerciales',
            return_value={'listas_precio': [{'codigo': 1, 'nombre': 'General'}],
                           'formas_pago': [{'codigo': 0, 'nombre': 'Efectivo'}],
                           'condiciones_venta': [{'codigo': 0, 'nombre': 'Contado'}],
                          'vendedores': [{'codigo': 12345678, 'nombre': 'Vendedor prueba'}],
                          'documentos_boleta': [{'codigo': 720, 'nombre': 'Boleta'}],
                          'documentos_factura': [{'codigo': 775, 'nombre': 'Factura'}]},
        )
        self.catalogos = catalogos.start()
        self.addCleanup(catalogos.stop)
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
        self.assertEqual(listado.json()['generales'], {
            'lista_precio': 1, 'forma_pago': 0, 'condicion_venta': '0',
            'vendedor': 12345678, 'bodega': 10, 'sucursal': 1,
            'producto_despacho': '8030001',
        })
        self.assertEqual(listado.json()['resultados'][0]['uuid'], uuid)
        self.assertNotIn('id', listado.json()['resultados'][0])
        self.assertEqual(self.client.post(f'{self.url}1/', self.datos).status_code, 404)
        self.assertEqual(self.client.post(f'{self.url}{uuid4()}/', self.datos).status_code, 404)
        self.assertEqual(self.client.get(f'{self.url}{uuid}/').status_code, 405)

    def test_configura_forma_pago_cupon_sin_depender_de_forma_heredada(self) -> None:
        datos = {**self.datos, 'forma_pago_cupon': '8'}
        respuesta = self.client.post(self.url, datos)
        self.assertEqual(respuesta.status_code, 201)
        config = ConfiguracionCanalInet.objects.get(uuid=respuesta.json()['uuid'])
        self.assertEqual((config.forma_pago, config.forma_pago_cupon), (7, 8))
        listado = self.client.get(self.url).json()['resultados'][0]
        self.assertEqual(listado['forma_pago_cupon'], 8)
        edicion = self.client.post(f'{self.url}{config.uuid}/', {**self.datos, 'forma_pago_cupon': '9'})
        self.assertEqual(edicion.status_code, 200)
        config.refresh_from_db()
        self.assertEqual((config.forma_pago, config.forma_pago_cupon), (7, 9))
        invalido = self.client.post(f'{self.url}{config.uuid}/',
                                    {**self.datos, 'forma_pago_cupon': '7'})
        self.assertEqual(invalido.status_code, 200)
        config.refresh_from_db()
        self.assertEqual(config.forma_pago_cupon, 7)

    def test_condicion_venta_independiente_de_recaudacion_y_compatible_con_clientes_antiguos(self) -> None:
        respuesta = self.client.post(self.url, {**self.datos, 'condicion_venta': '0'})
        self.assertEqual(respuesta.status_code, 201)
        uuid = respuesta.json()['uuid']
        self.assertEqual(self.client.get(self.url).json()['resultados'][0]['condicion_venta'], 0)
        self.assertEqual(resolver_parametros_canal('shopify').condicion_venta, '0')
        self.assertEqual(self.client.post(f'{self.url}{uuid}/', {
            **self.datos, 'condicion_venta': '22',
        }).status_code, 200)
        self.assertEqual(resolver_parametros_canal('shopify').condicion_venta, '22')
        self.assertEqual(self.client.post(f'{self.url}{uuid}/', self.datos).status_code, 200)
        self.assertEqual(resolver_parametros_canal('shopify').condicion_venta, '22')
        self.assertEqual(self.client.post(f'{self.url}{uuid}/', {
            **self.datos, 'condicion_venta': '',
        }).status_code, 200)
        self.assertIsNone(ConfiguracionCanalInet.objects.get(uuid=uuid).condicion_venta)
        self.assertEqual(resolver_parametros_canal('shopify').condicion_venta, '0')
        with self.settings(INET_PEDIDO_CONDICION='5'):
            self.assertEqual(resolver_parametros_canal('shopify').condicion_venta, '5')
            self.assertEqual(resolver_parametros_canal('otro').condicion_venta, '5')
            ConfiguracionCanalInet.objects.filter(uuid=uuid).update(condicion_venta=0)
            self.assertEqual(resolver_parametros_canal('shopify').condicion_venta, '0')

    def test_boleta_si_falta_tipo_se_configura_sin_activar_otros_canales(self) -> None:
        respuesta = self.client.post(self.url, {**self.datos, 'boleta_si_falta_tipo': 'true'})
        self.assertEqual(respuesta.status_code, 201)
        config = ConfiguracionCanalInet.objects.get(uuid=respuesta.json()['uuid'])
        self.assertTrue(config.boleta_si_falta_tipo)
        self.assertTrue(self.client.get(self.url).json()['resultados'][0]['boleta_si_falta_tipo'])
        # Un cliente anterior que no conoce el campo no desactiva esta política.
        self.assertEqual(self.client.post(f'{self.url}{config.uuid}/', self.datos).status_code, 200)
        config.refresh_from_db()
        self.assertTrue(config.boleta_si_falta_tipo)
        self.assertFalse(ConfiguracionCanalInet.objects.filter(canal='falabella',
                                                                boleta_si_falta_tipo=True).exists())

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

    def test_incluye_maestros_comerciales(self) -> None:
        datos = self.client.get(self.url).json()
        self.assertEqual(datos['listas_precio'], [{'codigo': 1, 'nombre': 'General'}])
        self.assertEqual(datos['formas_pago'], [{'codigo': 0, 'nombre': 'Efectivo'}])
        self.assertEqual(datos['condiciones_venta'], [{'codigo': 0, 'nombre': 'Contado'}])
        self.assertEqual(datos['vendedores'], [{'codigo': 12345678, 'nombre': 'Vendedor prueba'}])
        self.assertEqual(datos['documentos_boleta'][0]['codigo'], 720)
        self.assertEqual(datos['documentos_factura'][0]['codigo'], 775)
        self.assertEqual(datos['aviso_catalogos'], '')

    def test_fallo_erp_conserva_configuraciones_y_no_filtra_error(self) -> None:
        from django.db import DatabaseError

        self.catalogos.side_effect = DatabaseError('detalle privado')
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['listas_precio'], [])
        self.assertTrue(respuesta.json()['aviso_catalogos'])
        self.assertNotContains(respuesta, 'detalle privado')

    def test_lista_guardadas_sin_esperar_maestros_ni_recorrer_pedidos(self) -> None:
        config = ConfiguracionCanalInet.objects.create(canal='shopify', lista_precio=60, forma_pago=7)
        with patch('modulo.anymarket.views.configuracion_canales.con_canal') as consultar_pedidos:
            respuesta = self.client.get(self.url + '?solo_guardadas=1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['resultados'][0]['uuid'], str(config.uuid))
        self.assertEqual(respuesta.json()['total'], 1)
        self.assertNotIn('listas_precio', respuesta.json())
        self.catalogos.assert_not_called()
        consultar_pedidos.assert_not_called()
        self.assertIn('listas_precio', self.client.get(self.url + '?solo_opciones=1').json())

    def test_sin_permiso_no_consulta_maestros(self) -> None:
        self.usuario.user_permissions.clear()
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.catalogos.assert_not_called()

    def test_no_admite_duplicados_incluso_con_mayusculas_y_espacios(self) -> None:
        self.client.post(self.url, self.datos)
        self.assertEqual(self.client.post(self.url, {**self.datos, 'canal': 'shopify'}).status_code, 400)
        self.assertEqual(ConfiguracionCanalInet.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConfiguracionCanalInet.objects.create(canal='SHOPIFY', lista_precio=1, forma_pago=0)

    def test_valida_codigos_y_canal_en_servidor(self) -> None:
        for campos in ({'lista_precio': '0'}, {'lista_precio': '10000'}, {'lista_precio': '1.5'},
                        {'forma_pago': '-1'}, {'forma_pago': '10000'}, {'forma_pago': 'abc'},
                        {'condicion_venta': '-1'}, {'condicion_venta': '10000'},
                        {'condicion_venta': 'abc'}, {'condicion_venta': '1.5'},
                       {'canal': ' '}, {'canal': 'x' * 101}, {'vendedor': '-1'},
                       {'vendedor': '1000000000000'}, {'vendedor': '1.5'}, {'vendedor': 'abc'},
                       {'documento_boleta': '0'}, {'documento_factura': '1000'},
                       {'documento_boleta': 'abc'}, {'documento_factura': '1.5'},
                        {'bodega': '0'}, {'bodega': '100000'}, {'bodega': 'abc'},
                        {'modo_cliente': 'invalido'}, {'producto_despacho': 'x' * 31},
                        {'producto_despacho': 'codigo no valido'}):
            with self.subTest(campos=campos):
                self.assertEqual(self.client.post(self.url, {**self.datos, **campos}).status_code, 400)
        self.assertEqual(ConfiguracionCanalInet.objects.count(), 0)

    def test_guarda_y_limpia_vendedor_opcional(self) -> None:
        respuesta = self.client.post(self.url, {**self.datos, 'vendedor': '87654321'})
        self.assertEqual(respuesta.status_code, 201)
        uuid = respuesta.json()['uuid']
        self.assertEqual(self.client.get(self.url).json()['resultados'][0]['vendedor'], 87654321)
        self.assertEqual(resolver_parametros_canal('shopify').vendedor, 87654321)
        self.assertEqual(self.client.post(f'{self.url}{uuid}/', {**self.datos, 'vendedor': ''}).status_code, 200)
        self.assertIsNone(ConfiguracionCanalInet.objects.get(uuid=uuid).vendedor)
        self.assertEqual(resolver_parametros_canal('shopify').vendedor, 12345678)

    def test_guarda_y_limpia_documentos_opcionales(self) -> None:
        respuesta = self.client.post(self.url, {
            **self.datos, 'documento_boleta': '720', 'documento_factura': '775',
        })
        self.assertEqual(respuesta.status_code, 201)
        uuid = respuesta.json()['uuid']
        fila = self.client.get(self.url).json()['resultados'][0]
        self.assertEqual((fila['documento_boleta'], fila['documento_factura']), (720, 775))
        self.assertEqual(self.client.post(f'{self.url}{uuid}/', {
            **self.datos, 'documento_boleta': '', 'documento_factura': '',
        }).status_code, 200)
        config = ConfiguracionCanalInet.objects.get(uuid=uuid)
        self.assertIsNone(config.documento_boleta)
        self.assertIsNone(config.documento_factura)

    def test_configura_despacho_y_modo_cliente_por_canal(self) -> None:
        respuesta = self.client.post(self.url, {
            **self.datos, 'producto_despacho': 'COD-ENVIO', 'modo_cliente': 'api',
        })
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(self.client.get(self.url).json()['resultados'][0]['modo_cliente'], 'api')
        parametros = resolver_parametros_canal('shopify')
        self.assertEqual((parametros.producto_despacho, parametros.modo_cliente), ('COD-ENVIO', 'api'))
        self.assertEqual(self.client.post(f"{self.url}{respuesta.json()['uuid']}/", {
            **self.datos, 'producto_despacho': '', 'modo_cliente': 'generico',
        }).status_code, 200)
        parametros = resolver_parametros_canal('shopify')
        self.assertEqual((parametros.producto_despacho, parametros.modo_cliente), ('8030001', 'generico'))

    def test_bodega_deriva_sucursal_en_servidor_y_se_puede_limpiar(self) -> None:
        with patch('modulo.anymarket.forms.configuracion_canales.sucursal_para_bodega', return_value=2) as consulta:
            respuesta = self.client.post(self.url, {**self.datos, 'bodega': '5', 'sucursal': '99'})
        self.assertEqual(respuesta.status_code, 201)
        consulta.assert_called_once_with(5, 1)
        fila = self.client.get(self.url).json()['resultados'][0]
        self.assertEqual((fila['bodega'], fila['sucursal']), (5, 2))
        parametros = resolver_parametros_canal('shopify')
        self.assertEqual((parametros.bodega, parametros.sucursal), (5, 2))
        self.assertEqual(self.client.post(f"{self.url}{fila['uuid']}/", {
            **self.datos, 'bodega': '',
        }).status_code, 200)
        config = ConfiguracionCanalInet.objects.get(uuid=fila['uuid'])
        self.assertIsNone(config.bodega)
        self.assertIsNone(config.sucursal)
        parametros = resolver_parametros_canal('shopify')
        self.assertEqual((parametros.bodega, parametros.sucursal), (10, 1))

    def test_bodega_incompatible_o_erp_caido_no_guarda(self) -> None:
        from django.db import DatabaseError

        for error in (ValueError('Lista de otra sucursal.'), DatabaseError('detalle privado')):
            with self.subTest(error=type(error).__name__), patch(
                'modulo.anymarket.forms.configuracion_canales.sucursal_para_bodega', side_effect=error,
            ):
                respuesta = self.client.post(self.url, {**self.datos, 'bodega': '5'})
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn('bodega', respuesta.json()['errores'])
                self.assertNotEqual(respuesta.json()['error'], 'Revisa los datos de la configuración.')
                self.assertNotContains(respuesta, 'detalle privado', status_code=400)
        self.assertEqual(ConfiguracionCanalInet.objects.count(), 0)

    def test_vendedor_general_canal_inactivo_y_aislamiento(self) -> None:
        ConfiguracionCanalInet.objects.create(canal='shopify', lista_precio=1, forma_pago=0,
                                             vendedor=87654321, activa=False)
        self.assertEqual(resolver_parametros_canal('shopify').vendedor, 12345678)
        self.assertEqual(resolver_parametros_canal('otro').vendedor, 12345678)
        with self.settings(INET_PEDIDO_VENDEDOR='invalido'):
            from ..services.importes_inet import ImportePedidoError

            with self.assertRaises(ImportePedidoError):
                resolver_parametros_canal('otro')

    def test_restricciones_de_codigos_en_base_de_datos(self) -> None:
        for datos in ({'lista_precio': 0, 'forma_pago': 0}, {'lista_precio': 1, 'forma_pago': 10000},
                       {'lista_precio': 1, 'forma_pago': 0, 'condicion_venta': 10000},
                       {'lista_precio': 1, 'forma_pago': 0, 'vendedor': 1000000000000},
                      {'lista_precio': 1, 'forma_pago': 0, 'documento_boleta': 0},
                      {'lista_precio': 1, 'forma_pago': 0, 'documento_factura': 1000},
                      {'lista_precio': 1, 'forma_pago': 0, 'bodega': 5},
                      {'lista_precio': 1, 'forma_pago': 0, 'sucursal': 2}):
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
        Pedido.objects.create(anymarket_id=1, creado_en=timezone.now(), estado='PAID_WAITING_SHIP',
                              datos={'marketPlace': 'SHOPIFY', 'accountName': 'c52434-09'})
        datos = self.client.get(self.url + '?pagina=2').json()
        self.assertEqual((datos['pagina'], datos['paginas'], len(datos['resultados'])), (2, 2, 1))
        self.assertEqual(datos['canales'], ['c52434-09'])
        self.assertEqual(datos['nombres_canales'], {'c52434-09': 'YAKU'})


@override_settings(INET_PEDIDO_LISTA='1', INET_RECAUDACION_FORMA_PAGO='0',
                   INET_RECAUDACION_EQUIPO='1', INET_RECAUDACION_CAJERO='0', INET_PEDIDO_VENDEDOR='12345678')
class EnviosPorCanalTests(TestCase):
    def setUp(self) -> None:
        self.config = ConfiguracionCanalInet.objects.create(
            canal='shopify', lista_precio=60, forma_pago=7, formas_pago={'tarjeta': 7},
        )
        ConfiguracionCanalInet.objects.create(
            canal='otro', lista_precio=1, forma_pago=0, formas_pago={'tarjeta': 0},
        )
        ReglaDocumentoInet.objects.create(tipo='boleta', codigo=758, descripcion='Prueba')
        self.pedido = Pedido.objects.create(anymarket_id=12, creado_en=timezone.now(), estado='PAID_WAITING_SHIP', datos={
            'marketPlace': 'SHOPIFY', 'accountName': 'shopify', 'marketPlaceNumber': '12',
            'metadata': {'invoiceRequired': 'boleta'},
            'items': [{'sku': {'partnerId': 'SKU-FICTICIO'}, 'amount': 1, 'total': 1190}],
            'freight': 0, 'total': 1190,
            'payments': [{'method': 'tarjeta', 'status': 'approved', 'value': 1190}],
        })

    def test_mercado_libre_iva_medio_peso_concilia_con_concepto_170(self) -> None:
        ConfiguracionCanalInet.objects.create(
            canal='mercado_livre', lista_precio=1, forma_pago=7,
            formas_pago={'tarjeta': 7},
        )
        ReglaDocumentoInet.objects.create(
            tipo='boleta', canal='mercado_livre', codigo=756, descripcion='Boleta',
        )
        self.pedido.datos = {
            'marketPlace': 'MERCADO_LIVRE', 'marketPlaceNumber': '123456',
            'metadata': {'invoiceRequired': 'boleta'},
            'items': [
                {'sku': {'partnerId': f'SKU-{numero}'}, 'amount': 1, 'total': valor}
                for numero, valor in enumerate((6990, 8990, 990), 1)
            ],
            'freight': 0, 'total': 16970,
            'payments': [{'method': 'tarjeta', 'status': 'approved', 'value': 16970}],
        }
        documento = preparar_venta(self.pedido)
        conceptos = {
            item['ConceptoCodigo']: item['ConceptoValor']
            for item in documento['Totales']['ConceptosTotales']
        }
        self.assertEqual(sum(item['Iva'] for item in documento['Detalle']['LineasDetalle']), 2709.5)
        self.assertEqual((conceptos[100], conceptos[160], conceptos[170], conceptos[200]),
                         (14260, 14260, 2710, 16970))
        neto_lineas = sum(
            Decimal(str(linea['PrecioNeto'])) * Decimal(str(linea['Cantidad']))
            for linea in documento['Detalle']['LineasDetalle']
        )
        self.assertEqual(neto_lineas.quantize(Decimal('1'), rounding=ROUND_HALF_UP),
                         Decimal(str(conceptos[100])))
        self.assertEqual(sum(linea['TotalLinea'] for linea in documento['Detalle']['LineasDetalle']),
                         conceptos[200])

    def test_usa_lista_y_forma_de_pago_del_canal_sin_cambiar_importes(self) -> None:
        self.config.vendedor = 87654321
        self.config.save(update_fields=['vendedor'])
        documento = preparar_venta(self.pedido)
        self.assertEqual(documento['Encabezado']['Facturacion']['Vendedor'], 87654321)
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Facturacion']['Vendedor'], 87654321)
        self.assertEqual(documento['Encabezado']['Facturacion']['ListaPrecio'], 60)
        self.assertEqual(documento['Recaudacion']['Detalle'][0]['RDCodigo'], 7)
        self.assertEqual(documento['Detalle']['LineasDetalle'][0]['TotalLinea'], 1190)
        self.assertEqual(preparar_documento(self.pedido)['Encabezado']['Facturacion']['ListaPrecio'], 60)
        self.pedido.datos['marketPlace'] = 'OTRO'
        generales = preparar_venta(self.pedido)
        self.assertEqual(generales['Encabezado']['Facturacion']['ListaPrecio'], 1)
        self.assertEqual(generales['Recaudacion']['Detalle'][0]['RDCodigo'], 0)
        self.assertEqual(generales['Encabezado']['Facturacion']['Vendedor'], 12345678)

    def test_bodega_y_sucursal_en_pedidos_y_ventas(self) -> None:
        self.config.bodega, self.config.sucursal = 5, 2
        self.config.save(update_fields=['bodega', 'sucursal'])
        for preparar in (preparar_documento, preparar_venta):
            with self.subTest(preparar=preparar.__name__):
                facturacion = preparar(self.pedido)['Encabezado']['Facturacion']
                self.assertEqual((facturacion['BodegaSalida'], facturacion['Sucursal']), (5, 2))

    def test_condicion_por_canal_en_pedido_y_venta_sin_cambiar_recaudacion(self) -> None:
        self.config.canal = 'mercado_livre'
        self.config.formas_pago = {'tarjeta': 7}
        self.config.condicion_venta = 22
        self.config.save(update_fields=['canal', 'formas_pago', 'condicion_venta'])
        self.pedido.datos.update({
            'marketPlace': 'mercado_livre',
            'payments': [{'method': 'tarjeta', 'status': 'approved', 'value': 1190}],
        })
        for preparar in (preparar_documento, preparar_venta):
            with self.subTest(preparar=preparar.__name__):
                self.assertEqual(preparar(self.pedido)['Encabezado']['Facturacion']['CondicionVenta'], '22')
        self.assertEqual(preparar_venta(self.pedido)['Recaudacion']['Detalle'][0]['RDCodigo'], 7)
        self.config.activa = False
        self.config.save(update_fields=['activa'])
        self.assertEqual(resolver_parametros_canal('mercado_livre').condicion_venta, '0')

    def test_despacho_y_cliente_aislados_por_canal_en_pedido_y_venta(self) -> None:
        self.pedido.datos.update({
            'freight': 119, 'total': 1309,
            'payments': [{'method': 'tarjeta', 'status': 'approved', 'value': 1309}],
            'buyer': {'document': '12.345.678-5', 'name': 'Comprador prueba'},
            'billingAddress': {'address': 'Calle prueba', 'neighborhood': 'Comuna',
                               'city': 'Ciudad'},
            'metadata': {'invoiceRequired': 'boleta', 'giro': 'Comercio'},
        })
        self.config.producto_despacho = 'ENVIO-1'
        self.config.modo_cliente = 'api'
        self.config.save(update_fields=['producto_despacho', 'modo_cliente'])
        for preparar in (preparar_documento, preparar_venta):
            with self.subTest(preparar=preparar.__name__):
                documento = preparar(self.pedido)
                self.assertEqual(documento['Detalle']['LineasDetalle'][-1]['ProductoVentas'], 'ENVIO-1')
                self.assertEqual(documento['Encabezado']['Cliente']['ClienteCodigo'], '12345678')
                if preparar == preparar_venta:
                    self.assertEqual(documento['Recaudacion']['Encabezado']['REClienteCodigo'], '12345678')
        self.config.modo_cliente = 'generico'
        self.config.save(update_fields=['modo_cliente'])
        self.assertEqual(preparar_venta(self.pedido)['Encabezado']['Cliente']['ClienteCodigo'], '66666666')
        self.pedido.datos['metadata']['invoiceRequired'] = 'factura'
        self.config.documento_factura = 775
        self.config.save(update_fields=['documento_factura'])
        factura = preparar_venta(self.pedido)
        self.assertEqual(factura['Encabezado']['Cliente']['ClienteCodigo'], '12345678')
        self.assertEqual(factura['Recaudacion']['Encabezado']['REClienteCodigo'], '12345678')
        self.pedido.datos['metadata']['invoiceRequired'] = 'boleta'
        self.pedido.datos['marketPlace'] = 'otro'
        self.assertEqual(preparar_venta(self.pedido)['Detalle']['LineasDetalle'][-1]['ProductoVentas'], '8030001')

    def test_api_no_exige_maestro_previo_pero_si_datos_completos(self) -> None:
        self.config.modo_cliente = 'api'
        self.config.save(update_fields=['modo_cliente'])
        with patch('modulo.anymarket.services.inet.validar_cliente_documento') as verificar, patch(
            'modulo.anymarket.services.inet.crear_documento',
        ) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        verificar.assert_not_called()
        enviar.assert_not_called()
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.inet_estado, 'error')
        self.pedido.datos.update({
            'buyer': {'document': '12.345.678-5', 'name': 'Comprador ficticio'},
            'billingAddress': {'address': 'Calle ficticia', 'neighborhood': 'Prueba', 'city': 'Prueba'},
            'metadata': {'invoiceRequired': 'boleta', 'giro': 'Comercio'},
        })
        self.pedido.save(update_fields=['datos'])
        from modulo.informat.services.comercial import ResultadoComercial
        with patch('modulo.anymarket.services.inet.validar_cliente_documento') as verificar, patch(
            'modulo.anymarket.services.inet.crear_documento',
            return_value=ResultadoComercial('creado', numero='123'),
        ) as enviar:
            crear_pedido(self.pedido.uuid, venta=True)
        verificar.assert_not_called()
        self.assertEqual(enviar.call_args.args[0]['Encabezado']['Cliente']['ClienteCodigo'], '12345678')

    def test_factura_siempre_envia_comprador_independiente_del_modo(self) -> None:
        from modulo.informat.services.comercial import ResultadoComercial

        self.config.documento_factura = 775
        self.pedido.datos.update({
            'metadata': {'invoiceRequired': 'factura', 'buyerDNI': '12.345.678-5',
                         'razon': 'Empresa ficticia', 'giro': 'Comercio'},
            'billingAddress': {'address': 'Calle ficticia', 'neighborhood': 'Comuna', 'city': 'Ciudad'},
        })
        for modo in ('actual', 'generico', 'api'):
            with self.subTest(modo=modo):
                self.config.modo_cliente = modo
                self.config.save(update_fields=['documento_factura', 'modo_cliente'])
                self.pedido.inet_estado = 'pendiente'
                self.pedido.save(update_fields=['inet_estado', 'datos'])
                with patch('modulo.anymarket.services.inet.validar_cliente_documento') as verificar, patch(
                    'modulo.anymarket.services.inet.crear_documento',
                    return_value=ResultadoComercial('creado', numero='123'),
                ) as enviar:
                    crear_pedido(self.pedido.uuid, venta=True)
                verificar.assert_not_called()
                cliente = enviar.call_args.args[0]['Encabezado']['Cliente']
                self.assertEqual(cliente['ClienteCodigo'], '12345678')
                self.assertEqual(cliente['ClienteNombre'], 'Empresa ficticia')

    def test_documentos_del_canal_tienen_prioridad_y_vacios_conservan_reglas(self) -> None:
        self.config.documento_boleta = 720
        self.config.documento_factura = 775
        self.config.save(update_fields=['documento_boleta', 'documento_factura'])
        self.assertEqual(preparar_venta(self.pedido)['Encabezado']['Facturacion']['DocumentoaGenerar'], 720)
        self.pedido.datos.update({
            'metadata': {'invoiceRequired': 'factura', 'buyerDNI': '12345678-5',
                         'razon': 'Cliente ficticio', 'giro': 'Prueba'},
            'billingAddress': {'address': 'Dirección ficticia', 'neighborhood': 'Prueba', 'city': 'Prueba'},
        })
        self.assertEqual(preparar_venta(self.pedido)['Encabezado']['Facturacion']['DocumentoaGenerar'], 775)
        self.pedido.datos['metadata'] = {'invoiceRequired': 'boleta'}
        self.config.documento_boleta = None
        self.config.save(update_fields=['documento_boleta'])
        self.assertEqual(preparar_venta(self.pedido)['Encabezado']['Facturacion']['DocumentoaGenerar'], 758)
        self.config.activa = False
        self.config.save(update_fields=['activa'])
        self.assertIsNone(resolver_parametros_canal('shopify').documento_factura)
        self.assertIsNone(resolver_parametros_canal('otro').documento_factura)

    def test_cambiar_configuracion_no_reescribe_solicitud_guardada(self) -> None:
        with patch('modulo.anymarket.services.inet.validar_cliente_documento'), patch(
            'modulo.informat.services.comercial.insertar_documento',
            return_value={'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorCodigo': 3, 'ErrorDescripcion': 'Rechazo ficticio'}]}},
        ):
            crear_pedido(self.pedido.uuid, venta=True)
        intento = self.pedido.intentos_inet.get()
        original = intento.solicitud_cifrada
        self.config.lista_precio, self.config.forma_pago, self.config.vendedor = 80, 8, 87654321
        self.config.formas_pago = {'tarjeta': 8}
        self.config.save(update_fields=['lista_precio', 'forma_pago', 'vendedor', 'formas_pago'])
        intento.refresh_from_db()
        self.assertEqual(intento.solicitud_cifrada, original)
        documento = descifrar_mensaje(original)['DocumentoComercial']
        self.assertEqual(documento['Encabezado']['Facturacion']['ListaPrecio'], 60)
        self.assertEqual(documento['Recaudacion']['Detalle'][0]['RDCodigo'], 7)
        self.assertEqual(documento['Encabezado']['Facturacion']['Vendedor'], 12345678)
        self.assertEqual(preparar_venta(self.pedido)['Recaudacion']['Detalle'][0]['RDCodigo'], 8)
