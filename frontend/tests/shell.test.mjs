import assert from 'node:assert/strict';
import test from 'node:test';
import {
  filtrarEntradas,
  iniciarShell,
  leerPreferencias,
  normalizarPreferencias,
  normalizarTexto,
} from '../src/scripts/shell.js';

class ClassListFalsa {
  constructor() {
    this.valores = new Set();
  }
  add(...nombres) {
    for (const nombre of nombres) this.valores.add(nombre);
  }
  remove(...nombres) {
    for (const nombre of nombres) this.valores.delete(nombre);
  }
  contains(nombre) {
    return this.valores.has(nombre);
  }
  toggle(nombre, activo) {
    const estado = activo === undefined ? !this.valores.has(nombre) : Boolean(activo);
    if (estado) this.valores.add(nombre);
    else this.valores.delete(nombre);
    return estado;
  }
}

class ObservadorFalso {
  static instancias = [];
  constructor(callback) {
    this.callback = callback;
    this.objetivos = [];
    ObservadorFalso.instancias.push(this);
  }
  observe(objetivo) {
    this.objetivos.push(objetivo);
  }
}

function coincideSimple(nodo, selector) {
  const limpio = selector.trim();
  if (!limpio) return false;
  if (limpio.includes(',')) return limpio.split(',').some((parte) => coincideSimple(nodo, parte));
  if (limpio.startsWith('#')) return nodo.id === limpio.slice(1);
  if (limpio.startsWith('.')) return nodo.classList.contains(limpio.slice(1));
  const conAtributo = limpio.match(/^([a-z]+)?\[([^\]=]+)(?:=["']?([^"'\]]+)["']?)?\]$/);
  if (conAtributo) {
    const [, tag, atributo, valor] = conAtributo;
    if (tag && nodo.tagName !== tag.toUpperCase()) return false;
    const actual = nodo.attributes[atributo] ?? nodo[atributo];
    if (valor === undefined) return actual !== undefined && actual !== null && actual !== false;
    return String(actual) === valor;
  }
  if (limpio === 'a[href]') return nodo.tagName === 'A' && Boolean(nodo.attributes.href);
  if (limpio === 'button:not([disabled])') return nodo.tagName === 'BUTTON' && !nodo.attributes.disabled;
  if (/^(input|select|textarea)$/.test(limpio)) return nodo.tagName === limpio.toUpperCase();
  if (limpio.startsWith('[tabindex]')) return false;
  if (limpio.startsWith('[') && limpio.includes(':not(')) return false;
  if (/^[a-z]+$/i.test(limpio)) return nodo.tagName === limpio.toUpperCase();
  return false;
}

