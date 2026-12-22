"""Actualiza la marca de un corte creado antes del cambio a TABAD5."""

from uuid import UUID

from django.core.management.base import BaseCommand, CommandError, CommandParser

from modulo.inventario.models import CorteInventario
from modulo.inventario.services.corte import CorteNoDisponible, corregir_marcas_corte


class Command(BaseCommand):
    help = 'Corrige la columna Línea de un corte histórico usando la marca de TABAD5.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--inventario', required=True, help='UUID público del inventario')
        parser.add_argument('--dry-run', action='store_true', help='Simula la corrección sin guardar cambios')

    def handle(self, *args: object, **options: object) -> None:
        try:
            inventario_id = UUID(str(options['inventario']))
        except (TypeError, ValueError) as exc:
            raise CommandError('UUID de inventario inválido.') from exc
        corte = CorteInventario.objects.filter(inventario__public_id=inventario_id).first()
        if corte is None:
            raise CommandError('Inventario sin corte.')
        try:
            cambiadas = corregir_marcas_corte(corte, aplicar=not bool(options['dry_run']))
        except CorteNoDisponible as exc:
            raise CommandError('No fue posible consultar marcas en I-NET; no se guardaron cambios.') from exc
        estado = 'simuladas' if options['dry_run'] else 'actualizadas'
        self.stdout.write(self.style.SUCCESS(f'Filas {estado}: {cambiadas}'))
