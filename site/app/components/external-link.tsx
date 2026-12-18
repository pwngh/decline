import type { ComponentProps } from "react";

/** A link to another site. The page shell's `#external` text tells screen readers about the new tab. */
export function ExternalLink(props: ComponentProps<"a"> & { href: string }) {
  return <a {...props} target="_blank" rel="noopener noreferrer" aria-describedby="external" />;
}
