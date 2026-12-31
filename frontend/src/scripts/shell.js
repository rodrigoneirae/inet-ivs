const CLAVE_PREFERENCIAS = 'inet-ivs:switcher';
const CLAVE_TEMA = 'inet-ivs:tema';
const CLAVE_MENU = 'inet-ivs:menu';

const MENU_VALIDOS = new Set(['light', 'dark', 'color', 'gradient', 'transparent']);
const HEADER_VALIDOS = new Set(['light', 'dark', 'color', 'gradient', 'transparent']);
const PRIMARY_VALIDOS = new Set(['blue', 'teal', 'green', 'rose', 'violet']);
const NAV_VALIDOS = new Set(['expanded', 'collapsed']);

export const PREFERENCIAS_POR_DEFECTO = Object.freeze({
  menu: 'light',
  header: 'light',
  primary: 'blue',
  nav: 'expanded',
});

export function normalizarPreferencias(valor) {
  const base = { ...PREFERENCIAS_POR_DEFECTO };
  if (!valor || typeof valor !== 'object') return base;
  return {
    menu: MENU_VALIDOS.has(valor.menu) ? valor.menu : base.menu,
    header: HEADER_VALIDOS.has(valor.header) ? valor.header : base.header,
    primary: PRIMARY_VALIDOS.has(valor.primary) ? valor.primary : base.primary,
    nav: NAV_VALIDOS.has(valor.nav) ? valor.nav : base.nav,
  };
}

export function leerPreferencias(almacenamiento) {
  let preferencias = normalizarPreferencias(null);
  try {
    const crudo = almacenamiento && typeof almacenamiento.getItem === 'function'
      ? almacenamiento.getItem(CLAVE_PREFERENCIAS)
      : null;
    if (crudo) {
      preferencias = normalizarPreferencias(JSON.parse(crudo));
    } else {
      const menu = almacenamiento && typeof almacenamiento.getItem === 'function'
        ? almacenamiento.getItem(CLAVE_MENU)
        : null;
      if (menu === 'collapsed') preferencias = { ...preferencias, nav: 'collapsed' };
      if (menu === 'expanded') preferencias = { ...preferencias, nav: 'expanded' };
    }
  } catch {
    preferencias = normalizarPreferencias(null);
  }
  return preferencias;
}

