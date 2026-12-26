// Space news on /news/: the two API routes, the published page's own script, the service worker and the
// publish rule. Run: node --test tests/test_top_picks.mjs (Node 24+, no network)
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { registerHooks } from 'node:module';
import test from 'node:test';
import vm from 'node:vm';

// Pages bundles "./core" to core.ts; plain Node needs the extension.
registerHooks({ resolve: (s, c, next) => next(/^\.{1,2}\/.*[^/.]$/.test(s) && !/\.\w+$/.test(s) ? s + '.ts' : s, c) });
const file = (f) => fs.readFileSync(new URL('../' + f, import.meta.url), 'utf8');
const news = await import('../functions/api/top-picks/space-news.js');
const pics = await import('../functions/api/top-picks/images.js');

const ORIGIN = 'https://globalnewsshorts.com';
const article = { id: 1, title: 'Falcon 9 <launches>', url: 'https://news.example/a?b=1&c=2', news_site: 'Example', summary: 's', image_url: null, published_at: '2026-12-26T10:00:00Z' };
const hit = { id: 7, pageURL: 'https://pixabay.com/photos/x-7/', previewURL: 'https://cdn.pixabay.com/p.jpg', webformatURL: 'https://pixabay.com/get/w.jpg', webformatWidth: 640, webformatHeight: 400, user: 'ann', tags: 'rocket' };
const reply = (body, status = 200) => async () => new Response(JSON.stringify(body), { status });
const failures = [[() => new Promise(() => {}), 'timeout'], [reply({}, 429), 'rate-limited'], [reply({}, 503), 'http'], [async () => { throw new TypeError('offline'); }, 'network'], [reply({ nope: 1 }), 'bad-response'], [reply({ results: [], hits: [] }), 'empty']];
function memory() {
  const m = new Map(), store = { now: 0, ttls: {}, keys: () => [...m.keys()], async get(k) { const e = m.get(k); return e && e.until > store.now ? e.v : null; }, async put(k, v, ttl) { store.ttls[k] = ttl; m.set(k, { v, until: store.now + ttl }); } };
  return store;
}

test('space-news: fresh for 30 min, then last-good for a week, then an empty fallback', async () => {
  const store = memory(), ok = reply({ results: [article] });
  const first = await news.spaceNews(ORIGIN, { store, fetchImpl: ok });
  assert.deepEqual([first.source, first.status, first.items.length], ['spaceflightnews', 'fresh', 1]);
  assert.deepEqual(Object.values(store.ttls).sort((a, b) => a - b), [1800, 604800]);
  for (const [fetchImpl, reason] of failures) {
    store.now += 1800;
    const r = await news.spaceNews(ORIGIN, { store, fetchImpl, timeoutMs: 20 });
    assert.deepEqual([r.status, r.reason, r.items.length], ['stale', reason, 1]);
    const none = await news.spaceNews(ORIGIN, { store: memory(), fetchImpl, timeoutMs: 20 });
    assert.deepEqual([none.status, none.reason, none.items], ['fallback', reason, []]);
  }
});

test('images: no key makes no call; an unknown topic makes no call; the key never leaks', async () => {
  let calls = 0; const count = async () => { calls++; return new Response('{}'); };
  assert.deepEqual(await pics.images('rocket launch', undefined, ORIGIN, { fetchImpl: count, store: memory() }), { source: 'pixabay', status: 'fallback', items: [], reason: 'no-key', fetchedAt: null });
  assert.equal((await pics.images('anything', 'SECRETKEY', ORIGIN, { fetchImpl: count, store: memory() })).reason, 'empty');
  assert.equal(calls, 0);
  const store = memory(), r = await pics.images('Rocket Launch', 'SECRETKEY', ORIGIN, { fetchImpl: reply({ hits: [hit] }), store });
  assert.equal(r.status, 'fresh');
  assert.ok(!JSON.stringify([r, store.keys()]).includes('SECRETKEY'));
  assert.deepEqual([...new Set(Object.values(store.ttls))], [86400], 'Pixabay terms: 24 h at most');
  for (const [fetchImpl, reason] of failures) {
    const bad = await pics.images('rocket launch', 'SECRETKEY', ORIGIN, { fetchImpl, store: memory(), timeoutMs: 20 });
    assert.deepEqual([bad.status, bad.reason], ['fallback', reason]);
  }
});

