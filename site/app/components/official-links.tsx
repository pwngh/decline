import { ExternalLink } from "./external-link.tsx";

/** The publisher's own pages, as the `[text, address]` pairs reviewed in scripts/site_links.json. */
export function OfficialLinks({ links }: { links?: string[][] }) {
  if (!links?.length) return null;
  return (
    <p className="official-links">
      {links.map(([text, url]) => (
        <ExternalLink key={url} href={url!}>
          {text}
        </ExternalLink>
      ))}
    </p>
  );
}
