function fechaLocal(fecha) {
  const anio = fecha.getFullYear();
  const mes = String(fecha.getMonth() + 1).padStart(2, '0');
  const dia = String(fecha.getDate()).padStart(2, '0');
  return `${anio}-${mes}-${dia}`;
}

export function rangoUltimosSieteDias(ahora = new Date()) {
  const hasta = new Date(ahora.getFullYear(), ahora.getMonth(), ahora.getDate(), 12);
  const desde = new Date(hasta.getFullYear(), hasta.getMonth(), hasta.getDate() - 6, 12);
  return { desde: fechaLocal(desde), hasta: fechaLocal(hasta) };
}

export function aplicarRangoInicial(desde, hasta, ahora = new Date()) {
  if (desde.value || hasta.value) return false;
  const rango = rangoUltimosSieteDias(ahora);
  desde.value = rango.desde;
  hasta.value = rango.hasta;
  return true;
}
