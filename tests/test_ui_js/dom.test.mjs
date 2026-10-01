import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, serialize } from './dom-shim.mjs';
import { h, svg, text, replace, clear, visuallyHidden, uid } from '../../src/agentboard/ui/static/dom.js';

installDomShim();

test('h builds elements with attributes and flattens children', () => {
  const el = h('a', { href: '#/queue/q1', class: 'x', 'aria-current': 'page', hidden: false, tabindex: -1 }, 'a', 1, null, false, ['b', [h('span', {}, 'c')]]);
  assert.equal(el.getAttribute('href'), '#/queue/q1');
  assert.equal(el.getAttribute('tabindex'), '-1');
  assert.equal(el.hasAttribute('hidden'), false);
  assert.equal(el.textContent, 'a1bc');
  assert.equal(h('button', { disabled: true }).getAttribute('disabled'), '');
});

test('text nodes carry markup literally', () => {
  const el = h('p', {}, '<b>x</b> & "y"');
  assert.equal(el.textContent, '<b>x</b> & "y"');
  assert.equal(el.childNodes[0].nodeType, 3);
  assert.equal(serialize(el), '<p>&lt;b>x&lt;/b> &amp; "y"</p>');
  assert.equal(text(null).data, '');
});

test('svg elements use the SVG namespace', () => {
  const s = svg('svg', { viewBox: '0 0 16 16', width: 16 }, svg('path', { d: 'M0 0' }));
  assert.equal(s.namespaceURI, 'http://www.w3.org/2000/svg');
  assert.equal(s.childNodes[0].localName, 'path');
});

test('replace / clear / visuallyHidden / uid', () => {
  const box = h('div', {}, 'old');
  replace(box, 'new', [h('strong', {}, '!')]);
  assert.equal(box.textContent, 'new!');
  clear(box);
  assert.equal(box.childNodes.length, 0);
  assert.equal(visuallyHidden('v').getAttribute('class'), 'visually-hidden');
  assert.notEqual(uid('a'), uid('a'));
});
