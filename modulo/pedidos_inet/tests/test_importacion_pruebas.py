from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from modulo.pedidos_inet.management.commands.importar_pruebas_satventas import Command
from modulo.pedidos_inet.models import DetPedidoApi, EncPedidoApi
from modulo.pedidos_inet.services.importacion_pruebas import (
    campos_disponibles, preparar_copia, uuid_importacion,
)


class CopiaPruebasTests(SimpleTestCase):
    def test_copia_retiene_y_elimina_identidad_historial_y_referencias(self) -> None:
        uuid = uuid4()
        pedido, detalles = preparar_copia({
            'id': 42, 'uuid': uuid4(), 'cliente_codigo': 'DATO-FICTICIO',
            'cliente_nombre': 'Nombre ficticio', 'cliente_email': 'prueba@example.invalid',
            'glosa': 'Texto privado ficticio', 'usuario': 'usuario-ficticio',
            'vendedor': 'dato-ficticio', 'despacho_direccion': 'Dirección ficticia',
            'cliente_referencia': 'referencia-original', 'documento_nro': '123',
            'docto_referencia_nro': '456', 'estado': 2, 'estado_envio': 'P',
            'api_json': {'Seguridad': {'Token': 'token-ficticio'}},
            'api_documento_atencion': '789', 'solicitud_cifrada': 'historial',
            'documento_origen': 0, 'documento_a_generar': 771,
            'concepto_codigo_200': 1190,
        }, [{
            'id': 99, 'enc_pedido_id': 42, 'estado_envio': 'P',
            'producto_cliente': 'texto privado', 'nro_linea': 1,
            'producto_ventas': 'SKU-FICTICIO', 'cantidad': 2, 'total_linea': 1000,
        }], uuid=uuid)
        self.assertIsNone(pedido.pk)
        self.assertEqual(pedido.uuid, uuid)
        self.assertEqual(pedido.cliente_codigo, '0')
        self.assertEqual(pedido.cliente_referencia, f'PRUEBA-{uuid}')
        self.assertEqual(pedido.estado_envio, 'R')
        self.assertEqual(pedido.estado, 0)
        self.assertEqual(pedido.cliente_email, '')
        for campo in ('glosa', 'usuario', 'vendedor',
                      'despacho_direccion', 'api_json', 'api_documento_atencion'):
            self.assertIsNone(getattr(pedido, campo))
        self.assertEqual(pedido.documento_nro, '0')
        self.assertEqual(pedido.docto_referencia_nro, '')
        self.assertEqual(pedido.solicitud_cifrada, '')
        self.assertEqual(pedido.documento_origen, 0)
        self.assertEqual(pedido.concepto_codigo_200, 1190)
        self.assertEqual(detalles[0].estado_envio, 'R')
        self.assertIsNone(detalles[0].pk)
        self.assertIsNone(detalles[0].producto_cliente)
        self.assertEqual(detalles[0].producto_ventas, 'SKU-FICTICIO')

    def test_uuid_estable_y_separado_por_origen(self) -> None:
        self.assertEqual(uuid_importacion('origen', 1), uuid_importacion('origen', 1))
        self.assertNotEqual(uuid_importacion('origen', 1), uuid_importacion('otro', 1))
        self.assertNotEqual(uuid_importacion('origen', 1), uuid_importacion('origen', 2))

    def test_copia_completa_conserva_datos_comerciales_no_historial(self) -> None:
        pedido, detalles = preparar_copia({
            'cliente_codigo': 'CLIENTE-FICTICIO', 'cliente_nombre': 'Prueba ficticia',
            'cliente_email': 'prueba@example.invalid', 'vendedor': 'VENDEDOR-FICTICIO',
            'despacho_direccion': 'Dirección ficticia', 'documento_origen': 0,
            'estado': 2, 'estado_envio': 'E', 'cliente_referencia': 'ORIGINAL',
            'api_documento_numero': '123', 'api_json': {'Token': 'no-real'},
            'solicitud_cifrada': 'no-copiar', 'respuesta_cifrada': 'no-copiar',
        }, [{'nro_linea': 1, 'producto_cliente': 'CODIGO-FICTICIO'}],
            uuid=uuid4(), completos=True)
        self.assertEqual(pedido.cliente_codigo, 'CLIENTE-FICTICIO')
        self.assertEqual(pedido.vendedor, 'VENDEDOR-FICTICIO')
        self.assertEqual(pedido.cliente_email, 'prueba@example.invalid')
        self.assertEqual(pedido.despacho_direccion, 'Dirección ficticia')
        self.assertEqual(detalles[0].producto_cliente, 'CODIGO-FICTICIO')
        self.assertEqual(detalles[0].estado_envio, 'R')
        self.assertEqual(pedido.estado_envio, 'R')
        self.assertEqual(pedido.estado, 0)
        self.assertTrue(pedido.cliente_referencia.startswith('PRUEBA-'))
        self.assertIsNone(pedido.api_documento_numero)
        self.assertIsNone(pedido.api_json)
        self.assertEqual(pedido.solicitud_cifrada, '')
        self.assertEqual(pedido.respuesta_cifrada, '')

    def test_columnas_completas_excluyen_tokens_y_resultados(self) -> None:
        self.assertEqual(campos_disponibles(EncPedidoApi, {
            'cliente_codigo', 'vendedor', 'api_json', 'api_documento_atencion',
            'solicitud_cifrada', 'respuesta_cifrada', 'estado_envio', 'uuid',
        }, completos=True), ['cliente_codigo', 'vendedor'])

    def test_consulta_solo_columnas_permitidas(self) -> None:
        self.assertEqual(campos_disponibles(EncPedidoApi, {
            'documento_origen', 'api_json', 'cliente_codigo', 'glosa', 'campo_nuevo',
        }), ['documento_origen'])
        self.assertEqual(campos_disponibles(DetPedidoApi, {
            'nro_linea', 'producto_cliente', 'estado_envio',
        }), ['nro_linea'])

    @override_settings(DEBUG=False)
    def test_rechaza_produccion(self) -> None:
        with self.assertRaisesMessage(CommandError, 'solo está disponible en desarrollo'):
            call_command('importar_pruebas_satventas')

    @override_settings(DEBUG=True)
    def test_escritura_exige_confirmar_destino(self) -> None:
        with self.assertRaisesMessage(CommandError, '--confirmar-desarrollo'):
            call_command('importar_pruebas_satventas', aplicar=True)

    @override_settings(DEBUG=True)
    def test_limite_acotado(self) -> None:
        for limite in (0, 101):
            with self.assertRaisesMessage(CommandError, 'entre 1 y 100'):
                call_command('importar_pruebas_satventas', limite=limite)

    @override_settings(DEBUG=True)
    @patch.dict('os.environ', {
        'APPDB': 'ficticia', 'APPUSER': 'ficticio', 'APPPASSWORD': 'no-real',
        'APPHOST': 'localhost', 'APPPORT': '5432',
    })
    @patch('modulo.pedidos_inet.management.commands.importar_pruebas_satventas.psycopg.connect')
    def test_simulacion_no_escribe_y_origen_solo_lectura(self, conectar: MagicMock) -> None:
        copia = preparar_copia({'documento_origen': 2}, [{'nro_linea': 1}], uuid=uuid4())
        salida = StringIO()
        with patch.object(Command, '_leer_muestra', return_value=[copia]), patch.object(
            EncPedidoApi, 'save', side_effect=AssertionError('No debe escribir'),
        ):
            call_command('importar_pruebas_satventas', stdout=salida)
        self.assertNotIn('options', conectar.call_args.kwargs)
        cursor = conectar.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        self.assertEqual(cursor.execute.call_args_list[0].args, (
            'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY',
        ))
        self.assertEqual(cursor.execute.call_args_list[1].args, (
            "SET LOCAL statement_timeout = '15s'",
        ))
        self.assertIn('Simulación sin escrituras: 1 documentos seleccionados', salida.getvalue())
        self.assertIn('Estado R; sin envío', salida.getvalue())

    def test_muestra_alterna_tipos_y_omite_duplicados_y_sin_detalle(self) -> None:
        cursor = MagicMock()
        cursor.description = [SimpleNamespace(name=nombre) for nombre in (
            'id', 'documento_origen', 'documento_a_generar', 'enc_pedido_id',
            'nro_linea', 'producto_ventas', 'cantidad', 'precio_neto', 'total_linea',
        )]
        cursor.fetchall.side_effect = [
            [{'id': 4, 'documento_origen': 0}, {'id': 2, 'documento_origen': 0}],
            [{'id': 3, 'documento_origen': 2}, {'id': 1, 'documento_origen': 2}],
            [], [{'nro_linea': 1}], [{'nro_linea': 1}],
        ]
        with patch.object(EncPedidoApi.objects, 'filter') as filtrar:
            filtrar.return_value.exists.side_effect = [True, False, False, False]
            copias = Command()._leer_muestra(cursor, 2, 'origen-ficticio')
        self.assertEqual([p.documento_origen for p, _ in copias], [0, 2])
        self.assertTrue(all(p.estado_envio == 'R' for p, _ in copias))

    def test_rechaza_esquema_incompatible(self) -> None:
        cursor = MagicMock()
        cursor.description = [SimpleNamespace(name='id')]
        with self.assertRaisesMessage(CommandError, 'no cumplen el contrato'):
            Command()._leer_muestra(cursor, 10, 'origen-ficticio')

    def test_filtra_documento_en_ambos_origenes_sin_reemplazar_codigo(self) -> None:
        cursor = MagicMock()
        cursor.description = [SimpleNamespace(name=nombre) for nombre in (
            'id', 'documento_origen', 'documento_a_generar', 'enc_pedido_id',
            'nro_linea', 'producto_ventas', 'cantidad', 'precio_neto', 'total_linea',
        )]
        cursor.fetchall.side_effect = [[], []]
        self.assertEqual(Command()._leer_muestra(cursor, 10, 'ficticio', documento=771), [])
        consultas = cursor.execute.call_args_list[2:]
        self.assertEqual(len(consultas), 2)
        for llamada, tipo in zip(consultas, (0, 2)):
            self.assertIn('AND documento_a_generar = %s', llamada.args[0].as_string())
            self.assertEqual(llamada.args[1], (tipo, 771, 100))

    @override_settings(DEBUG=True)
    def test_documento_fuera_de_rango(self) -> None:
        for documento in (0, 1000):
            with self.assertRaisesMessage(CommandError, 'entre 1 y 999'):
                call_command('importar_pruebas_satventas', documento=documento)
