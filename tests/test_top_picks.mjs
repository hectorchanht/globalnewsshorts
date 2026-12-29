// Space news on /news/ (the two API routes and the page's own script), the service worker, the publish rule,
// the search box on the home page, and the published files as one set. Run: node --test tests/test_top_picks.mjs (Node 24+, no network)
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { registerHooks } from 'node:module';
import test from 'node:test';
import vm from 'node:vm';

// Pages bundles "./core" to core.ts; plain Node needs the extension.
// The bundler also imports JSON without an attribute.
registerHooks({ resolve: (s, c, next) => s.endsWith('.json') ? { ...next(s, { ...c, importAttributes: { type: 'json' } }), importAttributes: { type: 'json' } } : next(/^\.{1,2}\/.*[^/.]$/.test(s) && !/\.\w+$/.test(s) ? s + '.ts' : s, c) });
const file = (f) => fs.readFileSync(new URL('../' + f, import.meta.url), 'utf8');
const news = await import('../functions/api/top-picks/space-news.js');
const pics = await import('../functions/api/top-picks/images.js');
const guard = await import('../functions/_middleware.js');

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

test('publish rule: repo-only paths get the 404 page, site paths and the API go through', async () => {
  const ask = async (path, method = 'GET') => {
    let passed = false; const assets = [];
    const r = await guard.onRequest({
      request: new Request(ORIGIN + path, { method }),
      env: { ASSETS: { fetch: async (u) => { assets.push(new URL(u).pathname); return new Response('not found page'); } } },
      next: async () => { passed = true; return new Response('file'); },
    });
    return { passed, status: r.status, cache: r.headers.get('cache-control'), body: await r.text(), assets };
  };
  for (const path of ['/build.py', '/slot_guard.py', '/src/news.json', '/src/indexnow.key', '/src/videos/a.mp4', '/tests/test_icons.py',
    '/README.md', '/_routes.json', '/dawn-publish.json', '/clip-standard-legacy.json', '/functions/_middleware.js', '/.github/workflows/slot-guard.yml',
    '/.planning/x', '/SRC/news.json', '/%62uild.py', '/clips/../build.py', '/api/other', '/newsroom']) {
    assert.deepEqual(await ask(path), { passed: false, status: 404, cache: 'no-store', body: 'not found page', assets: ['/404'] }, path);
  }
  for (const path of ['/', '/index.html', '/404.html', '/about', '/about/', '/news', '/news/a/', '/clips/a/', '/embed/a/', '/tags/x/', '/videos/a.mp4',
    '/captions/a.vtt', '/posters/a.jpg', '/feed.xml', '/sitemap.xml', '/robots.txt', '/sw.js', '/search-index.json', '/api/top-picks/space-news']) {
    assert.equal((await ask(path)).passed, true, path);
  }
  const head = await ask('/build.py', 'HEAD');
  assert.deepEqual([head.status, head.body], [404, '']);
});

// sw.js in a small browser: `net` answers fetches (null = offline), `stored` is what the cache holds.
function worker(net, stored = {}, names = []) {
  const on = {}, put = [], deleted = [];
  const path = (r) => new URL(typeof r === 'string' ? r : r.url, ORIGIN).pathname;
  const self = { location: { origin: ORIGIN }, addEventListener: (n, f) => { on[n] = f; }, skipWaiting() {}, clients: { claim() {} } };
  const caches = { match: async (r) => (path(r) in stored ? new Response(stored[path(r)]) : undefined), keys: async () => names,
    delete: async (n) => { deleted.push(n); }, open: async () => ({ put: async (r) => { put.push(path(r)); } }) };
  vm.runInNewContext(file('sw.js'), { self, URL, caches, fetch: async (r) => { if (!net) throw new TypeError('offline'); return new Response(...net(path(r))); } });
  const get = async (p, { mode = 'cors', method = 'GET', headers = {}, origin = ORIGIN } = {}) => {
    let answer = null; on.fetch({ request: { method, url: origin + p, mode, headers: new Headers(headers) }, respondWith: (a) => { answer = a; } });
    const r = await answer; await new Promise((done) => setTimeout(done, 5));
    return r && r.text();
  };
  return { on, put, deleted, get };
}

test('service worker: a page comes from the network, offline from the cache, then the home page', async () => {
  const live = worker(() => ['new'], { '/about/': 'old' });
  assert.equal(await live.get('/about/', { mode: 'navigate' }), 'new');
  assert.deepEqual(live.put, ['/about/']);
  const missing = worker(() => ['gone', { status: 404 }]);
  assert.equal(await missing.get('/x/', { mode: 'navigate' }), 'gone');
  assert.deepEqual(missing.put, [], 'an error page is never stored');
  const offline = worker(null, { '/about/': 'old', '/': 'home' });
  assert.equal(await offline.get('/about/', { mode: 'navigate' }), 'old');
  assert.equal(await offline.get('/news/', { mode: 'navigate' }), 'home');
});

