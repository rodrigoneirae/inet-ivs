from argparse import ArgumentParser

from django.core.management.base import BaseCommand, CommandError

from ...models import TokenConsultaPdf


class Command(BaseCommand):
    help = 'Emite un token exclusivo para consultar PDF NC; muestra el secreto una sola vez.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('--nombre', required=True)
        parser.add_argument('--dias', type=int, default=90)

    def handle(self, *args: object, **options: object) -> None:
        try:
            registro, secreto = TokenConsultaPdf.emitir(options['nombre'], dias=options['dias'])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f'UUID: {registro.uuid}\nVence: {registro.expira_en.isoformat()}')
        self.stdout.write(f'Token (se muestra una sola vez): {secreto}')
