import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const detalle = readFileSync(new URL('../src/scripts/detalle-venta.js', import.meta.url), 'utf8');

test('el resumen de atención muestra bodega y observaciones de I-NET', () => {
  const resumen = detalle.split("campos(el('venta-detalle-resumen'), [")[1]
    .split("campos(el('venta-panel-despacho'), [")[0];
  assert.match(resumen, /\['Bodega de salida', etiqueta\(datos\.despacho\.bodega\)\]/);
  assert.match(resumen, /\['Glosa del documento', datos\.otros\.glosa\]/);
  assert.match(resumen, /\['Observación uno', datos\.otros\.observacion_uno\]/);
  assert.match(resumen, /\['Observación dos', datos\.otros\.observacion_dos\]/);
});

test('la atención sin pedido puede descargar su copia PDF', () => {
  assert.match(detalle, /hidden = !datos\.pedido && !datos\.atencion/);
  assert.match(detalle, /Atencion_\$\{datosActuales\.atencion\}_\$\{datosActuales\.tipo\}\.pdf/);
  assert.match(detalle, /'Ver PDF de la atención'/);
});
