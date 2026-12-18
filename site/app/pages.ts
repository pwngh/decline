import { CATEGORIES, PROVIDERS } from "./content/catalog.ts";

const providers = PROVIDERS.map(({ slug }) => `providers/${slug}/`);
const categories = Object.keys(CATEGORIES).map((slug) => `categories/${slug}/`);

/** Each page's address below the site root. The comparison page is left out, because it needs codes to show. */
export const PAGES = ["", "docs/", "reference/", ...providers, ...categories];

/** The old site's page files, each with the address its page has now. */
export const MOVED: Record<string, string> = {
  "usage.html": "docs/",
  "reference.html": "reference/",
  ...Object.fromEntries([...providers, ...categories].map((page) => [`${page.slice(0, -1)}.html`, page])),
};
