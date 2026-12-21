from django.core.management.base import BaseCommand

from ...services.indice import indexar_pdf


class Command(BaseCommand):
    help = 'Indexa PDFs NC bajo DTE_PDF_SOURCE_DIR.'

    def handle(self, *args: object, **options: object) -> None:
        cantidad = indexar_pdf()
        self.stdout.write(self.style.SUCCESS(f'PDF NC encontrados: {cantidad}'))
