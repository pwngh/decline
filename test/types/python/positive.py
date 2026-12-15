from typing import List, Literal, Optional, TypedDict, Union

from decline import customer_text, decide, decline, inspect, lookup, processors
from decline._types import (
    BaseAction, DecisionInput, InspectionResult, InspectInput, LookupResult,
    ProcessorName, ResponseDecisionResult, Signal,
)

payment = decline.authorize_net.status({"code": "4"})
if "error" not in payment and "sources" in payment:
    action: BaseAction = payment["baseAction"]
    checked: str = payment["sources"][0]["checkedAt"]
    if "tested" in payment:
        endpoint: str = payment["tested"]["endpoint"]

matched = lookup({"processor": "iso8583", "field": "39", "code": "05"})
if "error" not in matched and "sources" not in matched:
    original: str = matched["code"]

response = {"transaction": {"responseReasonCode": 8}}
report = inspect({"processor": "authorize.net", "operation": "getTransactionDetails", "response": response})
if "error" not in report:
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
profiles = processors()
assert isinstance(profiles, list) and profiles[0]["fields"]
copy: Optional[str] = customer_text({"processor": "stripe", "response": {}})

class StripeError(TypedDict):
    code: str


class StripeResponse(TypedDict):
    error: StripeError


stripe_error: StripeResponse = {"error": {"code": "card_declined"}}
mapped = decline.stripe.error(stripe_error)
assert "error" not in mapped and "sources" in mapped and mapped["reason"] == "card_declined"

xml = "<txn><ssl_result>0</ssl_result></txn>"
inspect({"processor": "elavon", "response": xml})
customer_text({"processor": "elavon", "operation": "sale", "response": xml})


def inspect_text(processor: ProcessorName, text: str) -> InspectionResult:
    return inspect({"processor": processor, "response": text})


assert "signals" in inspect_text("elavon", xml)

decision = decide({"processor": "nacha", "code": "R24"})
decline.decide({"processor": "authorize.net", "api": "json", "field": "transactionResponse.responseCode", "code": "4", "avs": "A"})
if "error" not in decision and "action" in decision:
    next_step: BaseAction = decision["action"]
    if "processorDeclineType" in decision:
        classification: Literal["hard", "soft"] = decision["processorDeclineType"]
    if "networkDeclineCategory" in decision:
        category: Literal[1, 2, 3] = decision["networkDeclineCategory"]
    decision_checked: str = decision["sources"][0]["checkedAt"]
    for hint in decision["wouldChangeWith"]:
        avs: Literal["avs"] = hint["field"]
elif "error" in decision:
    if decision["error"] == "invalid_input":
        issue: str = decision["issue"]
else:
    unknown: Literal["unknown"] = decision["reason"]
    snapshot: str = decision["dataVersion"]


# Response decisions keep the full report, including signals when no primary is selected.
raw = decide({"processor": "square", "operation": "error", "response": {"errors": []}})
if "error" not in raw:
    signals: List[Signal] = raw["report"]["signals"]
    for stop in raw["stops"]:
        stop_action: Literal["stop", "stop_recurring"] = stop["action"]
        stop_field: str = signals[stop["signalIndex"]]["field"]
    primary = raw["primaryDecision"]
    if primary is not None:
        if "error" in primary:
            unavailable: Literal["decision_unavailable"] = primary["error"]
        else:
            primary_action: BaseAction = primary["action"]
            primary_source: str = primary["sources"][0]["url"]
elif raw["error"] == "operation_required":
    operation: str = raw["operations"][0]

assert "report" in decline.decide({"processor": "elavon", "operation": "sale", "response": xml})
missing = decline.decide()
if missing["error"] == "invalid_input":
    missing_issue: str = missing["issue"]


def decide_text(processor: ProcessorName, text: str) -> ResponseDecisionResult:
    return decline.decide({"processor": processor, "response": text})


def action_for(args: Union[DecisionInput, InspectInput]) -> Optional[BaseAction]:
    result = decide(args)
    if "error" not in result and "action" in result:
        return result["action"]
    if "error" not in result and "report" in result:
        decision_for_field = result["primaryDecision"]
        if decision_for_field is not None and "action" in decision_for_field:
            return decision_for_field["action"]
    return None


state: LookupResult = decline.dwolla.transfer({"status": "failed"})
failure: Optional[LookupResult] = None
if "reason" in state:
    failure = decline.dwolla.failure({"code": "R01"})
if failure is not None and "error" not in failure and "sources" in failure:
    failure_action: BaseAction = failure["baseAction"]
