# The shop's emails: what they say, and how they're sent.
#
# For now (until phase 4) emails are NOT really sent: they are printed in
# the terminal (and in Render's logs), so you can see what customers would
# get. Phase 4 will change only send_email() to send through Brevo.

from flask import current_app, url_for


def send_email(to, subject, text):
    """Send one email. (For now: print it instead.)"""
    current_app.logger.info(
        "\n--- EMAIL (not sent yet: printed instead) ---\n"
        "To: %s\nSubject: %s\n\n%s\n--- END OF EMAIL ---", to, subject, text)


def order_lines(order):
    """The order's books as text lines, e.g. "2 x Some Book  £20.00"."""
    lines = [f"  {item.quantity} x {item.title}  £{item.line_total}"
             for item in order.items]
    lines.append(f"  Total: £{order.total}")
    return "\n".join(lines)


def send_order_placed(order):
    # _external=True gives the full address, https://..., for use in emails.
    link = url_for("order_detail", order_id=order.id, _external=True)
    send_email(
        order.email,
        f"Order #{order.id} placed",
        f"Hello {order.ship_name},\n\n"
        f"Thank you for your order #{order.id}. This is a demo shop, so no\n"
        f"payment was taken and nothing will really be sent.\n\n"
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
