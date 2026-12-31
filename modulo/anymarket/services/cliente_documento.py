"""Datos de cliente según WSComercial, §4.1.1 (página 8 del manual)."""

import logging
import re
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .importes_inet import ImportePedidoError

TELEFONO_NO_INFORMADO = '000000000'
logger = logging.getLogger(__name__)


def preparar_cliente(datos: dict[str, Any], *, tipo: str = 'pedido',
                     modo: str = 'actual') -> dict[str, Any]:
    """Determina cliente según tipo de documento y modalidad del canal."""
    if tipo not in ('boleta', 'factura', 'pedido'):
        raise ImportePedidoError('Tipo de documento de cliente inválido.')
    if modo not in ('actual', 'generico', 'api'):
        raise ImportePedidoError('Modo de cliente inválido.')
    # Una factura siempre informa al comprador para que WSComercial pueda
    # crear o actualizar el maestro, independiente de la opción de boletas.
    requiere_comprador = tipo == 'factura' or modo == 'api'
    metadata = datos.get('metadata') if isinstance(datos.get('metadata'), dict) else {}
    buyer = datos.get('buyer') if isinstance(datos.get('buyer'), dict) else {}
    direccion = datos.get('billingAddress') if isinstance(datos.get('billingAddress'), dict) else {}
    if not direccion and tipo != 'factura':
        direccion = datos.get('shippingAddress') if isinstance(datos.get('shippingAddress'), dict) else {}
    cliente: dict[str, Any] = {
        'ClienteCodigo': '66666666' if (
            (tipo == 'boleta' and modo != 'api') or (tipo == 'pedido' and modo == 'generico')
        )
                         else settings.INET_PEDIDO_CLIENTE,
        'ClienteSecuencia': 0,
    }
    if requiere_comprador:
        rut = metadata.get('buyerDNI') or buyer.get('document') or direccion.get('shipmentUserDocument')
        if not isinstance(rut, str):
            raise ImportePedidoError('El documento no tiene RUT del cliente.')
        rut = re.sub(r'[.\s-]', '', rut).upper()
        if not re.fullmatch(r'[0-9]{6,8}[0-9K]', rut, flags=re.ASCII):
            raise ImportePedidoError('El RUT del cliente no tiene un formato válido.')
        # WSComercial requiere el RUT sin dígito verificador ni formato.
        cliente['ClienteCodigo'] = rut[:-1]
    campos: dict[str, tuple[object, int]] = {
        'ClienteNombre': (metadata.get('razon') or buyer.get('name') or direccion.get('shipmentUserName'), 100),
        'ClienteGiro': (metadata.get('giro') or metadata.get('economicActivity') or buyer.get('economicActivity'), 80),
        'ClienteDireccion': (direccion.get('address') or direccion.get('street'), 70),
        'ClienteComuna': (direccion.get('neighborhood') or direccion.get('city'), 15),
        'ClienteCiudad': (direccion.get('city'), 40),
    }
    for nombre, (valor, limite) in campos.items():
        if not isinstance(valor, str) or not valor.strip():
            if requiere_comprador:
                raise ImportePedidoError(f'El documento requiere {nombre} válido (máximo {limite} caracteres).')
            continue
        if nombre in ('ClienteDireccion', 'ClienteComuna', 'ClienteGiro'):
            # AnyMarket conserva el valor completo en Pedido.datos. I-NET admite
            # límites menores para estos campos; no descartar el pedido.
            valor = ' '.join(valor.split())
            if len(valor) > limite:
                logger.warning('Se abreviará %s para respetar el límite de I-NET.', nombre)
                valor = valor[:limite - 3].rstrip() + '...'
        if len(valor.strip()) > limite:
            raise ImportePedidoError(f'{nombre} supera el máximo de {limite} caracteres de I-NET.')
        cliente[nombre] = valor.strip()
    email = buyer.get('email')
    if isinstance(email, str) and email.strip() and len(email.strip()) <= 40:
        try:
            validate_email(email.strip())
        except ValidationError:
            pass  # Dato opcional: no enviar un correo inválido a I-NET.
        else:
            cliente['ClienteEmail'] = email.strip()
    telefono = buyer.get('phone') or direccion.get('phone')
    if isinstance(telefono, str) and telefono.strip() and len(telefono.strip()) <= 10:
        cliente['ClienteTelefono'] = telefono.strip()
    elif requiere_comprador:
        # I-NET exige el dato al registrar un cliente nuevo; no representa
        # un número de contacto real del comprador.
        cliente['ClienteTelefono'] = TELEFONO_NO_INFORMADO
    return cliente


def observaciones_cliente(datos: dict[str, Any], cliente: dict[str, Any], *,
                           reservar_observacion_dos: bool = False) -> dict[str, str]:
    """Resumen en Referencias; con despacho reserva ObservacionUno para RUT y nombre."""
    metadata = datos.get('metadata') if isinstance(datos.get('metadata'), dict) else {}
    buyer = datos.get('buyer') if isinstance(datos.get('buyer'), dict) else {}
    direccion = datos.get('billingAddress') if isinstance(datos.get('billingAddress'), dict) else {}
    if not direccion:
        direccion = datos.get('shippingAddress') if isinstance(datos.get('shippingAddress'), dict) else {}
    rut = metadata.get('buyerDNI') or buyer.get('document') or direccion.get('shipmentUserDocument')
    partes: list[str] = []
    if isinstance(rut, str):
        normalizado = re.sub(r'[.\s-]', '', rut).upper()
        if re.fullmatch(r'[0-9]{6,8}[0-9K]', normalizado, flags=re.ASCII):
            # No sustituir el RUT del comprador por el del cliente genérico.
            partes.append(f'RUT: {normalizado[:-1]}-{normalizado[-1]}')
    campos = (
        ('ClienteNombre', 'Cliente'), ('ClienteDireccion', 'Dir.'),
        ('ClienteComuna', 'Comuna'), ('ClienteCiudad', 'Ciudad'),
        ('ClienteGiro', 'Giro'),
    )
    for campo, etiqueta in campos:
        valor = cliente.get(campo)
        if isinstance(valor, str) and valor.strip():
            partes.append(f'{etiqueta}: {" ".join(valor.split())}')
    resumen = ' | '.join(partes)
    if reservar_observacion_dos:
        identidad = ' | '.join(parte for parte in partes if parte.startswith(('RUT: ', 'Cliente: ')))
        if not identidad:
            return {}
        return {'ObservacionUno': identidad if len(identidad) <= 80 else identidad[:79] + '…'}
    # Solo se recorta el resumen: no modificar datos estructurados ni auditoría histórica.
    if len(resumen) > 160:
        resumen = resumen[:159] + '…'
    observacion_uno = resumen[:80]
    # Los datos de contacto nunca se reparten hacia ObservacionDos.
    if len(resumen) <= 80:
        for campo, etiqueta in (('ClienteEmail', 'Email'), ('ClienteTelefono', 'Tel.')):
            valor = cliente.get(campo)
            if campo == 'ClienteTelefono' and valor == TELEFONO_NO_INFORMADO:
                continue
            if isinstance(valor, str) and valor.strip():
                parte = f'{etiqueta}: {" ".join(valor.split())}'
                candidato = f'{observacion_uno} | {parte}' if observacion_uno else parte
                if len(candidato) <= 80:
                    observacion_uno = candidato
    if not observacion_uno:
        return {}
    observaciones = {'ObservacionUno': observacion_uno}
    if len(resumen) > 80:
        observaciones['ObservacionDos'] = resumen[80:]
    return observaciones
