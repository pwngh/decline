import context from "../decision-context.json" with { type: "json" };
import { lookupIn } from "./lookup.mjs";
import { readRequest } from "./wire.mjs";

const {avs: avsPolicy} = context;
const parameters = new Set(["processor", "api", "field", "code", "avs"]);

function isToken(value) {
  return typeof value === "string" && value.length > 0 && value.length <= 128;
}

function invalid(issue) {
  return { error: "invalid_input", issue };
}

function findEntry(catalog, input) {
  const { processor, code } = input;
  const profiles = catalog.processors.filter(profile => profile.processor === processor);
  const candidates = Object.hasOwn(input, "api") ? profiles.filter(profile => profile.api === input.api) : profiles;
  if (candidates.length === 0) return invalid("invalid_lookup");

  let field;
  if (Object.hasOwn(input, "field")) {
    field = input.field;
  } else {
    const fields = new Set(profiles.flatMap(profile => Object.keys(profile.fields)));
    if (fields.size !== 1) return invalid("field_required");
    [field] = fields;
  }
  const matches = candidates.filter(profile => Object.hasOwn(profile.fields, field));
  if (matches.length === 0) return invalid("invalid_lookup");
  if (matches.length > 1) return invalid("api_required");
  const result = lookupIn(catalog, { processor, api: matches[0].api, field, code });
  return result.error ? invalid("invalid_lookup") : result;
}

function supportsAvs({ processor, api, field, code }) {
  const rule = avsPolicy;
  return processor === rule.processor && api === rule.api &&
      Object.hasOwn(rule.primaryFields, field) && rule.primaryFields[field].includes(code);
}

function needsRules(entry) {
  return entry.rules.length > 0 || entry.baseAction === "retry";
}

export function decideIn(catalog, request, inspect) {
  const input = readRequest(request);
  if (input === null) return invalid("invalid_parameters");
  if (inspect && Object.hasOwn(input, "response")) return responseDecision(inspect, input);
  if (!Object.hasOwn(input, "processor") || !Object.hasOwn(input, "code") ||
      Reflect.ownKeys(input).some(key => !parameters.has(key) || !isToken(input[key]))) {
    return invalid("invalid_parameters");
  }
  if (Object.hasOwn(input, "avs") && !/^[A-Z]$/u.test(input.avs)) return invalid("invalid_avs");
  const entry = findEntry(catalog, input);
  if (entry.error) return entry;
  if (!entry.sources) return { reason: "unknown", dataVersion: entry.dataVersion };
  if (needsRules(entry)) return { error: "decision_unavailable" };

  if (!Object.hasOwn(input, "avs")) return decisionFor(entry);
  if (!supportsAvs(entry)) return invalid("unsupported_context");
  const avs = lookupIn(catalog, {
    processor: entry.processor, api: entry.api, field: avsPolicy.field, code: input.avs,
  });
  return avs.sources ? decisionFor(entry, avs) : invalid("invalid_avs");
}

function responseDecision(inspect, input) {
  let report;
  try {
    report = inspect(input);
  } catch {
    // A native SDK object may expose an unreadable property.
    return { error: "invalid_input" };
  }
  if (report.error) return report;
  const stops = [];
  for (const [signalIndex, { result }] of report.signals.entries()) {
    if (!Object.hasOwn(result, "baseAction")) continue;
    const action = result.baseAction;
    if (action === "stop" || action === "stop_recurring") stops.push({ signalIndex, action });
  }
  const entry = report.primary;
  if (!entry) return { primaryDecision: null, stops, report };

  const observations = supportsAvs(entry) ?
      report.signals.filter(signal => signal.field === avsPolicy.field) : [];
  const avs = observations.length === 1 ? observations[0].result : null;
  const decision = decisionFor(entry, avs?.sources ? avs : undefined);
  return { primaryDecision: structuredClone(decision), stops, report };
}

function decisionFor(entry, avs) {
  if (needsRules(entry) || (avs && needsRules(avs))) return { error: "decision_unavailable" };
  const { processor, api, field, code, reason, errorKind, audience, cardStatus, dataVersion } = entry;
  const decision = {
    processor, api, field, code, reason, errorKind, audience, cardStatus,
    action: entry.baseAction, usedContext: [], wouldChangeWith: [],
    staffText: entry.processorText, sources: [...entry.sources], dataVersion,
  };
  for (const key of ["processorDeclineType", "networkDeclineCategory", "tested"]) {
    if (Object.hasOwn(entry, key)) decision[key] = entry[key];
  }

  if (!avs) {
    if (supportsAvs(entry)) decision.wouldChangeWith.push({ field: "avs", changes: ["staffText", "sources"] });
    return decision;
  }
  const rule = avsPolicy;

  decision.usedContext.push("avs");
  const addressError = field === rule.errorField;
  if (addressError) decision.staffText = rule.errorPrefix.replace("{code}", code) + " " + entry.processorText;
  decision.staffText += " " + rule.observation.replace("{code}", avs.code) + " " + avs.processorText;
  if (addressError && rule.conflictingReasons.includes(avs.reason)) {
    decision.staffText += " " + rule.conflictText;
  }
  for (const source of avs.sources) {
    const cited = decision.sources.some(({ url, checkedAt, quote }) =>
      url === source.url && checkedAt === source.checkedAt && quote === source.quote);
    if (!cited) decision.sources.push(source);
  }
  return decision;
}
