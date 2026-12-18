import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const panel = readFileSync(new URL('../src/pages/index.astro', import.meta.url), 'utf8');
const app = readFileSync(new URL('../src/scripts/app.js', import.meta.url), 'utf8');
const styles = readFileSync(new URL('../src/styles/main.css', import.meta.url), 'utf8');

test('la asignación de perfiles tiene más espacio y cabecera accesible', () => {
  assert.match(panel, /<section id="user-profiles" class="w-full min-w-0 px-4 py-6 md:px-8 md:py-10" hidden>/);
  assert.doesNotMatch(panel, /<section id="user-profiles"[^>]*max-w-/);
  assert.match(panel, /<caption class="sr-only">Asignación de perfiles por usuario<\/caption>/);
  assert.match(panel, /<table class="w-full min-w-\[48rem\] text-left text-sm">/);
});

test('los perfiles se muestran como opciones con estado seleccionado y foco visible', () => {
  for (const regla of [
    '.perfil-opcion',
    '.perfil-opcion input',
    '.perfil-opcion-marca::after',
    '.perfil-opcion:has(input:checked)',
    '.perfil-opcion:has(input:focus-visible)',
  ]) {
    assert.ok(styles.includes(regla), `Falta la regla CSS ${regla}`);
  }
  assert.ok(app.includes("catalogoElemento('label', 'perfil-opcion')"));
  assert.ok(app.includes("catalogoElemento('span', 'perfil-opcion-marca')"));
  assert.ok(app.includes("formulario.setAttribute('aria-label', `Perfiles de ${usuario.username}`)"));
});

test('se distingue el estado del usuario y solo se habilita Guardar con cambios', () => {
  assert.ok(app.includes("`chip ${usuario.activo ? 'chip-success' : 'chip-neutral'}`"));
  assert.ok(app.includes("formulario.dataset.estadoInicial = estadoSeleccionPerfiles(formulario)"));
  assert.ok(app.includes('guardar.disabled = true'));
  assert.ok(app.includes("$('#perfiles-usuarios').addEventListener('change'"));
  assert.ok(app.includes("guardar.classList.toggle('btn-primary', cambios)"));
  assert.ok(app.includes('Los cambios se aplican al guardar.'));
});
