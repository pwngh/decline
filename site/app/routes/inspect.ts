import type { Answer, InspectorView } from "../inspect/types.ts";
import type { Route } from "./+types/inspect";

/**
 * What a failed load says, by whether the browser is online. The inspector says the same when it cannot
 * load this code (inspect/outcome.ts), kept apart so the page does not load this module to say it.
 */
function unloaded(): InspectorView {
  return navigator.onLine
    ? { kind: "message", text: "The catalog could not be loaded. Check your connection and try again.", reason: "catalog", retry: true }
    : { kind: "message", text: "You are offline. The catalog loads when you reconnect.", reason: "offline", retry: true };
}

/**
 * The inspector's action runs only in the browser: this static site has no server, and no request
 * carries what was pasted. The homepage and the search dialog both submit here. The reading code
 * loads with the engine, on first use or when the page is idle, never with the page.
 */
export async function clientAction({ request }: Route.ClientActionArgs): Promise<Answer> {
  const form = await request.formData();
  const field = (name: string) => {
    const value = form.get(name);
    return typeof value === "string" ? value : "";
  };
  const ticket = Number(field("ticket"));
  try {
    const [{ inspectText, nearby }, { loadEngine }] = await Promise.all([import("../inspect/run.ts"), import("../browser/engine.ts")]);
    const engine = await loadEngine();
    const read = inspectText(engine, {
      text: field("text"),
      operation: field("operation"),
      pick: field("pick"),
      load: field("load"),
      shared: field("shared"),
      part: field("part"),
      close: field("close") === "1",
      link: field("link"),
    });
    return { ...(await nearby(engine, read)), ticket };
  } catch {
    return { ...unloaded(), ticket };
  }
}
