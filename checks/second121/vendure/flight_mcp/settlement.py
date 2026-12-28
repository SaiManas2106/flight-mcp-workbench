"""Opt-in settlement contract for an airline that can permanently close an attempt.

The trusted host supplies a stable account and purchase, and must validate the
exact proposal and approval before either write. No approval comes from a
status check, an empty inventory, elapsed time or a message shown to an agent.
"""
import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass

from .purchase_guard import Decision, Receipt, Unavailable, _token
from .tau_guard import _fingerprint


@dataclass(frozen=True)
class Attempt:
    owner: str
    purchase: str
    number: int
    fingerprint: str
    cents: int


@dataclass(frozen=True)
class Outcome:
    attempt: Attempt
    state: str
    receipt: Receipt | None = None


def _terms(proposal):
    """The τ-bench boundary uses whole dollars. The host stores integer cents."""
    payments = proposal["payment_methods"]
    if not payments or any(type(p["amount"]) is not int or p["amount"] < 0 for p in payments):
        raise ValueError("Invalid payment amounts")
    cents = sum(p["amount"] for p in payments) * 100
    if not 0 < cents < 2**63:
        raise ValueError("Invalid total")
    exact = _token(json.dumps(proposal, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return _fingerprint(proposal, "payment_methods"), cents, exact


def _valid(outcome, attempt):
    # A provider integration must authenticate its own replies. Validate the
    # binding here even when the response arrived after another worker resumed.
    if type(outcome) is not Outcome or type(outcome.attempt) is not Attempt:
        return False
    if (type(outcome.attempt.number) is not int or type(outcome.attempt.cents) is not int
            or outcome.attempt != attempt or type(outcome.state) is not str):
        return False
    receipt = outcome.receipt
    if outcome.state == "closed":
        return receipt is None
    return (outcome.state == "booked" and type(receipt) is Receipt
            and type(receipt.reference) is str and bool(receipt.reference.strip())
            and type(receipt.cents) is int and receipt.cents == attempt.cents
            and receipt.fingerprint == attempt.fingerprint)


class SettlementHost:
    """One local journal for all workers. The supplier keeps its own durable state."""

    # Domain adapters change the approved terms, never the dispatch barrier.
    _terms = staticmethod(_terms)

    def __init__(self, path, account, purchase, supplier):
        self.path = path
        self.key = _token(account), _token(purchase)
        self.supplier = supplier
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS settlement_attempts (
                owner TEXT NOT NULL, purchase TEXT NOT NULL, number INTEGER NOT NULL,
                fingerprint TEXT NOT NULL, cents INTEGER NOT NULL, exact TEXT NOT NULL, authority TEXT NOT NULL,
                state TEXT NOT NULL, reference TEXT,
                PRIMARY KEY(owner, purchase, number), UNIQUE(owner, reference),
                CHECK(number IN (1, 2)), CHECK(state IN ('pending', 'booked', 'closed')))""")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _current(self, db):
        return db.execute("""SELECT * FROM settlement_attempts WHERE owner=? AND purchase=?
                             ORDER BY number DESC LIMIT 1""", self.key).fetchone()

    def _authority(self):
        # A new empty simulator must never close a write sent to another one.
        # Custom transports without an identity must pin their own endpoint.
        return _token(getattr(self.supplier, "authority", "fixed-endpoint"))

    @staticmethod
    def _decision(row):
        if row is None:
            return Decision("idle")
        if row["state"] == "closed":
            return Decision("closed" if row["number"] == 1 else "rejected")
        if row["state"] == "booked":
            return Decision("recovered", Receipt(row["reference"], row["fingerprint"], row["cents"]))
        return Decision("pending")

    def status(self):
        """Read only the local journal. Never close or dispatch on a read."""
        with closing(self._connect()) as db:
            return self._decision(self._current(db))

    def history(self):
        """Return the local attempt states in dispatch order, without purchase details."""
        with closing(self._connect()) as db:
            return [row[0] for row in db.execute(
                "SELECT state FROM settlement_attempts WHERE owner=? AND purchase=? ORDER BY number", self.key)]

    def _record(self, attempt, outcome, *, sent):
        if not _valid(outcome, attempt):
            return Decision("pending")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = self._current(db)
            if (not row or row["number"] != attempt.number or row["fingerprint"] != attempt.fingerprint
                    or row["cents"] != attempt.cents):
                return Decision("pending")  # A reply for an older generation has no authority.
            if row["state"] != "pending":
                return self._decision(row)
            ref = outcome.receipt.reference if outcome.receipt else None
            changed = db.execute("""UPDATE OR IGNORE settlement_attempts SET state=?, reference=?
                                    WHERE owner=? AND purchase=? AND number=? AND state='pending'""",
                                 (outcome.state, ref, *self.key, attempt.number)).rowcount
            if not changed:
                return Decision("pending")
            if sent and outcome.state == "booked":
                return Decision("confirmed", outcome.receipt)
            return self._decision(self._current(db))

    def resolve(self):
        """Ask for an original receipt or permanent closure. Never buy a ticket here."""
        with closing(self._connect()) as db:
            row = self._current(db)
        if not row or row["state"] != "pending":
            return self._decision(row)
        operation = getattr(self.supplier, "resolve", None)
        if not callable(operation) or row["authority"] != self._authority():
            return Decision("pending")
        attempt = Attempt(*self.key, row["number"], row["fingerprint"], row["cents"])
        try:
            outcome = operation(attempt)
        except (Unavailable, TimeoutError, ConnectionError, NotImplementedError):
            return Decision("pending")
        return self._record(attempt, outcome, sent=False)

    def book(self, proposal):
        """Dispatch the initial, already approved purchase at most once."""
        return self._dispatch(proposal, 1)

    def replace(self, proposal):
        """A separate trusted write after closure, limited to the exact approved order."""
        return self._dispatch(proposal, 2)

    def complete(self, reauthorize):
        """Resolve first. Only the trusted host may supply a fresh approved proposal.

        A callback returning None declines the replacement. Its approval must
        still match the original request in full, even after a process restart.
        """
        decision = self.resolve()
        if decision.status != "closed":
            return decision
        approved = reauthorize()
        return decision if approved is None else self.replace(approved)

    def _dispatch(self, proposal, number):
        request = deepcopy(proposal)
        if _token(request.get("user_id")) != self.key[0]:
            raise ValueError("This proposal belongs to another account")
        fingerprint, cents, exact = self._terms(request)
        attempt = Attempt(*self.key, number, fingerprint, cents)
        authority = self._authority()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = self._current(db)
            if number == 1:
                if row is not None:
                    return Decision("blocked")
                # An older host could have sent an unkeyed write. Its absence
                # at the new provider endpoint can never settle that old claim.
                if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='purchase_writes'").fetchone()
                        and db.execute("SELECT 1 FROM purchase_writes WHERE owner=? AND purchase=?", self.key).fetchone()):
                    return Decision("blocked")
            elif (not row or row["authority"] != authority or row["number"] != 1
                  or row["state"] != "closed" or row["exact"] != exact
                  or row["fingerprint"] != fingerprint or row["cents"] != cents):
                return Decision("blocked")
            db.execute("""INSERT INTO settlement_attempts
                          (owner,purchase,number,fingerprint,cents,exact,authority,state) VALUES (?,?,?,?,?,?,?,'pending')""",
                       (*self.key, number, fingerprint, cents, exact, authority))
        # Commit before the network boundary. A crash here leaves a resolvable claim.
        try:
            outcome = self.supplier.book(attempt, request)
        except (Unavailable, TimeoutError, ConnectionError):
            return Decision("pending")
        return self._record(attempt, outcome, sent=True)
