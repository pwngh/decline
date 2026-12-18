"""Responses with made-up personal details, the details themselves, `leaks(text)`, which finds them in what a page
shows, copies, keeps or sends, and `unfold(scope)`, which shows all the output holds before it is read. Every privacy
check reads them from here.

The responses are privacy.py's, home.py's PERSONAL, and the three values of the strict rule (9.2 of the homepage
spec) that sit where a code belongs: a name, a card number and a token."""

import re

# Made-up personal details. Every id carries "zq7v", so one marker finds them all. None of the card digits
# is also a code the catalog lists, so finding them in a result can only mean they leaked.
NAME, EMAIL, PHONE = "Ada Quillfeather", "ada.quillfeather@example.com", "+1 312 555 0187"
LAST4, BIN, POSTAL, STREET, ADDRESS = "4829", "431940", "60614", "1 Wharf Lane", "203.0.113.77"
CARD, TOKEN = "4111111111111111", "tok_private_test"
SECRETS = ("Quillfeather", "ada.quillfeather", "555 0187", LAST4, BIN, POSTAL, "Wharf", ADDRESS, "zq7v",
           # home.py's
           "4242", "411111", "60601", "kx7d2m9q",
           NAME, CARD, TOKEN)

STRIPE_INTENT = {"id": "pi_zq7v1", "object": "payment_intent", "amount": 2000, "currency": "usd", "customer": "cus_zq7v",
                 "receipt_email": EMAIL, "metadata": {"order": "zq7v-order"}, "status": "requires_payment_method"}
STRIPE_ERROR = {"charge": "ch_zq7v", "code": "card_declined", "decline_code": "insufficient_funds",
                "advice_code": "do_not_try_again", "message": "Your card has insufficient funds.", "type": "card_error",
                "request_log_url": "https://dashboard.stripe.com/test/logs/req_zq7v",
                "payment_method": {"id": "pm_zq7v", "billing_details": {
                    "email": EMAIL, "name": NAME, "phone": PHONE,
                    "address": {"line1": STREET, "postal_code": POSTAL, "country": "US"}},
                    "card": {"brand": "visa", "last4": LAST4, "iin": BIN}}}
BRAINTREE = {"id": "zq7vtxn", "status": "processor_declined", "type": "sale", "amount": "10.00",
             "customer": {"id": "zq7vcus", "firstName": "Ada", "lastName": "Quillfeather", "email": EMAIL, "phone": PHONE},
             "billing": {"streetAddress": STREET, "postalCode": POSTAL},
             "creditCard": {"bin": BIN, "last4": LAST4, "cardholderName": NAME},
             "customerDetails": {"deviceData": ADDRESS},
             "processorResponseCode": "2001", "processorResponseText": "Insufficient Funds",
             "merchantAdviceCode": "21", "merchantAdviceCodeText": "Stop recurring payment", "cvvResponseCode": "M"}
