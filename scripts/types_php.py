"""Render analysis-only signatures for the Composer client."""
from collections import defaultdict
import json

from decision_types import RESULT

DIRECTORY = "clients/php/phpstan"


def literals(values):
    return "|".join(str(value) if type(value) is int else
                    "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'" for value in values)


def schema_type(node, definitions, entry_fields=None):
    if "catalogField" in node:
        return entry_fields[node["catalogField"]]
    if "const" in node:
        return literals([node["const"]])
    if "tuple" in node:
        return "array{" + ", ".join(schema_type(item, definitions, entry_fields) for item in node["tuple"]) + "}"
    if "$ref" in node:
        return schema_type(definitions[node["$ref"].split("/")[-1]], definitions)
    if "enum" in node:
        return literals(node["enum"])
    kind = node["type"]
    if kind == "integer":
        return "int"
    if kind in ("string", "null"):
        return kind
    if kind == "array":
        if node.get("maxItems") == 1:
            return "array{0?: " + schema_type(node["items"], definitions, entry_fields) + "}"
        name = "non-empty-list" if node.get("minItems", 0) >= 1 else "list"
        return f"{name}<{schema_type(node['items'], definitions, entry_fields)}>"
    if kind == "object":
        fields = []
        for name, child in node["properties"].items():
            key = name if name in node["required"] else name + "?"
            fields.append(f"{key}: {schema_type(child, definitions, entry_fields)}")
        return "array{" + ", ".join(fields) + "}"
    raise ValueError(f"Unsupported catalog schema type {kind!r}")


