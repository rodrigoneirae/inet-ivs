from argparse import ArgumentParser

from django.core.management.base import BaseCommand, CommandError

from ...models import TokenConsultaPdf


class Command(BaseCommand):
    help = 'Emite un token exclusivo para consultar PDF NC; muestra el secreto una sola vez.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('--nombre', required=True)
        vencimiento = parser.add_mutually_exclusive_group()
        vencimiento.add_argument('--dias', type=int, default=None)
        vencimiento.add_argument('--sin-vencimiento', action='store_true')

    def handle(self, *args: object, **options: object) -> None:
        try:
            registro, secreto = TokenConsultaPdf.emitir(
                options['nombre'],
                dias=options['dias'] if options['dias'] is not None else 90,
                sin_vencimiento=options['sin_vencimiento'],
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        vencimiento = registro.expira_en.isoformat() if registro.expira_en else 'Sin vencimiento'
        self.stdout.write(f'UUID: {registro.uuid}\nVence: {vencimiento}')
        self.stdout.write(f'Token (se muestra una sola vez): {secreto}')
