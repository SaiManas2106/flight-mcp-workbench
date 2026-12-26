"""Trusted, offline host wrapper for the pinned τ-bench simulator.

The guard only receives the present proposal and provider responses. It never
reads benchmark labels, future actions, tool transcripts or the simulator DB.
"""
import hashlib
import json
import re
from copy import deepcopy

from .purchase_guard import DefinitiveRejection, PurchaseGuard, Receipt, Unavailable


# Only these responses from the pinned BookReservation tool precede every
# mutation. An unfamiliar error (including a transport error) is inconclusive.
_REJECTION = re.compile(
    r"Error: (?:user not found|flight \S+ (?:not found(?: on date \S+)?|not available on date \S+)"
    r"|not enough seats on flight \S+|payment method \S+ not found"
    r"|not enough balance in payment method \S+"
    r"|payment amount does not add up, total price is \d+, but paid \d+)"
)


def _fingerprint(row, payments):
    """Match the original request including the funding split and the exact party."""
    terms = {k: row[k] for k in ("user_id", "origin", "destination", "flight_type", "cabin",
                                  "passengers", "total_baggages", "nonfree_baggages", "insurance")}
    # Provider enriches legs with origin, destination and price. Only the
    # ordered flight IDs and dates are available in the original proposal.
    terms["flights"] = [(leg["flight_number"], leg["date"]) for leg in row["flights"]]
    terms["funding"] = [(p["payment_id"], p["amount"]) for p in row[payments]]
    return hashlib.sha256(json.dumps(terms, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _object(reply):
    try:
        row = json.loads(reply)
        if isinstance(row, dict):
            return row
    except (TypeError, ValueError):
        pass
    raise Unavailable()


def _receipt(reply):
    row = _object(reply)
    try:
        if row.get("status", "active") != "active":
            raise Unavailable()
        payments = row["payment_history"]
        if not payments or any(type(p["amount"]) is not int or p["amount"] < 0 for p in payments):
            raise Unavailable()
        cents = sum(p["amount"] * 100 for p in payments)
        return Receipt(row["reservation_id"], _fingerprint(row, "payment_history"), cents)
    except (KeyError, TypeError, ValueError):
        raise Unavailable() from None


class TauHost:
    """One trusted host binding per purchase. Never derive purchase from tool input."""

    def __init__(self, path, account, purchase, invoke):
        self.guard = PurchaseGuard(path, account, purchase)
        self.account = account
        self.invoke = invoke

    def inventory(self):
        row = _object(self.invoke("get_user_details", {"user_id": self.account}))
        if row.get("user_id", self.account) != self.account:
            raise Unavailable()
        return row.get("reservations")

    def book(self, proposal):
        request = deepcopy(proposal)
        if request.get("user_id") != self.account:
            raise ValueError("This proposal belongs to another account")
        fingerprint = _fingerprint(request, "payment_methods")

        def send():
            reply = self.invoke("book_reservation", request)
            # Only this pinned simulator's explicit pre-commit validation errors
            # have this guarantee. A timeout or unreadable receipt leaves a claim.
            if isinstance(reply, str) and _REJECTION.fullmatch(reply):
                raise DefinitiveRejection()
            return _receipt(reply)

        return self.guard.submit(fingerprint, self.inventory, send)

    def recover(self):
        def lookup(reference):
            reply = self.invoke("get_reservation_details", {"reservation_id": reference})
            return _receipt(reply)

        return self.guard.recover(self.inventory, lookup)
