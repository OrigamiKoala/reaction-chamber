// Crawlability of the built site (web/dist; run `npm run build` in web/ first): what a crawler that gets no WebGL and
// maybe no JavaScript finds in the files. Run: node tests/seo.mjs
import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const dist = fileURLToPath(new URL('../web/dist/', import.meta.url));
assert.ok(existsSync(join(dist, 'index.html')), 'web/dist is missing: run `npm run build` in web/');
const read = (f) => readFileSync(join(dist, f), 'utf8');
const pages = readdirSync(dist).filter((f) => f.endsWith('.html'));
const first = (html, re, what) => {
  const all = [...html.matchAll(re)];
  assert.equal(all.length, 1, `${what}: expected once, found ${all.length}`);
  return all[0][1];
};

// robots.txt and the sitemap: the listed pages are exactly the built ones
const robots = read('robots.txt');
const sitemapUrl = first(robots, /^Sitemap: (https:\/\/\S+)$/gm, 'Sitemap line');
const site = sitemapUrl.replace(/sitemap\.xml$/, '');
const disallowed = [...robots.matchAll(/^Disallow: (.*)$/gm)].map((m) => m[1]);
assert.deepEqual(disallowed, ['/api/'], 'only the data proxy is closed to crawlers');
const locs = [...read('sitemap.xml').matchAll(/<loc>(.*?)<\/loc>/g)].map((m) => m[1]);
const urlOf = (f) => site + (f === 'index.html' ? '' : f);
assert.deepEqual([...locs].sort(), pages.map(urlOf).sort(), 'sitemap lists every page once');

const seen = new Set();
for (const f of pages) {
  const html = read(f);
  assert.ok(!html.includes('%SITE_URL%'), `${f}: unresolved site address`);
  assert.ok(!/noindex/i.test(html), `${f}: noindex`);
  assert.equal(first(html, /<link rel="canonical" href="(.*?)"/g, `${f} canonical`), urlOf(f));
  const title = first(html, /<title>(.*?)<\/title>/g, `${f} title`);
  const desc = first(html, /<meta name="description" content="(.*?)"/g, `${f} description`);
  assert.ok(title.length >= 20 && title.length <= 60, `${f}: title has ${title.length} characters`);
  assert.ok(desc.length >= 70 && desc.length <= 160, `${f}: description has ${desc.length} characters`);
  assert.ok(!seen.has(title) && !seen.has(desc), `${f}: title / description repeated`);
  seen.add(title).add(desc);
  first(html, /<h1[^>]*>(.*?)<\/h1>/g, `${f} h1`);
  const og = first(html, /property="og:image" content="(.*?)"/g, `${f} og:image`);
  assert.ok(og.startsWith(site) && existsSync(join(dist, og.slice(site.length))), `${f}: ${og} is not in the build`);
  for (const [, j] of html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)) JSON.parse(j);
  for (const [tag] of html.matchAll(/<img [^>]*>/g)) assert.match(tag, /alt="[^"]+"/, `${f}: image without alt`);
  // local links and files resolve
  for (const [, ref] of html.matchAll(/(?:href|src)="(\.[^"]*|[a-z][\w-]*\.html)"/g))
    assert.ok(existsSync(join(dist, ref === './' ? 'index.html' : ref)), `${f}: broken reference ${ref}`);
  const text = html.replace(/<head>[\s\S]*<\/head>/, '').replace(/<[^>]+>/g, ' ').split(/\s+/).filter(Boolean);
  assert.ok(text.length > 100, `${f}: only ${text.length} words of static text`);
}
// every other page is reachable from the start page through a plain link
for (const f of pages) if (f !== 'index.html') assert.ok(read('index.html').includes(`<a href="${f}"`), `${f}: not linked`);
console.log(`seo: ${pages.length} pages ok (${site})`);
