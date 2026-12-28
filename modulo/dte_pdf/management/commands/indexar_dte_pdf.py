from datetime import date

from django.core.management.base import BaseCommand
from django.core.management.base import CommandParser

from ...services.indice import indexar_pdf


class Command(BaseCommand):
    help = 'Indexa PDFs NC bajo DTE_PDF_SOURCE_DIR.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            '--fecha', type=date.fromisoformat,
            help='Indexa solo esta fecha (AAAA-MM-DD), sin desactivar otros PDF.',
        )

    def handle(self, *args: object, **options: object) -> None:
        cantidad = indexar_pdf(options['fecha'])
        self.stdout.write(self.style.SUCCESS(f'PDF NC encontrados: {cantidad}'))
