// Minimal DOM for `node --test` (no dependencies). The HTML-injection sinks THROW and are counted,
// so any code path that uses innerHTML/outerHTML/insertAdjacentHTML/document.write fails a test.

export const sinks = { calls: [] };

function sink(name) {
  sinks.calls.push(name);
  throw new Error(`DOM sink used: ${name}`);
}

class Node {
  constructor(nodeType) {
    this.nodeType = nodeType;
    this.childNodes = [];
    this.parentNode = null;
    this._listeners = {};
  }

  get firstChild() {
    return this.childNodes[0] ?? null;
  }

  appendChild(child) {
    if (child.nodeType === 11) {
      for (const c of [...child.childNodes]) this.appendChild(c);
      return child;
    }
    if (child.parentNode) child.parentNode.childNodes = child.parentNode.childNodes.filter((c) => c !== child);
    child.parentNode = this;
    this.childNodes.push(child);
    return child;
  }

  append(...nodes) {
    for (const n of nodes) this.appendChild(typeof n === 'string' ? new Text(n) : n);
  }

  replaceChildren(...nodes) {
    for (const c of this.childNodes) c.parentNode = null;
    this.childNodes = [];
    this.append(...nodes);
  }

  remove() {
    if (this.parentNode) this.parentNode.childNodes = this.parentNode.childNodes.filter((c) => c !== this);
    this.parentNode = null;
  }

  contains(n) {
    for (let x = n; x; x = x.parentNode) if (x === this) return true;
    return false;
  }

  get textContent() {
    if (this.nodeType === 3) return this.data;
    return this.childNodes.map((c) => c.textContent).join('');
  }

  set textContent(v) {
    if (this.nodeType === 3) this.data = String(v);
    else this.replaceChildren(...(String(v) === '' ? [] : [new Text(String(v))]));
  }

  addEventListener(type, fn) {
    (this._listeners[type] ??= []).push(fn);
  }

  removeEventListener(type, fn) {
    this._listeners[type] = (this._listeners[type] ?? []).filter((f) => f !== fn);
  }

  dispatchEvent(ev) {
    ev.target ??= this;
    for (const fn of [...(this._listeners[ev.type] ?? [])]) fn(ev);
    return true;
  }
}

class Text extends Node {
  constructor(data) {
    super(3);
    this.data = String(data);
  }
}

class Fragment extends Node {
  constructor() {
    super(11);
  }
}

class Element extends Node {
  constructor(tag, ns) {
    super(1);
    this.tagName = ns ? tag : tag.toUpperCase();
    this.localName = tag;
    this.namespaceURI = ns ?? 'http://www.w3.org/1999/xhtml';
    this.attributes = new Map();
    this.value = '';
    this.checked = false;
    this.focused = false;
  }

  setAttribute(k, v) {
    if (/^on/i.test(k)) sink('setAttribute(on*)');
    this.attributes.set(k, String(v));
    if (k === 'value') this.value = String(v);
  }

  getAttribute(k) {
    return this.attributes.has(k) ? this.attributes.get(k) : null;
  }

  hasAttribute(k) {
    return this.attributes.has(k);
  }

  removeAttribute(k) {
    this.attributes.delete(k);
  }

  get classList() {
    const self = this;
    return {
      contains: (c) => (self.getAttribute('class') ?? '').split(/\s+/).includes(c),
      add: (c) => self.setAttribute('class', [...new Set([...(self.getAttribute('class') ?? '').split(/\s+/).filter(Boolean), c])].join(' ')),
      remove: (c) => self.setAttribute('class', (self.getAttribute('class') ?? '').split(/\s+/).filter((x) => x && x !== c).join(' ')),
    };
  }

  get className() {
    return this.getAttribute('class') ?? '';
  }

  set className(v) {
    this.setAttribute('class', v);
  }

  get id() {
    return this.getAttribute('id') ?? '';
  }

  get hidden() {
    return this.hasAttribute('hidden');
  }

  set hidden(v) {
    if (v) this.setAttribute('hidden', '');
    else this.removeAttribute('hidden');
  }

  get disabled() {
    return this.hasAttribute('disabled');
  }

  get innerHTML() {
    return sink('innerHTML get');
  }

  set innerHTML(_v) {
    sink('innerHTML');
  }

  get outerHTML() {
    return sink('outerHTML get');
  }

  set outerHTML(_v) {
    sink('outerHTML');
  }

