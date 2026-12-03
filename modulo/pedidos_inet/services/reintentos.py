"""Clasificación conservadora del rechazo y revisión optimista del reintento."""

import hashlib
import re
from typing import Any

from ..models import EncPedidoApi
from .auditoria import AuditoriaNoDisponible, descifrar


def revision_reintento(pedido: EncPedidoApi) -> str:
    return hashlib.sha256(
        (pedido.solicitud_cifrada + '\0' + pedido.respuesta_cifrada).encode(),
    ).hexdigest()


def rechazo_confirmado(pedido: EncPedidoApi) -> bool:
    if (pedido.estado_envio != 'ER' or not pedido.solicitud_cifrada or not pedido.respuesta_cifrada
            or any((pedido.api_documento_numero, pedido.api_documento_atencion,
                    pedido.api_documento_codigo, pedido.api_documento_estado,
                    pedido.api_json, pedido.api_json_response))):
        return False
    try:
        datos = descifrar(pedido.respuesta_cifrada)
    except AuditoriaNoDisponible:
        return False
    proceso = datos.get('RespuestaProceso')
    if (not isinstance(proceso, dict) or type(proceso.get('Tipo')) is not int
            or proceso['Tipo'] != 1 or proceso.get('Datos')):
        return False
    errores = proceso.get('Errores')
    if not isinstance(errores, list) or not errores or len(errores) > 1000:
        return False
    for error in errores:
        if (not isinstance(error, dict) or type(error.get('ErrorCodigo')) is not int
                or error['ErrorCodigo'] not in (1, 2, 3)
                or not isinstance(error.get('ErrorDescripcion'), str)
                or not error['ErrorDescripcion'].strip()):
            return False
        texto = error['ErrorDescripcion'].casefold()
        # Una referencia duplicada puede indicar que otro envío ya creó el
        # documento. Exige conciliación, aunque venga en una respuesta Tipo=1.
        if re.search(r'referencia.*(existe|registrad|duplicad)|'
                     r'(existe|registrad|duplicad).*referencia|duplicad|'
                     r'(documento|atenci[oó]n).*ya.*(exist|registr|cread|generad)|'
                     r'time.?out|tiempo de espera|resultado incierto', texto):
            return False
    return True


def error_seguro(pedido: EncPedidoApi, mensaje: str) -> str:
    campos = (
        'cliente_codigo', 'cliente_nombre', 'cliente_direccion', 'cliente_email',
        'cliente_telefono', 'cliente_giro', 'cliente_comuna', 'cliente_ciudad',
        'cliente_region', 'cliente_adicional_codigo', 'vendedor',
        'vendedor2', 'despacho_direccion', 'despacho_transportista', 'despacho_chofer',
        'despacho_patente', 'usuario', 'pasaporte',
    )
    privados = sorted((str(getattr(pedido, nombre) or '') for nombre in campos), key=len, reverse=True)
    for privado in privados:
        if len(privado) >= 4:
            mensaje = re.sub(re.escape(privado), '[dato reservado]', mensaje, flags=re.IGNORECASE)
    mensaje = re.sub(r'\b[0-9a-fA-F]{32,}\b', '[dato reservado]', mensaje)
    mensaje = re.sub(r'\b(token|password|authorization)\s*[:=]\s*\S+', r'\1=[dato reservado]',
                     mensaje, flags=re.IGNORECASE)
    mensaje = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[correo reservado]', mensaje)
    return mensaje[:2000]


def errores_guardados(pedido: EncPedidoApi, respuesta_cifrada: str) -> list[dict[str, Any]]:
    if not respuesta_cifrada:
        return []
    try:
        proceso = descifrar(respuesta_cifrada).get('RespuestaProceso', {})
    except AuditoriaNoDisponible:
        return [{'codigo': None, 'descripcion': 'No fue posible leer la respuesta guardada. Requiere revisión.'}]
    errores = proceso.get('Errores', []) if isinstance(proceso, dict) else []
    if not isinstance(errores, list):
        return []
    return [{
        'codigo': error.get('ErrorCodigo') if type(error.get('ErrorCodigo')) is int else None,
        'descripcion': error_seguro(pedido, str(error.get('ErrorDescripcion', 'Error de I-NET'))),
    } for error in errores[:50] if isinstance(error, dict)]
