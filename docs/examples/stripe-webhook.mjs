import { decline } from "@pwngh/decline";

/**
 * @param {object} event
 * @param {string} event.type
 * @param {object} [event.data]
 * @param {{ object: string, last_payment_error?: unknown } | null} [event.data.object]
 */
export function lookupStripeFailure(event) {
  if (event.type !== "payment_intent.payment_failed") {
    return null;
  }

  const intent = event.data?.object;
  if (intent?.object !== "payment_intent") {
    return null;
  }

  const error = intent.last_payment_error;
  return error ? decline.stripe.error({ error }) : null;
}
