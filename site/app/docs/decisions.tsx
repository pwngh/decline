import { Code, Result } from "../components/code.tsx";
import { LanguageTabs } from "../components/language-tabs.tsx";
import { Provenance } from "../components/provenance.tsx";
import { ReturnedExamples, ReturnedFields } from "../components/returns.tsx";
import { to } from "../site.ts";
import type { DocsProps } from "./props.ts";

/** decide(): its returned fields beside its examples, then the response, client and HTTP decisions. */
export function Decisions({ code, results, returns, setup }: DocsProps) {
  return (
    <section id="decide">
      <h2>
        Get the next step with <code>decide()</code>
      </h2>
      <Provenance className="call">
        <div className="call-text">
          <p>
            <code>decide()</code> takes a gateway response with its processor, or one field and its code. Its
            parameters are in the <a href={to("reference/#decide")}>API Reference</a>.
          </p>
          <ReturnedFields returns={returns.decide} reference={false} />
        </div>
        <div className="call-example">
          <ReturnedExamples returns={returns.decide} setup={setup} reference={false} />
        </div>
      </Provenance>
      <h3 id="response-decision">Get the primary decision from a response</h3>
      <p>
        Pass the response and the same processor and operation you use for <code>inspect</code>. A held
        transaction with an address mismatch still needs a status check.
      </p>
      <LanguageTabs
        name="response-decision-language"
        samples={[
          { choice: "JavaScript", panel: <Code {...code.responseJs} /> },
          { choice: "Python", panel: <Code {...code.responsePython} /> },
          { choice: "PHP", panel: <Code {...code.responsePhp} /> },
        ]}
      />
      <Code {...code.responseCurl} />
      <p>
        On the command line, pipe the bare response to <code>decline decide --processor ID</code>. An{" "}
        <a href="#mcp">MCP client</a> calls the <code>decide</code> tool with the same three fields. All
        three need version 0.74.0 or later.
      </p>
      <p>
        <code>report</code> contains the complete inspection, including unmapped codes and separate
        advice. <code>primaryDecision</code> describes the selected field and is <code>null</code> for an
        unresolved primary. Check for an <code>error</code> on the outer result when processing arbitrary
        input. A decision that requires an unsupported rule has{" "}
        <code>error: "decision_unavailable"</code>.
      </p>
      <p>
        Check <code>stops</code> even if the primary decision is null. Each <code>stop</code> or{" "}
        <code>stop_recurring</code> action points to its evidence at{" "}
        <code>report.signals[stop.signalIndex]</code>. For example, Braintree processor response 2001 says
        to contact the customer, while merchant advice 21 says to stop recurring payments. An empty list
        gives no permission to retry.
      </p>
      <p>
        Only those two actions appear in <code>stops</code>. Check each signal’s result separately for{" "}
        <code>baseAction: "pause_customer_transfers"</code> and <code>cardStatus: "retire"</code>. For
        example, Stripe’s <code>lost_card</code> calls for a new card and retirement of the old one even
        when the stop list is empty.
      </p>
      <p>
        A decision describes the selected field. For example, Authorize.net response code 1 reports an
        approval, but an outer <code>messages.resultCode</code> of <code>Error</code> can make the
        operation a request error. Send the complete response to <code>POST /v1/decide</code> to read its
        outcome and accompanying signals. The self-hosted <code>/openapi.json</code> describes both
        routes.
      </p>
      <h3 id="offline-decide">Get a cited next step in JavaScript, Python or PHP</h3>
      <LanguageTabs
        name="offline-decide-language"
        samples={[
          { choice: "JavaScript", panel: <Code {...code.decideJs} /> },
          { choice: "Python", panel: <Code {...code.decidePython} /> },
          { choice: "PHP", panel: <Code {...code.decidePhp} /> },
        ]}
      />
      <Code {...code.avsDecision} />
      <Result blocks={results.avsDecision} />
      <p>
        The transaction stays <code>held_for_review</code>. AVS result <code>A</code> adds a cited
        observation that the street address matched and the ZIP differed. Supply the result letter from
        the same transaction. The JSON profile accepts AVS for response codes 2, 3 and 4 and for{" "}
        <code>transactionResponse.errors[].errorCode</code> 27.
      </p>
      <p>
        <code>usedContext</code> lists the inputs that contributed to the answer.{" "}
        <code>wouldChangeWith</code> names the fields that additional context could refine. The current
        catalog supplies base actions. Retry schedules require an applicable rule. The decision includes{" "}
        <code>processorDeclineType</code> and <code>networkDeclineCategory</code> when the matched field
        supplies them. Use the separate <code>customerText</code> helper for checkout wording.
      </p>
      <h3 id="http-decide">Get the next step for a code over HTTP</h3>
      <p>
        Call <code>GET /v1/decide</code> on the self-hosted API. Supply the exact field when the processor
        has several. Add <code>api</code> when two profiles use the same field. A Nacha return needs only
        its processor and code. Send only code fields and supported result letters. Configure reverse
        proxies and access logs to omit query strings.
      </p>
      <Code {...code.nachaDecision} />
      <Result blocks={results.nachaDecision} />
      <p>
        For <code>R24</code>, <code>reason</code> is <code>duplicate</code> and <code>action</code> is{" "}
        <code>check_status_first</code>. <code>staffText</code> explains why, and <code>sources</code>{" "}
        provides the dated evidence. An unmapped code returns <code>404</code> with{" "}
        <code>reason: "unknown"</code> and the catalog version.
      </p>
    </section>
  );
}
