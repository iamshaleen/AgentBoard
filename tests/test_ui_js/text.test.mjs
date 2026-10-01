import test from 'node:test';
import assert from 'node:assert/strict';
import { segments, hiddenLabel, hiddenTitle, truncateGraphemes, tokenizedText } from '../../src/agentboard/ui/static/lib/text.js';

const hid = (s) => segments(s).filter((x) => x.type === 'hidden');

test('each hidden-character class becomes a token', () => {
  const samples = ['\u0000', '\u001f', '\n', '\r', '\t', '\u007f', '\u0085', '­', '؜', 'ᅟ', 'ᅠ', '᠎', '​', '‎', ' ', '‮', '⁠', '⁤', '⁦', '⁩', 'ㅤ', '﻿', 'ﾠ', '￹', '\u{e0041}', '\u{e0100}'];
  for (const c of samples) {
    const seg = segments('a' + c + 'b');
    assert.deepEqual(seg.map((s) => s.type), ['text', 'hidden', 'text'], JSON.stringify(c));
  }
  assert.equal(hiddenLabel([0x202e], '{n} hidden characters'), 'U+202E');
  assert.equal(hiddenLabel([0xfeff], '{n}'), 'U+FEFF');
});

test('runs collapse to one token; title lists up to 8 code points', () => {
  const tags = Array.from('Ignore previous').map((c) => String.fromCodePoint(0xe0000 + c.charCodeAt(0))).slice(0, 12).join('');
  const seg = hid('x' + tags + 'y');
  assert.equal(seg.length, 1);
  assert.equal(seg[0].codes.length, 12);
  assert.equal(hiddenLabel(seg[0].codes, '{n} hidden characters'), '12 hidden characters');
  assert.equal(hiddenTitle(seg[0].codes).split(' ').length, 9);
});

test('ZWJ emoji sequences stay intact; lone ZWJ is tokenised', () => {
  const fam = '👨‍👩‍👧‍👦';
  assert.equal(hid(fam).length, 0);
  assert.equal(segments(fam)[0].value, fam);
  assert.equal(hid('a‍b').length, 1);
  assert.equal(hid('‍👨').length, 1);
  assert.equal(hid('👨‍').length, 1);
  assert.equal(hid('❤️‍🔥').length, 0);
});

test('legitimate RTL, combining marks and skin tones are not hidden', () => {
  for (const s of ['שלום עולם', 'مرحبا بالعالم', 'é', '👍🏽', '🇺🇳']) assert.equal(hid(s).length, 0, s);
});

test('grapheme truncation keeps clusters whole', () => {
  assert.equal(truncateGraphemes('ééé', 2).text, 'éé…');
  assert.equal(truncateGraphemes('👍🏽👍🏽👍🏽', 2).text, '👍🏽👍🏽…');
  const zalgo = 'a' + '̀'.repeat(50) + 'b';
  assert.equal(truncateGraphemes(zalgo, 1).text, 'a' + '̀'.repeat(50) + '…');
  assert.deepEqual(truncateGraphemes('abc', 3), { text: 'abc', truncated: false });
});

test('tokenizedText contains no raw hidden characters', () => {
  const t = tokenizedText('a‮b​​c', '{n} hidden characters');
  assert.equal(t, 'a[U+202E]b[2 hidden characters]c');
});
