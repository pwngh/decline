import { Fragment, memo } from "react";
import type { Row, Section } from "../catalog.server.ts";
import {
  cardNote,
  CATEGORIES,
  categoryFor,
  isStop,
  label,
  rowId,
  type Provider,
} from "../content/catalog.ts";
import { ACTIONS } from "../content/meanings.ts";
import { REPOSITORY_URL, SITE_URL, to } from "../site.ts";
import { ExternalLink } from "./external-link.tsx";
import { openSearch } from "./search.tsx";

/** Lets a long name wrap after each separator without changing what a reader copies. */
export function Breakable({ text, after }: { text: string; after: string }) {
  const parts = text.split(after);
  return parts.map((part, i) =>
    i < parts.length - 1 ? (
      <Fragment key={i}>
        {part + after}
        <wbr />
      </Fragment>
    ) : (
      part
    ),
  );
}

function reportUrl(provider: Provider, section: Pick<Section, "api" | "field">, code: string, page: string) {
  const title = `Review ${[provider.id, section.api, section.field, code].join(" / ")}`;
  return `${REPOSITORY_URL}/issues/new?${new URLSearchParams({ title, body: page })}`;
}

interface RowProps {
  provider: Provider;
  api: string;
  field: string;
  row: Row;
  version: string;
  hidden: boolean;
  onCopy: (url: string, done: string) => void;
}

const CodeRow = memo(function CodeRow({ provider, api, field, row, version, hidden, onCopy }: RowProps) {
  const { code, reason, processorText, baseAction, processorDeclineType, sources, varies } = row;
  const id = rowId(provider.id, api, field, code);
  const path = `providers/${provider.slug}/#${id}`;
  const reasonPage = categoryFor("reason", reason);
  const typePage = categoryFor("processorDeclineType", processorDeclineType);
  const note = cardNote(row);

  return (
    <tr id={id} className={isStop(row) ? "warning" : undefined} hidden={hidden}>
      <th scope="row">
        <a className="row-link" href={to(path)}>
          <code className="key">
            <Breakable text={code} after="_" />
          </code>
        </a>{" "}
        <button
          type="button"
          className="row-copy"
          aria-label={`Copy link to code ${code}`}
          title="Copy row link"
          onClick={() => onCopy(new URL(to(path), location.href).href, "Row link copied.")}
        >
          #
        </button>
        <span className="row-scope">
          {`${provider.name} · ${api}`}
          <br />
          <code>
            <Breakable text={field} after="." />
          </code>
          {varies && (
            <a
              className="same-code"
              href={`?${new URLSearchParams({ q: `processor:${provider.id} ${code}` })}`}
              onClick={(event) => {
                if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                openSearch({ query: `processor:${provider.id} ${code}` }, event.currentTarget);
              }}
            >
              Compare next steps by field
            </a>
          )}
        </span>
        {typePage && (
          <a className={`badge ${processorDeclineType}`} href={to(`categories/${typePage}/`)}>
            {CATEGORIES[typePage]!.title}
          </a>
        )}
      </th>
      <td className="meaning">
        <strong>
          {reasonPage ? <a href={to(`categories/${reasonPage}/`)}>{label(reason)}</a> : label(reason)}
        </strong>
        {` ${processorText}`}
      </td>
      <td className="action">
        <span>{ACTIONS[baseAction]}</span>{" "}
        {note && (
          <>
            <span>{note}</span>{" "}
          </>
        )}
        <code data-label="Next step">{baseAction}</code>
      </td>
      <td>
        <details className="sources">
          <summary>{`Sources (${sources.length})`}</summary>
          <ul className="source-list">
            {sources.map(({ url, checkedAt, quote }, i) => (
              <li key={i}>
                <ExternalLink href={url}>{new URL(url).hostname}</ExternalLink> <time>{checkedAt}</time>
                <q>{quote}</q>
              </li>
            ))}
          </ul>
          <ExternalLink
            className="row-report"
            href={reportUrl(provider, { api, field }, code, `Catalog ${version}\n${SITE_URL}${path}`)}
          >
            Report outdated code
          </ExternalLink>
        </details>
      </td>
    </tr>
  );
});

interface TableProps {
  provider: Provider;
  section: Section;
  label: string;
  version: string;
  /** The codes to show. Every row shows when this is absent. */
  visible?: Set<string>;
  onCopy: RowProps["onCopy"];
}

export const CodeTable = memo(function CodeTable({ provider, section, label, version, visible, onCopy }: TableProps) {
  const { api, field, rows } = section;
  return (
    <div className="table-scroll" role="region" aria-label={label}>
      <table className="code-table" role="table">
        <thead>
          <tr>
            <th scope="col">Code</th>
            <th scope="col">Reason</th>
            <th scope="col">Next step</th>
            <th scope="col">Evidence</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <CodeRow
              key={row.code}
              provider={provider}
              api={api}
              field={field}
              row={row}
              version={version}
              hidden={visible ? !visible.has(row.code) : false}
              onCopy={onCopy}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
});
