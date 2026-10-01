import test from 'node:test';
import assert from 'node:assert/strict';
import { createAuth, KEY_STORAGE } from '../../src/agentboard/ui/static/auth.js';

const fakeStorage = () => {
  const m = new Map();
  return { m, getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};

test('default: memory only', () => {
  const s = fakeStorage();
  const a = createAuth({ getStorage: () => s });
  a.set('KEY123');
  assert.equal(a.get(), 'KEY123');
  assert.equal(a.has(), true);
  assert.equal(a.remembered, false);
  assert.equal(s.m.size, 0);
});

test('remember writes one item; clear removes memory and storage; restore reloads', () => {
  const s = fakeStorage();
  const a = createAuth({ getStorage: () => s });
  a.set('KEY123', { remember: true });
  assert.equal(s.m.get(KEY_STORAGE), 'KEY123');
  assert.equal(s.m.size, 1);
  const b = createAuth({ getStorage: () => s });
  assert.equal(b.restore(), true);
  assert.equal(b.get(), 'KEY123');
  a.clear();
  assert.equal(a.get(), null);
  assert.equal(s.m.size, 0);
  assert.equal(createAuth({ getStorage: () => s }).restore(), false);
});

test('storage that throws does not crash and is not remembered', () => {
  const boom = () => { throw new Error('denied'); };
  const a = createAuth({ getStorage: boom });
  a.set('KEY123', { remember: true });
  assert.equal(a.get(), 'KEY123');
  assert.equal(a.remembered, false);
  assert.equal(a.restore(), false);
  a.clear();
  assert.equal(a.get(), null);
});
