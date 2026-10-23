import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
for (const scenario of ['navigation', 'auth-loss', 'signup', 'mail-off', 'mail-on', 'late-membership', 'late-membership-signout', 'late-body']) {
  test('R4 real app lifecycle: ' + scenario, () => {
    const r = spawnSync(process.execPath, [new URL('./app-harness.mjs', import.meta.url).pathname, scenario], { encoding: 'utf8', timeout: 15000 });
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.equal(JSON.parse(r.stdout).passed, true);
  });
}

for (const scenario of [
  // Regression R1/R2, /qa 2026-10-22: agent-logs/reviewer-t243.md; evidence in agent-logs/fixer-t243.md.
  't243-r1-board', 't243-r1-shopping', 't243-r1-queue', 't243-signout-everywhere-navigation-about', 't243-signout-everywhere-navigation-help', 't243-signout-everywhere-replacement-session',
  't243-same-login-success', 't243-same-login-failure', 't243-same-signup-success', 't243-same-signup-failure', 't243-mail-adopt-current',
  't243-restore-expired-key', 't243-restore-expired-session', 't243-public', 't243-root-login', 't243-legacy', 't243-ticker-account', 't243-ticker-me', 't243-signout-everywhere',
  ...['stale-login', 'stale-signup', 'key-verify', 'session-verify', 'signup-verify', 'restore', 'mail-adopt'].flatMap((kind) =>
    ['success', 'failure', 'signout'].map((result) => 't243-' + kind + '-' + result)),
]) {
  test('T243 real app: ' + scenario, () => {
    const r = spawnSync(process.execPath, [new URL('./app-harness.mjs', import.meta.url).pathname, scenario], { encoding: 'utf8', timeout: 15000 });
    assert.equal(r.status, 0, r.stdout + r.stderr);
    assert.equal(JSON.parse(r.stdout).passed, true);
  });
}
