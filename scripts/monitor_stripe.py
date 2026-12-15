"""Monitor Stripe's live decline tables and v1 response bindings alongside the pinned builders."""
import json

from advice_sources import properties, response_schema, run, table, verify
from build_stripe import FIELD, ROOT
from build_stripe_errors import advice_entries, error_properties

FIELDS = "e3ca314fb5dd660e0735031497a26bf3130a4090bde19b99cd525342e65109a8"
ADVICE = "8b9750ac2ee1be42a68ab262ac36ac9bf10750fbebded972f4e8c7f8c77fcca2"
CARD = "b145fb1eff48603274ffea2a353485c3a5ec332c02368dbf0474f24cfd002a8b"
LOCAL = "f9518b50489fbe774b1582fea03a4e2089350f375357f6623ca63936ff1bac1c"
CODES = {"confirm_card_data", "do_not_try_again", "try_again_later"}


def check_fields(text):
    spec = json.loads(text)
    fields = error_properties(spec)
    schemas = spec["components"]["schemas"]
    for method, path in (("post", "/v1/payment_intents"),
                         ("get", "/v1/payment_intents/{intent}"),
                         ("post", "/v1/payment_intents/{intent}/confirm")):
        for status, name in (("200", "payment_intent"), ("default", "error")):
            if response_schema(spec, path, status, method=method) != {"$ref": "#/components/schemas/" + name}:
                raise ValueError(f"Stripe {method.upper()} {path} {status} response changed")
    intent = schemas["payment_intent"]
    discriminator = properties(intent)["object"]
    if ("object" not in intent["required"] or discriminator.get("type") != "string"
            or discriminator.get("enum") != ["payment_intent"] or set(discriminator) - {"type", "enum", "description"}):
        raise ValueError("Stripe PaymentIntent discriminator changed")
    reference = schemas["error"]["properties"]["error"]
    last = properties(intent)["last_payment_error"]
    outcome = properties(schemas["charge"])["outcome"]
    advice = properties(schemas["charge_outcome"])["advice_code"]
    if (last["anyOf"] != [reference] or outcome["anyOf"] != [{"$ref": "#/components/schemas/charge_outcome"}]
            or any(item.get("nullable") is not True or set(item) - {"anyOf", "description", "nullable"}
                   for item in (last, outcome))
            or set(advice["enum"]) != CODES):
        raise ValueError("Stripe PaymentIntent or charge advice binding changed")
    verify("Stripe error fields", [reference, fields["advice_code"], advice, fields["decline_code"]], FIELDS)
    return "Verified error.decline_code, error.advice_code, PaymentIntent.last_payment_error and charge advice enum."


def validate_quotes(rows):
    by_code = {row[0].strip("`"): row[1:] for row in rows}
    for row in advice_entries():
        if not any(row["sources"][0]["quote"] in cell for cell in by_code[row["code"]]):
            raise ValueError("Stripe advice quote missing for " + row["code"])


def check_advice(text):
    # Stripe publishes two column labels but three body cells. Check both prose cells.
    rows = table(text, "## Declined card retries", ["Advice code", "Next steps"], width=3)
    if {row[0] for row in rows} != {f"`{code}`" for code in CODES}:
        raise ValueError("Stripe advice codes differ from the reviewed charge enum")
    verify("Stripe card advice", rows, ADVICE)
    validate_quotes(rows)
    return f"Verified {len(rows)} Stripe advice rows."


def check_declines(text):
    card = table(text, "## Card decline codes", ["Decline code", "Description", "Next steps"])
    local = table(text, "## Local payment method decline codes",
                  ["Decline code", "Charge outcome reason", "Seller message", "API error message"])
    verify("Stripe card decline rows", card, CARD)
    verify("Stripe local payment method decline rows", local, LOCAL)
    # The same code can appear with several outcome reasons or in both sections.
    codes = {row[0].removeprefix("(Deprecated)").strip("`") for row in card + local}
    catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
    if codes != set(catalog["entriesByScope"][f"stripe|v1|{FIELD}"]["exact"]):
        raise ValueError("Stripe decline_code inventory differs from the two live tables")
    return f"Verified {len(card)} card and {len(local)} local payment method rows covering {len(codes)} codes."


if __name__ == "__main__":
    run({
        "fields": ("https://raw.githubusercontent.com/stripe/openapi/master/openapi/spec3.json", check_fields),
        "advice": ("https://docs.stripe.com/declines/card.md", check_advice),
        "declines": ("https://docs.stripe.com/declines/codes.md", check_declines),
    })
