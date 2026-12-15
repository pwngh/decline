"""Offline callers for the SDK fragments in usage.html. Only Decline is installed."""

from pathlib import Path
from shutil import copyfile
from textwrap import indent


def write_fixtures():
    """Prepare the temporary consumer. The Plaid adapter checks both classes by identity."""
    vectors = Path(__file__).resolve().parents[1] / "docs/merchant-test-vectors.json"
    copyfile(vectors, vectors.name)
    for directory in ("plaid", "plaid/types", "plaid/core"):
        path = Path(directory)
        path.mkdir(exist_ok=True)
        (path / "__init__.py").touch()
    Path("plaid/types/plaid_error.py").write_text("""class PlaidError:
    error_type = "ITEM_ERROR"
    error_code = "ITEM_LOGIN_REQUIRED"

    @classmethod
    def model_construct(cls) -> "PlaidError":
        return cls()
""")
    Path("plaid/core/api_error.py").write_text("""from plaid.types.plaid_error import PlaidError

class ApiError(Exception):
    status_code = 400
    body = PlaidError()
""")


SALE = """const result = {
  success: false,
  transaction: {
    type: "sale",
    id: "sale-1",
    merchantAccountId: "shop",
    status: "processor_declined",
    processorResponseCode: "2001",
    merchantAdviceCode: "21",
  },
};"""

# Pair a caller with a result check independent of the snippet's own output.
JS = {
    "stripe-error": (
        """class StripeError extends Error {
  raw = { type: "card_error", code: "card_declined", decline_code: "insufficient_funds" };
}
class StripeConnectionError extends StripeError {}
const Stripe = { errors: { StripeError, StripeConnectionError } };
const err = new StripeError();""",
        '"reason" in payment && payment.reason === "insufficient_funds"',
    ),
    "braintree-sale": (
        SALE,
        """report && !("error" in report) &&
  report.primary?.reason === "insufficient_funds" &&
  report.signals.some(({ result }) => "baseAction" in result && result.baseAction === "stop_recurring")""",
    ),
    "braintree-advice": (
        SALE
        + """
const recurringDebit = { transactionId: "sale-1", merchantAccountId: "shop", agreementId: "plan" };""",
        '''advice && "baseAction" in advice && advice.baseAction === "stop_recurring" &&
  appliesTo && "agreementId" in appliesTo && appliesTo.agreementId === "plan"''',
    ),
    "square-payment": (
        """const paymentId = "sale-1";
const client = { payments: { get } };
async function get({ paymentId = "" }) {
  if (paymentId !== "sale-1") {
    throw new Error("Wrong payment");
  }
  const cardDetails = { errors: [{ code: "CARD_EXPIRED" }] };
  return { payment: { sourceType: "CARD", status: "FAILED", cardDetails } };
}""",
        '''!("error" in requestReport) && requestReport.signals.length === 0 &&
  cardReport && !("error" in cardReport) && cardReport.primary?.reason === "expired_card"''',
    ),
    "square-error": (
        """class SquareError extends Error {
  body = { errors: [{ code: "CARD_EXPIRED" }, { code: "UNMAPPED_TEST_CODE" }] };
}
const err = new SquareError();""",
        """requestReport.signals.length === 2 &&
  requestReport.signals.some(({ result }) => "reason" in result && result.reason === "expired_card")""",
    ),
    "affinipay-event": (
        """const event = {
  type: "transaction.failed",
  data: { type: "CHARGE", status: "FAILED", failure_code: "settlement_failed" },
};""",
        '!("error" in report) && report.primary?.reason === "settlement_failure"',
    ),
    "plaid-error": (
        """class PlaidError extends Error {
  body = { error_type: "ITEM_ERROR", error_code: "ITEM_LOGIN_REQUIRED" };
}
const err = new PlaidError();""",
        '"baseAction" in failure && failure.baseAction === "reconnect_bank"',
    ),
    "adyen-payment": (
        'const paymentResponse = { resultCode: "Refused", refusalReasonCode: "12" };',
        """!("error" in report) && report.primary?.reason === "payment_declined" &&
  report.signals.some(({ result }) => "reason" in result && result.reason === "insufficient_funds")""",
    ),
}


PYTHON = {
    "stripe-error": (
        """from decline import decline

class stripe:
    class StripeError(Exception):
        error: dict[str, str] | None = {
            "type": "card_error",
            "code": "card_declined",
            "decline_code": "insufficient_funds",
        }
        json_body = {"error": error}

    class APIConnectionError(StripeError):
        pass

try:
    raise stripe.StripeError()
except stripe.StripeError as err:""",
        'assert payment.get("reason") == "insufficient_funds"',
    ),
    "plaid-error": (
        """from plaid.core.api_error import ApiError as FixtureError

class Auth:
    def get(self, *, access_token: str) -> object:
        assert access_token == "fixture"
        raise FixtureError()

class Client:
    auth = Auth()

client = Client()
access_token = "fixture"
failure = None""",
        '''assert failure and failure.get("baseAction") == "reconnect_bank"''',
    ),
    "dwolla-failure": (
        '''from typing import Any, NamedTuple

class Reply(NamedTuple):
    body: dict[str, Any]

class Token:
    def get(self, url: str) -> Reply:
        if url == "/transfers/1":
            return Reply({"status": "failed", "_links": {"failure": {"href": "/failures/1"}}})
        assert url == "/failures/1"
        return Reply({"code": "R01"})

app_token = Token()
transfer_url = "/transfers/1"''',
        '''assert state.get("reason") == "transaction_unsuccessful"
assert failure and failure.get("reason") == "insufficient_funds"''',
    ),
}


PHP = {
    "stripe-error": (
        r"""namespace Stripe\Exception;
class ApiErrorException extends \Exception {
    public function getError(): ?\stdClass { return new \stdClass(); }

    /** @return array<string, array<string, string>> */
    public function getJsonBody(): array {
        return ['error' => [
            'type' => 'card_error',
            'code' => 'card_declined',
            'decline_code' => 'insufficient_funds',
        ]];
    }
}
class ApiConnectionException extends ApiErrorException {}
function failure(): ApiErrorException { return new ApiErrorException(); }
$err = failure();""",
        "$payment['reason'] ?? null",
    ),
    "braintree-sale": (
        r"""class Sale extends \stdClass {
    public function __construct(public bool $success, public ?\stdClass $transaction) {}
}
$result = new Sale(false, (object) [
    'status' => 'processor_declined',
    'processorResponseCode' => '2001',
    'merchantAdviceCode' => '21',
]);""",
        "$report['primary']['reason'] ?? null",
    ),
}


def wrap(example):
    """Keep the published source intact, indenting only the Python except body."""
    key, source = example.key, example.source
    if key == "merchant-vector":
        return source
    if example.language == "js":
        setup, condition = JS[key]
        if key not in {"braintree-advice", "braintree-sale", "square-payment"}:
            setup = 'import { decline } from "@pwngh/decline";\n' + setup
        return f'{setup}\n{source}\nif (!({condition})) {{ throw new Error("{key}"); }}\n'
    if example.language == "python":
        setup, check = PYTHON[key]
        body = f"{source}\n{check}\n"
        return setup + "\n" + (indent(body, "    ") if key == "stripe-error" else body)
    setup, reason = PHP[key]
    return f"""<?php
declare(strict_types=1);
{setup}
require __DIR__ . '/vendor/autoload.php';
{source}
if (({reason}) !== 'insufficient_funds') {{
    throw new \\RuntimeException('{key}');
}}
"""