test('service worker: files come from the cache and are refreshed; videos and foreign requests are left alone', async () => {
  const w = worker(() => ['new'], { '/logo.png': 'old' });
  assert.equal(await w.get('/logo.png'), 'old');
  assert.deepEqual(w.put, ['/logo.png']);
  for (const [path, opt] of [['/videos/a.mp4'], ['/x.mp4'], ['/logo.png', { headers: { range: 'bytes=0-' } }], ['/logo.png', { method: 'POST' }], ['/a.js', { origin: 'https://cdn.example' }]]) {
    assert.equal(await w.get(path, opt), null, path);
  }
});

test('service worker: a new version drops the caches of the old one', async () => {
  const now = /const CACHE = "([^"]+)"/.exec(file('sw.js'))[1], w = worker(null, {}, ['gns-v0', now]);
  let done; w.on.activate({ waitUntil: (p) => { done = p; } }); await done;
  assert.deepEqual(w.deleted, ['gns-v0']);
});

// The search script exactly as published in index.html.
function searchBox() {
  const js = /<script>\n(let IDX=null;[\s\S]*?)<\/script>/.exec(file('index.html'))[1];
  let type; const els = { q: { addEventListener: (_, f) => { type = f; } }, clipgrid: { innerHTML: 'ALL' }, 'search-meta': { textContent: '' } }, asked = [];
  const scope = { document: { getElementById: (id) => els[id] }, fetch: async (u) => { asked.push(u); return new Response(file(u.slice(1))); } };
  scope.window = scope;
  vm.runInNewContext(js, scope);
  return { els, asked, type: (value) => type({ target: { value } }) };
}
async function search(words) {
  const { els, asked, type } = searchBox();
  for (const value of words) await type(value);
  return { grid: els.clipgrid.innerHTML, meta: els['search-meta'].textContent, asked };
}

test('search: finds a clip by its words, says when nothing matches, and gives the list back', async () => {
  const hit = await search(['taking the fifth', 'Pleads the FIFTH']);
  assert.match(hit.grid, /<h2>\$?Fauci Pleads the Fifth<\/h2>/);
  assert.match(hit.meta, /^\d+ results? for “Pleads the FIFTH”$/);
  assert.deepEqual(hit.asked, ['/search-index.json'], 'the index is fetched once');
  const none = await search(['zzqqxx']);
  assert.deepEqual([none.grid, none.meta], ['', 'No clips match “zzqqxx”.']);
  assert.deepEqual(await search(['fauci', 'f']).then((r) => [r.grid, r.meta]), ['ALL', '']);
});

// BUG, live since f427f2db1 (2026-10-07): build.py writes $${{c.url}} in an f-string, so every result links to
// "$/clips/..." (404), has no poster, and shows a "$" before its text. Drop `todo` with the fix.
test('search: a result links to its page and shows its poster', { todo: 'build.py writes a stray $ before each value' }, async () => {
  const { grid } = await search(['Pleads the Fifth']);
  assert.match(grid, /href="\/clips\/fauci-pleads-the-fifth\/"/);
  assert.match(grid, /src="\/posters\/fauci-pleads-the-fifth\.jpg"/);
  assert.ok(!grid.includes('$'));
});

// BUG: the handler waits for the index, then writes its results whatever the box holds by then.
test('search: results that arrive after the box is cleared do not replace the list', { todo: 'a late answer overwrites the cleared list' }, async () => {
  const s = searchBox(), first = s.type('fauci');
  await s.type('');
  await first;
  assert.equal(s.els.clipgrid.innerHTML, 'ALL');
});

// The scripts of a published clip page: the player, then the footer's button functions.
const CLIP_PAGE = file('clips/fauci-pleads-the-fifth/index.html');
function clipPage({ plyr = true, query = '' } = {}) {
  const calls = [], timers = [], players = [];
  const video = { currentTime: 0, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, play() { calls.push('video.play'); }, scrollIntoView() { calls.push('scroll'); } };
  const code = { value: '<iframe>', select() { calls.push('select'); } };
  const scope = { document: { getElementById: (id) => ({ clipvideo: video, embedcode: code })[id] ?? null }, location: { search: query }, parseFloat, setTimeout: (f) => timers.push(f),
    navigator: { clipboard: { writeText: async (t) => { calls.push('copy ' + t); } } } };
  scope.window = scope;
  if (plyr) scope.Plyr = class { constructor(el, o) { Object.assign(this, { el, o, on: (n, f) => { this[n] = f; }, play: () => calls.push('player.play') }); players.push(this); } };
  vm.createContext(scope);
  for (const mark of ["(function(){\nvar vid='", '\nfunction copyLink']) {
    const from = CLIP_PAGE.indexOf('<script>' + mark);
    assert.ok(from > 0, mark);
    vm.runInContext(CLIP_PAGE.slice(from + 8, CLIP_PAGE.indexOf('</script>', from)), scope);
  }
  return { scope, video, players, calls, timers };
}

