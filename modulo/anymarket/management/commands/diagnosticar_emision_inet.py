"""Diagnóstico de solo lectura para una OC que no entra en emisión automática."""

from argparse import ArgumentParser
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from modulo.anymarket.models import ConfiguracionCanalInet, Pedido
from modulo.anymarket.services.canales import codigo_canal
from modulo.anymarket.services.tipo_documento import tipo_documento_venta


class Command(BaseCommand):
    help = 'Explica por qué una OC no puede entrar en emisión automática; nunca envía documentos.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument('numero', nargs='?', help='Número de OC mostrado en /pedidos/.')
        parser.add_argument('--uuid', type=UUID, help='UUID público si la OC aparece en más de un canal.')

    def handle(self, *args: object, **options: object) -> None:
        numero: str | None = options['numero']
        uuid_pedido: UUID | None = options['uuid']
        if bool(numero) == bool(uuid_pedido) or (numero and len(numero) > 100):
            raise CommandError('Indica una OC o --uuid, pero no ambos.')
        if uuid_pedido:
            pedidos = list(Pedido.objects.filter(uuid=uuid_pedido)[:1])
        else:
            filtro = Q(datos__marketPlaceNumber=numero) | Q(datos__marketPlaceId=numero)
            if numero is not None and numero.isascii() and numero.isdecimal():
                filtro |= Q(datos__marketPlaceNumber=int(numero)) | Q(datos__marketPlaceId=int(numero))
            pedidos = list(Pedido.objects.filter(
                filtro,
            )[:2])
        if not pedidos:
            raise CommandError('OC no encontrada en los pedidos sincronizados.')
        if len(pedidos) > 1:
            raise CommandError('La OC corresponde a más de un pedido; requiere identificación por UUID.')
        pedido = pedidos[0]
        canal = codigo_canal(pedido.datos)
        boleta_por_canal = ConfiguracionCanalInet.objects.filter(
            canal__iexact=canal, activa=True, boleta_si_falta_tipo=True,
        ).exists()
        tipo = tipo_documento_venta(pedido.datos, boleta_si_falta_tipo=boleta_por_canal)
        intentos = pedido.intentos_inet.count()
        habilitado = settings.ANYMARKET_AUTO_DOCUMENTOS_ENABLED
        desde = settings.ANYMARKET_AUTO_DOCUMENTOS_DESDE if habilitado else None
        motivos: list[str] = []
        if not habilitado:
            motivos.append('La emisión automática está desactivada en este proceso.')
        if habilitado and pedido.creado_en < desde:
            motivos.append('El pedido fue creado antes de ANYMARKET_AUTO_DOCUMENTOS_DESDE.')
        if pedido.estado != 'PAID_WAITING_SHIP':
            motivos.append('No está en estado PAID_WAITING_SHIP.')
        if pedido.datos.get('fulfillment') is True:
            motivos.append('Es fulfillment; no genera documento.')
        if tipo not in ('boleta', 'factura'):
            motivos.append('El tipo de documento solicitado no es inequívoco.')
        if pedido.inet_estado != 'pendiente':
            motivos.append('I-NET ya tiene un estado distinto de pendiente.')
        if intentos:
            motivos.append('Ya existe un intento I-NET; no se reenvía automáticamente.')
        if pedido.auto_inet_reservado:
            motivos.append('Tiene una reserva previa; requiere revisar si hubo envío antes de reactivarlo.')
        if not pedido.auto_inet_revisable:
            motivos.append('No está habilitado para revisión automática (posible importación previa a la activación).')
        if not pedido.auto_inet_elegible:
            motivos.append('La bandera de elegibilidad no está activa.')
        self.stdout.write(
            f'UUID: {pedido.uuid}\nCanal: {canal}\n'
            f'Creado en: {pedido.creado_en.isoformat()}\n'
            f'Estado AnyMarket: {pedido.estado}\nEstado I-NET: {pedido.inet_estado}\n'
            f'Tipo interpretado: {tipo or "por confirmar"}\n'
            f'Emisión automática habilitada en este proceso: {habilitado}\n'
            f'Fecha de activación: {desde.isoformat() if desde else "no aplica"}\n'
            f'Elegible: {pedido.auto_inet_elegible}\n'
            f'Revisable: {pedido.auto_inet_revisable}\n'
            f'Reservado: {pedido.auto_inet_reservado}\nIntentos I-NET: {intentos}'
        )
        for motivo in motivos:
            self.stdout.write(f'Bloqueo: {motivo}')
        if not motivos:
            self.stdout.write(
                'Cumple las condiciones de selección; revisar Celery Beat y los logs del worker.'
            )
