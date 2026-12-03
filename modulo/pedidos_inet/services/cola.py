"""Cola con reclamación atómica antes de cualquier envío externo."""

import logging
from datetime import timedelta
from hmac import compare_digest
from uuid import UUID

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from modulo.informat.services.clientes import ConsultaClienteError
from modulo.informat.services.comercial import crear_documento, validar_cliente_documento

from ..models import EncPedidoApi, IntentoEnvioInet
from .auditoria import cifrar
from .documento import preparar_documento
from .estado import tiene_envio_previo
from .reintentos import error_seguro, rechazo_confirmado, revision_reintento

logger = logging.getLogger(__name__)


def procesar_pedido(
    uuid_pedido: UUID, *, manual: bool = False, reintento_revision: str | None = None,
    usuario: AbstractBaseUser | None = None,
) -> bool:
    if not settings.PEDIDOS_INET_ENABLED:
        return False
    with transaction.atomic():
        pedido = EncPedidoApi.objects.select_for_update().get(uuid=uuid_pedido)
        estados = ('R', 'P', 'ER') if manual else ('P',)
        if pedido.estado_envio not in estados:
            return False
        if manual and (pedido.documento_origen not in (0, 2) or pedido.estado != 0):
            return False
        if reintento_revision is not None:
            if (not manual or not rechazo_confirmado(pedido)
                    or not compare_digest(revision_reintento(pedido), reintento_revision)):
                return False
        # Una fila que ya tuvo un envío no se puede reactivar cambiando solo su estado.
        elif tiene_envio_previo(pedido):
            pedido.estado_envio = 'RV'
            pedido.api_documento_error = 'Existe un envío anterior. Conciliar en I-NET antes de intervenir.'
            pedido.save(update_fields=['estado_envio', 'api_documento_error', 'updated_at'])
            return False
        detalles = list(pedido.detalles.select_for_update().all()[:1001])
        try:
            documento = preparar_documento(pedido, detalles)
        except ValidationError as exc:
            pedido.estado_envio = 'ER'
            pedido.api_documento_error = '; '.join(exc.messages)[:255]
            pedido.save(update_fields=['estado_envio', 'api_documento_error', 'updated_at'])
            return False
        pedido.estado_envio = 'PR'
        pedido.procesando_desde = timezone.now()
        reclamacion = pedido.procesando_desde
        pedido.save(update_fields=['estado_envio', 'procesando_desde', 'updated_at'])

    # Sin transacciones abiertas durante las llamadas SQL Server/HTTP.
    try:
        validar_cliente_documento(documento)
    except ConsultaClienteError:
        EncPedidoApi.objects.filter(uuid=uuid_pedido, estado_envio='PR', procesando_desde=reclamacion).update(
            estado_envio='ER', api_documento_error='No se pudo validar el cliente en I-NET.',
            updated_at=timezone.now())
        return False

    # Persistir ANTES de llamar al servicio. Un fallo posterior nunca habilita un reenvío.
    solicitud = cifrar({'DocumentoComercial': documento})
    with transaction.atomic():
        pedido = EncPedidoApi.objects.select_for_update().get(uuid=uuid_pedido)
        if pedido.estado_envio != 'PR' or pedido.procesando_desde != reclamacion:
            return False
        ultimo = pedido.intentos_envio.order_by('-numero').first()
        numero_intento = ultimo.numero if ultimo else 0
        if pedido.solicitud_cifrada and (
            ultimo is None or ultimo.solicitud_cifrada != pedido.solicitud_cifrada
            or ultimo.respuesta_cifrada != pedido.respuesta_cifrada
        ):
            # Respaldo compatible de un envío anterior a la tabla de intentos.
            # Se conserva el cifrado original, sin borrarlo ni reinterpretarlo.
            numero_intento += 1
            IntentoEnvioInet.objects.create(
                pedido=pedido, numero=numero_intento, estado='ER', historico=True,
                detalle=error_seguro(pedido, pedido.api_documento_error or '')[:255],
                solicitud_cifrada=pedido.solicitud_cifrada, respuesta_cifrada=pedido.respuesta_cifrada,
                finalizado_en=timezone.now(),
            )
        intento = IntentoEnvioInet.objects.create(
            pedido=pedido, numero=numero_intento + 1, solicitud_cifrada=solicitud,
            solicitado_por=usuario,
        )
        pedido.solicitud_cifrada = solicitud
        pedido.respuesta_cifrada = ''
        pedido.api_documento_error = ''
        pedido.save(update_fields=['solicitud_cifrada', 'respuesta_cifrada', 'api_documento_error', 'updated_at'])
    try:
        resultado = crear_documento(documento)
        respuesta = cifrar(resultado.respuesta) if resultado.respuesta is not None else ''
    except Exception:
        # No registrar la excepción: puede contener datos del cliente o del servicio.
        logger.error('Resultado incierto en la cola I-NET para %s.', uuid_pedido)
        with transaction.atomic():
            EncPedidoApi.objects.filter(uuid=uuid_pedido, estado_envio='PR', procesando_desde=reclamacion).update(
                estado_envio='RV', api_documento_error='Resultado incierto. Revisar en I-NET; no reenviar.',
                updated_at=timezone.now())
            IntentoEnvioInet.objects.filter(uuid=intento.uuid).update(
                estado='RV', detalle='Resultado incierto. Revisar en I-NET; no reenviar.',
                finalizado_en=timezone.now())
        return False

    estado = {'creado': 'E', 'error': 'ER', 'revision': 'RV'}.get(resultado.estado, 'RV')
    with transaction.atomic():
        pedido = EncPedidoApi.objects.select_for_update().get(uuid=uuid_pedido)
        mensaje = '' if estado == 'E' else error_seguro(pedido, resultado.detalle) or {
            'ER': 'I-NET rechazó el documento o su autenticación. Revisar antes de reenviar.',
            'RV': 'Resultado incierto. Revisar en I-NET; no reenviar.',
        }[estado]
        IntentoEnvioInet.objects.filter(uuid=intento.uuid).update(
            estado=estado, detalle=mensaje[:255], respuesta_cifrada=respuesta,
            finalizado_en=timezone.now())
        # Una conciliación automática por antigüedad puede haberlo pasado a RV.
        if pedido.estado_envio not in ('PR', 'RV') or pedido.procesando_desde != reclamacion:
            return False
        pedido.estado_envio = estado
        pedido.api_documento_numero = resultado.numero[:255]
        pedido.api_documento_codigo = resultado.tipo_documento[:255]
        pedido.api_documento_error = mensaje[:255]
        pedido.respuesta_cifrada = respuesta
        if resultado.respuesta:
            proceso = resultado.respuesta.get('RespuestaProceso', {})
            datos = proceso.get('Datos', []) if isinstance(proceso, dict) else []
            if isinstance(datos, list):
                for dato in datos:
                    if not isinstance(dato, dict):
                        continue
                    campo = {'DOCUMENTO_ATENCION': 'api_documento_atencion',
                             'DOCUMENTO_ESTADO': 'api_documento_estado'}.get(dato.get('NOMBRE'))
                    if campo:
                        setattr(pedido, campo, str(dato.get('DATO', ''))[:255])
        pedido.save(update_fields=['estado_envio', 'api_documento_numero', 'api_documento_codigo',
                                   'api_documento_error', 'respuesta_cifrada', 'api_documento_atencion',
                                   'api_documento_estado', 'updated_at'])
        if estado == 'E':
            pedido.detalles.update(estado_envio='E', updated_at=timezone.now())
    logger.info('Cola I-NET: documento %s finalizó con estado %s.', uuid_pedido, estado)
    return estado == 'E'


