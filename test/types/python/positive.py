from typing import Literal, Optional, TypedDict

from decline import customer_text, decide, decline, inspect, lookup, processors
from decline._types import BaseAction, InspectionResult, ProcessorName

payment = decline.authorize_net.status({"code": "4"})
if "sources" in payment:
    action: BaseAction = payment["baseAction"]
    checked: str = payment["sources"][0]["checkedAt"]
    if "tested" in payment:
        endpoint: str = payment["tested"]["endpoint"]

matched = lookup({"processor": "iso8583", "field": "39", "code": "05"})
if "error" not in matched and "sources" not in matched:
    original: str = matched["code"]

response = {"transaction": {"responseReasonCode": 8}}
report = inspect({"processor": "authorize.net", "operation": "getTransactionDetails", "response": response})
if "signals" in report:
    if report["primary"] is not None:
        status: str = report["primary"]["cardStatus"]
    for signal in report["signals"]:
        if "index" in signal:
            position: int = signal["index"]
else:
    if report["error"] == "operation_required":
        available: str = report["operations"][0]

result = decline.paypal.order({}, field="processor_response.response_code", index=1)
if "error" in result and result["error"] == "multiple_matches":
    count: int = result["count"]

decline.heartland.gateway({"Header": {"GatewayRspCode": 0}})
decline.nacha.return_entry({"returnCode": "R01"})
decline.iso8583.response1987({"fields": {"39": "05"}})
decline.elavon.sale("<txn><ssl_result>0</ssl_result></txn>")
inspect({"processor": "authorize.net", "response": response})
assert processors()[0]["fields"]
copy: Optional[str] = customer_text({"processor": "stripe", "response": {}})

class StripeError(TypedDict):
    code: str


class StripeResponse(TypedDict):
    error: StripeError


stripe_error: StripeResponse = {"error": {"code": "card_declined"}}
mapped = decline.stripe.error(stripe_error)
assert "sources" in mapped and mapped["reason"] == "card_declined"

xml = "<txn><ssl_result>0</ssl_result></txn>"
inspect({"processor": "elavon", "response": xml})
customer_text({"processor": "elavon", "operation": "sale", "response": xml})


def inspect_text(processor: ProcessorName, text: str) -> InspectionResult:
    return inspect({"processor": processor, "response": text})


assert "signals" in inspect_text("elavon", xml)

decision = decide({"processor": "nacha", "code": "R24"})
decline.decide({"processor": "authorize.net", "api": "json", "field": "transactionResponse.responseCode", "code": "4", "avs": "A"})
if "action" in decision:
    next_step: BaseAction = decision["action"]
    payer_text: None = decision["customerText"]
    decision_checked: str = decision["sources"][0]["checkedAt"]
    for hint in decision["wouldChangeWith"]:
        avs: Literal["avs"] = hint["field"]
elif "error" in decision:
    if decision["error"] == "invalid_input":
        issue: str = decision["issue"]
else:
    unknown: Literal["unknown"] = decision["reason"]
    snapshot: str = decision["dataVersion"]
