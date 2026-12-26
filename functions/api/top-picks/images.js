// GET /api/top-picks/images?q=<topic> → PickResult<ImageItem> from Pixabay. Topics are a fixed list, so
// nobody can burn the key's quota. Without the PIXABAY_KEY secret it answers "fallback" / "no-key" and
// makes no upstream call; once the key is set the page shows the photos with no other change.
import { topPick } from '../../_lib/dawn-toppicks/core';
import { fetchPixabayImages, PIXABAY_SOURCE, PIXABAY_TTL } from '../../_lib/dawn-toppicks/pixabay';

export const TOPICS = ['rocket launch'];

export async function images(topic, key, origin, { fetchImpl, store, timeoutMs = 3000 } = {}) {
  const q = topic.trim().toLowerCase();
  if (!key || !TOPICS.includes(q)) {
    return { source: PIXABAY_SOURCE, status: 'fallback', items: [], reason: key ? 'empty' : 'no-key', fetchedAt: null };
  }
  return topPick({
    source: PIXABAY_SOURCE,
    key: `${origin}/__toppicks/images/v1/${encodeURIComponent(q)}`, // never the API key
    ttl: PIXABAY_TTL,
    staleTtl: PIXABAY_TTL, // Pixabay terms: 24 h at most
    store,
    load: () => fetchPixabayImages(key, { q, perPage: 4 }, { fetchImpl, timeoutMs }),
  });
}

export const onRequestGet = async ({ request, env }) => {
  const url = new URL(request.url);
  return Response.json(await images(url.searchParams.get('q') ?? '', env.PIXABAY_KEY, url.origin), { headers: { 'cache-control': 'public, max-age=300' } });
};
