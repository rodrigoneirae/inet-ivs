from django.test import SimpleTestCase, override_settings

from ..checks import http_sin_cifrar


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
