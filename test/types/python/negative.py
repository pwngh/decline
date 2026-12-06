from typing import TypedDict

from decline import decide, decline, inspect
from decline._types import DecisionInput

decline.authorize_net.status({"code": 4})  # type: ignore[typeddict-item]
decline.authorize_net.transaction({}, field="transaction.status")  # type: ignore[arg-type]
decline.square.error({}, index="0")  # type: ignore[arg-type]
payment = decline.authorize_net.status({"code": "4"})
print(payment["baseAction"])  # type: ignore[typeddict-item]
inspect({"processor": "stripe", "operation": "getTransactionDetails", "response": {}})  # type: ignore[arg-type]
inspect({"processor": "authorize.net", "operation": "get_transaction_details", "response": {}})  # type: ignore[arg-type]

decoded = {"txn": {"ssl_result": "0"}}
decline.elavon.sale(decoded)  # type: ignore[arg-type]
inspect({"processor": "elavon", "response": decoded})  # type: ignore[arg-type]
decline.customer_text({"processor": "elavon", "operation": "sale", "response": decoded})  # type: ignore[arg-type]

decline.plaid.auth_error(4)  # type: ignore[arg-type]
decline.plaid.auth_error(ConnectionError("offline"))  # type: ignore[arg-type]
decline.plaid.auth_error(object())  # type: ignore[arg-type]


class CodeCarrier:
    error_code = "ITEM_LOGIN_REQUIRED"
    error_type = "ITEM_ERROR"


decline.plaid.auth_error(CodeCarrier())  # type: ignore[arg-type]

decline.decide({"processor": "nacha", "code": 4})  # type: ignore[call-overload]
decision = decline.decide({"processor": "nacha", "code": "R99"})
if "reason" in decision and "action" not in decision:
    print(decision["code"])  # type: ignore[typeddict-item]

raw = decide({"processor": "square", "response": {"errors": []}})
if "error" not in raw:
    print(raw["report"]["issue"])  # type: ignore[typeddict-item]
    primary = raw["primaryDecision"]
    if primary is not None and "error" not in primary:
        print(primary["baseAction"])  # type: ignore[typeddict-item]
else:
    print(raw["issue"])  # type: ignore[typeddict-item]

decide({"processor": "elavon", "response": decoded})  # type: ignore[call-overload]
decline.decide({"processor": "square", "operation": "getTransactionDetails", "response": {}})  # type: ignore[call-overload]
decide({"processor": "nacha", "code": "R01", "response": {}})  # type: ignore[call-overload]


class FieldOptions(TypedDict, total=False):
    api: str
    field: str
    avs: str


class MixedRequest(FieldOptions):
    processor: str
    code: str
    response: object


def field_only(request: MixedRequest) -> DecisionInput:
    return request  # type: ignore[return-value]
