"""One-way write barrier for a simulated supplier without idempotency keys.

The trusted host chooses caller and purchase, after its usual pricing and
approval checks. The provider adapter supplies a fingerprint of all approved
terms. No approval or permission to write is granted by this module.
"""
import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from typing import Callable


class DefinitiveRejection(Exception):
    """The provider guarantees that this call did not and cannot book."""


class Unavailable(Exception):
    """The adapter could not validate the provider's observation."""


@dataclass(frozen=True)
class Receipt:
    reference: str
    fingerprint: str
    cents: int


@dataclass(frozen=True)
class Decision:
    status: str
    receipt: Receipt | None = None


def _token(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A stable nonempty host identifier is required")
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _inventory(fetch):
    refs = fetch()
    if (not isinstance(refs, list) or any(not isinstance(r, str) or not r.strip() for r in refs)
            or len(set(refs)) != len(refs)):
        raise Unavailable()
    return {_token(r): r for r in refs}


def _matches(receipt, row):
    return (isinstance(receipt, Receipt) and type(receipt.cents) is int and receipt.cents > 0
            and isinstance(receipt.reference, str) and bool(receipt.reference.strip())
            and isinstance(receipt.fingerprint, str) and bool(receipt.fingerprint.strip())
            and _token(receipt.fingerprint) == row["terms"]
            and (row["cents"] is None or row["cents"] == receipt.cents))


class PurchaseGuard:
    """All hosts for these synthetic accounts must share the same SQLite file.

    A pending write occupies the whole caller until it can be identified. Once
    confirmed, only that intended purchase stays occupied. An empty lookup
    never releases a write. This supplier has no authoritative closure.
    """

    def __init__(self, db_path, caller: str, purchase: str):
        self.path = db_path
        self.key = (_token(caller), _token(purchase))
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS purchase_writes (
                attempt INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL, purchase TEXT NOT NULL, terms TEXT NOT NULL,
                prior TEXT NOT NULL, reference TEXT, cents INTEGER,
                UNIQUE (owner, purchase), UNIQUE (owner, reference))""")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _current(self, db):
        return db.execute("SELECT * FROM purchase_writes WHERE owner=? AND purchase=?",
                          self.key).fetchone()

    def _claim(self, terms, inventory):
        # The local simulator's bounded read runs under the same lock as the
        # snapshot and claim. The actual supplier write runs AFTER commit.
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("""SELECT 1 FROM purchase_writes
                              WHERE owner=? AND (purchase=? OR reference IS NULL)""", self.key).fetchone():
                return None
            before = _inventory(inventory)
            known = db.execute("SELECT reference FROM purchase_writes WHERE owner=?", self.key[:1])
            if any(row[0] not in before for row in known):
                raise Unavailable()
            db.execute("""INSERT INTO purchase_writes(owner,purchase,terms,prior)
                          VALUES (?,?,?,?)""", (*self.key, terms, json.dumps(sorted(before))))
            return self._current(db)

    def _save(self, row, receipt):
        if not _matches(receipt, row):
            return False
        ref = _token(receipt.reference)
        if ref in json.loads(row["prior"]):
            return False
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = self._current(db)
            if not current or row["attempt"] != current["attempt"]:
                return False
            if current["reference"] is not None:
                return current["reference"] == ref and current["cents"] == receipt.cents
            return db.execute("""UPDATE OR IGNORE purchase_writes SET reference=?, cents=?
                                 WHERE attempt=? AND reference IS NULL""",
                              (ref, receipt.cents, row["attempt"])).rowcount == 1

    def submit(self, fingerprint: str, inventory: Callable[[], list[str]],
               write: Callable[[], Receipt]) -> Decision:
        """Invoke write at most once while the purchase is pending or confirmed."""
        try:
            row = self._claim(_token(fingerprint), inventory)
        except (Unavailable, TimeoutError, ConnectionError):
            return Decision("unavailable")
        if row is None:
            return Decision("blocked")
        try:
            receipt = write()
        except DefinitiveRejection:
            with closing(self._connect()) as db, db:
                removed = db.execute("""DELETE FROM purchase_writes
                                        WHERE attempt=? AND reference IS NULL""",
                                     (row["attempt"],)).rowcount
            return Decision("rejected" if removed else "pending")
        except (Unavailable, TimeoutError, ConnectionError):
            return Decision("pending")
        # Any other exception (including a process crash) leaves the claim intact.
        if self._save(row, receipt):
            return Decision("confirmed", receipt)
        return Decision("pending")

    def recover(self, inventory: Callable[[], list[str]], lookup: Callable[[str], Receipt]) -> Decision:
        """Read only. Require a known receipt or exactly one new matching record."""
        with closing(self._connect()) as db:
            row = self._current(db)
        if not row:
            return Decision("idle")
        try:
            refs = _inventory(inventory)
            prior = set(json.loads(row["prior"]))
            if not prior.issubset(refs):
                return Decision("pending")
            if row["reference"] is not None:
                candidate = refs.get(row["reference"])
            else:
                added = set(refs) - prior
                candidate = refs[added.pop()] if len(added) == 1 else None
            if candidate:
                receipt = lookup(candidate)
                if (isinstance(receipt, Receipt) and receipt.reference == candidate
                        and self._save(row, receipt)):
                    return Decision("recovered", receipt)
        except (Unavailable, TimeoutError, ConnectionError):
            pass
        return Decision("pending")
