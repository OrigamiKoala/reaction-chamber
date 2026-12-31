import { resolve } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

/**
 * Public address of the site: canonical links, social tags, structured data, robots.txt and the sitemap use it. Search
 * engines reject a sitemap that lists another host than the one it is served from, so on Vercel this follows the
 * project's production domain (its shortest custom domain, else the vercel.app one; also set on preview builds). Set
 * SITE_URL in the build environment to choose another one, e.g. when the shortest domain only redirects.
 */
const vercelDomain = process.env.VERCEL_PROJECT_PRODUCTION_URL;
const SITE_URL = (
  process.env.SITE_URL ||
  (vercelDomain ? `https://${vercelDomain}` : 'https://reaction-chamber-theta.vercel.app')
).replace(/\/*$/, '/');

/** Indexable pages: every one is a build input and a sitemap entry ('' = the bench itself, index.html). */
const PAGES = ['', 'about.html'];

function seo(): Plugin {
  return {
    name: 'reaction-chamber-seo',
    transformIndexHtml: { order: 'pre', handler: (html) => html.replaceAll('%SITE_URL%', SITE_URL) },
    generateBundle() {
      this.emitFile({
        type: 'asset',
        fileName: 'robots.txt',
        // everything the page needs to render must stay crawlable; /api/ is the rate-limited data proxy
        source: `User-agent: *\nDisallow: /api/\n\nSitemap: ${SITE_URL}sitemap.xml\n`,
      });
      const urls = PAGES.map((p) => `  <url><loc>${SITE_URL}${p}</loc></url>\n`).join('');
      this.emitFile({
        type: 'asset',
        fileName: 'sitemap.xml',
        source: `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}</urlset>\n`,
      });
    },
  };
}

export default defineConfig({
  root: '.',
  plugins: [seo()],
  // relative asset URLs: the same build works at a site root (python3 run.py) and under a GitHub Pages project path
  base: './',
  publicDir: 'public',
  build: {
    outDir: 'dist',
    target: 'esnext',
    emptyOutDir: true,
    rollupOptions: { input: PAGES.map((p) => resolve(__dirname, p || 'index.html')) },
  },
  worker: {
    format: 'es',
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
});
