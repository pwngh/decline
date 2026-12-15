"""Monitor the Checkout.com POST /payments 201 advice fields and their distinct code tables."""
import json
import re

from advice_sources import properties, response_schema, run, table, verify
from build_checkout import RECOMMENDATION, SPEC, advice_entries

FIELDS = "36045e2fba4500d4d50d4e9964a0c71003364b35f63f491fb27e2cededf4e65f"
SCOPE = "64ba0ce884d2ae912b0b8de64477113b2fc63b3fe6a7d1a75d8d1d43948228f4"
RECOMMENDATIONS = "8b4d2e0791cff52742616ade866caaab8db83b1ef538ba53fddcbf5f41cc034e"
MASTERCARD = "ff2789cb850ba86897a68f6fe3f49d353068b1b8bff2963f25c2907a7123a234"
DOCS = "https://www.checkout.com/docs/developer-resources/codes/recommendation-codes.md"


def check_fields(text):
    spec = json.loads(text)
    if response_schema(spec, "/payments", "201") != {"$ref": "#/components/schemas/PaymentResponse"}:
        raise ValueError("Checkout.com POST /payments 201 binding changed")
    response = properties(spec["components"]["schemas"]["PaymentResponse"])
    processing = properties(response["processing"])
    fields = [processing[key] for key in ("recommendation_code", "partner_merchant_advice_code")]
    verify("Checkout.com processing advice fields", fields, FIELDS)
    # The authorized example uses number 2. The field schema and merchant guide use string "02".
    media = spec["paths"]["/payments"]["post"]["responses"]["201"]["content"]["application/json"]
    sample = media["examples"]["PaymentResponse"]["value"]
    code = sample["processing"]["recommendation_code"]
    if (set(media["examples"]) != {"PaymentResponse"} or "example" in media
            or sample.get("approved") is not True or sample.get("status") != "Authorized"
            or type(code) is not int or code != 2 or "partner_merchant_advice_code" in sample["processing"]):
        raise ValueError("Review Checkout.com POST /payments 201 processing advice examples")
    return 'Verified both 201 advice fields. Authorized example uses number 2, field example uses string "02".'


def check_advice(text):
    labels = ["Recommendation summary", "Possible decline reasons"]
    recommendations = table(text, "# Recommendation codes", ["Recommendation code", *labels])
    mastercard = table(text, "### Mastercard merchant advice codes", ["Merchant advice code", *labels])
    # Check the publisher's wire example too. Identically numbered codes belong to different fields.
    heading = "## Partner merchant advice codes"
    parts = text.split("\n" + heading + "\n")
    if len(parts) != 2:
        raise ValueError("Missing or duplicate Checkout.com merchant advice section")
    section = parts[1].split("\n#", 1)[0]
    intro = parts[0].split("# Recommendation codes\n", 1)[1].split("|", 1)[0].split("> **Information**", 1)[0]
    binding = section.split("```json", 1)[0]
    verify("Checkout.com scope and advice binding", [" ".join(part.split()) for part in (intro, binding)], SCOPE)
    examples = re.findall(r"^```json\n(.*?)\n```$", section, flags=re.M | re.S)
    expected = {"recommendation_code": "02", "partner_merchant_advice_code": "24"}
    if ("`processing.partner_merchant_advice_code`" not in section or len(examples) != 1
            or json.loads(examples[0])["processing"] != expected):
        raise ValueError("Checkout.com processing advice example changed")
    verify("Checkout.com recommendation rows", recommendations, RECOMMENDATIONS)
    verify("Checkout.com Mastercard advice rows", mastercard, MASTERCARD)
    for row in advice_entries():
        table_rows = recommendations if row["field"] == RECOMMENDATION else mastercard
        key = "`" + row["code"] + "`"
        if not any(code == key and label == row["sources"][0]["quote"] for code, label, _ in table_rows):
            raise ValueError("Missing stop guidance for " + row["field"] + " " + row["code"])
    return f"Verified {len(recommendations)} recommendation and {len(mastercard)} Mastercard advice rows."


if __name__ == "__main__":
    run({"fields": (SPEC, check_fields), "advice": (DOCS, check_advice)})
