import { Fragment } from "react";
import { Code, Result } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { Inline } from "../components/inline.tsx";
import { Preview } from "../components/preview.tsx";
import { to } from "../site.ts";
import type { Block } from "./previews.server.ts";
import type { DocsProps } from "./props.ts";

function Blocks({ blocks }: { blocks: Block[] }) {
  return blocks.map((block, i) => {
    if (typeof block === "string") {
      return (
        <p key={i}>
          <Inline text={block} />
        </p>
      );
    }
    if ("heading" in block) return <h4 key={i}>{block.heading}</h4>;
    return (
      <dl key={i}>
        {block.map(([term, meaning]) => (
          <Fragment key={term}>
            <dt>
              <Inline text={term} />
            </dt>
            <dd>
              <Inline text={meaning} />
            </dd>
          </Fragment>
        ))}
      </dl>
    );
  });
}

/** Using a result: its shape, routing it, and testing the handling. */
export function Contract({ code, results, previews, coverage }: DocsProps) {
  return (
    <section id="response-contract">
      <h2>Response contract & integration patterns</h2>
      <p>
        See the <a href={to("reference/#outputs")}>API Reference for output fields, enums and errors</a>.
      </p>
      <h3 id="lookup-result">Result for the request above</h3>
      <Code {...code.lookupResult} />
      <p>
        <strong>Lookup key.</strong> Read <code>processor</code>, <code>api</code>, <code>field</code> and{" "}
        <code>code</code> together. Here, <code>"4"</code> belongs to the Authorize.net JSON transaction
        status field.
      </p>
      <p>
        <strong>Decision.</strong> <code>held_for_review</code> is a gateway state. Check the transaction
        status before another attempt. Leave the saved card unchanged.
      </p>
      <p>
        <a href={to("v1/authorize.net/json/transactionResponse.responseCode/4/index.json")}>
          Open this response as JSON
        </a>
      </p>
      <h3>Route a lookup result</h3>
      <p>
        Pass the lookup result and your app’s handlers for the current transaction. If a response helper
        finds several matches, select the relevant one. For a matched code, apply any saved-card
        instruction, then route the payment action.
      </p>
      <Code {...code.routing} />
      <h3 id="merchant-test-vectors">Test payment handling in your app</h3>
      <p>
        Download the <a href={to("merchant-test-vectors.json")} download>merchant test vectors (JSON)</a>.
        Pin the fixture file and the client to the same Git commit in CI. Each case gives the method,
        input, expected fields and origin. Compare error objects and unknown-code results in full. For
        HTTP, CLI and MCP, remove <code>code</code> from expected unmapped results, including those in
        signals. For other objects, match the listed fields recursively. Arrays must match in order and
        length. For lookups, <code>codeRange</code> appears only on range matches. Cases with{" "}
        <code>httpStatus</code> also run through GET lookup. Inspection cases run through POST on the
        self-hosted API.
      </p>
      <p>
        The ACH pairs show how to keep sources attached to the right response. Dwolla and Nacha each
        explain <code>R01</code>. In these fixtures, Dwolla returns unknown for <code>R24</code>. The
        separate Nacha return record identifies a duplicate entry.
      </p>
      <Code {...code.merchantVector} />
      <Result blocks={results.merchantVector} />
      <p>
        {`These ${coverage.cases} cases exercise ${coverage.outcomes
          .map(({ name, covered, total }) => `${covered} of ${total} ${name}`)
          .join(" and ")} in the catalog.`}
      </p>
      <details>
        <summary>Catalog outcomes outside this sample</summary>
        {coverage.outcomes.map(({ name, remaining }) => (
          <p key={name}>
            <Inline text={`Other ${name}: ${remaining.map((value) => `\`${value}\``).join(", ")}.`} />
          </p>
        ))}
      </details>
      {Object.entries(previews).map(([id, { title, blocks }]) => (
        <Preview key={id} id={id} title={title}>
          <Blocks blocks={blocks} />
        </Preview>
      ))}
      <h3>Validate a catalog entry</h3>
      <p>
        Validate entries from the{" "}
        <ExternalLink href="https://github.com/pwngh/decline/blob/main/data/catalog.json">
          catalog
        </ExternalLink>{" "}
        against the{" "}
        <ExternalLink href="https://github.com/pwngh/decline/blob/main/contracts/entry.schema.json">
          entry schema
        </ExternalLink>.
        In the catalog, use the <code>processor|api|field</code> key in <code>entriesByScope</code> and
        select the code in <code>exact</code> or the stored entry in <code>ranges</code>. Replace{" "}
        <code>sourceIds</code> with <code>sources</code> by resolving each zero-based index against the
        top-level <code>sources</code> array in order.
      </p>
      <p>
        For a matched lookup response, validate the hydrated entry after removing{" "}
        <code>dataVersion</code>.
      </p>
      <p>See <a href={to("reference/#calls")}>catalog pin parameters</a> in the API Reference.</p>
    </section>
  );
}
