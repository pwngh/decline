"""Monitor Adyen's v72 field binding and Mastercard guidance. Labels are not wire examples."""
import json
import re
from xml.etree import ElementTree

from advice_sources import properties, response_schema, run, verify
from build_adyen import REPO, RESPONSES, SPEC_PATH, payment_response

FIELD = "fc413b6f71d0a4a1691adac1b432439505085bd2e3c9a3164da0da3a65e2e9c9"
BINDING = "d40eadac822c7671cf77ca13fd9c2fcc27d9299897bc3dfc9408b112053ccf14"
ADVICE = "30598c057d23a7b02f0119b0b89562a1585e8e4eb971d1b3ef51fedb821d217f"
COMMON = "ResponseAdditionalDataCommon"


def check_fields(text):
    spec = json.loads(text)
    if spec["info"]["version"] != "72":
        raise ValueError("Expected Adyen Checkout v72")
    common = properties(spec["components"]["schemas"][COMMON])
    verify("Adyen merchantAdviceCode field", [common["merchantAdviceCode"]], FIELD)
    for path, name in RESPONSES.items():
        check_payment(spec, path, name)
    return "Verified Checkout v72 payment and details additionalData.merchantAdviceCode string bindings."


def check_payment(spec, path, name):
    response_schema(spec, path, "200")
    payment = payment_response(spec, path, name)
    data = properties(payment)["additionalData"]
    reference = {"$ref": "#/components/schemas/" + COMMON}
    if (data.get("type") != "object"
            or set(data) != {"type", "description", "additionalProperties", "x-anyOf"}
            or data["additionalProperties"] != {"type": "string"}
            or not isinstance(data["x-anyOf"], list) or data["x-anyOf"].count(reference) != 1):
        raise ValueError("Adyen v72 additionalData binding changed")
    # The reference lists labels, not a JSON value. Review any newly published payment example.
    media = spec["paths"][path]["post"]["responses"]["200"]["content"]["application/json"]
    examples = [media.get("example")]
    for item in media.get("examples", {}).values():
        if "$ref" in item:
            prefix = "#/components/examples/"
            if not item["$ref"].startswith(prefix):
                raise ValueError("Unrecognized Adyen payment example reference")
            item = spec["components"]["examples"][item["$ref"].removeprefix(prefix)]
        examples.append(item["value"])
    for example in examples:
        if isinstance(example, dict) and "merchantAdviceCode" in (example.get("additionalData") or {}):
            raise ValueError("Review the new Adyen merchantAdviceCode wire example")


def check_advice(text):
    heading = "<h2>Mastercard Merchant Advice Codes</h2>"
    if text.count(heading) != 1:
        raise ValueError("Missing or duplicate Mastercard advice section")
    section = text.split(heading)[1].split("<h2", 1)[0]
    if section.count("<table>") != 1 or section.count("</table>") != 1:
        raise ValueError("Expected one Mastercard advice table")
    prose, body = section.split("<table>")
    body, suffix = body.split("</table>")
    if suffix.strip():
        raise ValueError("Review new guidance after the Mastercard advice table")
    verify("Adyen Mastercard advice binding", " ".join(re.sub(r"<[^>]+>", " ", prose).split()), BINDING)
    # This table is well-formed apart from HTML line breaks. Refuse partial or malformed rows.
    try:
        table = ElementTree.fromstring("<table>" + body.replace("<br>", "<br/>") + "</table>")
    except ElementTree.ParseError as error:
        raise ValueError("Malformed Mastercard advice table") from error
    headers = ["".join(cell.itertext()).strip() for cell in table.findall("thead/tr/th")]
    if headers != ["merchantAdviceCode", "Description", "Recommended action"]:
        raise ValueError("Adyen merchant advice columns changed")
    rows = [[" ".join(" ".join(cell.itertext()).split()) for cell in row] for row in table.findall("tbody/tr")]
    if any(len(row) != 3 for row in rows) or len(table.findall(".//tr")) != len(rows) + 1:
        raise ValueError("Unexpected Mastercard advice row")
    verify("Adyen Mastercard advice rows", rows, ADVICE)
    return f"Verified {len(rows)} Mastercard advice rows including 03 and 21. Wire examples remain unconfirmed."


if __name__ == "__main__":
    run({
        "fields": (f"https://raw.githubusercontent.com/{REPO}/main/{SPEC_PATH}", check_fields),
        "advice": ("https://docs.adyen.com/development-resources/raw-acquirer-responses/", check_advice),
    })
