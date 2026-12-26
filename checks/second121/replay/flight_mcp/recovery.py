"""Receipt recovery for independently approved purchases on the local τ-bench airline.

The host binds a stable purchase id before handing a proposal to the supplier.
A plan change, transport retry or process restart never creates a new purchase.
"""
import json
from contextlib import closing
from copy import deepcopy

from .purchase_guard import Decision, PurchaseGuard, Receipt, Unavailable, _inventory, _matches
from .tau_guard import TauHost, _fingerprint, _receipt


class _CapacityReached(Exception):
    """The bounded simulator has no remaining slots for a new reservation."""


class OrderGuard(PurchaseGuard):
    """Reuse the durable write barrier, with a narrower conflict rule and exact receipt matching."""

    capacity = None

    def _claim(self, terms, inventory):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # A different purchase is safe to dispatch only if an outstanding
            # receipt cannot be confused with its own. Never key by price alone.
            if db.execute("""SELECT 1 FROM purchase_writes WHERE owner=?
                             AND (purchase=? OR (reference IS NULL AND terms=?))""",
                          (*self.key, terms)).fetchone():
                return None
            # Pending writes may already occupy a slot. Reserve them under the
            # same transaction as the claim, even when the supplier is slow.
            if self.capacity is not None:
                used, = db.execute("SELECT COUNT(*) FROM purchase_writes WHERE owner=?", self.key[:1]).fetchone()
                if used >= self.capacity:
                    raise _CapacityReached()
            before = _inventory(inventory)
            for record in db.execute("SELECT reference, prior FROM purchase_writes WHERE owner=?", self.key[:1]):
                if record["reference"] is not None and record["reference"] not in before:
                    raise Unavailable()
                if not set(json.loads(record["prior"])).issubset(before):
                    raise Unavailable()
            db.execute("""INSERT INTO purchase_writes(owner,purchase,terms,prior)
                          VALUES (?,?,?,?)""", (*self.key, terms, json.dumps(sorted(before))))
            return self._current(db)

    def observe(self, inventory, lookup):
        """One read-only supplier pass. Transport failures propagate to the retry policy."""
        with closing(self._connect()) as db:
            row = self._current(db)
        if row is None:
            return Decision("idle")
        refs = _inventory(inventory)
        prior = set(json.loads(row["prior"]))
        if not prior.issubset(refs):
            return Decision("pending")
        if row["reference"] is not None:
            candidates = [row["reference"]] if row["reference"] in refs else []
        else:
            candidates = sorted(set(refs) - prior)
        match = None
        for key in candidates:
            receipt = lookup(refs[key])
            # Inspect the entire delta. A failed or malformed lookup might
            # mask a second matching receipt, even after finding a valid one.
            if (not isinstance(receipt, Receipt) or receipt.reference != refs[key]
                    or type(receipt.cents) is not int or receipt.cents <= 0
                    or not isinstance(receipt.fingerprint, str) or not receipt.fingerprint.strip()):
                return Decision("pending")
            if _matches(receipt, row):
                if match is not None:
                    return Decision("pending")
                match = receipt
        # The inherited atomic save rechecks the attempt id and enforces a
        # unique supplier reference per owner, including after a restart.
        if match is not None and self._save(row, match):
            return Decision("recovered", match)
        return Decision("pending")

    def recover(self, inventory, lookup):
        try:
            return self.observe(inventory, lookup)
        except (Unavailable, TimeoutError, ConnectionError):
            return Decision("pending")


MAX_CHECKS = 4


class RecoveryHost(TauHost):
    """Caller and purchase are trusted host inputs. The agent can only select approved actions."""

    def __init__(self, path, account, purchase, invoke):
        self.guard = OrderGuard(path, account, purchase)
        # Sierra's pinned tool allocates at most three new references per
        # fixture. All writers for this synthetic account share this file.
        self.guard.capacity = 3
        self.account = account
        self.invoke = invoke

    def book(self, proposal):
        try:
            return super().book(proposal)
        except _CapacityReached:
            return Decision("capacity")

    def book_and_recover(self, proposal):
        """For a trusted workflow with an exact approval. Safe to resume after a restart.

        A blocked repeat might refer to a different payment plan. Never report
        that plan as fulfilled by a receipt for the original purchase.
        """
        request = deepcopy(proposal)
        expected = _fingerprint(request, "payment_methods")
        result = self.book(request)
        if result.status not in ("pending", "blocked"):
            return result
        observed, _ = self.reconcile()
        if observed.receipt is not None and observed.receipt.fingerprint == expected:
            return observed
        return result

    def reconcile(self, max_checks=MAX_CHECKS):
        """Retry only interrupted reads. Never repeat a booking on a timeout or empty search."""
        if type(max_checks) is not int or not 1 <= max_checks <= MAX_CHECKS:
            raise ValueError(f"Expected 1 to {MAX_CHECKS} status checks")

        def lookup(reference):
            return _receipt(self.invoke("get_reservation_details", {"reservation_id": reference}))

        checks = []
        for _ in range(max_checks):
            try:
                decision = self.guard.observe(self.inventory, lookup)
            except (TimeoutError, ConnectionError):
                checks.append("offline")
                continue
            except Unavailable:
                decision = Decision("pending")
            checks.append({"idle": "empty", "recovered": "found", "pending": "pending"}[decision.status])
            return decision, checks
        return Decision("pending"), checks
