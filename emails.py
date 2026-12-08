# The shop's emails: what they say, and how they're sent.
#
# Emails are sent through Brevo's API (a web address the app sends the
# email to, as JSON). It needs two settings, in .env and on Render:
#   BREVO_API_KEY  the secret key from Brevo (Settings -> SMTP & API)
#   MAIL_SENDER    the "from" address, verified in Brevo (Senders)
# If either is missing, the email is printed in the log instead, so the
# shop still works while you set things up.

import json
import os

import urllib3
from flask import current_app, url_for

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
http = urllib3.PoolManager()


def send_email(to, subject, text):
    """Send one email. Returns True if Brevo accepted it.

    It never raises an error: a failed email must not undo an order that
    has already been placed. Problems are written to the log instead.
    """
    log = current_app.logger
    api_key = os.environ.get("BREVO_API_KEY")
    sender = os.environ.get("MAIL_SENDER")

    if not api_key or not sender:
        log.info("\n--- EMAIL (not sent: BREVO_API_KEY or MAIL_SENDER "
                 "is not set, so it's printed instead) ---\n"
                 "To: %s\nSubject: %s\n\n%s\n--- END OF EMAIL ---",
                 to, subject, text)
        return False

    # What Brevo expects: who it's from, who it's to, subject and text.
    message = {
        "sender": {"name": os.environ.get("MAIL_SENDER_NAME", "Flask Hello Shop"),
                   "email": sender},
        "to": [{"email": to}],
        # Brevo may send from its own address (e.g. ...@brevosend.com) when
        # MAIL_SENDER is a Gmail address; replyTo makes "Reply" still come
        # back to MAIL_SENDER.
        "replyTo": {"email": sender},
        "subject": subject,
        "textContent": text,
    }
    try:
        response = http.request(
            "POST", BREVO_URL,
            body=json.dumps(message).encode("utf-8"),
            headers={"api-key": api_key,
                     "Content-Type": "application/json",
                     "Accept": "application/json"},
            timeout=10.0, retries=False)
    except urllib3.exceptions.HTTPError as error:
        log.error("Email to %s not sent: couldn't reach Brevo (%s)", to, error)
        return False

    # 201 means "created": Brevo accepted the email and will deliver it.
    if response.status == 201:
        log.info("Email sent to %s: %s", to, subject)
        return True

    reply = response.data.decode("utf-8", "replace")[:300]
    hint = ""
    if response.status == 401:
        hint = (" (Is BREVO_API_KEY right? Keys expire after 90 days unused,"
                " and Brevo's IP blocking for API keys must be off.)")
    elif response.status == 400 and "sender" in reply.lower():
        hint = " (Is MAIL_SENDER verified in Brevo -> Senders?)"
    log.error("Brevo refused the email to %s: %s %s%s",
              to, response.status, reply, hint)
    return False


def order_lines(order):
    """The order's books as text lines, e.g. "2 x Some Book  £20.00"."""
    lines = [f"  {item.quantity} x {item.title}  £{item.line_total}"
             for item in order.items]
    lines.append(f"  Total: £{order.total}")
    return "\n".join(lines)


def send_order_placed(order):
    # _external=True gives the full address, https://..., for use in emails.
    link = url_for("order_detail", order_id=order.id, _external=True)
    if order.paid_at:
        payment = ("It was paid by card in Stripe TEST mode, so no real "
                   "money was taken.")
    else:
        payment = "No payment was taken."
    send_email(
        order.email,
        f"Order #{order.id} placed",
        f"Hello {order.ship_name},\n\n"
        f"Thank you for your order #{order.id}. {payment}\n"
        f"This is a demo shop, so nothing will really be sent.\n\n"
        f"{order_lines(order)}\n\n"
        f"Delivery to:\n  {order.ship_name}\n  {order.ship_address}\n"
        f"  {order.ship_postcode}\n\n"
        f"See your order: {link}\n")


def send_status_changed(order):
    link = url_for("order_detail", order_id=order.id, _external=True)
    send_email(
        order.email,
        f"Order #{order.id}: {order.status_label}",
        f"Hello {order.ship_name},\n\n"
        f"Your order #{order.id} is now: {order.status_label}.\n\n"
        f"{order_lines(order)}\n\n"
        f"See your order: {link}\n")
