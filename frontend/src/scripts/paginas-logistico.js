export function paginasVisibles(actual, total) {
  const cantidad = Math.max(1, total);
  const inicio = Math.min(Math.max(1, actual - 2), Math.max(1, cantidad - 4));
  return Array.from({ length: Math.min(5, cantidad - inicio + 1) }, (_, indice) => inicio + indice);
}
