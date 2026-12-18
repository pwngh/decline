import { REPOSITORY_URL } from "../site.ts";
import { ExternalLink } from "./external-link.tsx";

export function Footer({ version }: { version: string }) {
  return (
    <footer>
      Catalog <code>{version}</code>
      {" · "}
      <ExternalLink href={`${REPOSITORY_URL}/issues/new`}>Report a problem</ExternalLink>
      {" · "}
      <ExternalLink href={`${REPOSITORY_URL}/blob/main/LICENSE`}>License</ExternalLink>
      {" · "}
      <ExternalLink href={`${REPOSITORY_URL}/blob/main/THIRD_PARTY_NOTICES.md`}>Third-party notices</ExternalLink>
    </footer>
  );
}
