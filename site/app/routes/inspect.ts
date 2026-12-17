import { loadEngine } from "../browser/engine.ts";
import { inspectText } from "../inspect/run.ts";
import type { InspectorView } from "../inspect/types.ts";
import type { Route } from "./+types/inspect";

/**
 * The inspector's action runs only in the browser: this static site has no server, and no request
 * carries what was pasted. The homepage and the search dialog both submit here.
 */
export async function clientAction({ request }: Route.ClientActionArgs) {
  const form = await request.formData();
  const field = (name: string) => {
    const value = form.get(name);
    return typeof value === "string" ? value : "";
  };
  try {
    return inspectText(await loadEngine(), {
      text: field("text"),
      operation: field("operation"),
      pick: field("pick"),
      shared: field("shared"),
    });
  } catch {
    const failed: InspectorView = { kind: "message", text: "The catalog could not be loaded. Check your connection and try again.", retry: true };
    return failed;
  }
}
