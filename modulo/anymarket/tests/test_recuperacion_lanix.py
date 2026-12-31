from datetime import date, datetime, timezone
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from modulo.anymarket.models import ControlTareas, Pedido, Sincronizacion


@override_settings(ANYMARKET_IMPORTAR_DESPUES_ID=417421, ANYMARKET_TIME_ZONE='America/Santiago')
class RecuperacionLanixTests(TestCase):
    def setUp(self) -> None:
        self.control = ControlTareas.objects.create(
            importar_desde=date(2026, 12, 31), importacion_pausada=True,
            emision_pausada=True,
        )
        Sincronizacion.objects.create(
            clave='pedidos', actualizado_hasta=datetime(2027, 1, 2, tzinfo=timezone.utc),
        )

    def test_vista_previa_no_contacta_api_ni_modifica_cursor(self) -> None:
        with patch('modulo.anymarket.management.commands.recuperar_pedidos_lanix.procesar_bloques') as procesar:
            salida = StringIO()
            call_command('recuperar_pedidos_lanix', stdout=salida)
        procesar.assert_not_called()
        self.assertIn('no se consultó AnyMarket', salida.getvalue())
        self.assertEqual(Pedido.objects.count(), 0)

    def test_exige_ambas_pausas_y_corte(self) -> None:
        self.control.emision_pausada = False
        self.control.save(update_fields=['emision_pausada'])
        with self.assertRaises(CommandError):
            call_command('recuperar_pedidos_lanix', aplicar=True)
        with override_settings(ANYMARKET_IMPORTAR_DESPUES_ID=0), self.assertRaises(CommandError):
            call_command('recuperar_pedidos_lanix')

    def test_aplicacion_importa_todos_los_estados_sin_retroceder_cursor(self) -> None:
        ahora = datetime(2027, 1, 3, tzinfo=timezone.utc)

        def consultar(_filtros: dict[str, str]) -> list[dict[str, object]]:
            return [
                {'id': identificador, 'status': 'PENDING', 'createdAt': '2026-12-31T10:35:07Z'}
                for identificador in (417421, 417422)
            ]

        with patch('modulo.anymarket.management.commands.recuperar_pedidos_lanix.timezone.now',
                   return_value=ahora), patch(
            'modulo.anymarket.services.sincronizacion_pedidos.consultar_pedidos',
            side_effect=consultar,
        ) as consulta:
            call_command('recuperar_pedidos_lanix', aplicar=True, stdout=StringIO())
        self.assertEqual(consulta.call_count, 1)
        self.assertEqual(consulta.call_args.args[0]['createdAfter'], '2026-12-31T00:00:00-03:00')
        self.assertEqual(list(Pedido.objects.values_list('anymarket_id', flat=True)), [417422])
        self.assertEqual(
            Sincronizacion.objects.get(clave='pedidos').actualizado_hasta,
            datetime(2027, 1, 2, tzinfo=timezone.utc),
        )
