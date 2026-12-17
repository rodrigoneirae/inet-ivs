import assert from 'node:assert/strict';
import test from 'node:test';

import { tipoErrorInet } from '../src/scripts/tipo-error-inet.js';

test('clasifica errores I-NET sin incluir detalles del pedido en la etiqueta', () => {
  for (const [detalle, esperado] of [
    ['Linea Nro.(2) Producto:32100099. No existe Producto de Ventas: 32100099.; Linea Nro.(2) Producto:32100099. Precio Neto Producto no cuadra.', 'Producto'],
    ['TOTALES. Suma de los montos Netos de las líneas distinta a Total Neto del Documento.', 'Totales'],
    ['RECAUDACIÓN. Forma de Pago código: 22, requiere valor número de Cuotas.', 'Recaudación'],
    ['El cliente no existe en I-NET.', 'Cliente'],
    ['Configura el canal YAKU antes de crear el pedido.', 'Configuración'],
    ['No fue posible autenticar con Informat.', 'Conexión'],
    ['Producto no existe; TOTALES. Total IVA no coincide.', 'Varios errores'],
    ['<script>rechazo</script>', 'Otro error'],
    ['', 'Otro error'],
  ]) {
    assert.equal(tipoErrorInet(detalle), esperado);
  }
});
