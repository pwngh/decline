import context from "../decision-context.json" with { type: "json" };
import { lookupIn } from "./lookup.mjs";

const parameters = new Set(["processor", "api", "field", "code", "avs"]);

function isToken(value) {
  return typeof value === "string" && value.length > 0 && value.length <= 128;
}

function readParameters(input) {
  if (input === null || typeof input !== "object") return null;
  let descriptors;
  try {
    const prototype = Object.getPrototypeOf(input);
    if (prototype !== null && prototype !== Object.prototype) return null;
    descriptors = Object.getOwnPropertyDescriptors(input);
  } catch {
    return null;
  }
  if (!Object.hasOwn(descriptors, "processor") || !Object.hasOwn(descriptors, "code")) return null;

  const values = Object.create(null);
  for (const key of Reflect.ownKeys(descriptors)) {
    const { value } = descriptors[key];
    if (!parameters.has(key) || !isToken(value)) return null;
    values[key] = value;
  }
  return values;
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
  const rule = context.avs;
  return processor === rule.processor && api === rule.api &&
      Object.hasOwn(rule.primaryFields, field) && rule.primaryFields[field].includes(code);
}

function needsRules(entry) {
  return entry.rules.length > 0 || entry.baseAction === "retry";
}

export function decideIn(catalog, request) {
  const input = readParameters(request);
  if (input === null) return invalid("invalid_parameters");
  if (Object.hasOwn(input, "avs") && !/^[A-Z]$/u.test(input.avs)) return invalid("invalid_avs");
  const entry = findEntry(catalog, input);
  if (entry.error) return entry;
  if (!entry.sources) return { reason: "unknown", dataVersion: entry.dataVersion };
  if (needsRules(entry)) return { error: "decision_unavailable" };

  const { processor, api, field, code, reason, errorKind, audience, cardStatus, dataVersion } = entry;
  const decision = {
    processor, api, field, code, reason, errorKind, audience, cardStatus,
    action: entry.baseAction, appliedRules: [], usedContext: [], wouldChangeWith: [],
    staffText: entry.processorText, customerText: null, sources: entry.sources, dataVersion,
  };
  if (entry.tested) decision.tested = entry.tested;

  const canUseAvs = supportsAvs(entry);
  if (!Object.hasOwn(input, "avs")) {
    if (canUseAvs) decision.wouldChangeWith.push({ field: "avs", changes: ["staffText", "sources"] });
    return decision;
  }
  if (!canUseAvs) return invalid("unsupported_context");
  const rule = context.avs;
  const avs = lookupIn(catalog, { processor, api, field: rule.field, code: input.avs });
  if (!avs.sources) return invalid("invalid_avs");
  if (needsRules(avs)) return { error: "decision_unavailable" };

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
