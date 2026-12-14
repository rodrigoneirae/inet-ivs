from django.test import SimpleTestCase, override_settings

from ..checks import hosts_http_sin_autorizar, http_sin_cifrar


class ChecksInformatTests(SimpleTestCase):
    @override_settings(DEBUG=False, INFORMAT_PERMITIR_HTTP=False)
    def test_sin_bandera_no_advierte(self) -> None:
        self.assertEqual(http_sin_cifrar(None), [])

    @override_settings(DEBUG=True, INFORMAT_PERMITIR_HTTP=True)
    def test_desarrollo_no_advierte(self) -> None:
        self.assertEqual(http_sin_cifrar(None), [])

    @override_settings(DEBUG=False, INFORMAT_PERMITIR_HTTP=True,
                       INFORMAT_HTTP_HOSTS_PERMITIDOS=frozenset({'192.168.0.10'}))
    def test_bandera_con_hosts_advierte_http(self) -> None:
        self.assertEqual([mensaje.id for mensaje in http_sin_cifrar(None)], ['informat.W001'])

    @override_settings(DEBUG=False, INFORMAT_PERMITIR_HTTP=True,
                       INFORMAT_HTTP_HOSTS_PERMITIDOS=frozenset())
    def test_bandera_sin_hosts_advierte_que_no_autoriza_ninguno(self) -> None:
        self.assertEqual([mensaje.id for mensaje in http_sin_cifrar(None)], ['informat.W001', 'informat.W002'])
        self.assertEqual(hosts_http_sin_autorizar(None), [])


class HostsHttpTests(SimpleTestCase):
    @override_settings(DEBUG=False, INFORMAT_PERMITIR_HTTP=True,
                       INFORMAT_HTTP_HOSTS_PERMITIDOS=frozenset({'192.168.0.10'}),
                       URLTOKEN='http://ws.inetcloud.cl:8081/ssi',
                       URL_WSPRODUCTOSVENTAS='http://192.168.0.10/rest/wsproductosventas',
                       URL_WSCOMERCIAL='https://inet.example/rest/wscomercial')
    def test_avisa_la_url_http_sin_autorizar(self) -> None:
        mensajes = hosts_http_sin_autorizar(None)
        self.assertEqual([mensaje.id for mensaje in mensajes], ['informat.W003'])
        self.assertIn('URLTOKEN', mensajes[0].msg)

    @override_settings(DEBUG=False, INFORMAT_PERMITIR_HTTP=True,
                       INFORMAT_HTTP_HOSTS_PERMITIDOS=frozenset({'ws.inetcloud.cl', '192.168.0.10'}),
                       URLTOKEN='http://ws.inetcloud.cl:8081/ssi',
                       URL_WSPRODUCTOSVENTAS='http://192.168.0.10/rest/wsproductosventas',
                       URL_WSCOMERCIAL='http://192.168.0.10/rest/wscomercial')
    def test_host_y_puerto_autorizados_no_avisan(self) -> None:
        self.assertEqual(hosts_http_sin_autorizar(None), [])

    @override_settings(DEBUG=False, INFORMAT_PERMITIR_HTTP=True,
                       INFORMAT_HTTP_HOSTS_PERMITIDOS=frozenset({'192.168.0.10'}),
                       URLTOKEN='https://ws.inetcloud.cl:8081/ssi',
                       URL_WSPRODUCTOSVENTAS='https://192.168.0.10/rest/wsproductosventas',
                       URL_WSCOMERCIAL='')
    def test_https_no_avisa(self) -> None:
        self.assertEqual(hosts_http_sin_autorizar(None), [])
