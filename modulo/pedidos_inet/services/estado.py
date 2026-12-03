from ..models import EncPedidoApi


def tiene_envio_previo(pedido: EncPedidoApi) -> bool:
    """Incluye evidencia del contrato histórico, no solo la auditoría nueva."""
    return any((
        pedido.api_documento_numero, pedido.api_documento_atencion,
        pedido.api_documento_codigo, pedido.api_documento_estado,
        pedido.solicitud_cifrada, pedido.respuesta_cifrada,
        pedido.api_json, pedido.api_json_response,
    ))