test('clip page: the player starts at ?t=, and without Plyr the browser controls appear', () => {
  const p = clipPage({ query: '?x=1&t=12.5' });
  assert.deepEqual([p.players.length, p.players[0].el === p.video, p.video.attrs], [1, true, {}]);
  p.players[0].loadedmetadata();
  assert.equal(p.players[0].currentTime, 12.5);
  assert.equal(clipPage({ query: '?t=abc' }).players[0].loadedmetadata, undefined);
  assert.deepEqual(clipPage({ plyr: false }).video.attrs, { controls: '' });
});

test('clip page: a transcript time jumps there and plays, with or without Plyr', () => {
  const button = { dataset: { t: /data-t="([\d.]+)" onclick="seekTo\(this\)"/.exec(CLIP_PAGE.slice(CLIP_PAGE.indexOf('data-t=') + 7))[1] } };
  const at = parseFloat(button.dataset.t);
  assert.ok(at > 0);
  const p = clipPage(), bare = clipPage({ plyr: false });
  p.scope.seekTo(button);
  assert.deepEqual([p.players[0].currentTime, p.calls], [at, ['player.play', 'scroll']]);
  bare.scope.seekTo(button);
  assert.deepEqual([bare.video.currentTime, bare.calls], [at, ['video.play', 'scroll']]);
});

test('clip page: copy link and copy code fill the clipboard, say so, then change back', async () => {
  const p = clipPage(), label = { textContent: 'Copy link' }, code = { textContent: 'Copy code' };
  const url = /onclick="copyLink\(this,'([^']+)'\)"/.exec(CLIP_PAGE)[1];
  assert.equal(url, ORIGIN + '/clips/fauci-pleads-the-fifth/');
  p.scope.copyLink({ querySelector: () => label }, url);
  p.scope.copyEmbed(code);
  await new Promise((done) => setTimeout(done, 5));
  assert.deepEqual(p.calls, ['copy ' + url, 'select', 'copy <iframe>']);
  assert.deepEqual([label.textContent, code.textContent], ['Copied!', 'Copied!']);
  p.timers.forEach((f) => f());
  assert.deepEqual([label.textContent, code.textContent], ['Copy link', 'Copy code']);
  assert.ok(CLIP_PAGE.includes(`src="${ORIGIN}/embed/fauci-pleads-the-fifth/"`), 'the code embeds this clip');
});

const there = (path) => fs.existsSync(new URL('..' + path, import.meta.url));
const folders = (top) => fs.readdirSync(new URL('../' + top, import.meta.url), { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name.normalize('NFC')).sort();

test('published files: every story has its page, media, and place in the sitemap, feed and llms.txt', () => {
  const index = JSON.parse(file('search-index.json')), [sitemap, feed, llms] = ['sitemap.xml', 'feed.xml', 'llms.txt'].map(file);
  assert.ok(index.length > 100);
  const bad = [], slugs = { clips: [], news: [] };
  for (const { url, poster } of index) {
    const [, top, slug] = url.split('/');
    slugs[top].push(slug);
    const files = [url + 'index.html', poster, ...(top === 'clips' ? [`/videos/${slug}.mp4`, `/embed/${slug}/index.html`] : [])];
    bad.push(...files.filter((f) => !there(f)));
    if (there(url + 'index.html') && !file(url.slice(1) + 'index.html').includes(`<link rel="canonical" href="${ORIGIN}${url}">`)) bad.push('canonical ' + url);
    for (const [name, text, mark] of [['sitemap', sitemap, `<loc>${ORIGIN}${url}</loc>`], ['feed', feed, `<link>${ORIGIN}${url}</link>`], ['llms', llms, `(${ORIGIN}${url})`]]) if (!text.includes(mark)) bad.push(`${name} ${url}`);
  }
  assert.deepEqual(bad, []);
  assert.deepEqual([folders('clips'), folders('embed'), folders('news')], [slugs.clips, slugs.clips, slugs.news].map((s) => s.toSorted()), 'no page is left without a story');
  const dead = [...sitemap.matchAll(/<loc>https:\/\/globalnewsshorts\.com([^<]*)<\/loc>/g)].map((m) => m[1]).filter((p) => !there(p + 'index.html'));
  assert.deepEqual(dead, []);
});

// Left by three clips that were taken down; slot_guard's rebuild never deletes. Take names out as they go.
const ORPHAN_TAGS = ['andes', 'antónio-guterres', 'huancavelica', 'interoceanic-highway', 'landslide', 'netherlands', 'new-york', 'puno', 'san-gabán', 'secretary-general'];
test('published files: no new tag page is left without a clip', () => {
  const linked = new Set([...file('tags/index.html').matchAll(/href="\/tags\/([^"]+)\/"/g)].map((m) => m[1].normalize('NFC')));
  assert.ok(linked.size > 100);
  assert.deepEqual(folders('tags').filter((t) => !linked.has(t) && !ORPHAN_TAGS.includes(t)), []);
});
