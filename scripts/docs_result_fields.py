"""Field previews for the public return values in the usage guide."""

import json
from html import escape


def code(text):
    return f"<code>{escape(text)}</code>"


def field_list(names):
    return ", ".join(code(name) for name in names)


def definitions(rows):
    return "<dl>" + "".join(f"<dt>{name}</dt><dd>{value}</dd>" for name, value in rows) + "</dl>"


def matched_fields(schema):
    """Group scalar fields and keep the members of each structured field together."""
    required = []
    optional = []
    integers = []
    structured = []
    for name, spec in schema["properties"].items():
        if spec.get("type") not in ("object", "array"):
            numeric = all(type(value) is int for value in spec.get("enum", [""]))
            (integers if numeric else required if name in schema["required"] else optional).append(name)
            continue
        item = spec.get("items", spec)
        if "$ref" in item:
            item = schema["$defs"][item["$ref"].split("/")[-1]]
        nested = [key if key in item["required"] else key + "?" for key in item["properties"]]
        label = name if name in schema["required"] else name + "?"
        if spec["type"] == "array":
            label += "[]"
        structured.append((code(label), field_list(nested)))
    return (
        "<h4>Matched entry</h4>" + definitions([
            ("Required strings", field_list([*required, "dataVersion"])),
            ("Optional strings", field_list(optional)),
            ("Optional integers", field_list(integers)),
            *structured,
        ]) + "<p>Brackets indicate an array. A question mark marks an optional field.</p>"
    )


def fixture_fields(case):
    """Show the fields and values from the same pinned vector as the example."""
    rows = []
    for name, value in case.items():
        if isinstance(value, dict):
            rendered = ", ".join(code(f"{key}: {json.dumps(item, ensure_ascii=False)}")
                                 for key, item in value.items())
        else:
            rendered = code(json.dumps(value, ensure_ascii=False))
        rows.append((code(name), rendered))
    return definitions(rows)


def preview_templates(schema, hold_case, example_entry, decision_schema):
    """Return inert templates for the variables annotated in usage.html."""
    matched = matched_fields(schema)
    invalid = code('{error: "invalid_input"}')
    unknown = code('{reason: "unknown", code, dataVersion}')
    alternatives = f"<p>An unmapped code returns {unknown}. Invalid input returns {invalid}.</p>"
    signal = definitions([
        (code("field"), "Catalog field path for this signal."),
        (code("index") + " (optional)", "Zero-based position in the source list."),
        (code("result"), "Matched entry below, an unmapped code or an input error."),
    ])
    inspection = definitions([
        (field_list(("processor", "api", "operation")), "Names identifying the inspected response."),
        (code("primary"), "Matched entry below, or <code>null</code> when the outcome is unresolved."),
        (code("signals"), "Array of field results in inspection order. May be empty."),
    ])
    signal_fields = ("<h4>Each signal</h4>" + signal
                     + f"<p>For an unmapped code, the signal’s result is {unknown}. "
                     + f"For an invalid code, its result is {invalid}.</p>" + matched)
    inspection_errors = (
        f"<p>Invalid input returns {invalid}. If the processor requires an operation and it is omitted, "
        + code('{error: "operation_required", operations}') + " lists the available operations.</p>"
    )
    decision_fields = ("<p>A matched decision contains " + field_list(decision_schema["required"]) + ". "
                       + "Optional fields are " + field_list(
                           key for key in decision_schema["properties"] if key not in decision_schema["required"]
                       ) + ".</p>")
    decision_fields += definitions([
        (code("sources[]"), field_list(schema["$defs"]["source"]["properties"])),
        (code("tested") + " (optional)", field_list(schema["properties"]["tested"]["properties"])),
        (code("wouldChangeWith[]"), field_list(decision_schema["properties"]["wouldChangeWith"]["items"]["const"])),
    ])
    unavailable = code('{error: "decision_unavailable"}')
    missing_decision_field = "<p>If the outer decision returns an error, this variable is <code>undefined</code>.</p>"
    undefined = "<p>On an inspection error, destructuring this field gives <code>undefined</code>.</p>"
    previews = {
        "inspection": ("Inspection report", inspection + inspection_errors + signal_fields),
        "batch": ("Batch results", "<p>Each item contains an inspection report or an input error "
                  "in the same order as the request.</p>" + inspection + inspection_errors + signal_fields),
        "detection": ("Operation detection", definitions([
            (code("detectedOperation"), "Qualified operation name when exactly one operation matches."),
            (code("ambiguous_operation"), "The candidates array lists all matching operations."),
            (code("unrecognized_operation"), "No operation matched the response shape."),
        ]) + inspection + signal_fields),
        "decision-report": ("Inspection inside the decision", inspection + missing_decision_field + signal_fields),
        "field-decision": ("Field decision", decision_fields + "<p>An unmapped code returns "
                           + code('{reason: "unknown", dataVersion}') + ". Invalid input returns "
                           + code('{error: "invalid_input", issue}') + ", where " + code("issue")
                           + " identifies the problem with the field request. "
                           "An unsupported rule returns "
                           + unavailable + ".</p>"),
        "primary-decision": ("Decision for the primary field", decision_fields
                             + "<p>An unresolved primary gives <code>null</code>. An unsupported rule returns "
                             + unavailable + ".</p>" + missing_decision_field),
        "optional-inspection": ("Inspection report or null",
                                "<p>The example sets this variable to <code>null</code> when "
                                "it skips inspection.</p>" + inspection + inspection_errors + signal_fields),
        "primary": ("Primary result", "<p>A matched entry, or <code>null</code> when no primary "
                    "result was resolved.</p>" + undefined + matched),
        "signals": ("Inspection signals", "<p>An array with one item for each reported field "
                    "occurrence. The array can be empty.</p>" + undefined
                    + signal_fields),
        "lookup": ("Lookup result", alternatives + matched),
        "optional-provider": ("Failure lookup or None", "<p>The example keeps <code>None</code> "
                              "until it retrieves a failure resource.</p>" + alternatives + matched),
        "merchant-advice": ("Observed merchant advice", "<p>The result for the transaction’s "
                            "<code>merchantAdviceCode</code>, or <code>null</code> when the "
                            "inspection has no advice signal.</p>" + alternatives + matched),
        "advice-target": ("Scope of the advice", "<p>A payment or recurring agreement identified by "
                         "this example, or <code>null</code> when no target was established.</p>"
                         + definitions([(code("transactionId"), "ID of the declined Braintree sale for advice 03."),
                                        (code("agreementId"), "App-owned agreement ID for advice 21.")])),
        "hold-payment": ("Matched payment", "<p>The lookup returns these fields for this hold.</p>"
                         + fixture_fields(example_entry)),
        "hold": ("Merchant test vector", "<p>These are the values in the pinned hold fixture. "
                 "If the ID is absent, <code>find()</code> returns <code>undefined</code>.</p>"
                 + fixture_fields(hold_case)),
    }
    return "".join(f'<template id="fields-{kind}"><h3>{title}</h3>{body}</template>'
                   for kind, (title, body) in previews.items())
