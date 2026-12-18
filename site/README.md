# Decline site

The next [documentation site](https://pwngh.github.io/decline/), built with React Router 8 and rendered to static files. Until it replaces the live site, visitors still get the pages in `docs/`.

Use Node 22.22 or later.

```sh
npm ci
npm run dev
```

| Command | What it does |
| --- | --- |
| `npm run dev` | Serves the site and reloads as you edit. |
| `npm run typecheck` | Checks the types, including each route's loader data. |
| `npm run build` | Writes the finished site to `build/client`. |
| `npm test` | Checks the built pages: security policy, links, and text compared with the live site. |
| `npm run test:browser` | Uses the built pages in Chromium. Needs Python Playwright, as in the Conformance workflow. |

## Where things are

| Path | What it holds |
| --- | --- |
| `app/routes` | One file for each kind of page. |
| `app/content` | Provider names, categories and wording. The library's types require an entry for every value. |
| `app/catalog.server.ts` | Every table row, read from the library while the site is built. |
| `app/entry.server.tsx` | The script hashes that complete each page's security policy. |
| `finish.ts` | Arranges the build as GitHub Pages serves it and adds the images and example files from `docs/`. |

Every page is a separate document. Links between pages are plain anchors, so linked rows, the Back button and a page without scripts all work as the browser intends.
