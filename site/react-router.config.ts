import type { Config } from "@react-router/dev/config";
import { CATEGORIES, PROVIDERS } from "./app/content/catalog.ts";
import { finish } from "./finish.ts";

export default {
  basename: "/decline/",
  ssr: false,
  prerender: [
    "/",
    "/docs/",
    "/reference/",
    "/compare/",
    "/search-index.json",
    "/catalog.json",
    ...PROVIDERS.map(({ slug }) => `/providers/${slug}/`),
    ...Object.keys(CATEGORIES).map((slug) => `/categories/${slug}/`),
  ],
  buildEnd: ({ reactRouterConfig }) => finish(reactRouterConfig.buildDirectory),
} satisfies Config;
