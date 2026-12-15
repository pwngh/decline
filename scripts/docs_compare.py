"""Small, fully cited comparisons for the landing page, rendered from the shipped catalog."""

from html import escape
from urllib.parse import quote, urlencode, urlsplit

from catalog_format import exact_catalog_entry

PAIRS = (
    ("Held for review", ("authorize.net", "json", "transactionResponse.responseCode", "4"),
     ("paypal", "payflow-gateway", "RESULT", "126")),
    ("Recurring stop", ("braintree", "node", "merchantAdviceCode", "21"),
     ("worldpay", "access-card-payments-v7", "advice.code", "21")),
    ("Lost or stolen", ("braintree", "node", "processorResponseCode", "2012"),
     ("checkout.com", "payments-201", "response_code", "30041")),
    ("Unauthorized ACH", ("nacha", "ach", "returnCode", "R10"),
     ("dwolla", "ach-transfers", "code", "R10")),
)


def row_anchor(scope, code):
    """Use a colon-delimited tuple, escaping component bytes with ~HH instead of URL percent escapes."""
    parts = [quote(value, safe="").replace("~", "%7E").replace("%", "~") for value in (*scope, code)]
    return "code:" + ":".join(parts)


def comparison_entry(catalog, paths, key, anchor):
    processor, api, field, code = key
    row = exact_catalog_entry(catalog, key[:3], code)
    if not row:
        raise ValueError(f"Missing comparison entry: {key}")
    source = row["sources"][0]
    host = urlsplit(source["url"]).hostname
    details = " · ".join(f"{name} {row[name]}" for name in (
        "cardStatus", "processorDeclineType", "networkDeclineCategory"
    ) if name in row)
    return (
        f'<article><h3>{escape(processor)} / {escape(api)}</h3>'
        f'<a href="{escape(paths[processor])}#{anchor}">'
        f'<code>{escape(field)} = {escape(code)}</code></a>'
        f'<p>{escape(row["processorText"])}</p>'
        f'<code><strong>{escape(row["reason"])} → {escape(row["baseAction"])}</strong></code>'
        f'<code>{escape(details)}</code>'
        f'<div class="pair-source">“{escape(source["quote"])}” · '
        f'<a href="{escape(source["url"])}" target="_blank" rel="noopener noreferrer" '
        f'aria-describedby="external">{escape(host)}</a></div></article>'
    )


def comparison_examples(catalog, paths):
    """Use native radio buttons so selecting a pair needs neither scripts nor a catalog fetch."""
    parts = [
        '<section id="compare" aria-labelledby="compare-heading"><div class="pair-heading">'
        '<h2 id="compare-heading">One outcome, different fields.</h2>'
        '<button type="button" id="more" aria-haspopup="dialog" hidden>Compare any codes ↗</button></div>'
        '<div class="pair-options" role="group" aria-label="Compare by outcome">'
    ]
    for index, (label, *keys) in enumerate(PAIRS):
        anchors = [row_anchor(key[:3], key[3]) for key in keys]
        query = urlencode({"compare": anchors}, doseq=True)
        selected = " checked" if not index else ""
        parts.append(
            f'<input type="radio" id="outcome-{index}" name="outcome" aria-controls="pair-{index}"{selected}>'
            f'<label for="outcome-{index}">{escape(label)}</label>'
            f'<div class="compare-pair" id="pair-{index}">'
        )
        parts.extend(comparison_entry(catalog, paths, key, anchor) for key, anchor in zip(keys, anchors))
        parts.append(f'<a href="index.html?{escape(query)}">Compare full entries →</a></div>')
    parts.append('</div></section>')
    return "\n".join(parts)