  insertAdjacentHTML() {
    sink('insertAdjacentHTML');
  }

  focus() {
    this.focused = true;
    shim.activeElement = this;
  }

  click() {
    if (this.localName === 'button' && this.disabled) return;
    this.dispatchEvent({ type: 'click', preventDefault() {} });
  }

  querySelectorAll(sel) {
    const out = [];
    const chain = sel.trim().split(/\s+/).map(parseCompound);
    const walk = (n, depth, ancestors) => {
      for (const c of n.childNodes) {
        if (c.nodeType !== 1) continue;
        const path = [...ancestors, c];
        if (matchChain(path, chain)) out.push(c);
        walk(c, depth + 1, path);
      }
    };
    walk(this, 0, []);
    return out;
  }

  querySelector(sel) {
    return this.querySelectorAll(sel)[0] ?? null;
  }
}

function parseCompound(s) {
  const m = { tag: null, classes: [], attrs: [] };
  const re = /^([a-zA-Z][\w-]*)|\.([\w-]+)|\[([\w-]+)(?:=("[^"]*"|[^\]]*))?\]/;
  let rest = s;
  while (rest) {
    const r = re.exec(rest);
    if (!r) throw new Error('shim: unsupported selector ' + s);
    if (r[1]) m.tag = r[1].toLowerCase();
    else if (r[2]) m.classes.push(r[2]);
    else m.attrs.push([r[3], r[4] === undefined ? undefined : r[4].replace(/^"|"$/g, '')]);
    rest = rest.slice(r[0].length);
  }
  return m;
}

function matchOne(el, m) {
  if (m.tag && el.localName.toLowerCase() !== m.tag) return false;
  const cls = (el.getAttribute('class') ?? '').split(/\s+/);
  if (!m.classes.every((c) => cls.includes(c))) return false;
  return m.attrs.every(([k, v]) => el.hasAttribute(k) && (v === undefined || el.getAttribute(k) === v));
}

function matchChain(path, chain) {
  if (!matchOne(path[path.length - 1], chain[chain.length - 1])) return false;
  let ci = chain.length - 2;
  for (let i = path.length - 2; i >= 0 && ci >= 0; i -= 1) if (matchOne(path[i], chain[ci])) ci -= 1;
  return ci < 0;
}

export function serialize(node) {
  if (node.nodeType === 3) return node.data.replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const attrs = node.nodeType === 1 ? [...node.attributes].map(([k, v]) => ` ${k}="${v}"`).join('') : '';
  const inner = node.childNodes.map(serialize).join('');
  return node.nodeType === 1 ? `<${node.localName}${attrs}>${inner}</${node.localName}>` : inner;
}

/** All elements below (and including) root. */
export function allElements(root) {
  const out = root.nodeType === 1 ? [root] : [];
  for (const c of root.childNodes) if (c.nodeType === 1) out.push(...allElements(c));
  return out;
}

/** All text nodes below root. */
export function allTextNodes(root) {
  const out = [];
  const walk = (n) => {
    for (const c of n.childNodes) {
      if (c.nodeType === 3) out.push(c);
      else walk(c);
    }
  };
  walk(root);
  return out;
}

export const shim = { activeElement: null, title: '' };

export function installDomShim() {
  sinks.calls.length = 0;
  const body = new Element('body');
  const html = new Element('html');
  html.appendChild(body);
  const events = new Node(9);
  const doc = {
    documentElement: html, hidden: false,
    getElementById: (id) => allElements(html).find((el) => el.id === id) ?? null,
    querySelector: (sel) => html.querySelector(sel),
    querySelectorAll: (sel) => html.querySelectorAll(sel),
    addEventListener: (...args) => events.addEventListener(...args),
    removeEventListener: (...args) => events.removeEventListener(...args),
    dispatchEvent: (ev) => events.dispatchEvent(ev),
    createElement: (t) => new Element(t),
    createElementNS: (ns, t) => new Element(t, ns),
    createTextNode: (d) => new Text(d),
    createDocumentFragment: () => new Fragment(),
    write: () => sink('document.write'),
    writeln: () => sink('document.writeln'),
    body,
    get title() {
      return shim.title;
    },
    set title(v) {
      shim.title = String(v);
    },
    get activeElement() {
      return shim.activeElement;
    },
  };
  globalThis.document = doc;
  return doc;
}

installDomShim();