export function normalizarTexto(texto) {
  return String(texto ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

export function filtrarEntradas(entradas, consulta) {
  const termino = normalizarTexto(consulta);
  if (!termino) return [];
  return entradas.filter((entrada) => normalizarTexto(entrada.etiqueta).includes(termino));
}

function guardarPreferencias(almacenamiento, preferencias) {
  try {
    if (almacenamiento && typeof almacenamiento.setItem === 'function') {
      almacenamiento.setItem(CLAVE_PREFERENCIAS, JSON.stringify(preferencias));
    }
  } catch {
    /* El navegador puede bloquear el almacenamiento local. */
  }
}

function esVisible(elemento) {
  if (!elemento || elemento.hidden) return false;
  if (typeof elemento.closest === 'function' && elemento.closest('[hidden]')) return false;
  return true;
}

function contiene(contenedor, objetivo) {
  if (!contenedor || !objetivo) return false;
  if (typeof contenedor.contains === 'function') {
    try {
      return contenedor.contains(objetivo);
    } catch {
      /* Algunos nodos sintéticos no admiten contains. */
    }
  }
  if (contenedor === objetivo) return true;
  let nodo = objetivo;
  while (nodo) {
    if (nodo === contenedor) return true;
    nodo = nodo.parentElement || null;
  }
  return false;
}

function agregar(padre, hijo) {
  if (!padre) return;
  if (typeof padre.append === 'function') padre.append(hijo);
  else if (typeof padre.appendChild === 'function') padre.appendChild(hijo);
}

function vaciar(elemento) {
  if (!elemento) return;
  if (typeof elemento.replaceChildren === 'function') elemento.replaceChildren();
  else elemento.textContent = '';
}

export function iniciarShell(entorno = globalThis) {
  const doc = entorno.document;
  if (!doc) return null;

  const win = entorno.window || entorno;
  const almacenamiento = entorno.localStorage || (win && win.localStorage) || null;
  const html = doc.documentElement;
  if (html && html.dataset && html.dataset.shellInit === 'true') return null;
  if (html && html.dataset) html.dataset.shellInit = 'true';

  const $ = (selector) => {
    if (typeof doc.querySelector !== 'function') return null;
    return doc.querySelector(selector);
  };
  const $$ = (selector) => {
    if (typeof doc.querySelectorAll !== 'function') return [];
    try {
      return Array.from(doc.querySelectorAll(selector));
    } catch {
      return [];
    }
  };

  const enlaces = () => $$('#sidebar .nav-link')
    .filter(esVisible)
    .map((elemento) => {
      const etiquetaNodo = typeof elemento.querySelector === 'function'
        ? elemento.querySelector('.nav-label')
        : null;
      const etiqueta = (etiquetaNodo?.textContent || elemento.getAttribute?.('title') || elemento.textContent || '').trim();
      const href = elemento.getAttribute?.('href') || '';
      return { el: elemento, etiqueta, href };
    })
    .filter((entrada) => entrada.etiqueta);

  let preferencias = leerPreferencias(almacenamiento);
  const htmlClass = html?.classList;
  const temaInicial = (() => {
    try {
      const guardado = almacenamiento && typeof almacenamiento.getItem === 'function'
        ? almacenamiento.getItem(CLAVE_TEMA)
        : null;
      if (guardado === 'light' || guardado === 'dark') return guardado;
    } catch {
      /* Almacenamiento no disponible. */
    }
    const media = typeof win?.matchMedia === 'function'
      ? win.matchMedia('(prefers-color-scheme: dark)')
      : null;
    return media && media.matches ? 'dark' : 'light';
  })();

  function aplicarTema(tema, persistir = false) {
    const oscuro = tema === 'dark';
    if (htmlClass && typeof htmlClass.toggle === 'function') htmlClass.toggle('dark', oscuro);
    if (persistir) {
      try {
        if (almacenamiento && typeof almacenamiento.setItem === 'function') {
          almacenamiento.setItem(CLAVE_TEMA, oscuro ? 'dark' : 'light');
        }
      } catch {
        /* El navegador puede bloquear el almacenamiento local. */
      }
    }
    const meta = $('meta[name="theme-color"]');
    if (meta && typeof meta.setAttribute === 'function') {
      meta.setAttribute('content', oscuro ? '#19202f' : '#003a70');
    }
  }

  function temaActual() {
    return htmlClass && typeof htmlClass.contains === 'function' && htmlClass.contains('dark') ? 'dark' : 'light';
  }

  function aplicarPreferencias(preferenciasActuales, opciones = {}) {
    const { persistirNav = true } = opciones;
    if (html && html.dataset) {
      html.dataset.menuStyles = preferenciasActuales.menu;
      html.dataset.headerStyles = preferenciasActuales.header;
      html.dataset.primary = preferenciasActuales.primary;
    }
    const sidebar = $('#sidebar');
    if (sidebar && sidebar.dataset) {
      const contraido = preferenciasActuales.nav === 'collapsed';
      sidebar.dataset.collapsed = String(contraido);
      const boton = $('#sidebar-collapse');
      if (boton && typeof boton.setAttribute === 'function') {
        boton.setAttribute('aria-expanded', String(!contraido));
        boton.setAttribute('aria-label', contraido ? 'Expandir el menú' : 'Contraer el menú');
      }
      if (persistirNav) {
        try {
          if (almacenamiento && typeof almacenamiento.setItem === 'function') {
            almacenamiento.setItem(CLAVE_MENU, contraido ? 'collapsed' : 'expanded');
          }
        } catch {
          /* El navegador puede bloquear el almacenamiento local. */
        }
      }
    }
  }

  function marcarEstados() {
    const tema = temaActual();
    for (const boton of $$('[data-switcher]')) {
      const grupo = boton.dataset?.switcher;
      const valor = boton.dataset?.value;
      let activo = false;
      if (grupo === 'theme') activo = valor === tema;
      else if (grupo === 'menu') activo = valor === preferencias.menu;
      else if (grupo === 'header') activo = valor === preferencias.header;
      else if (grupo === 'primary') activo = valor === preferencias.primary;
      else if (grupo === 'nav') activo = valor === preferencias.nav;
      if (typeof boton.setAttribute === 'function') boton.setAttribute('aria-pressed', String(activo));
    }
  }

  function sincronizarPerfil() {
    const nombre = ($('#username')?.textContent || '').trim();
    const iniciales = ($('#user-initials')?.textContent || '').trim();
    if (nombre) {
      for (const selector of ['#profile-username', '#profile-username-full']) {
        const objetivo = $(selector);
        if (objetivo) objetivo.textContent = nombre;
      }
    }
    if (iniciales && iniciales !== '–') {
      for (const selector of ['#profile-initials', '#profile-initials-lg']) {
        const objetivo = $(selector);
        if (objetivo) objetivo.textContent = iniciales;
      }
    }
  }

  function sincronizarPantallaCompleta() {
    const boton = $('#fullscreen-toggle');
    if (!boton || typeof boton.setAttribute !== 'function') return;
    const activo = Boolean(doc.fullscreenElement);
    boton.setAttribute('aria-pressed', String(activo));
    boton.setAttribute('aria-label', activo ? 'Salir de pantalla completa' : 'Entrar en pantalla completa');
  }

  // --- Preferencias del switcher ---------------------------------------
  for (const boton of $$('[data-switcher]')) {
    if (typeof boton.addEventListener !== 'function') continue;
    boton.addEventListener('click', () => {
      const grupo = boton.dataset?.switcher;
      const valor = boton.dataset?.value;
      if (!valor) return;
      if (grupo === 'theme') {
        aplicarTema(valor, true);
      } else if (grupo === 'nav') {
        preferencias = normalizarPreferencias({ ...preferencias, nav: valor });
        aplicarPreferencias(preferencias);
        guardarPreferencias(almacenamiento, preferencias);
      } else if (grupo === 'menu' || grupo === 'header' || grupo === 'primary') {
        preferencias = normalizarPreferencias({ ...preferencias, [grupo]: valor });
        aplicarPreferencias(preferencias, { persistirNav: false });
        guardarPreferencias(almacenamiento, preferencias);
      } else {
        return;
      }
      marcarEstados();
    });
  }

  // --- Switcher offcanvas ----------------------------------------------
  let switcherAbierto = false;
  let focoPrevio = null;
  const switcher = $('#theme-switcher');
  const switcherBackdrop = $('#theme-switcher-backdrop');
  const switcherToggle = $('#switcher-toggle');

  function focusablesEn(contenedor) {
    if (!contenedor || typeof contenedor.querySelectorAll !== 'function') return [];
    try {
      return Array.from(contenedor.querySelectorAll('a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])'))
        .filter((elemento) => !elemento.hidden);
    } catch {
      return [];
    }
  }

  function abrirSwitcher() {
    if (!switcher) return;
    focoPrevio = doc.activeElement || null;
    switcher.hidden = false;
    if (switcher.dataset) switcher.dataset.open = 'true';
    if (switcherBackdrop) switcherBackdrop.hidden = false;
    switcherToggle?.setAttribute?.('aria-expanded', 'true');
    switcherAbierto = true;
    const cerrar = $('#switcher-close');
    if (cerrar && typeof cerrar.focus === 'function') cerrar.focus();
  }

  function cerrarSwitcher(devolverFoco = true) {
    if (!switcher) return;
    if (switcher.dataset) switcher.dataset.open = 'false';
    switcher.hidden = true;
    if (switcherBackdrop) switcherBackdrop.hidden = true;
    switcherToggle?.setAttribute?.('aria-expanded', 'false');
    switcherAbierto = false;
    if (devolverFoco) {
      const destino = focoPrevio && typeof focoPrevio.focus === 'function' ? focoPrevio : switcherToggle;
      if (destino && typeof destino.focus === 'function') destino.focus();
    }
  }

  switcherToggle?.addEventListener?.('click', () => {
    if (switcherAbierto) cerrarSwitcher();
    else abrirSwitcher();
  });
  $('#switcher-close')?.addEventListener?.('click', () => cerrarSwitcher());
  switcherBackdrop?.addEventListener?.('click', () => cerrarSwitcher());

  const reset = $('#switcher-reset');
  reset?.addEventListener?.('click', () => {
    preferencias = normalizarPreferencias(null);
    try {
      if (almacenamiento && typeof almacenamiento.removeItem === 'function') {
        almacenamiento.removeItem(CLAVE_PREFERENCIAS);
      }
    } catch {
      /* Almacenamiento no disponible. */
    }
    aplicarTema('light', true);
    aplicarPreferencias(preferencias);
    marcarEstados();
  });

  // --- Dropdowns de perfil y notificaciones ----------------------------
  const dropdowns = [
    { toggle: $('#profile-toggle'), panel: $('#profile-panel') },
    { toggle: $('#notifications-toggle'), panel: $('#notifications-panel') },
  ].filter((item) => item.toggle && item.panel);

  function cerrarDropdowns(excepto = null) {
    for (const item of dropdowns) {
      if (item === excepto) continue;
      item.panel.hidden = true;
      item.toggle.setAttribute?.('aria-expanded', 'false');
    }
  }

  for (const item of dropdowns) {
    item.toggle.addEventListener?.('click', (evento) => {
      evento?.stopPropagation?.();
      const abrir = Boolean(item.panel.hidden);
      cerrarDropdowns(item);
      item.panel.hidden = !abrir;
      item.toggle.setAttribute?.('aria-expanded', String(abrir));
    });
  }

  // --- Búsqueda global sobre las entradas visibles del menú ------------
  const buscador = $('#global-search');
  const resultados = $('#global-search-results');
  const formularioBusqueda = buscador && typeof buscador.closest === 'function'
    ? buscador.closest('form')
    : $('.header-search');
  let controlesResultados = [];
  let indiceActivo = -1;

  function cerrarResultados() {
    if (resultados) {
      resultados.hidden = true;
      vaciar(resultados);
    }
    buscador?.setAttribute?.('aria-expanded', 'false');
    controlesResultados = [];
    indiceActivo = -1;
  }

  function marcarResultadoActivo() {
    controlesResultados.forEach((control, indice) => {
      if (indice === indiceActivo) control.classList?.add('is-active');
      else control.classList?.remove('is-active');
    });
  }

  function mostrarResultados(consulta) {
    if (!resultados || !buscador) return;
    const termino = normalizarTexto(consulta);
    if (!termino) {
      cerrarResultados();
      return;
    }
    const coincidencias = filtrarEntradas(enlaces(), consulta);
    vaciar(resultados);
    controlesResultados = [];
    indiceActivo = -1;
    if (coincidencias.length === 0) {
      const vacio = doc.createElement('p');
      vacio.className = 'search-empty';
      vacio.textContent = `Sin resultados para "${consulta.trim()}".`;
      agregar(resultados, vacio);
    } else {
      const lista = doc.createElement('ul');
      lista.className = 'search-results-list';
      coincidencias.forEach((entrada) => {
        const elementoLista = doc.createElement('li');
        let control;
        if (entrada.href) {
          control = doc.createElement('a');
          control.setAttribute('href', entrada.href);
        } else {
          control = doc.createElement('button');
          control.setAttribute('type', 'button');
        }
        control.className = 'search-result';
        control.setAttribute('role', 'option');
        control.textContent = entrada.etiqueta;
        control.addEventListener?.('click', () => {
          if (!entrada.href) entrada.el.click?.();
          cerrarResultados();
        });
        controlesResultados.push(control);
        agregar(elementoLista, control);
        agregar(lista, elementoLista);
      });
      agregar(resultados, lista);
    }
    resultados.hidden = false;
    buscador.setAttribute?.('aria-expanded', 'true');
  }

  if (formularioBusqueda) {
    formularioBusqueda.addEventListener?.('submit', (evento) => evento?.preventDefault?.());
  }
  buscador?.addEventListener?.('input', () => mostrarResultados(buscador.value || ''));
  buscador?.addEventListener?.('focus', () => {
    if ((buscador.value || '').trim()) mostrarResultados(buscador.value);
  });
  buscador?.addEventListener?.('keydown', (evento) => {
    if (!evento) return;
    if (evento.key === 'Escape') {
      evento.preventDefault?.();
      cerrarResultados();
      return;
    }
    if (evento.key === 'ArrowDown' && resultados?.hidden && (buscador.value || '').trim()) {
      mostrarResultados(buscador.value);
    }
    if (!controlesResultados.length) return;
    if (evento.key === 'ArrowDown') {
      evento.preventDefault?.();
      indiceActivo = (indiceActivo + 1) % controlesResultados.length;
      marcarResultadoActivo();
    } else if (evento.key === 'ArrowUp') {
      evento.preventDefault?.();
      indiceActivo = (indiceActivo - 1 + controlesResultados.length) % controlesResultados.length;
      marcarResultadoActivo();
    } else if (evento.key === 'Enter') {
      evento.preventDefault?.();
      const control = controlesResultados[indiceActivo >= 0 ? indiceActivo : 0];
      control?.click?.();
    }
  });

  // --- Pantalla completa ------------------------------------------------
  const botonPantalla = $('#fullscreen-toggle');
  botonPantalla?.addEventListener?.('click', async () => {
    try {
      if (doc.fullscreenElement) {
        if (typeof doc.exitFullscreen === 'function') await doc.exitFullscreen();
      } else if (html && typeof html.requestFullscreen === 'function') {
        await html.requestFullscreen();
      }
    } catch {
      /* El navegador puede rechazar o no admitir pantalla completa. */
    }
    sincronizarPantallaCompleta();
  });
  doc.addEventListener?.('fullscreenchange', sincronizarPantallaCompleta);

  // --- Eventos globales -------------------------------------------------
  doc.addEventListener?.('click', (evento) => {
    const objetivo = evento?.target;
    for (const item of dropdowns) {
      if (!item.panel.hidden && !contiene(item.toggle, objetivo) && !contiene(item.panel, objetivo)) {
        item.panel.hidden = true;
        item.toggle.setAttribute?.('aria-expanded', 'false');
      }
    }
    if (resultados && !resultados.hidden && formularioBusqueda && !contiene(formularioBusqueda, objetivo)) {
      cerrarResultados();
    }
  });

  doc.addEventListener?.('keydown', (evento) => {
    if (!evento) return;
    if (evento.key === 'Escape') {
      if (switcherAbierto) {
        evento.preventDefault?.();
        cerrarSwitcher();
        return;
      }
      const abierto = dropdowns.find((item) => !item.panel.hidden);
      if (abierto) {
        abierto.panel.hidden = true;
        abierto.toggle.setAttribute?.('aria-expanded', 'false');
        abierto.toggle.focus?.();
        return;
      }
      if (resultados && !resultados.hidden) cerrarResultados();
      return;
    }
    if (evento.key === 'Tab' && switcherAbierto && switcher) {
      const focusables = focusablesEn(switcher);
      if (!focusables.length) return;
      const primero = focusables[0];
      const ultimo = focusables[focusables.length - 1];
      if (evento.shiftKey && doc.activeElement === primero) {
        evento.preventDefault?.();
        ultimo.focus?.();
      } else if (!evento.shiftKey && doc.activeElement === ultimo) {
        evento.preventDefault?.();
        primero.focus?.();
      }
    }
  });

  // --- Observadores de tema y perfil ------------------------------------
  const Observador = win?.MutationObserver || entorno.MutationObserver;
  if (typeof Observador === 'function') {
    if (html) {
      const observadorTema = new Observador(() => {
        aplicarTema(temaActual(), false);
        marcarEstados();
      });
      observadorTema.observe(html, { attributes: true, attributeFilter: ['class'] });
    }
    const observadorPerfil = new Observador(() => sincronizarPerfil());
    for (const selector of ['#username', '#user-initials']) {
      const nodo = $(selector);
      if (nodo) observadorPerfil.observe(nodo, { childList: true, characterData: true, subtree: true });
    }
  }

  // --- Inicialización ---------------------------------------------------
  aplicarTema(temaInicial, false);
  aplicarPreferencias(preferencias);
  marcarEstados();
  sincronizarPerfil();
  sincronizarPantallaCompleta();

  return {
    abrirSwitcher,
    cerrarSwitcher,
    cerrarResultados,
    mostrarResultados,
    cerrarDropdowns,
    sincronizarPerfil,
    aplicarTema,
    aplicarPreferencias,
    obtenerPreferencias: () => ({ ...preferencias }),
  };
}
