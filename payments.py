# Card payments with Stripe Checkout, in TEST MODE only.
#
# How it works:
#   1. We ask Stripe to create a "Checkout Session": a payment page on
#      Stripe's own website, for this order's books and prices.
#   2. The customer's browser goes to that page and pays there. Card
#      numbers are typed on Stripe's site; this app never sees them.
#   3. Stripe sends the browser back to us with the session's id. We then
#      ask Stripe ourselves whether it was paid (never trusting the browser).
#
# Setting (in .env and on Render):
#   STRIPE_SECRET_KEY   the TEST secret key, starting "sk_test_"
#                       (Stripe dashboard -> Developers -> API keys)
# Without it, checkout works as the no-payment demo.

import os

import stripe


def stripe_key():
    """The Stripe test key, or None if card payments are switched off.

    A LIVE key (sk_live_..., which takes real money) is refused: this is
    a demo shop.
    """
    key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if not key:
        return None
    if not key.startswith(("sk_test_", "rk_test_")):
        raise RuntimeError(
            "STRIPE_SECRET_KEY must be a TEST key (sk_test_...). "
            "This demo shop never takes real payments.")
    return key


def payments_enabled():
    return stripe_key() is not None


def pence(amount):
    """Stripe counts money in the smallest unit: £12.34 is 1234 pence."""
    return int(round(amount * 100))


def create_checkout_session(order, success_url, cancel_url):
    """Ask Stripe for a payment page for this order. Returns the session;
    session.url is the page to send the customer to."""
    return stripe.checkout.Session.create(
        api_key=stripe_key(),
        mode="payment",
        line_items=[{
            "price_data": {
                "currency": "gbp",
                "unit_amount": pence(item.unit_price),
                "product_data": {"name": item.title[:250]},
            },
            "quantity": item.quantity,
        } for item in order.items],
        customer_email=order.email,
        # Our order number, so we can check the payment is for THIS order.
        client_reference_id=str(order.id),
        metadata={"order_id": str(order.id)},
        success_url=success_url,
        cancel_url=cancel_url,
    )


def fetch_checkout_session(session_id):
    """Ask Stripe for a session's details (for example, was it paid?)."""
    return stripe.checkout.Session.retrieve(session_id, api_key=stripe_key())


def session_paid_for(session, order):
    """True only if Stripe says this session paid the FULL amount of THIS
    order, in pounds."""
    return (session.payment_status == "paid"
            and session.client_reference_id == str(order.id)
            and session.currency == "gbp"
            and session.amount_total == pence(order.total))
