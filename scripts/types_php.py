"""Render PHPStan's analysis-only signatures for the Composer client."""
from collections import defaultdict
import json

DIRECTORY = "clients/php/phpstan"


def literals(values):
    return "|".join("'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'" for value in values)


def schema_type(node, definitions):
    if "$ref" in node:
        return schema_type(definitions[node["$ref"].split("/")[-1]], definitions)
    if "enum" in node:
        return literals(node["enum"])
    kind = node["type"]
    if kind == "string":
        return "string"
    if kind == "array":
        name = "non-empty-list" if node.get("minItems", 0) >= 1 else "list"
        return f"{name}<{schema_type(node['items'], definitions)}>"
    if kind == "object":
        fields = []
        for name, child in node["properties"].items():
            key = name if name in node["required"] else name + "?"
            fields.append(f"{key}: {schema_type(child, definitions)}")
        return "array{" + ", ".join(fields) + "}"
    raise ValueError(f"Unsupported catalog schema type {kind!r}")


def render(schema, operations):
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
    for name, child in schema["properties"].items():
        value = schema_type(child, schema["$defs"])
        if value != "string":
            alias = "Decline" + name[0].upper() + name[1:]
            aliases[alias] = value
            value = alias
        key = name if name in schema["required"] else name + "?"
        matched.append(f"{key}: {value}")
    aliases["DeclineMatch"] = "array{" + ", ".join([*matched, "dataVersion: string"]) + "}"
    aliases.update({
        "DeclineUnknown": "array{reason: 'unknown', code: string, dataVersion: string}",
        "DeclineInvalid": "array{error: 'invalid_input'}",
        "DeclineLookup": "DeclineMatch|DeclineUnknown|DeclineInvalid",
        "DeclineMultiple": "array{error: 'multiple_matches', field: string, count: int, indices?: list<int>}",
        "DeclineResponse": "DeclineLookup|DeclineMultiple",
        "DeclineSignal": "array{field: string, index?: int, result: DeclineLookup}",
        "DeclineReport": "array{processor: string, api: string, operation: string, primary: DeclineMatch|null, signals: list<DeclineSignal>}",
        "DeclineInspection": "DeclineReport|DeclineInvalid|array{error: 'operation_required', operations: list<string>}",
        "DeclineBody": r"array<array-key, mixed>|\stdClass|string",
        "DeclineLookupInput": r"array{processor: string, api?: string, field: string, code: string}|\stdClass",
    })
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
        "/** @param DeclineLookupInput $input", " *  @return DeclineLookup */",
        "function lookup($input = null): array", "{", "}", "",
        "/** @param DeclineInspectInput $input", " *  @return DeclineInspection */",
        "function inspect(mixed $input = null): array", "{", "}", "",
        "/** @param DeclineInspectInput $input */",
        "function customerText(mixed $input = null): ?string", "{", "}", "",
        "/** @return list<array{processor: string, api: string, fields: array<array-key, int>|\\stdClass, codePatterns?: array<array-key, string>|\\stdClass}> */",
        "function processors(): array", "{", "}", "",
    ])
    config = ["# Generated from contracts/entry.schema.json and clients/operations.json.",
              "parameters:", "    stubFiles:", "        - decline.stub",
              "    scanFiles:", "        - decline.stub", "    typeAliases:"]
    config.extend(f"        {name}: {json.dumps(value)}" for name, value in aliases.items())
    return {f"{DIRECTORY}/decline.stub": "\n".join(declarations),
            f"{DIRECTORY}/extension.neon": "\n".join(config) + "\n"}
