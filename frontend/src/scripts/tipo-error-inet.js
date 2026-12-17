const CATEGORIAS = [
  ['Producto', /\bproducto(?:s)?\b|\bsku\b|\bl[ií]nea\s*nro\b/i],
  ['Totales', /\btotales\b|\btotal\s+neto\b|\btotal\s+iva\b|\bconcepto\s+c[oó]digo\b/i],
  ['Recaudación', /\brecaudaci[oó]n\b|\bforma\s+de\s+pago\b|\bcuotas?\b|\bcup[oó]n\b/i],
  ['Cliente', /\bcliente\b|\brut\b|\braz[oó]n\s+social\b|\bdirecci[oó]n\b/i],
  ['Configuración', /\bconfigur(?:a|aci[oó]n)\b|\bmaestro\b|\bregla\s+activa\b/i],
  ['Documento', /\bdocumento\b|\bfactura\b|\bboleta\b|\breferencia\b|\borden\s+de\s+compra\b/i],
  ['Conexión', /\bconexi[oó]n\b|\btimeout\b|\bautentic(?:ar|aci[oó]n)\b|\bservicio\s+no\s+disponible\b/i],
];

export function tipoErrorInet(mensaje) {
  if (typeof mensaje !== 'string' || !mensaje.trim()) return 'Otro error';
  const categorias = new Set();
  for (const parte of mensaje.split(/[;\n]+/)) {
    const categoria = CATEGORIAS.find(([, patron]) => patron.test(parte));
    categorias.add(categoria ? categoria[0] : 'Otro error');
  }
  return categorias.size === 1 ? [...categorias][0] : 'Varios errores';
}
