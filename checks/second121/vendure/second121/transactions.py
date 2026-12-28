"""Trusted, synthetic transaction boundary. No approval or supplier access for agents."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Callable

from flight_mcp.purchase_guard import Decision, Receipt, Unavailable, _token
from flight_mcp.settlement import Outcome, SettlementHost


def _text(value):
    return type(value) is str and bool(value.strip())


def _key(*values):
    return _token(json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False))


@dataclass(frozen=True)
class Order:
    buyer: str
    purchase: str
    item: str
    cents: int
    currency: str = "EUR"
    terms: str = ""  # Optional stable version of additional exact approved conditions.

    def __post_init__(self):
        if not all(map(_text, (self.buyer, self.purchase, self.item))) or type(self.terms) is not str:
            raise ValueError("Use stable synthetic buyer, purchase, item and terms identifiers")
        if type(self.cents) is not int or not 0 < self.cents < 2**63:
            raise ValueError("Expected a positive integer in minor units")
        if not (_text(self.currency) and len(self.currency) == 3 and self.currency.isascii()
                and self.currency.isalpha() and self.currency.isupper()):
            raise ValueError("Expected a three-letter uppercase currency")


@dataclass(frozen=True)
class Request:
    order: Order
    reference: str


@dataclass(frozen=True)
class Paid:
    reference: str
    order: Order
    receipt: str


@dataclass(frozen=True)
class Absent:
    """There is no current record. The original request could still arrive."""
    reference: str


@dataclass(frozen=True)
class Closed:
    """The provider guarantees that this attempt can never settle."""
    reference: str


Callback = Callable[[Request], Paid | Absent | Closed | None]


@dataclass(frozen=True)
class Adapter:
    """One trusted provider and shared journal. Supply only synthetic checkout callbacks."""
    journal: str | Path
    provider: str
    send: Callback
    lookup: Callback
    seal: Callback | None = None

    def __post_init__(self):
        if (not isinstance(self.journal, (str, Path)) or not str(self.journal).strip()
                or str(self.journal) == ":memory:" or not _text(self.provider)):
            raise ValueError("A persistent journal and stable provider identity are required")
        if not callable(self.send) or not callable(self.lookup) or self.seal is not None and not callable(self.seal):
            raise TypeError("Supply send and lookup functions, and optionally seal")

    def _host(self, order):
        if type(order) is not Order:
            raise TypeError("Expected an Order")
        return _Host(self.journal, order.buyer, order.purchase, _Supplier(self, order))

    def submit(self, order: Order) -> Decision:
        """Reserve this buyer's purchase before sending its first approved write."""
        return self._host(order).book(_proposal(order))

    def recover(self, order: Order, *, reapprove: Callable[[], Order | None] | None = None) -> Decision:
        """Only permanent closure and fresh exact host approval permit one replacement."""
        host = self._host(order)
        mismatch = host.mismatch(order)
        if mismatch is not None:
            return mismatch

        def fresh():
            approval = reapprove()
            if approval is None:
                return None
            if type(approval) is not Order or approval != order:
                raise _Changed
            return _proposal(approval)

        if reapprove is None:
            return host.resolve()
        try:
            return host.complete(fresh)
        except _Changed:
            return Decision("blocked")


class _Changed(Exception):
    pass


def _proposal(order):
    return dict(user_id=order.buyer, order=asdict(order))


class _Host(SettlementHost):
    @staticmethod
    def _terms(proposal):
        order = proposal["order"]
        fingerprint = _key("second121.order.v1", order)
        return fingerprint, order["cents"], fingerprint

    def mismatch(self, order):
        # Even cached receipts must match the provider and all of the caller's terms.
        # Claims survive closure; a given purchase cannot change provider or terms.
        db = self._connect()
        try:
            row = self._current(db)
        finally:
            db.close()
        if row is None:
            return Decision("idle")
        if row["authority"] != self._authority() or row["exact"] != self._terms(_proposal(order))[2]:
            return Decision("blocked")
        return None


@dataclass(frozen=True)
class _Supplier:
    adapter: Adapter
    order: Order

    @property
    def authority(self):
        return _key("second121.provider.v1", self.adapter.provider)

    def _request(self, attempt):
        if (attempt.owner != _token(self.order.buyer) or attempt.purchase != _token(self.order.purchase)
                or attempt.fingerprint != _Host._terms(_proposal(self.order))[0]):
            raise Unavailable()
        return Request(self.order, _key(self.authority, attempt.owner, attempt.purchase, attempt.number))

    @staticmethod
    def _outcome(attempt, request, evidence, *, allow_closed):
        if (type(evidence) is Paid and evidence.reference == request.reference
                and type(evidence.order) is Order and evidence.order == request.order and _text(evidence.receipt)):
            return Outcome(attempt, "booked", Receipt(evidence.receipt, attempt.fingerprint, attempt.cents))
        if allow_closed and type(evidence) is Closed and evidence.reference == request.reference:
            return Outcome(attempt, "closed")
        return Outcome(attempt, "pending")

    def book(self, attempt, proposal):
        request = self._request(attempt)
        return self._outcome(attempt, request, self.adapter.send(request), allow_closed=False)

    def resolve(self, attempt):
        request = self._request(attempt)
        result = self.adapter.lookup(request)
        if (type(result) is Absent and result.reference == request.reference
                and self.adapter.seal is not None):
            result = self.adapter.seal(request)
        return self._outcome(attempt, request, result, allow_closed=True)