def procesar_pendientes(limite: int = 20) -> int:
    if not settings.PEDIDOS_INET_ENABLED:
        return 0
    if not 1 <= limite <= 100:
        raise ValueError('El límite debe estar entre 1 y 100.')
    # Una tarea muerta pudo haber enviado el documento: nunca volver a P automáticamente.
    with transaction.atomic():
        interrumpidos = list(EncPedidoApi.objects.select_for_update().filter(
            estado_envio='PR', procesando_desde__lt=timezone.now() - timedelta(minutes=10),
        ).values_list('pk', flat=True)[:100])
        EncPedidoApi.objects.filter(pk__in=interrumpidos).update(
            estado_envio='RV', api_documento_error='Procesamiento interrumpido. Conciliar en I-NET antes de reenviar.',
            updated_at=timezone.now())
        IntentoEnvioInet.objects.filter(pedido_id__in=interrumpidos, estado='PR').update(
            estado='RV', detalle='Procesamiento interrumpido. Conciliar en I-NET antes de reenviar.',
            finalizado_en=timezone.now())
    pendientes = list(EncPedidoApi.objects.filter(estado_envio='P').values_list('uuid', flat=True)[:limite])
    enviados = 0
    for uuid_pedido in pendientes:
        try:
            enviados += int(procesar_pedido(uuid_pedido))
        except EncPedidoApi.DoesNotExist:
            continue
    return enviados
