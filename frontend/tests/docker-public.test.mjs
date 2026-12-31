import assert from 'node:assert/strict';
import { access, readFile } from 'node:fs/promises';
import test from 'node:test';

for (const [dockerfile, origen] of [
  ['../../Dockerfile', 'frontend/public'],
  ['../Dockerfile', 'public'],
]) {
  test(`${dockerfile} incluye los recursos públicos en el build Astro`, async () => {
    const contenido = await readFile(new URL(dockerfile, import.meta.url), 'utf8');
    const copia = `COPY ${origen} ./public`;
    assert.ok(contenido.split(/\r?\n/).includes(copia));
    assert.ok(contenido.indexOf(copia) < contenido.indexOf('RUN npm run build'));
    await Promise.all(['LOGO-INVERSIERRA.png', 'toggle-logo.png']
      .map(nombre => access(new URL(`../public/${nombre}`, import.meta.url))));
  });
}
