"""Revisa pedidos históricos sin enviar documentos a I-NET."""

from argparse import ArgumentParser

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Exists, OuterRef

from modulo.anymarket.models import ConfiguracionCanalInet, IntentoInet, Pedido
from modulo.anymarket.services.canales import codigo_canal
from modulo.anymarket.services.tipo_documento import tipo_documento_venta


def puede_emitirse(pedido: Pedido, canales_boleta: set[str]) -> bool:
    canal = codigo_canal(pedido.datos)
    return (
        pedido.estado == 'PAID_WAITING_SHIP'
        and pedido.creado_en >= settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE
        and pedido.datos.get('fulfillment') is not True
        and tipo_documento_venta(
            pedido.datos,
            boleta_si_falta_tipo=isinstance(canal, str) and canal.strip().casefold() in canales_boleta,
        ) in ('boleta', 'factura')
    )


class Command(BaseCommand):
    help = 'Previsualiza o habilita para emisión automática pedidos históricos sin intentos.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('--aplicar', action='store_true', help='Habilita los pedidos seleccionados.')

    def handle(self, *args: object, **options: object) -> None:
        if not settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED:
            raise CommandError('La emisión automática debe estar habilitada.')
        canales_boleta = {
            canal.strip().casefold()
            for canal in ConfiguracionCanalInet.objects.filter(
                activa=True, boleta_si_falta_tipo=True,
            ).values_list('canal', flat=True)
        }
        sin_intentos = ~Exists(IntentoInet.objects.filter(pedido_id=OuterRef('pk')))
        candidatos = (Pedido.objects.filter(
            auto_inet_elegible=False, auto_inet_revisable=False, auto_inet_reservado=False,
            inet_estado='pendiente',
            creado_en__gte=settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE,
        ).filter(sin_intentos).order_by('pk'))
        encontrados = 0
        revisables = 0
        habilitados = 0
        for candidato in candidatos.iterator(chunk_size=200):
            revisables += 1
            if puede_emitirse(candidato, canales_boleta):
                encontrados += 1
            if options['aplicar']:
                with transaction.atomic():
                    pedido = Pedido.objects.select_for_update().get(pk=candidato.pk)
                    if (not pedido.auto_inet_elegible and not pedido.auto_inet_revisable
                            and not pedido.auto_inet_reservado
                            and pedido.inet_estado == 'pendiente'
                            and not pedido.intentos_inet.exists()
                            and pedido.creado_en >= settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE):
                        pedido.auto_inet_revisable = True
                        pedido.auto_inet_elegible = puede_emitirse(pedido, canales_boleta)
                        pedido.save(update_fields=['auto_inet_revisable', 'auto_inet_elegible'])
                        habilitados += int(pedido.auto_inet_elegible)
        if options['aplicar']:
            self.stdout.write(f'Pedidos habilitados ahora: {habilitados} (históricos revisados: {revisables}).')
        else:
            self.stdout.write(
                f'Pedidos que se habilitarían ahora: {encontrados} '
                f'(históricos revisables: {revisables}). No se modificó ningún registro.'
            )
