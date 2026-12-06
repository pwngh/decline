"""Use genuine plaid-python inputs through Decline's installed public API."""
from decline import decide, decline, inspect
from decline._types import LookupResult
from plaid.core.api_error import ApiError
from plaid.types.plaid_error import PlaidError


def check(model: PlaidError, error: ApiError) -> None:
    expected: LookupResult = decline.plaid.auth_error({"error_code": model.error_code})
    assert decline.plaid.auth_error(model) == expected
    assert decline.plaid.auth_error(error, field="error_code") == expected
    inspected = inspect({"processor": "plaid", "operation": "authError", "response": error})
    assert "error" not in inspected and inspected["primary"] == expected
    raw = decide({"processor": "plaid", "response": error})
    assert "error" not in raw and raw["report"] == inspected
    primary = raw["primaryDecision"]
    assert primary is not None and "action" in primary and primary["action"] == "reconnect_bank"


class OtherModel:
    error_type = "ITEM_ERROR"
    error_code = "ITEM_LOGIN_REQUIRED"

    @classmethod
    def model_construct(cls) -> "OtherModel":
        return cls()


class OtherException(Exception):
    body: PlaidError
    status_code = 400


def type_only(model: PlaidError) -> None:
    decline.plaid.auth_error(OtherModel())  # type: ignore[arg-type]
    decline.plaid.auth_error(OtherException())  # type: ignore[arg-type]
    decline.dwolla.failure(model)  # type: ignore[arg-type]
    decline.plaid.auth_error(model, field="code")  # type: ignore[arg-type]


if __name__ == "__main__":
    model = PlaidError(error_type="ITEM_ERROR", error_code="ITEM_LOGIN_REQUIRED", error_message="fixture")
    check(model, ApiError(body=model, status_code=400))
