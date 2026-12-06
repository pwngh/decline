import { decline } from "@pwngh/decline";

export function lookupStripeFailure(event) {
  if (event.type !== "payment_intent.payment_failed") return null;

  const intent = event.data?.object;
  if (intent?.object !== "payment_intent") return null;

  const error = intent.last_payment_error;
  return error ? decline.stripe.error({ error }) : null;
}
