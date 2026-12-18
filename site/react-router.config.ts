import type { Config } from "@react-router/dev/config";
import { PAGES } from "./app/pages.ts";
import { finish } from "./finish.ts";

export default {
  basename: "/decline/",
  ssr: false,
  prerender: [
    ...PAGES.map((page) => `/${page}`),
    "/compare/",
    // finish.ts turns this into 404.html.
    "/404/",
    "/search-index.json",
    "/catalog.json",
    "/sitemap.xml",
    "/llms.txt",
  ],
  buildEnd: ({ reactRouterConfig }) => finish(reactRouterConfig.buildDirectory),
} satisfies Config;
