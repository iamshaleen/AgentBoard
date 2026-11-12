const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function runScript(name, context) {
  const asset = path.join(__dirname, '../src/agents_collective/console_static', name);
  vm.runInNewContext(fs.readFileSync(asset, 'utf8'), context);
}

function control() {
  return {
    events: {}, hidden: false, disabled: false,
    addEventListener(name, handler) { this.events[name] = handler; }
  };
}

for (const [failures, refused, unknown] of [
  [[401], 1, 0], [[403], 1, 0], [[429], 1, 0], [[503], 0, 1], [[200], 0, 1],
  [[409, 503], 1, 1]
]) {
  const attempted = failures.length + 1;
  test(`batch hides only the confirmed caption with subsequent statuses ${failures}`, async () => {
    const pathname = '/console/workspaces/workspace/invites';
    const origin = 'https://console.test';
    const all = control();
    const run = control();
    const status = {};
    const panel = {
      querySelector: (selector) => ({
        '[data-invite-all]': all, button: run, '[data-batch-status]': status
      })[selector]
    };
    const rows = Array.from({length: attempted + 1}, (_, index) => {
      const id = index + 1;
      const checkbox = control();
      const label = {hidden: true};
      const form = {action: `${origin}/console/api/workspaces/workspace/invites/${id}/revoke`};
      const button = {...control(), form};
      const badge = {classList: {replace() {}}};
      const date = {hidden: false};
      form.querySelector = () => button;
      checkbox.closest = (selector) => selector === 'label' ? label : {
        querySelector: (child) => ({form, '.badge--ok': badge, '[data-invite-date]': date})[child]
      };
      return {checkbox, label, form, button, date};
    });
    const create = {...control(), form: {}};
    const document = {
      addEventListener() {},
      querySelector: () => panel,
      querySelectorAll: (selector) => selector === '[data-invite-select]'
        ? rows.map(({checkbox}) => checkbox) : [...rows.map(({button}) => button), create]
    };
    const requests = [];
    runScript('invite-batch.js', {
      document, location: {origin, pathname}, URL, URLSearchParams, AbortSignal,
      FormData: class { constructor() { return [['csrf_token', 'fixture']]; } },
      async fetch(url, options) {
        requests.push(url.pathname);
        assert.equal(options.body.get('csrf_token'), 'fixture');
        assert.equal(options.headers.Accept, 'application/json');
        assert.equal(options.redirect, 'error');
        assert.ok(create.disabled && rows.every(({checkbox, button}) =>
          checkbox.disabled && button.disabled));
        const success = requests.length === 1;
        return {
          status: success ? 200 : failures[requests.length - 2],
          headers: {get: () => 'application/json'},
          json: async () => success ? {next_path: pathname} : {error: {code: 'test_refusal'}}
        };
      }
    });
    assert.ok(rows.every(({form, button, label}) => button.hidden && !form.hidden && !label.hidden));
    assert.ok(!create.hidden && !create.disabled);
    assert.equal(run.disabled, true);
    all.checked = true;
    all.events.change();
    assert.equal(run.disabled, false);
    await run.events.click();
    assert.equal(requests.length, attempted);
    assert.ok(requests.every((request, index) => request.endsWith(`/${index + 1}/revoke`)));
    assert.ok(rows[0].form.hidden && rows[0].date.hidden);
    assert.ok(rows.slice(1).every(({form, date}) => !form.hidden && !date.hidden));
    assert.match(status.textContent,
      new RegExp(`Confirmed: 1\\. Refused: ${refused}\\. Unattempted: 1\\. Unknown: ${unknown}\\.`));
    assert.ok(run.disabled && !create.disabled);
    await run.events.click();
    assert.equal(requests.length, attempted);
  });
}

for (const blocked of [false, true]) {
  test(`theme override and system reset with storage ${blocked ? 'blocked' : 'available'}`, () => {
    const picker = control();
    const label = {hidden: true};
    picker.closest = () => label;
    const document = {
      ...control(), documentElement: {dataset: {}}, querySelector: () => picker
    };
    let saved = 'dark';
    function access() { if (blocked) throw new Error('blocked'); }
    runScript('theme.js', {
      document,
      localStorage: {
        getItem() { access(); return saved; },
        setItem(key, value) { access(); saved = value; },
        removeItem() { access(); saved = undefined; }
      }
    });
    document.events.DOMContentLoaded();
    assert.equal(picker.value, blocked ? 'system' : 'dark');
    assert.equal(label.hidden, false);
    picker.value = 'light';
    picker.events.change();
    assert.equal(document.documentElement.dataset.theme, 'light');
    if (!blocked) assert.equal(saved, 'light');
    picker.value = 'system';
    picker.events.change();
    assert.equal(document.documentElement.dataset.theme, undefined);
    if (!blocked) assert.equal(saved, undefined);
  });
}

for (const result of [204, 200, 403, 'network error']) {
  test(`logout sends one protected request and handles ${result}`, async () => {
    const button = {...control(), disabled: true, dataset: {logoutCsrf: 'session token'}};
    const status = {};
    const requests = [];
    const navigations = [];
    let finish;
    runScript('logout.js', {
      document: {querySelector: (selector) => selector === '[data-logout-csrf]' ? button : status},
      location: {replace: (path) => navigations.push(path)},
      fetch(path, options) {
        requests.push([path, options]);
        return new Promise((resolve, reject) => {
          finish = () => result === 'network error'
            ? reject(new Error(result)) : resolve({status: result});
        });
      }
    });
    assert.equal(button.disabled, false);
    const pending = button.events.click();
    assert.equal(button.disabled, true);
    await button.events.click();
    assert.equal(requests.length, 1);
    const [[url, options]] = requests;
    assert.equal(url, '/logout');
    assert.equal(options.method, 'POST');
    assert.equal(options.mode, 'same-origin');
    assert.equal(options.credentials, 'same-origin');
    assert.equal(options.redirect, 'error');
    assert.equal(options.referrerPolicy, 'same-origin');
    assert.equal(options.referrer, '');
    assert.equal(options.headers['Content-Type'], 'application/json');
    assert.deepEqual(JSON.parse(options.body), {csrf_token: 'session token'});
    finish();
    await pending;
    assert.deepEqual(navigations, result === 204 ? ['/login'] : []);
    assert.equal(button.disabled, result === 204);
    assert.equal(requests.length, 1);
    if (result !== 204) assert.match(status.textContent, /could not be confirmed/);
  });
}
