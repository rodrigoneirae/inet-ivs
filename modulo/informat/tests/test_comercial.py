from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from ..services.comercial import crear_documento, insertar_documento
from ..services import ServicioInformatError, ServicioInformatTimeout


@override_settings(URLTOKEN='https://ssi.example', EMPRUT='empresa', CONID='conexion',
                   APLID='aplicacion', WSCOMERCIAL='comercial',
                   URL_WSCOMERCIAL='https://inet.example/comercial')
class DocumentoComercialTests(SimpleTestCase):
    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_servicio_global_conserva_respuesta_y_numero(self, enviar: MagicMock) -> None:
        respuesta = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '42'},
            {'NOMBRE': 'DOCUMENTO_ATENCION', 'DATO': '13'},
            {'NOMBRE': 'DOCUMENTO_CODIGO', 'DATO': '777'}]}}
        enviar.return_value = respuesta
        resultado = crear_documento({'Encabezado': {}})
        self.assertEqual((resultado.estado, resultado.tipo_documento, resultado.numero), ('creado', '777', '42'))
        self.assertEqual(resultado.respuesta, respuesta)

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_documento_pendiente_usa_numero_de_atencion(self, enviar: MagicMock) -> None:
        enviar.return_value = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_CODIGO', 'DATO': '775'},
            {'NOMBRE': 'DOCUMENTO_ATENCION', 'DATO': '13'},
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '0'},
        ]}}
        resultado = crear_documento({})
        self.assertEqual((resultado.estado, resultado.tipo_documento, resultado.numero),
                         ('creado', '775', '13'))

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_sin_folio_ni_atencion_valida_requiere_revision(self, enviar: MagicMock) -> None:
        enviar.return_value = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_ATENCION', 'DATO': '0'},
            {'NOMBRE': 'DOCUMENTO_NUMERO', 'DATO': '0'},
        ]}}
        self.assertEqual(crear_documento({}).estado, 'revision')

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_servicio_global_clasifica_errores_e_incertidumbre(self, enviar: MagicMock) -> None:
        enviar.return_value = {'RespuestaProceso': {'Tipo': 1, 'Errores': [{'ErrorDescripcion': 'Cliente inválido'}]}}
        self.assertEqual((crear_documento({}).estado, crear_documento({}).detalle), ('error', 'Cliente inválido'))
        enviar.side_effect = ServicioInformatTimeout('timeout')
        self.assertEqual(crear_documento({}).estado, 'revision')
    @patch('modulo.informat.services.comercial._post_json')
    def test_usa_funcionalidad_comercial_y_no_modifica_documento(self, post: MagicMock) -> None:
        post.side_effect = [
            {'SalidaAut': {'CodigoError': 200, 'Token': 'token-prueba'}},
            {'RespuestaProceso': {'Tipo': 0}},
        ]
        documento = {'Encabezado': {'Referencias': {'ClienteReferencia': 'ANY-1'}}}
        respuesta = insertar_documento(documento)
        self.assertEqual(respuesta['RespuestaProceso']['Tipo'], 0)
        self.assertEqual(post.call_args_list[0].args[1]['EntradaAut']['FncId'], 'comercial')
        self.assertEqual(post.call_args_list[1].args[1]['DocumentoComercial']['Seguridad']['Token'], 'token-prueba')
        self.assertNotIn('Seguridad', documento)

    @patch('modulo.informat.services.comercial._post_json')
    def test_no_reintenta_escritura_incierta(self, post: MagicMock) -> None:
        post.side_effect = [
            {'SalidaAut': {'CodigoError': 200, 'Token': 'token-prueba'}},
            ServicioInformatTimeout('timeout'),
        ]
        with self.assertRaises(ServicioInformatTimeout):
            insertar_documento({})
        self.assertEqual(post.call_count, 2)

    @patch('modulo.informat.services.comercial._post_json')
    def test_autenticacion_rechazada_no_envia_documento(self, post: MagicMock) -> None:
        post.return_value = {'SalidaAut': {'CodigoError': 402}}
        with self.assertRaises(ServicioInformatError):
            insertar_documento({})
        self.assertEqual(post.call_count, 1)

    @patch('modulo.informat.services.comercial.monotonic', side_effect=[10.0, 10.3, 11.0, 26.0])
    @patch('modulo.informat.services.comercial._post_json')
    def test_registra_fase_y_duracion_sin_exponer_secretos(
        self, post: MagicMock, reloj: MagicMock,
    ) -> None:
        post.side_effect = [
            {'SalidaAut': {'CodigoError': 200, 'Token': 'token-secreto'}},
            ServicioInformatTimeout('URL-y-cliente-secreto'),
        ]
        with self.assertLogs('modulo.informat.services.comercial', level='INFO') as registro:
            with self.assertRaises(ServicioInformatTimeout):
                insertar_documento({'Cliente': 'cliente-secreto'})
        texto = '\n'.join(registro.output)
        self.assertIn('fase=autenticacion resultado=ok duracion=0.30s', texto)
        self.assertIn('fase=envio error=ServicioInformatTimeout duracion=15.00s', texto)
        self.assertNotIn('token-secreto', texto)
        self.assertNotIn('cliente-secreto', texto)
        self.assertNotIn('URL-y-cliente-secreto', texto)
        self.assertEqual(post.call_count, 2)

    @patch('modulo.informat.services.comercial.monotonic', side_effect=[10.0, 12.0])
    @patch('modulo.informat.services.comercial._post_json')
    def test_fallo_de_autenticacion_registra_tipo_sin_enviar(
        self, post: MagicMock, reloj: MagicMock,
    ) -> None:
        post.side_effect = ServicioInformatTimeout('token-secreto')
        with self.assertLogs('modulo.informat.services.comercial', level='WARNING') as registro:
            resultado = crear_documento({'Cliente': 'cliente-secreto'})
        self.assertEqual(resultado.estado, 'error')
        self.assertIn('fase=autenticacion error=ServicioInformatTimeout duracion=2.00s',
                      registro.output[0])
        self.assertNotIn('cliente-secreto', '\n'.join(registro.output))
        self.assertNotIn('token-secreto', '\n'.join(registro.output))
        self.assertEqual(post.call_count, 1)

    @patch('modulo.informat.services.comercial.insertar_documento')
    def test_respuesta_sin_numero_registra_motivo_sin_contenido(self, enviar: MagicMock) -> None:
        enviar.return_value = {'RespuestaProceso': {'Tipo': 0, 'Datos': [
            {'NOMBRE': 'DOCUMENTO_ATENCION', 'DATO': '0'},
            {'NOMBRE': 'CLIENTE', 'DATO': 'cliente-secreto'},
        ]}}
        with self.assertLogs('modulo.informat.services.comercial', level='WARNING') as registro:
            self.assertEqual(crear_documento({}).estado, 'revision')
        self.assertIn('fase=respuesta error=NumeroOAtencionAusente', registro.output[0])
        self.assertNotIn('cliente-secreto', '\n'.join(registro.output))
