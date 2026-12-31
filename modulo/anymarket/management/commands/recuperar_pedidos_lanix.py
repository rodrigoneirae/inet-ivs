"""Recupera pedidos posteriores al corte Lanix sin alterar el cursor incremental."""

from argparse import ArgumentParser
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from modulo.anymarket.models import ControlTareas, Pedido
from modulo.anymarket.services.sincronizacion_pedidos import procesar_bloques


class Command(BaseCommand):
    help = 'Reconsulta pedidos desde el 31/12/2026; por defecto solo muestra el plan.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('--aplicar', action='store_true', help='Consulta AnyMarket y guarda pedidos.')

    def handle(self, *args: object, **options: object) -> None:
        corte = settings.ANYMARKET_IMPORTAR_DESPUES_ID
        if corte != 417421:
            raise CommandError('Configura ANYMARKET_IMPORTAR_DESPUES_ID=417421 antes de recuperar.')
        control = ControlTareas.objects.filter(clave='anymarket').first()
        if control is None or not control.importacion_pausada or not control.emision_pausada:
            raise CommandError('Pausa importación y emisión en Control de tareas antes de recuperar.')
        inicio = timezone.make_aware(datetime.combine(
            datetime(2026, 12, 31).date(), time.min,
        ), ZoneInfo(settings.ANYMARKET_TIME_ZONE))
        if control.importar_desde > inicio.date():
            raise CommandError('Configura importar_desde como máximo al 31/12/2026.')
        hasta = timezone.now()
        previos = Pedido.objects.filter(anymarket_id__gt=corte).count()
        self.stdout.write(
            f'Corte exclusivo: {corte}; intervalo de creación: {inicio.isoformat()} '
            f'a {hasta.isoformat()}; pedidos locales posteriores al corte: {previos}.'
        )
        if not options['aplicar']:
            self.stdout.write('Vista previa: no se consultó AnyMarket ni se cambió el cursor.')
            return
        with connection.cursor() as db:
            db.execute('SELECT pg_try_advisory_lock(%s)', [731984601241])
            adquirido = db.fetchone()[0]
        if not adquirido:
            raise CommandError('Otra sincronización está activa; vuelve a intentar más tarde.')
        try:
            cursor = inicio
            while cursor < hasta:
                control.refresh_from_db()
                if not control.importacion_pausada or not control.emision_pausada:
                    raise CommandError('La recuperación se detuvo: se reanudó alguna tarea.')
                fin = min(cursor + timedelta(days=119), hasta)
                procesar_bloques(
                    {'createdAfter': cursor.isoformat(), 'createdBefore': fin.isoformat()}, inicio,
                )
                cursor = fin
            total = Pedido.objects.filter(anymarket_id__gt=corte).count()
            self.stdout.write(self.style.SUCCESS(
                f'Recuperación finalizada: {total} pedidos locales posteriores al corte '
                f'({total - previos} nuevos). No se modificó el cursor incremental.',
            ))
        finally:
            with connection.cursor() as db:
                db.execute('SELECT pg_advisory_unlock(%s)', [731984601241])
