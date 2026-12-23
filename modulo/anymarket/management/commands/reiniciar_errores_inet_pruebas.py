"""Restablece errores locales de I-NET únicamente en una base de pruebas confirmada."""

import os
from argparse import ArgumentParser

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from modulo.anymarket.models import IntentoInet, Pedido


class Command(BaseCommand):
    help = 'Previsualiza o reinicia todos los pedidos I-NET en error de una base de pruebas; no envía documentos.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('--aplicar', action='store_true', help='Borra intentos y deja los pedidos pendientes.')
        parser.add_argument('--confirmar-pruebas', action='store_true',
                            help='Confirma que PostgreSQL e I-NET son exclusivamente de pruebas.')

    def handle(self, *args: object, **options: object) -> None:
        pedidos = Pedido.objects.filter(inet_estado='error')
        total = pedidos.count()
        intentos = IntentoInet.objects.filter(pedido__inet_estado='error').count()
        self.stdout.write(f'Pedidos en error: {total}. Intentos que se borrarían: {intentos}.')
        self.stdout.write('Se dejarán pendientes, sin elegibilidad automática; el comando NO contacta I-NET.')
        if not options['aplicar']:
            self.stdout.write('Vista previa: no se modificó ningún registro.')
            return
        if not options['confirmar_pruebas'] or os.environ.get('INET_PERMITIR_REINICIO_PRUEBAS') != 'si':
            raise CommandError(
                'Para aplicar, confirma --confirmar-pruebas y define '
                'INET_PERMITIR_REINICIO_PRUEBAS=si solo en esta ejecución.',
            )
        with transaction.atomic():
            ids = list(Pedido.objects.select_for_update().filter(inet_estado='error')
                       .order_by('pk').values_list('pk', flat=True))
            eliminados, _ = IntentoInet.objects.filter(pedido_id__in=ids).delete()
            actualizados = Pedido.objects.filter(pk__in=ids).update(
                inet_estado='pendiente', inet_error='', inet_numero='', inet_tipo_documento='',
                auto_inet_elegible=False, auto_inet_revisable=False,
                auto_inet_reservado=False, auto_inet_reintento_reservado=True,
            )
        self.stdout.write(self.style.SUCCESS(
            f'Reiniciados: {actualizados}. Intentos borrados: {eliminados}. '
            'Reenvío automático bloqueado; usa la acción manual cuando proceda.',
        ))
