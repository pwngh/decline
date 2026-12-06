import { lookupIn } from "../clients/javascript/lookup.mjs";

const parameters = new Set(["processor", "api", "field", "code", "avs"]);

function validParameters(input) {
  if (input === null || typeof input !== "object") return false;
  const prototype = Object.getPrototypeOf(input);
  if (prototype !== null && prototype !== Object.prototype) return false;
  if (!Object.hasOwn(input, "processor") || !Object.hasOwn(input, "code")) return false;

  return Reflect.ownKeys(input).every(key => {
    const { value } = Object.getOwnPropertyDescriptor(input, key);
    return parameters.has(key) && typeof value === "string" && value.length > 0 && value.length <= 128;
  });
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
  if (processor !== "authorize.net" || api !== "json") return false;
  if (field === "transactionResponse.errors[].errorCode") return code === "27";
  return field === "transactionResponse.responseCode" && ["2", "3", "4"].includes(code);
}

function needsRules(entry) {
  return entry.rules.length > 0 || entry.baseAction === "retry";
}

export function decide(catalog, input) {
  if (!validParameters(input)) return invalid("invalid_parameters");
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
  const avs = lookupIn(catalog, { processor, api, field: "transactionResponse.avsResultCode", code: input.avs });
  if (!avs.sources) return invalid("invalid_avs");
  if (needsRules(avs)) return { error: "decision_unavailable" };

  decision.usedContext.push("avs");
  const addressError = field === "transactionResponse.errors[].errorCode";
  if (addressError) decision.staffText = "The gateway returned error 27. " + entry.processorText;
  decision.staffText += " AVS returned " + avs.code + ". " + avs.processorText;
  if (addressError && (avs.reason === "avs_match" || avs.reason === "avs_not_applicable")) {
    decision.staffText += " The two fields disagree about address verification. Review the original transaction response.";
  }
  for (const source of avs.sources) {
    const cited = decision.sources.some(({ url, checkedAt, quote }) =>
      url === source.url && checkedAt === source.checkedAt && quote === source.quote);
    if (!cited) decision.sources.push(source);
  }
  return decision;
}