RESPONSES = {
    "Stripe error body": {"error": {**STRIPE_ERROR, "payment_intent": {**STRIPE_INTENT, "last_payment_error": STRIPE_ERROR}}},
    "Stripe webhook event": {"id": "evt_zq7v", "object": "event", "type": "payment_intent.payment_failed",
                             "data": {"object": {**STRIPE_INTENT, "last_payment_error": STRIPE_ERROR}}},
    "Stripe Charge": {"id": "ch_zq7v", "object": "charge", "status": "failed", "failure_code": "card_declined",
                      "billing_details": {"email": EMAIL, "name": NAME, "phone": PHONE},
                      "outcome": {"network_status": "declined_by_network", "reason": "insufficient_funds",
                                  "type": "issuer_declined"},
                      "payment_method_details": {"card": {"last4": LAST4, "iin": BIN}}},
    "Braintree sale result": {"success": False, "message": "Insufficient Funds", "transaction": BRAINTREE},
    "Authorize.net held transaction": {
        "transactionResponse": {"responseCode": "4", "authCode": "ZQ7V01", "avsResultCode": "Y", "cvvResultCode": "M",
                                "transId": "zq7v0001", "accountNumber": "XXXX" + LAST4, "accountType": "Visa",
                                "messages": [{"code": "252", "description": "Your order has been received."}]},
        "refId": "zq7v-ref", "messages": {"resultCode": "Ok", "message": [{"code": "I00001", "text": "Successful."}]},
        "billTo": {"firstName": "Ada", "lastName": "Quillfeather", "address": STREET, "zip": POSTAL}},
    "PayPal declined capture": {
        "id": "zq7vorder", "status": "COMPLETED", "payer": {"email_address": EMAIL, "name": {"surname": "Quillfeather"}},
        "payment_source": {"card": {"name": NAME, "last_digits": LAST4, "brand": "VISA"}},
        "purchase_units": [{"payments": {"captures": [{
            "id": "zq7vcap", "status": "DECLINED",
            "processor_response": {"avs_code": "Y", "cvv_code": "M", "response_code": "5120", "payment_advice_code": "21"}}]}}]},
    "Adyen refusal": {"pspReference": "zq7vpsp", "resultCode": "Refused", "refusalReason": "Not enough balance",
                      "refusalReasonCode": "12", "merchantReference": "zq7v-order",
                      "additionalData": {"cardHolderName": NAME, "cardSummary": LAST4, "cardBin": BIN,
                                         "shopperEmail": EMAIL, "shopperIP": ADDRESS}},
    "Checkout.com decline": {"id": "pay_zq7v", "approved": False, "status": "Declined", "response_code": "20051",
                             "response_summary": "Insufficient funds", "reference": "zq7v-order",
                             "customer": {"id": "cus_zq7v", "email": EMAIL, "name": NAME},
                             "source": {"type": "card", "last4": LAST4, "bin": BIN, "name": NAME,
                                        "billing_address": {"address_line1": STREET, "zip": POSTAL}}},
    "Square payment error": {"errors": [{"category": "PAYMENT_METHOD_ERROR", "code": "INSUFFICIENT_FUNDS"}],
                             "payment": {"id": "zq7vpay", "status": "FAILED", "buyer_email_address": EMAIL,
                                         "card_details": {"card": {"last_4": LAST4, "bin": BIN, "cardholder_name": NAME}}}},
    "Dwolla transfer failure": {"_links": {"self": {"href": "https://api.dwolla.com/transfers/zq7v/failure"}},
                                "code": "R01", "description": "Insufficient Funds"},
    "Nacha return as JSON": {"returnCode": "R10", "traceNumber": "zq7v0001", "individualName": NAME},
    # home.py's PERSONAL.
    "Braintree with a customer": {"transaction": {
        "id": "kx7d2m9q", "status": "processor_declined", "processorResponseCode": "2001",
        "processorResponseText": "Insufficient Funds", "merchantAdviceCode": "21",
        "customer": {"firstName": "Ada", "lastName": "Quillfeather", "email": EMAIL},
        "creditCard": {"bin": "411111", "last4": "4242", "cardholderName": NAME},
        "billing": {"streetAddress": "1 Wharf Lane", "postalCode": "60601"}}},
    # Where a code belongs: a name, a card number and a token.
    "Checkout.com status holding a name": {"approved": False, "status": NAME, "response_code": "20051"},
    "Braintree code holding a card number": {"status": "processor_declined", "processorResponseCode": CARD},
    "Stripe code holding a token": {"error": {"type": "card_error", "code": TOKEN, "decline_code": "lost_card"}},
}


def leaks(text):
    """The personal details a text holds, whatever their case."""
    return [secret for secret in SECRETS if secret.lower() in text.lower()]


def unfold(scope):
    """Open every <details> and press every "more" and "+n more", so the output shows all it holds."""
    for _ in range(4):
        buttons = [button for button in scope.get_by_role("button", name=re.compile(r"^(\+\d+ )?more$")).all() if button.is_visible()]
        for button in buttons:
            button.click()
        if not buttons:
            break
    scope.locator("details").evaluate_all("all => all.forEach((details) => { details.open = true; })")
