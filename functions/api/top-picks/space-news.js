// GET /api/top-picks/space-news → PickResult<NewsItem>: the latest headlines from the Spaceflight
// News API. Always 200: on an upstream failure the body says "stale" (last-good copy) or "fallback"
// (items []), and the page hides the block. The shared core lives in ../../_lib/dawn-toppicks.
import { topPick } from '../../_lib/dawn-toppicks/core';
import { fetchSpaceflightNews, SNAPI_SOURCE } from '../../_lib/dawn-toppicks/spaceflightNews';

export const LIMIT = 4;
export const TTL = 1800; // 30 min fresh
export const STALE_TTL = 7 * 86400; // a week-old copy beats an empty block

export const spaceNews = (origin, { fetchImpl, store, timeoutMs = 3000 } = {}) => topPick({
  source: SNAPI_SOURCE,
  key: `${origin}/__toppicks/space-news/v1`,
  ttl: TTL,
  staleTtl: STALE_TTL,
  store,
  load: () => fetchSpaceflightNews({ limit: LIMIT }, { fetchImpl, timeoutMs }),
});

export const onRequestGet = async ({ request }) =>
  Response.json(await spaceNews(new URL(request.url).origin), { headers: { 'cache-control': 'public, max-age=300' } });
