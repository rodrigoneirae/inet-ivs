"""El reinicio de pruebas nunca envía documentos ni habilita emisión automática."""

from datetime import datetime, timezone
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from modulo.anymarket.models import IntentoInet, Pedido
from modulo.anymarket.services.emision_automatica import crear_documentos_nuevos, reintentar_documentos_sin_envio


@override_settings(ANYMARKET_AUTO_DOCUMENTOS_ENABLED=True, ANYMARKET_AUTO_REINTENTOS_ENABLED=True,
                   ANYMARKET_AUTO_DOCUMENTOS_DESDE=datetime(2026, 1, 1, tzinfo=timezone.utc))
class ReinicioErroresPruebasTests(TestCase):
    def setUp(self) -> None:
        self.error = Pedido.objects.create(
            anymarket_id=101, creado_en=datetime(2026, 12, 20, tzinfo=timezone.utc),
            estado='PAID_WAITING_SHIP', datos={'marketPlace': 'prueba'},
            inet_estado='error', inet_error='Error anterior',
            auto_inet_elegible=True, auto_inet_revisable=True, auto_inet_reservado=True,
        )
        self.otro = Pedido.objects.create(
            anymarket_id=102, creado_en=datetime(2026, 12, 20, tzinfo=timezone.utc),
            estado='PAID_WAITING_SHIP', datos={'marketPlace': 'prueba'},
            inet_estado='creado', inet_numero='123',
        )
        self.cancelado = Pedido.objects.create(
            anymarket_id=103, creado_en=datetime(2025, 12, 20, tzinfo=timezone.utc),
            estado='CANCELED', datos={'marketPlace': 'prueba'}, inet_estado='error',
            inet_error='Error anterior',
        )
        IntentoInet.objects.create(pedido=self.error, resultado='error', detalle='Anterior')
        IntentoInet.objects.create(pedido=self.otro, resultado='creado')
        IntentoInet.objects.create(pedido=self.cancelado, resultado='error')

    def test_vista_previa_y_falta_confirmacion_no_modifican_datos(self) -> None:
        salida = StringIO()
        call_command('reiniciar_errores_inet_pruebas', stdout=salida)
        self.assertIn('Pedidos en error: 2', salida.getvalue())
        self.assertIn('Vista previa', salida.getvalue())
        with self.assertRaises(CommandError):
            call_command('reiniciar_errores_inet_pruebas', '--aplicar', '--confirmar-pruebas',
                         stdout=StringIO())
        with patch.dict('os.environ', {'INET_PERMITIR_REINICIO_PRUEBAS': 'si'}):
            with self.assertRaises(CommandError):
                call_command('reiniciar_errores_inet_pruebas', '--aplicar', stdout=StringIO())
        self.error.refresh_from_db()
        self.assertEqual(self.error.inet_estado, 'error')
        self.assertEqual(self.error.intentos_inet.count(), 1)

    def test_aplicar_solo_reinicia_errores_sin_habilitar_reenvio(self) -> None:
        with patch.dict('os.environ', {'INET_PERMITIR_REINICIO_PRUEBAS': 'si'}), patch(
            'modulo.anymarket.services.inet.crear_documento',
        ) as enviar:
            call_command('reiniciar_errores_inet_pruebas', '--aplicar', '--confirmar-pruebas',
                         stdout=StringIO())
            self.assertEqual(crear_documentos_nuevos(), 0)
            self.assertEqual(reintentar_documentos_sin_envio(), 0)
            enviar.assert_not_called()
        self.error.refresh_from_db()
        self.otro.refresh_from_db()
        self.cancelado.refresh_from_db()
        self.assertEqual((self.error.inet_estado, self.error.inet_error, self.error.inet_numero),
                         ('pendiente', '', ''))
        self.assertFalse(self.error.auto_inet_elegible)
        self.assertFalse(self.error.auto_inet_revisable)
        self.assertFalse(self.error.auto_inet_reservado)
        self.assertTrue(self.error.auto_inet_reintento_reservado)
        self.assertFalse(self.error.intentos_inet.exists())
        self.assertEqual(self.cancelado.inet_estado, 'pendiente')
        self.assertTrue(self.cancelado.auto_inet_reintento_reservado)
        self.assertFalse(self.cancelado.intentos_inet.exists())
        self.assertEqual(self.otro.inet_numero, '123')
        self.assertEqual(self.otro.intentos_inet.count(), 1)