def render(schema, operations, decisions):
    providers = defaultdict(list)
    methods = defaultdict(list)
    for name, binding in operations.items():
        provider, method = name.split(".")
        providers[provider].append((method, binding))
        if name != "authorizeNet.status":
            body = "string" if binding.get("format") == "elavon" else "DeclineBody"
            methods[binding["processor"], body].append(method)

    aliases = {}
    matched = []
    entry_fields = {}
    for name, child in schema["properties"].items():
        value = schema_type(child, schema["$defs"])
        if value != "string":
            alias = "Decline" + name[0].upper() + name[1:]
            aliases[alias] = value
            value = alias
        key = name if name in schema["required"] else name + "?"
        matched.append(f"{key}: {value}")
        entry_fields[name] = value
    aliases["DeclineMatch"] = "array{" + ", ".join([*matched, "dataVersion: string"]) + "}"
    aliases.update({
        "DeclineUnknown": "array{reason: 'unknown', code: string, dataVersion: string}",
        "DeclineInvalid": "array{error: 'invalid_input'}",
        "DeclineCatalogIntegrityFailed": "array{error: 'catalog_integrity_failed'}",
        "DeclineCatalogOptions": "array{expectedCatalogSha256?: string}",
        "DeclineLookup": "DeclineMatch|DeclineUnknown|DeclineInvalid|DeclineCatalogIntegrityFailed",
        "DeclineMultiple": "array{error: 'multiple_matches', field: string, count: int, indices?: list<int>}",
        "DeclineResponse": "DeclineLookup|DeclineMultiple",
        "DeclineSignal": "array{field: string, index?: int, result: DeclineLookup}",
        "DeclineReport": "array{processor: string, api: string, operation: string, primary: DeclineMatch|null, signals: list<DeclineSignal>}",
        "DeclineOperationRequired": "array{error: 'operation_required', operations: list<string>}",
        "DeclineInspection": "DeclineReport|DeclineInvalid|DeclineOperationRequired|DeclineCatalogIntegrityFailed",
        "DeclineDetection": "array{processor: string, api: string, operation: string, primary: DeclineMatch|null, "
                            "signals: list<DeclineSignal>, detectedOperation: string}"
                            "|array{error: 'invalid_input', detectedOperation: string}"
                            "|array{error: 'unrecognized_operation'}|array{error: 'ambiguous_operation', candidates: list<string>}"
                            "|DeclineInvalid|DeclineCatalogIntegrityFailed",
        "DeclineBody": r"array<array-key, mixed>|\stdClass|string",
        "DeclineLookupInput": r"array{processor: string, api?: string, field: string, code: string}|\stdClass",
    })
    for name, node in decisions.items():
        aliases[f"Decline{name}"] = schema_type(node, schema["$defs"], entry_fields)
    aliases["DeclineDecisionResult"] = "|".join([*(f"Decline{name}" for name in RESULT), "DeclineCatalogIntegrityFailed"])
    # PHPStan permits wider shapes. An array typed with code may also carry response,
    # which the raw inspector rejects as a bare invalid_input.
    aliases["DeclineFieldDecision"] = "DeclineDecisionResult|DeclineInvalid"
    aliases["DeclineInspectedDecision"] = ("array{report: DeclineReport, primaryDecision: DeclineDecision|DeclineDecisionUnavailable|null, "
                                          "stops: list<DeclineDecisionStop>}")
    aliases["DeclineResponseDecision"] = "DeclineInspectedDecision|DeclineInvalid|DeclineOperationRequired|DeclineCatalogIntegrityFailed"
    inputs = []
    for (provider, body), names in methods.items():
        shape = f"{{processor: {literals([provider])}, operation?: {literals(names)}, response: {body}}}"
        inputs.append(f"array{shape}")
    aliases["DeclineInspectInput"] = "|".join([*inputs, r"\stdClass"])

    directory = []
    declarations = ["<?php", "// Generated for static analysis only.", "namespace Decline\\PHPStan ;", ""]
    for provider, bindings in providers.items():
        family = provider[0].upper() + provider[1:] + "Operations"
        directory.append(f"{provider}: \\Decline\\PHPStan\\{family}")
        declarations.extend([f"interface {family}", "{"])
        for method, binding in bindings:
            if provider == "authorizeNet" and method == "status":
                declarations.extend([r"    /** @param array{code: string}|\stdClass $body",
                                     "     *  @return DeclineLookup */", "    public function status($body): array ;"])
            else:
                fields = [*binding["primary"], *binding.get("extra", [])]
                repeated = (provider, method) == ("paypal", "order") or any("[]" in field for field in fields)
                result = "DeclineResponse" if repeated else "DeclineLookup"
                options = "array{field?: " + literals(fields) + r", index?: int<0, max>}|\stdClass"
                body = "string" if binding.get("format") == "elavon" else "DeclineBody"
                declarations.extend([f"    /** @param {body} $body", f"     *  @param {options} $options",
                                     f"     *  @return {result} */",
                                     f"    public function {method}($body, $options = []): array ;"])
        declarations.extend(["}", ""])
    aliases["DeclineProviders"] = r"\stdClass&object{" + ", ".join(directory) + "}"

    declarations.extend([
        "namespace Decline ;", "",
        "/** @return DeclineProviders */", r"function decline(): \stdClass", "{", "}", "",
        "/** @param DeclineDecisionInput|DeclineInspectInput $input",
        " *  @param DeclineCatalogOptions $options",
        " *  @return ($input is array{response: mixed, ...}|object{response: mixed} ? DeclineResponseDecision",
        " *      : ($input is array{code: string, ...} ? DeclineFieldDecision : DeclineDecisionResult|DeclineResponseDecision)) */",
        "function decide(mixed $input = null, array $options = []): array", "{", "}", "",
        "/** @param DeclineLookupInput $input", " *  @param DeclineCatalogOptions $options", " *  @return DeclineLookup */",
        "function lookup($input = null, array $options = []): array", "{", "}", "",
        "/** @param DeclineInspectInput $input", " *  @param DeclineCatalogOptions $options", " *  @return DeclineInspection */",
        "function inspect(mixed $input = null, array $options = []): array", "{", "}", "",
        "/** @param DeclineCatalogOptions $options", " *  @return list<DeclineInspection>|DeclineInvalid|DeclineCatalogIntegrityFailed */",
        "function inspectBatch(mixed $items, array $options = []): array", "{", "}", "",
        "/** @param DeclineCatalogOptions $options", " *  @return DeclineDetection */",
        "function detectAndInspect(mixed $input, array $options = []): array", "{", "}", "",
        "/** @param DeclineInspectInput $input */",
        "function customerText(mixed $input = null): ?string", "{", "}", "",
        "/** @param DeclineCatalogOptions $options",
        " *  @return list<array{processor: string, api: string, fields: array<array-key, int>|\\stdClass, codePatterns?: array<array-key, string>|\\stdClass}>|DeclineCatalogIntegrityFailed */",
        "function processors(array $options = []): array", "{", "}", "",
    ])
    config = ["# Generated by scripts/build_types.py.",
              "parameters:", "    stubFiles:", "        - decline.stub",
              "    scanFiles:", "        - decline.stub", "    typeAliases:"]
    config.extend(f"        {name}: {json.dumps(value)}" for name, value in aliases.items())
    psalm_aliases = [f"/** @psalm-type {name} = {value} */" for name, value in aliases.items()]
    psalm = [*declarations[:2], *psalm_aliases, *declarations[2:]]
    return {"clients/php/psalm/decline.stub": "\n".join(psalm),
            f"{DIRECTORY}/decline.stub": "\n".join(declarations),
            f"{DIRECTORY}/extension.neon": "\n".join(config) + "\n"}
