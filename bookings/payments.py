"""A fake payment gateway, so checkout can be tried end to end.

There is no real money involved. Any payment token is accepted except
DECLINED_TOKEN, which lets you test the "card declined" path.
"""

import secrets

from .exceptions import PaymentDeclined

DECLINED_TOKEN = "tok_declined"


def charge(amount, payment_token):
    """Pretend to charge `amount` and return a payment reference."""
    if payment_token == DECLINED_TOKEN:
        raise PaymentDeclined()
    return f"pay_{secrets.token_hex(12)}"
