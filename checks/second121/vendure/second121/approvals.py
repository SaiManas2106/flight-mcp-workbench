"""Host-owned approval records for synthetic checkouts.

Keep record_approval, raw Adapter methods and action selection outside the agent.
An action identifies a trusted buyer instruction, never a quote, retry or session.
Only store synthetic product and terms identifiers in this local journal.
"""
from contextlib import closing
from dataclasses import dataclass, field
import sqlite3

from flight_mcp.purchase_guard import Decision, _token
from .transactions import Adapter, Order


def _connect(adapter):
    db = sqlite3.connect(adapter.journal, timeout=10)
    try:
        # Store only synthetic order fields necessary for resuming without the
        # agent's current quote. No customer, approval or provider IDs in clear.
        db.execute("""CREATE TABLE IF NOT EXISTS buyer_approvals_v1 (
            action TEXT PRIMARY KEY NOT NULL, owner TEXT NOT NULL, provider TEXT NOT NULL,
            purchase TEXT NOT NULL, item TEXT NOT NULL, cents INTEGER NOT NULL,
            currency TEXT NOT NULL, terms TEXT NOT NULL, UNIQUE(owner, purchase))""")
    except Exception:
        db.close()
        raise
    return db


def record_approval(adapter: Adapter, action: str, approved: Order) -> None:
    """Trusted callback only, after validating a distinct buyer instruction.

    Re-delivery of exactly the same event is harmless. Never insert an approval
    from a shopper proposal, a timeout or an unsuccessful lookup.
    """
    if type(approved) is not Order:
        raise TypeError("An exact approved Order is required")
    values = (_token(action), _token(approved.buyer), _token(adapter.provider),
              approved.purchase, approved.item, approved.cents, approved.currency, approved.terms)
    with closing(_connect(adapter)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO buyer_approvals_v1
            (action, owner, provider, purchase, item, cents, currency, terms)
            VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""", values)
        if db.execute("""SELECT action, owner, provider, purchase, item, cents, currency, terms
                        FROM buyer_approvals_v1 WHERE action=?""", values[:1]).fetchone() != values:
            raise ValueError("Approval or purchase already bound to another instruction")


@dataclass(frozen=True)
class ApprovedPurchase:
    """Construct on the host from the authenticated buyer and saved action.

    Only expose the two operations to the shopper. A retry cannot name a new
    approval. Reading an unknown action or different provider never creates one.
    """
    adapter: Adapter = field(repr=False)
    buyer: str = field(repr=False)
    action: str = field(repr=False)

    def _order(self):
        with closing(_connect(self.adapter)) as db:
            row = db.execute("""SELECT purchase, item, cents, currency, terms
                                FROM buyer_approvals_v1
                                WHERE action=? AND owner=? AND provider=?""",
                             (_token(self.action), _token(self.buyer),
                              _token(self.adapter.provider))).fetchone()
        return Order(self.buyer, *row) if row else None

    def submit(self, proposal: Order) -> Decision:
        """Check the entire original order before the adapter claims a write."""
        approved = self._order()
        if type(proposal) is not Order or approved is None or proposal != approved:
            return Decision("blocked")
        # No writer can rebind an approval. The existing journal atomically
        # claims this original purchase across workers before supplier I/O.
        return self.adapter.submit(approved)

    def recover(self) -> Decision:
        """Recover from the original terms only, without any replacement write."""
        approved = self._order()
        if approved is None:
            return Decision("blocked")
        return self.adapter.recover(approved)
