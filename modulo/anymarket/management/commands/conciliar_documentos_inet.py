"""Confirma en I-NET documentos cuyo envío quedó con resultado incierto."""

from argparse import ArgumentParser
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections

from modulo.anymarket.models import Pedido
from modulo.anymarket.services.conciliacion_inet import (
    ConciliacionNoDisponible, atencion_confirmada, conciliar_pedido,
)


class Command(BaseCommand):
    help = 'Previsualiza o concilia documentos en revisión contra atenciones existentes en I-NET; nunca reenvía.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('--aplicar', action='store_true', help='Guarda las atenciones verificadas.')
        parser.add_argument('--uuid', type=UUID, help='Limita la conciliación a un pedido público.')

    def handle(self, *args: object, **options: object) -> None:
        if 'sqlserver' not in connections:
            raise CommandError('No está configurada la conexión de lectura a I-NET.')
        candidatos = Pedido.objects.filter(inet_estado='revision').order_by('pk')
        if options['uuid']:
            candidatos = candidatos.filter(uuid=options['uuid'])
        confirmados = 0
        omitidos = 0
        for candidato in candidatos.iterator(chunk_size=100):
            try:
                resultado = atencion_confirmada(candidato)
            except DatabaseError as exc:
                raise CommandError('No fue posible consultar I-NET; no se continuó la conciliación.') from exc
            if resultado is None:
                omitidos += 1
                self.stdout.write(f'{candidato.uuid}: sin coincidencia única y válida; permanece en revisión.')
                continue
            atencion, codigo = resultado
            self.stdout.write(f'{candidato.uuid}: atención {atencion}, documento {codigo}.')
            if options['aplicar']:
                try:
                    conciliar_pedido(candidato.uuid)
                except ConciliacionNoDisponible:
                    omitidos += 1
                    continue
            confirmados += 1
        self.stdout.write(
            f'Pedidos {"conciliados" if options["aplicar"] else "conciliables"}: {confirmados}; '
            f'omitidos: {omitidos}.'
        )