test('the Pages handlers answer 200 with a PickResult', async (t) => {
  globalThis.caches = { default: { match: async () => undefined, put: async () => {} } };
  t.mock.method(globalThis, 'fetch', reply({ results: [article] }));
  t.after(() => { delete globalThis.caches; });
  const a = await news.onRequestGet({ request: new Request(ORIGIN + '/api/top-picks/space-news') });
  assert.deepEqual([a.status, (await a.json()).status], [200, 'fresh']);
  const b = await pics.onRequestGet({ request: new Request(ORIGIN + '/api/top-picks/images?q=rocket%20launch'), env: {} });
  assert.deepEqual([b.status, (await b.json()).reason], [200, 'no-key']);
});

test('the publish guard lets the routes through', () => {
  const rules = JSON.parse(file('dawn-publish.json')).functions;
  assert.ok(rules.includes('/api/top-picks/*'));
});

// The script exactly as published in news/index.html, against a tiny page.
async function page(answers) {
  const html = file('news/index.html'), js = /<\/section>\n<script>(\(function\(\)\{\nvar box=[\s\S]*?)<\/script>/.exec(html)[1];
  const el = () => ({ attrs: {}, innerHTML: '', hidden: true, setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; } });
  const els = { space: el(), 'space-list': el(), 'space-photos': el() }, asked = [];
  const fetch = async (u) => { asked.push(u); const a = answers[u.includes('images') ? 'images' : 'news']; if (!a) throw new TypeError('offline'); return new Response(JSON.stringify(a)); };
  vm.runInNewContext(js, { document: { getElementById: (id) => els[id] }, fetch, AbortSignal, Error, Date, String });
  assert.equal(els.space.hidden, false, 'the skeleton shows at once');
  await new Promise((r) => setTimeout(r, 30));
  return { ...els, asked };
}
const item = { id: 'snapi:1', title: '<img src=x onerror=alert(1)>', url: 'https://news.example/a?b=1&c=2', site: 'Example', publishedAt: '2026-12-26T10:00:00.000Z' };
const photo = { pageUrl: 'https://pixabay.com/photos/x-7/', imageUrl: 'https://pixabay.com/get/w.jpg', tags: 'rocket', user: 'ann' };
const got = (source, items) => ({ source, status: items.length ? 'fresh' : 'fallback', items });

test('page: headlines render escaped, with outlet and date; no photos without a key', async () => {
  const p = await page({ news: got('spaceflightnews', [item, { ...item, url: 'javascript:alert(1)' }]), images: got('pixabay', []) });
  assert.deepEqual([p.space.hidden, p.space.attrs['data-source'], p.space.attrs['data-status']], [false, 'spaceflightnews', 'fresh']);
  const list = p['space-list'].innerHTML;
  assert.ok(!list.includes('<img') && !list.includes('javascript:'));
  assert.match(list, /href="https:\/\/news\.example\/a\?b=1&#38;c=2"/);
  assert.match(list, /Example · <time datetime="2026-12-26T10:00:00\.000Z">Dec 26, 2026</);
  assert.equal(p['space-photos'].hidden, true);
});

test('page: photos appear with their credit as soon as the key works', async () => {
  const p = await page({ news: got('spaceflightnews', [item]), images: got('pixabay', [photo]) });
  assert.equal(p['space-photos'].hidden, false);
  assert.match(p['space-photos'].innerHTML, /href="https:\/\/pixabay\.com\/photos\/x-7\/".*ann \/ Pixabay/);
});

test('page: a fallback or an outage hides the block, a photo outage does not', async () => {
  assert.equal((await page({ news: got('spaceflightnews', []) })).space.hidden, true);
  assert.equal((await page({})).space.hidden, true);
  assert.equal((await page({ news: got('spaceflightnews', [item]) })).space.hidden, false);
});

test('page: hidden parts take no room (the rule comes after every display rule)', () => {
  const css = /<style>(\.space\{[\s\S]*?)<\/style>/.exec(file('news/index.html'))[1];
  assert.ok(css.lastIndexOf('[hidden]{display:none}') > css.lastIndexOf('display:grid'));
});

test('the service worker never stores /api/ answers', () => {
  assert.equal(file('sw.js'), file('src/sw.js'));
  const on = {};
  const self = { location: { origin: ORIGIN }, addEventListener: (n, f) => { on[n] = f; } };
  vm.runInNewContext(file('sw.js'), { self, URL, caches: { match: async () => undefined }, fetch: async () => new Response('') });
  const handled = (path) => { let hit = false; on.fetch({ request: { method: 'GET', url: ORIGIN + path, mode: 'cors', headers: new Headers() }, respondWith: () => { hit = true; } }); return hit; };
  assert.deepEqual([handled('/logo.png'), handled('/api/top-picks/images?q=rocket%20launch')], [true, false]);
});
