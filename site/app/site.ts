import type { MetaDescriptor } from "react-router";

export const SITE_URL = "https://pwngh.github.io/decline/";
export const REPOSITORY_URL = "https://github.com/pwngh/decline";

/**
 * GitHub Pages cannot send headers, so every page carries its security policy as a meta tag.
 * entry.server.tsx adds the exact hash of each inline block React Router writes.
 */
export const POLICY =
  "default-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'";

const SOCIAL_ALT =
  "Decline payment debugger. Tell a hold from a decline. Authorize.net 4 is held for review. Braintree advice 21 stops the affected recurring payment.";

/**
 * The address of a page or file on this site. Pages are separate documents, so links between them
 * are plain anchors. That keeps `:target` rows, the Back button and focus working natively.
 */
export function to(path: string) {
  return import.meta.env.BASE_URL + path;
}

/** Head tags for one page. `path` is relative to the site root, as in `docs/`. */
export function pageMeta(title: string, description: string, path: string): MetaDescriptor[] {
  const full = `${title} · Decline`;
  return [
    { title: full },
    { name: "description", content: description },
    { tagName: "link", rel: "canonical", href: SITE_URL + path },
    { property: "og:type", content: "website" },
    { property: "og:title", content: full },
    { property: "og:description", content: description },
    { property: "og:url", content: SITE_URL + path },
    { property: "og:image", content: `${SITE_URL}social-card.png` },
    { property: "og:image:alt", content: SOCIAL_ALT },
    { property: "og:image:type", content: "image/png" },
    { property: "og:image:width", content: "1200" },
    { property: "og:image:height", content: "630" },
    { name: "twitter:card", content: "summary_large_image" },
    { name: "twitter:image", content: `${SITE_URL}social-card.png` },
    { name: "twitter:image:alt", content: SOCIAL_ALT },
  ];
}
