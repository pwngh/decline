import { REPOSITORY_URL, to } from "../site.ts";
import { GITHUB_MARK } from "./github-mark.ts";
import { SearchButton } from "./search.tsx";

/** The homepage's top bar. Inner pages have the sidebar instead. */
export function Mast({ version }: { version: string }) {
  return (
    <header className="mast">
      <div className="wrap">
        <a className="brand" href={to("")} aria-label="Decline home">
          <span className="wordmark" />
        </a>
        <span className="version">{`v${version}`}</span>
        <nav aria-label="Main">
          <a href={to("docs/")}>Docs</a>
          <a href="#compare">Compare</a>
          <a href="#install">Install</a>
        </nav>
        <SearchButton />
        <a
          className="repo-link"
          href={REPOSITORY_URL}
          target="_blank"
          rel="noopener noreferrer"
          aria-label="Decline on GitHub"
          aria-describedby="external"
        >
          <svg viewBox="0 0 16 16" width="20" height="20" aria-hidden="true">
            <path d={GITHUB_MARK} />
          </svg>
          <span aria-hidden="true">GitHub</span>
        </a>
      </div>
    </header>
  );
}
