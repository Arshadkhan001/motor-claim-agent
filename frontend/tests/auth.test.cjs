const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../app.js'), 'utf8').split('// ---- tabs')[0];

function app(fetch) {
  const elements = {};
  let callback;
  const context = {
    APP_CONFIG: {}, setTimeout, openTab() {}, fetch,
    document: { getElementById: id => elements[id] ||= { hidden: true, classList: { toggle() {} } } },
    supabase: { createClient: () => ({ auth: {
      onAuthStateChange: cb => { callback = cb; },
      getSession: () => { throw Error('Unexpected nested session lookup'); },
    } }) },
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  return { elements, event: (...args) => callback(...args) };
}
const session = { user: { id: 'customer' }, access_token: 'test-token' };
const tick = () => new Promise(resolve => setTimeout(resolve, 20));

test('Google session opens customer dashboard using the supplied token', async () => {
  const ui = app(async (url, options) => {
    assert.equal(url, '/api/me');
    assert.equal(options.headers.Authorization, 'Bearer test-token');
    return { ok: true, json: async () => ({ id: 'customer', email: 'test@example.com', role: 'customer' }) };
  });
  ui.event('SIGNED_IN', session);
  await tick();
  assert.equal(ui.elements['auth-view'].hidden, true);
  assert.equal(ui.elements['app-view'].hidden, false);
  assert.equal(ui.elements['review-tab'].hidden, true);
});

test('backend permission error appears on the login screen', async () => {
  const ui = app(async () => ({ ok: false, status: 503, json: async () => ({ detail: 'Database permissions missing' }) }));
  ui.event('SIGNED_IN', session);
  await tick();
  assert.match(ui.elements['auth-msg'].textContent, /Database permissions missing/);
  assert.equal(ui.elements['app-view'].hidden, true);
});

test('sign-out while profile loads cannot reopen the dashboard', async () => {
  let resolve;
  const ui = app(() => new Promise(done => { resolve = done; }));
  ui.event('SIGNED_IN', session);
  await tick();
  ui.event('SIGNED_OUT', null);
  resolve({ ok: true, json: async () => ({ id: 'customer', role: 'customer' }) });
  await tick();
  assert.equal(ui.elements['app-view'].hidden, true);
  assert.equal(ui.elements['auth-view'].hidden, false);
});
