from argparse import ArgumentParser
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from ...models import TokenConsultaPdf


class Command(BaseCommand):
    help = 'Revoca inmediatamente un token de consulta PDF por su UUID público.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('uuid', type=UUID)

    def handle(self, *args: object, **options: object) -> None:
        actualizados = TokenConsultaPdf.objects.filter(uuid=options['uuid'], activo=True).update(activo=False)
        if not actualizados:
            raise CommandError('Token activo no encontrado.')
        self.stdout.write(self.style.SUCCESS('Token revocado.'))
