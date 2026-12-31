from django.test import SimpleTestCase, override_settings

from ..services.cliente_documento import observaciones_cliente, preparar_cliente
from ..services.importes_inet import ImportePedidoError


@override_settings(INET_PEDIDO_CLIENTE='85644700')
class ClienteDocumentoTests(SimpleTestCase):
    def setUp(self) -> None:
        self.datos = {
            'buyer': {'name': ' Cliente de prueba ', 'document': '12.345.678-5',
                      'email': 'cliente@example.test', 'phone': '912345678'},
            'billingAddress': {'address': 'Calle ficticia 123', 'city': 'Prueba',
                               'neighborhood': 'Comuna prueba'},
            'metadata': {'giro': 'Comercio ficticio'},
        }

    def test_boleta_agrega_datos_sin_reemplazar_codigo_generico(self) -> None:
        cliente = preparar_cliente(self.datos, tipo='boleta')
        self.assertEqual(cliente, {
            'ClienteCodigo': '66666666', 'ClienteSecuencia': 0,
            'ClienteNombre': 'Cliente de prueba', 'ClienteGiro': 'Comercio ficticio',
            'ClienteDireccion': 'Calle ficticia 123', 'ClienteComuna': 'Comuna prueba',
            'ClienteCiudad': 'Prueba', 'ClienteEmail': 'cliente@example.test',
            'ClienteTelefono': '912345678',
        })

    def test_factura_rut_sin_dv_y_datos_obligatorios(self) -> None:
        self.assertEqual(preparar_cliente(self.datos, tipo='factura')['ClienteCodigo'], '12345678')
        self.assertEqual(preparar_cliente(self.datos, tipo='factura', modo='generico')['ClienteCodigo'], '12345678')
        for clave in ('buyer', 'billingAddress', 'metadata'):
            with self.subTest(clave=clave):
                datos = {**self.datos, clave: {}}
                with self.assertRaises(ImportePedidoError):
                    preparar_cliente(datos, tipo='factura')

    def test_telefono_por_defecto_solo_al_enviar_comprador_por_api(self) -> None:
        datos = {**self.datos, 'buyer': {**self.datos['buyer'], 'phone': ''}}
        for tipo, modo in (('factura', 'actual'), ('factura', 'generico'),
                           ('boleta', 'api'), ('pedido', 'api')):
            with self.subTest(tipo=tipo, modo=modo):
                cliente = preparar_cliente(datos, tipo=tipo, modo=modo)
                self.assertEqual(cliente['ClienteTelefono'], '000000000')
                observaciones = observaciones_cliente(datos, cliente)
                self.assertNotIn('Tel.: 000000000', ''.join(observaciones.values()))
        self.assertNotIn('ClienteTelefono', preparar_cliente(datos, tipo='boleta'))
        self.assertNotIn('ClienteTelefono', preparar_cliente(datos, tipo='pedido'))
        self.assertEqual(preparar_cliente(self.datos, tipo='factura')['ClienteTelefono'], '912345678')
        datos['buyer']['phone'] = 'x' * 11
        self.assertEqual(preparar_cliente(datos, tipo='factura')['ClienteTelefono'], '000000000')

    def test_fallback_despacho_solo_para_boleta(self) -> None:
        datos = {'buyer': {'name': 'Prueba'}, 'shippingAddress': {'street': 'Dirección ficticia', 'city': 'Prueba'}}
        self.assertEqual(preparar_cliente(datos)['ClienteDireccion'], 'Dirección ficticia')
        with self.assertRaises(ImportePedidoError):
            preparar_cliente(datos, tipo='factura')

    def test_boleta_siempre_usa_cliente_fijo_independiente_del_entorno_y_comprador(self) -> None:
        for general in ('11111111', '99999999'):
            with self.subTest(general=general), self.settings(INET_PEDIDO_CLIENTE=general):
                self.assertEqual(preparar_cliente(self.datos, tipo='boleta')['ClienteCodigo'], '66666666')
                self.assertEqual(preparar_cliente(self.datos)['ClienteCodigo'], general)
                self.assertEqual(preparar_cliente(self.datos, tipo='factura')['ClienteCodigo'], '12345678')

    def test_campos_opcionales_invalidos_no_se_envian_y_no_inventa_datos(self) -> None:
        for datos in ({}, {'buyer': [], 'billingAddress': 'invalido', 'metadata': None},
                      {'buyer': {'email': 'invalido', 'phone': 'x' * 11}}):
            self.assertEqual(preparar_cliente(datos), {'ClienteCodigo': '85644700', 'ClienteSecuencia': 0})

    def test_limites_no_truncan_datos_ni_exponen_valores(self) -> None:
        self.datos['buyer']['name'] = 'x' * 101
        with self.assertRaisesMessage(ImportePedidoError, 'ClienteNombre supera el máximo'):
            preparar_cliente(self.datos)

    def test_direccion_larga_se_ajusta_sin_modificar_datos_originales(self) -> None:
        original = '  ' + 'Calle muy larga ' * 6 + '  1234  '
        self.datos['billingAddress']['address'] = original
        for tipo in ('boleta', 'factura'):
            with self.subTest(tipo=tipo):
                direccion = preparar_cliente(self.datos, tipo=tipo)['ClienteDireccion']
                self.assertLessEqual(len(direccion), 70)
                self.assertTrue(direccion.endswith('...'))
                self.assertNotIn('  ', direccion)
                self.assertEqual(self.datos['billingAddress']['address'], original)

    def test_direccion_en_limite_y_espacios_redundantes(self) -> None:
        self.datos['billingAddress']['address'] = 'x' * 70
        self.assertEqual(preparar_cliente(self.datos)['ClienteDireccion'], 'x' * 70)
        self.datos['billingAddress']['address'] = 'Calle  123\n Depto   4'
        self.assertEqual(preparar_cliente(self.datos)['ClienteDireccion'], 'Calle 123 Depto 4')

    def test_comuna_larga_se_abrevia_sin_cambiar_el_dato_original(self) -> None:
        original = '  San   Pedro de la Paz  '
        self.datos['billingAddress']['neighborhood'] = original
        for tipo in ('boleta', 'factura'):
            with self.subTest(tipo=tipo):
                comuna = preparar_cliente(self.datos, tipo=tipo)['ClienteComuna']
                self.assertLessEqual(len(comuna), 15)
                self.assertTrue(comuna.endswith('...'))
                self.assertEqual(self.datos['billingAddress']['neighborhood'], original)

    def test_comuna_en_limite_y_espacios_redundantes(self) -> None:
        self.datos['billingAddress']['neighborhood'] = 'x' * 15
        self.assertEqual(preparar_cliente(self.datos)['ClienteComuna'], 'x' * 15)
        self.datos['billingAddress']['neighborhood'] = '  San   Pedro '
        self.assertEqual(preparar_cliente(self.datos)['ClienteComuna'], 'San Pedro')

    def test_giro_largo_se_abrevia_para_factura_sin_cambiar_el_original(self) -> None:
        original = '  Comercio   mayorista y minorista de artículos para el hogar  ' * 2
        self.datos['metadata']['giro'] = original
        for tipo in ('factura', 'boleta', 'pedido'):
            with self.subTest(tipo=tipo):
                giro = preparar_cliente(self.datos, tipo=tipo)['ClienteGiro']
                self.assertLessEqual(len(giro), 80)
                self.assertTrue(giro.endswith('...'))
                self.assertNotIn('  ', giro)
                self.assertEqual(self.datos['metadata']['giro'], original)

    def test_giro_en_limite_no_se_abrevia(self) -> None:
        self.datos['metadata']['giro'] = 'G' * 80
        self.assertEqual(preparar_cliente(self.datos, tipo='factura')['ClienteGiro'], 'G' * 80)

    def test_observaciones_resumen_datos_del_comprador_y_respetan_limites(self) -> None:
        cliente = preparar_cliente(self.datos)
        original = cliente.copy()
        observaciones = observaciones_cliente(self.datos, cliente)
        resumen = observaciones['ObservacionUno'] + observaciones['ObservacionDos']
        self.assertTrue(resumen.startswith('RUT: 12345678-5 | Cliente: Cliente de prueba'))
        self.assertIn('Dir.: Calle ficticia 123', resumen)
        self.assertNotIn('Email:', resumen)
        self.assertNotIn('Tel.:', resumen)
        self.assertTrue(all(len(valor) <= 80 for valor in observaciones.values()))
        self.assertEqual(cliente, original)

    def test_contacto_solo_se_agrega_a_observacion_uno_si_cabe(self) -> None:
        cliente = {
            'ClienteNombre': 'Ana Pérez',
            'ClienteEmail': 'ana@example.test',
            'ClienteTelefono': '912345678',
        }
        observaciones = observaciones_cliente({}, cliente)
        self.assertIn('Email: ana@example.test', observaciones['ObservacionUno'])
        self.assertIn('Tel.: 912345678', observaciones['ObservacionUno'])
        self.assertNotIn('ObservacionDos', observaciones)
        self.assertEqual(
            observaciones_cliente({}, {'ClienteEmail': 'ana@example.test'}),
            {'ObservacionUno': 'Email: ana@example.test'},
        )

    def test_contacto_no_pasa_a_observacion_dos_si_la_uno_esta_llena(self) -> None:
        observaciones = observaciones_cliente({}, {
            'ClienteNombre': 'N' * 78,
            'ClienteEmail': 'ana@example.test',
            'ClienteTelefono': '912345678',
        })
        self.assertIn('ObservacionDos', observaciones)
        self.assertNotIn('Email:', ''.join(observaciones.values()))
        self.assertNotIn('Tel.:', ''.join(observaciones.values()))

    def test_observaciones_sin_datos_no_copian_cliente_generico(self) -> None:
        self.assertEqual(observaciones_cliente({}, preparar_cliente({})), {})
        self.assertEqual(observaciones_cliente({'buyer': []}, {}), {})
        self.assertEqual(observaciones_cliente({'buyer': {'document': 'invalido'}}, {}), {})

    def test_observacion_corta_normaliza_espacios_y_no_inventa_segundo_campo(self) -> None:
        cliente = {'ClienteNombre': 'Prueba\n  cliente', 'ClienteEmail': 'prueba@example.test'}
        self.assertEqual(observaciones_cliente({}, cliente), {
            'ObservacionUno': 'Cliente: Prueba cliente | Email: prueba@example.test',
        })

    def test_observaciones_en_limites_exactos(self) -> None:
        for longitud in (80, 81, 160, 161):
            with self.subTest(longitud=longitud):
                observaciones = observaciones_cliente({}, {'ClienteNombre': 'x' * (longitud - 9)})
                resumen = ''.join(observaciones.values())
                self.assertEqual(len(resumen), min(longitud, 160))
                self.assertEqual(resumen.endswith('…'), longitud > 160)
