// Light and dark (conv-742): dark on the first open, a saved choice wins, the switch works on every page, and text
// is readable in both. Run: node --test tests/test_theme.mjs (Node 24+, no network)
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const file = (f) => fs.readFileSync(new URL('../' + f, import.meta.url), 'utf8');
const module = (js) => 'data:text/javascript,' + encodeURIComponent(js);
const lib = await import(module(file('dawn-theme.js')));
const PAGE = file('404.html');
const HEAD = /<script>(try\{[\s\S]*?)<\/script>/.exec(PAGE)[1];
const SWITCH = /<script type="module">([\s\S]*?)<\/script>/.exec(PAGE)[1];
const OPTS = JSON.parse(/const opts=(\{.*?\}),btn=/.exec(SWITCH)[1]);

// A page with the published head script already run.
function open(saved = {}) {
  const el = (attrs = {}) => ({ attrs, style: {}, on: {}, setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] ?? null; }, addEventListener(n, f) { this.on[n] = f; } });
  const root = el(), meta = el({ content: '' }), button = el();
  const localStorage = { getItem: (k) => saved[k] ?? null, setItem: (k, v) => { saved[k] = v; } };
  const document = { documentElement: root, querySelector: (q) => (q.includes('theme-color') ? meta : null), getElementById: () => button };
  vm.runInNewContext(HEAD, { document, localStorage, window: {} });
  return { root, meta, button, document, localStorage, saved, theme: () => root.attrs['data-theme'] };
}

test('the head script is the one @dawn-studio/theme makes from the options of the page', () => {
  assert.equal(file('src/theme-init.js').trim(), lib.themeInitScript(OPTS), 'write this to src/theme-init.js');
  assert.equal(HEAD, file('src/theme-init.js').trim());
  assert.equal(file('dawn-theme.js'), file('src/dawn-theme.js'));
});

test('first open is dark, a saved choice wins, a broken one does not', () => {
  assert.deepEqual([open().theme(), open().root.style.colorScheme, open().meta.attrs.content], ['dark', 'dark', '#0b1020']);
  const light = open({ 'gns-theme': 'light' });
  assert.deepEqual([light.theme(), light.root.style.colorScheme, light.meta.attrs.content], ['light', 'light', '#f4efe3']);
  assert.equal(open({ 'gns-theme': 'blue' }).theme(), 'dark');
});

test('the switch flips the page, says what it does next, and the next page opens the same', async (t) => {
  const p = open();
  Object.assign(globalThis, { document: p.document, window: { localStorage: p.localStorage } });
  t.after(() => { delete globalThis.document; delete globalThis.window; });
  await import(module(SWITCH.replace('"/dawn-theme.js"', JSON.stringify(module(file('dawn-theme.js'))))));
  assert.equal(p.button.attrs['aria-label'], 'Switch to light theme');
  p.button.on.click();
  assert.deepEqual([p.theme(), p.button.attrs['aria-label'], open(p.saved).theme()], ['light', 'Switch to dark theme', 'light']);
  p.button.on.click();
  assert.deepEqual([p.theme(), open(p.saved).theme()], ['dark', 'dark']);
});

const pages = (top) => fs.readdirSync(new URL('../' + top, import.meta.url), { recursive: true }).filter((f) => f.endsWith('.html')).map((f) => top + '/' + f);
test('every page with the header has the head script before its styles, the button and the switch', () => {
  const all = ['index.html', '404.html', ...['about', 'clips', 'news', 'tags'].flatMap(pages)];
  assert.ok(all.length > 300);
  const bad = all.filter((f) => { const h = file(f), at = h.indexOf(`<script>${HEAD}</script>`); return at < 0 || at > h.indexOf('<link rel="stylesheet"') || h.split('id="theme"').length !== 2 || !h.includes(SWITCH); });
  assert.deepEqual(bad, []);
});

const CSS = /<style>(\*\{[\s\S]*?)<\/style>/.exec(PAGE)[1];
const block = (selector) => Object.fromEntries([...CSS.slice(CSS.indexOf(selector + '{') + selector.length + 1).split('}')[0].matchAll(/(--[\w-]+):([^;]+)/g)].map((m) => [m[1], m[2]]));
const dark = block(':root'), light = { ...dark, ...block('[data-theme="light"]') };
const lum = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)).reduce((n, v, i) => n + v * [.2126, .7152, .0722][i], 0);
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + .05) / (lo + .05); };

test('text is at least 4.5:1 on every surface in both themes, and light is cream, never white', () => {
  const low = [];
  for (const [name, t] of Object.entries({ dark, light })) for (const text of ['--ink', '--text', '--muted', '--link', '--accent-ink']) for (const on of ['--bg', '--card', '--chip', '--field']) {
    const r = ratio(t[text], t[on]);
    if (!(r >= 4.5)) low.push(`${name} ${text} on ${on}: ${r.toFixed(2)}`);
  }
  assert.deepEqual(low, []);
  for (const on of ['--bg', '--card', '--chip', '--field']) assert.ok(light[on] !== dark[on] && !/^#f{3,6}$/i.test(light[on]), on);
});

test('a colour outside the tokens only sits on a picture, a video or the player', () => {
  const rules = [CSS, file('buttons.css'), /<style>(\.space\{[\s\S]*?)<\/style>/.exec(file('news/index.html'))[1]].join('\n').split('\n');
  assert.deepEqual(rules.filter((r) => /#[0-9a-f]{3,8}\b|rgba?\(/i.test(r.replace(/\/\*.*?\*\//g, '')) && !/^(:root|\[data-theme="light"\]|\.thumb|\.play|\.badge|\.embedpage|\.player)/.test(r)), []);
});