class NodoFalso {
  constructor(doc, tag, opciones = {}) {
    this.doc = doc;
    this.tagName = tag.toUpperCase();
    this.id = opciones.id || '';
    this.hidden = Boolean(opciones.hidden);
    this.dataset = { ...(opciones.dataset || {}) };
    this.attributes = { ...(opciones.attributes || {}) };
    if (this.id) this.attributes.id = this.id;
    this.children = [];
    this.parentElement = null;
    this.listeners = {};
    this.textContent = opciones.textContent || '';
    this.value = opciones.value || '';
    this.classList = new ClassListFalsa();
    this.className = opciones.className || '';
  }
  set className(valor) {
    this._className = valor;
    this.classList = new ClassListFalsa();
    for (const clase of String(valor || '').split(/\s+/).filter(Boolean)) this.classList.add(clase);
  }
  get className() {
    return this._className || '';
  }
  append(...nodos) {
    for (const nodo of nodos) {
      nodo.parentElement = this;
      this.children.push(nodo);
    }
  }
  replaceChildren(...nodos) {
    this.children = [];
    this.append(...nodos);
  }
  contains(nodo) {
    let actual = nodo;
    while (actual) {
      if (actual === this) return true;
      actual = actual.parentElement;
    }
    return false;
  }
  setAttribute(nombre, valor) {
    this.attributes[nombre] = String(valor);
    if (nombre === 'id') this.id = String(valor);
    if (nombre === 'class') this.className = String(valor);
  }
  getAttribute(nombre) {
    return this.attributes[nombre] ?? null;
  }
  addEventListener(tipo, callback) {
    (this.listeners[tipo] ||= []).push(callback);
  }
  dispatch(tipo, evento = {}) {
    const completo = {
      target: this,
      currentTarget: this,
      preventDefault() { this.defaultPrevented = true; },
      stopPropagation() { this.propagacionDetenida = true; },
      ...evento,
    };
    for (const callback of this.listeners[tipo] || []) callback(completo);
    return completo;
  }
  click() {
    return this.dispatch('click');
  }
  focus() {
    this.doc.activeElement = this;
  }
  closest(selector) {
    let actual = this;
    while (actual) {
      if (selector === 'form' && actual.tagName === 'FORM') return actual;
      if (selector === '[hidden]' && actual.hidden) return actual;
      if (selector.startsWith('.') && actual.classList?.contains(selector.slice(1))) return actual;
      actual = actual.parentElement;
    }
    return null;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  querySelectorAll(selector) {
    const resultados = [];
    const visitar = (nodo) => {
      for (const hijo of nodo.children) {
        if (coincideSimple(hijo, selector)) resultados.push(hijo);
        visitar(hijo);
      }
    };
    visitar(this);
    return resultados;
  }
}

function crearEntorno({ storageInicial = {}, temaOscuroSistema = false } = {}) {
  ObservadorFalso.instancias = [];
  const almacen = new Map(Object.entries(storageInicial));
  const localStorage = {
    getItem: (clave) => (almacen.has(clave) ? almacen.get(clave) : null),
    setItem: (clave, valor) => almacen.set(clave, String(valor)),
    removeItem: (clave) => almacen.delete(clave),
  };

  const nodosPorId = new Map();
  const registrar = (nodo) => {
    if (nodo.id) nodosPorId.set(nodo.id, nodo);
    return nodo;
  };

  const documentElement = new NodoFalso(null, 'html');
  documentElement.dataset = {};
  documentElement.classList = new ClassListFalsa();
  documentElement.requestFullscreen = async () => {
    doc.fullscreenElement = documentElement;
  };

  const doc = {
    documentElement,
    body: null,
    activeElement: null,
    fullscreenElement: null,
    listeners: {},
    querySelector(selector) {
      if (selector === 'meta[name="theme-color"]') return metaTema;
      if (selector.startsWith('#') && !selector.includes(' ')) return nodosPorId.get(selector.slice(1)) || null;
      return this.querySelectorAll(selector)[0] || null;
    },
    querySelectorAll(selector) {
      const todos = [];
      const visitar = (nodo) => {
        for (const hijo of nodo.children) {
          todos.push(hijo);
          visitar(hijo);
        }
      };
      visitar(documentElement);
      const adicionales = [...nodosPorId.values()].filter((nodo) => !todos.includes(nodo));
      const universo = [...todos, ...adicionales];
      if (selector === '[data-switcher]') return universo.filter((nodo) => nodo.dataset.switcher);
      if (selector === '#sidebar .nav-link') {
        const sidebar = nodosPorId.get('sidebar');
        return sidebar ? universo.filter((nodo) => nodo.classList.contains('nav-link') && sidebar.contains(nodo)) : [];
      }
      return universo.filter((nodo) => coincideSimple(nodo, selector));
    },
    createElement(tag) {
      return new NodoFalso(doc, tag);
    },
    addEventListener(tipo, callback) {
      (this.listeners[tipo] ||= []).push(callback);
    },
    dispatch(tipo, evento = {}) {
      const completo = {
        target: null,
        preventDefault() { this.defaultPrevented = true; },
        stopPropagation() {},
        ...evento,
      };
      for (const callback of this.listeners[tipo] || []) callback(completo);
      return completo;
    },
    exitFullscreen: async () => {
      doc.fullscreenElement = null;
    },
  };
  documentElement.doc = doc;
  doc.body = new NodoFalso(doc, 'body');

  const metaTema = new NodoFalso(doc, 'meta', { attributes: { name: 'theme-color', content: '#003a70' } });

  // Sidebar y enlaces
  const sidebar = registrar(new NodoFalso(doc, 'aside', { id: 'sidebar', dataset: { collapsed: 'false', state: 'closed' } }));
  const nav = new NodoFalso(doc, 'nav');
  sidebar.append(nav);
  const crearEnlace = (id, etiqueta, { href, hidden = false, dentroOculto = false } = {}) => {
    const enlace = registrar(new NodoFalso(doc, href ? 'a' : 'button', {
      id, className: 'nav-link', hidden, attributes: href ? { href, title: etiqueta } : { title: etiqueta },
    }));
    const label = new NodoFalso(doc, 'span', { className: 'nav-label', textContent: etiqueta });
    enlace.append(label);
    if (dentroOculto) {
      const detalles = new NodoFalso(doc, 'details', { hidden: true });
      detalles.append(enlace);
      nav.append(detalles);
    } else {
      nav.append(enlace);
    }
    return enlace;
  };
  crearEnlace('nav-home', 'Inicio', { href: '/' });
  crearEnlace('nav-orders', 'Pedidos AnyMarket', { href: '/pedidos/' });
  crearEnlace('nav-shopify', 'Pedidos Shopify', { href: '/shopify/pedidos/' });
  crearEnlace('nav-resumen-logistico', 'Resumen logístico', { href: '/ecommerce/resumen-logistico/' });
  crearEnlace('nav-catalogo', 'Catálogo', { href: '/catalogo/' });
  crearEnlace('nav-configuracion', 'Configuración oculta', { href: '/configuracion/', hidden: true });
  crearEnlace('nav-secreto', 'Menú oculto', { href: '/oculto/', dentroOculto: true });
  registrar(new NodoFalso(doc, 'button', { id: 'sidebar-collapse' }));

  // Perfil y usuarios
  const username = registrar(new NodoFalso(doc, 'span', { id: 'username', textContent: 'María Pérez' }));
  const userInitials = registrar(new NodoFalso(doc, 'span', { id: 'user-initials', textContent: 'MP' }));
  const profileUsername = registrar(new NodoFalso(doc, 'span', { id: 'profile-username' }));
  const profileUsernameFull = registrar(new NodoFalso(doc, 'p', { id: 'profile-username-full' }));
  const profileInitials = registrar(new NodoFalso(doc, 'span', { id: 'profile-initials', textContent: '–' }));
  const profileInitialsLg = registrar(new NodoFalso(doc, 'span', { id: 'profile-initials-lg', textContent: '–' }));

  // Dropdowns
  const profileToggle = registrar(new NodoFalso(doc, 'button', { id: 'profile-toggle' }));
  const profilePanel = registrar(new NodoFalso(doc, 'div', { id: 'profile-panel', hidden: true }));
  const notificationsToggle = registrar(new NodoFalso(doc, 'button', { id: 'notifications-toggle' }));
  const notificationsPanel = registrar(new NodoFalso(doc, 'div', { id: 'notifications-panel', hidden: true }));
  const fuera = new NodoFalso(doc, 'div', { id: 'fuera' });

  // Búsqueda
  const formBusqueda = new NodoFalso(doc, 'form', { className: 'header-search' });
  const globalSearch = registrar(new NodoFalso(doc, 'input', { id: 'global-search' }));
  const searchResults = registrar(new NodoFalso(doc, 'div', { id: 'global-search-results', hidden: true }));
  formBusqueda.append(globalSearch, searchResults);

  // Switcher
  const themeSwitcher = registrar(new NodoFalso(doc, 'aside', { id: 'theme-switcher', hidden: true, dataset: { open: 'false' } }));
  const switcherBackdrop = registrar(new NodoFalso(doc, 'div', { id: 'theme-switcher-backdrop', hidden: true }));
  const switcherToggle = registrar(new NodoFalso(doc, 'button', { id: 'switcher-toggle' }));
  const switcherClose = registrar(new NodoFalso(doc, 'button', { id: 'switcher-close' }));
  const switcherReset = registrar(new NodoFalso(doc, 'button', { id: 'switcher-reset' }));
  themeSwitcher.append(switcherClose, switcherReset);

  const botonesSwitcher = [
    ['theme', 'light'], ['theme', 'dark'],
    ['menu', 'light'], ['menu', 'dark'], ['menu', 'color'], ['menu', 'gradient'], ['menu', 'transparent'],
    ['header', 'light'], ['header', 'dark'], ['header', 'color'], ['header', 'gradient'], ['header', 'transparent'],
    ['primary', 'blue'], ['primary', 'teal'], ['primary', 'green'], ['primary', 'rose'], ['primary', 'violet'],
    ['nav', 'expanded'], ['nav', 'collapsed'],
  ].map(([switcher, value]) => new NodoFalso(doc, 'button', {
    className: 'switcher-option',
    dataset: { switcher, value },
    attributes: { 'aria-pressed': 'false' },
  }));
  themeSwitcher.append(...botonesSwitcher);
  const botonSwitcher = (grupo, valor) => botonesSwitcher.find(
    (boton) => boton.dataset.switcher === grupo && boton.dataset.value === valor,
  );

  // Pantalla completa
  const fullscreenToggle = registrar(new NodoFalso(doc, 'button', { id: 'fullscreen-toggle' }));

  documentElement.append(metaTema);
  for (const nodo of nodosPorId.values()) {
    if (nodo !== documentElement && !nodo.parentElement) documentElement.append(nodo);
  }

  const window = {
    localStorage,
    matchMedia: () => ({ matches: temaOscuroSistema }),
    MutationObserver: ObservadorFalso,
  };
  const entorno = { document: doc, window, localStorage };

  const api = iniciarShell(entorno);

  const notificarObservadores = () => {
    for (const observador of ObservadorFalso.instancias) observador.callback();
  };

  return {
    entorno, api, doc, almacen, localStorage, documentElement, metaTema, sidebar,
    username, userInitials, profileUsername, profileUsernameFull, profileInitials, profileInitialsLg,
    profileToggle, profilePanel, notificationsToggle, notificationsPanel, fuera,
    formBusqueda, globalSearch, searchResults,
    themeSwitcher, switcherBackdrop, switcherToggle, switcherClose, switcherReset, botonSwitcher,
    fullscreenToggle, nav, notificarObservadores,
  };
}

test('las preferencias se normalizan y respetan valores válidos', () => {
  assert.deepEqual(normalizarPreferencias(null), { menu: 'light', header: 'light', primary: 'blue', nav: 'expanded' });
  assert.deepEqual(normalizarPreferencias({ menu: 'color', header: 'dark', primary: 'teal', nav: 'collapsed' }), {
    menu: 'color', header: 'dark', primary: 'teal', nav: 'collapsed',
  });
  assert.deepEqual(normalizarPreferencias({ menu: 'ataque', header: 3, primary: 'x', nav: '' }), {
    menu: 'light', header: 'light', primary: 'blue', nav: 'expanded',
  });
});

test('la búsqueda ignora tildes y mayúsculas y filtra por etiqueta', () => {
  assert.equal(normalizarTexto('  Resumen LOGÍSTICO '), 'resumen logistico');
  const entradas = [
    { etiqueta: 'Pedidos AnyMarket', href: '/pedidos/' },
    { etiqueta: 'Resumen logístico', href: '/ecommerce/resumen-logistico/' },
  ];
  assert.deepEqual(filtrarEntradas(entradas, 'resumen logistico').map((e) => e.etiqueta), ['Resumen logístico']);
  assert.deepEqual(filtrarEntradas(entradas, ''), []);
  assert.deepEqual(filtrarEntradas(entradas, 'inexistente'), []);
});

test('las preferencias guardadas se aplican al iniciar el shell', () => {
  const ambiente = crearEntorno({
    storageInicial: {
      'inet-ivs:switcher': JSON.stringify({ menu: 'color', header: 'dark', primary: 'teal', nav: 'collapsed' }),
      'inet-ivs:tema': 'dark',
    },
  });
  assert.equal(ambiente.documentElement.dataset.menuStyles, 'color');
  assert.equal(ambiente.documentElement.dataset.headerStyles, 'dark');
  assert.equal(ambiente.documentElement.dataset.primary, 'teal');
  assert.equal(ambiente.sidebar.dataset.collapsed, 'true');
  assert.equal(ambiente.almacen.get('inet-ivs:menu'), 'collapsed');
  assert.equal(ambiente.documentElement.classList.contains('dark'), true);
  assert.equal(ambiente.metaTema.attributes.content, '#19202f');
  assert.equal(ambiente.botonSwitcher('menu', 'color').attributes['aria-pressed'], 'true');
  assert.equal(ambiente.botonSwitcher('theme', 'dark').attributes['aria-pressed'], 'true');
  assert.equal(ambiente.botonSwitcher('nav', 'collapsed').attributes['aria-pressed'], 'true');
  assert.equal(ambiente.profileUsername.textContent, 'María Pérez');
  assert.equal(ambiente.profileUsernameFull.textContent, 'María Pérez');
  assert.equal(ambiente.profileInitials.textContent, 'MP');
  assert.equal(ambiente.profileInitialsLg.textContent, 'MP');
});

test('sin preferencias del switcher se respeta el estado previo del menú', () => {
  const ambiente = crearEntorno({ storageInicial: { 'inet-ivs:menu': 'collapsed' } });
  assert.equal(ambiente.sidebar.dataset.collapsed, 'true');
  assert.equal(ambiente.botonSwitcher('nav', 'collapsed').attributes['aria-pressed'], 'true');
  assert.equal(leerPreferencias(ambiente.localStorage).nav, 'collapsed');
});

test('el switcher aplica y persiste tema, estilos, color y navegación', () => {
  const ambiente = crearEntorno();
  assert.equal(ambiente.botonSwitcher('theme', 'light').attributes['aria-pressed'], 'true');

  ambiente.botonSwitcher('menu', 'gradient').click();
  assert.equal(ambiente.documentElement.dataset.menuStyles, 'gradient');
  assert.equal(JSON.parse(ambiente.almacen.get('inet-ivs:switcher')).menu, 'gradient');

  ambiente.botonSwitcher('header', 'color').click();
  assert.equal(ambiente.documentElement.dataset.headerStyles, 'color');

  ambiente.botonSwitcher('primary', 'rose').click();
  assert.equal(ambiente.documentElement.dataset.primary, 'rose');
  assert.equal(JSON.parse(ambiente.almacen.get('inet-ivs:switcher')).primary, 'rose');
  assert.equal(ambiente.botonSwitcher('primary', 'rose').attributes['aria-pressed'], 'true');
  assert.equal(ambiente.botonSwitcher('primary', 'blue').attributes['aria-pressed'], 'false');

  ambiente.botonSwitcher('nav', 'collapsed').click();
  assert.equal(ambiente.sidebar.dataset.collapsed, 'true');
  assert.equal(ambiente.almacen.get('inet-ivs:menu'), 'collapsed');

  ambiente.botonSwitcher('theme', 'dark').click();
  assert.equal(ambiente.documentElement.classList.contains('dark'), true);
  assert.equal(ambiente.almacen.get('inet-ivs:tema'), 'dark');
  assert.equal(ambiente.metaTema.attributes.content, '#19202f');
  assert.equal(ambiente.botonSwitcher('theme', 'dark').attributes['aria-pressed'], 'true');
});

test('restablecer vuelve a los valores por defecto y al tema claro', () => {
  const ambiente = crearEntorno({
    storageInicial: {
      'inet-ivs:switcher': JSON.stringify({ menu: 'dark', header: 'gradient', primary: 'violet', nav: 'collapsed' }),
      'inet-ivs:tema': 'dark',
      'inet-ivs:menu': 'collapsed',
    },
  });
  ambiente.switcherReset.click();
  assert.equal(ambiente.documentElement.dataset.menuStyles, 'light');
  assert.equal(ambiente.documentElement.dataset.headerStyles, 'light');
  assert.equal(ambiente.documentElement.dataset.primary, 'blue');
  assert.equal(ambiente.sidebar.dataset.collapsed, 'false');
  assert.equal(ambiente.almacen.get('inet-ivs:menu'), 'expanded');
  assert.equal(ambiente.almacen.has('inet-ivs:switcher'), false);
  assert.equal(ambiente.documentElement.classList.contains('dark'), false);
  assert.equal(ambiente.almacen.get('inet-ivs:tema'), 'light');
  assert.equal(ambiente.metaTema.attributes.content, '#003a70');
  assert.equal(ambiente.botonSwitcher('theme', 'light').attributes['aria-pressed'], 'true');
});

test('los dropdowns se abren, cierran entre sí, con Escape y con clic fuera', () => {
  const ambiente = crearEntorno();
  ambiente.profileToggle.click();
  assert.equal(ambiente.profilePanel.hidden, false);
  assert.equal(ambiente.profileToggle.attributes['aria-expanded'], 'true');

  ambiente.notificationsToggle.click();
  assert.equal(ambiente.profilePanel.hidden, true);
  assert.equal(ambiente.profileToggle.attributes['aria-expanded'], 'false');
  assert.equal(ambiente.notificationsPanel.hidden, false);

  ambiente.doc.dispatch('keydown', { key: 'Escape' });
  assert.equal(ambiente.notificationsPanel.hidden, true);
  assert.equal(ambiente.notificationsToggle.attributes['aria-expanded'], 'false');

  ambiente.profileToggle.click();
  assert.equal(ambiente.profilePanel.hidden, false);
  ambiente.doc.dispatch('click', { target: ambiente.fuera });
  assert.equal(ambiente.profilePanel.hidden, true);
});

test('la búsqueda global lista entradas visibles, ignora tildes y navega con teclado', () => {
  const ambiente = crearEntorno();
  ambiente.globalSearch.value = 'resumen logistico';
  ambiente.globalSearch.dispatch('input');
  assert.equal(ambiente.searchResults.hidden, false);
  assert.equal(ambiente.globalSearch.attributes['aria-expanded'], 'true');
  const controles = ambiente.searchResults.querySelectorAll('.search-result');
  assert.deepEqual(controles.map((control) => control.textContent), ['Resumen logístico']);
  assert.equal(controles[0].attributes.href, '/ecommerce/resumen-logistico/');

  ambiente.globalSearch.dispatch('keydown', { key: 'ArrowDown' });
  assert.equal(controles[0].classList.contains('is-active'), true);
  ambiente.globalSearch.dispatch('keydown', { key: 'Enter' });
  assert.equal(ambiente.searchResults.hidden, true);

  ambiente.globalSearch.value = 'oculto';
  ambiente.globalSearch.dispatch('input');
  assert.equal(ambiente.searchResults.querySelectorAll('.search-result').length, 0);
  const vacio = ambiente.searchResults.children[0];
  assert.match(vacio.textContent, /Sin resultados/);
  assert.equal(vacio.textContent.includes('Menú oculto'), false);

  ambiente.globalSearch.value = 'inicio';
  ambiente.globalSearch.dispatch('input');
  const inicio = ambiente.searchResults.querySelectorAll('.search-result')[0];
  inicio.click();
  assert.equal(ambiente.searchResults.hidden, true);
});

test('el offcanvas se abre con foco, se cierra con Escape y devuelve el foco', () => {
  const ambiente = crearEntorno();
  ambiente.switcherToggle.focus();
  ambiente.switcherToggle.click();
  assert.equal(ambiente.themeSwitcher.hidden, false);
  assert.equal(ambiente.themeSwitcher.dataset.open, 'true');
  assert.equal(ambiente.switcherBackdrop.hidden, false);
  assert.equal(ambiente.switcherToggle.attributes['aria-expanded'], 'true');
  assert.equal(ambiente.doc.activeElement, ambiente.switcherClose);

  ambiente.doc.dispatch('keydown', { key: 'Escape' });
  assert.equal(ambiente.themeSwitcher.hidden, true);
  assert.equal(ambiente.themeSwitcher.dataset.open, 'false');
  assert.equal(ambiente.switcherBackdrop.hidden, true);
  assert.equal(ambiente.switcherToggle.attributes['aria-expanded'], 'false');
  assert.equal(ambiente.doc.activeElement, ambiente.switcherToggle);

  ambiente.switcherToggle.click();
  ambiente.switcherBackdrop.click();
  assert.equal(ambiente.themeSwitcher.hidden, true);
});

test('pantalla completa alterna el estado y refleja fullscreenchange', async () => {
  const ambiente = crearEntorno();
  await ambiente.fullscreenToggle.dispatch('click');
  assert.equal(ambiente.doc.fullscreenElement, ambiente.documentElement);
  assert.equal(ambiente.fullscreenToggle.attributes['aria-pressed'], 'true');
  assert.equal(ambiente.fullscreenToggle.attributes['aria-label'], 'Salir de pantalla completa');

  ambiente.documentElement.doc.fullscreenElement = null;
  ambiente.doc.dispatch('fullscreenchange');
  assert.equal(ambiente.fullscreenToggle.attributes['aria-pressed'], 'false');
  assert.equal(ambiente.fullscreenToggle.attributes['aria-label'], 'Entrar en pantalla completa');
});

test('el perfil se sincroniza cuando cambia el usuario del menú', () => {
  const ambiente = crearEntorno();
  ambiente.username.textContent = 'Operador Nuevo';
  ambiente.userInitials.textContent = 'ON';
  ambiente.notificarObservadores();
  assert.equal(ambiente.profileUsername.textContent, 'Operador Nuevo');
  assert.equal(ambiente.profileUsernameFull.textContent, 'Operador Nuevo');
  assert.equal(ambiente.profileInitials.textContent, 'ON');
  assert.equal(ambiente.profileInitialsLg.textContent, 'ON');
});

test('el cambio de tema desde el conmutador encabezado actualiza el switcher y la meta', () => {
  const ambiente = crearEntorno();
  ambiente.documentElement.classList.toggle('dark', true);
  ambiente.notificarObservadores();
  assert.equal(ambiente.metaTema.attributes.content, '#19202f');
  assert.equal(ambiente.botonSwitcher('theme', 'dark').attributes['aria-pressed'], 'true');
});
