export function esPedidoCancelado(estado) {
  return estado === 'CANCELED' || estado === 'CANCELLED';
}
