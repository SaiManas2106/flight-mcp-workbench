import hashlib
import json
import logging
import re
import secrets
import time

from .models import DomainError, SearchInput
from .partner import connect
from .security import RateLimiter, verify_token

logger = logging.getLogger("flight_workbench")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def active_attempt(db, caller, trip):
    """A submitted quote owns the trip until the supplier closes it."""
    return db.execute("""
        SELECT q.*, a.result FROM quotes q JOIN attempts a
          ON a.caller=q.caller AND a.quote_id=q.id
        WHERE q.caller=? AND q.trip=? AND q.closed=0
        ORDER BY a.result IS NOT NULL DESC, a.rowid LIMIT 1
    """, (caller, trip)).fetchone()


def require_available(db, row):
    active = active_attempt(db, row["caller"], row["trip"])
    if active and active["id"] != row["id"]:
        if active["result"]:
            raise DomainError("TRIP_ALREADY_BOOKED", "Check get_booking_status for the original reservation.")
        raise DomainError("BOOKING_PENDING", "Use get_booking_status and resolve_booking before starting over.")
    if row["closed"]:
        raise DomainError("ATTEMPT_CLOSED", "This attempt is closed. Review and approve a fresh quote.")


def validate_receipt(result, offer):
    if (not isinstance(result, dict) or not isinstance(result.get("booking_id"), str)
            or not result["booking_id"].startswith("SIM-") or result.get("simulated") is not True
            or type(result.get("total_minor")) is not int or result["total_minor"] != offer["total_minor"]
            or result.get("currency") != offer["currency"]):
        raise DomainError("PARTNER_SCHEMA", "Unrecognized receipt. Check the original booking status.")
    return {key: result[key] for key in ("booking_id", "total_minor", "currency", "simulated")}


def approve_quote(db_path, quote_id, expected_hash, clock=time.time):
    """Trusted-host operation. Deliberately never registered as an MCP tool."""
    with connect(db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM quotes WHERE id=?", (quote_id,)).fetchone()
        if not row or row["expires"] <= clock() or row["hash"] != expected_hash:
            raise DomainError("APPROVAL_REJECTED", "Quote missing, expired or fingerprint mismatch.")
        if digest(json.loads(row["offer"])) != expected_hash:
            raise DomainError("APPROVAL_REJECTED", "Quote content was modified.")
        require_available(db, row)
        db.execute("UPDATE quotes SET approved_hash=? WHERE id=?", (expected_hash, quote_id))


class FlightService:
    def __init__(self, db_path, adapter, token, signing_key, *, clock=time.time, limiter=None,
                 trip_id="primary"):
        self.db_path, self.adapter, self.token, self.signing_key = db_path, adapter, token, signing_key
        self.clock, self.limiter = clock, limiter or RateLimiter()
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", trip_id):
            raise ValueError("Choose a stable host trip ID with 1-64 letters, numbers, underscores or hyphens.")
        self.trip_id = trip_id
        with connect(db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS offers (caller TEXT, id TEXT, offer TEXT, PRIMARY KEY(caller,id))")
            db.execute("CREATE TABLE IF NOT EXISTS quotes (id TEXT PRIMARY KEY, caller TEXT, offer TEXT, hash TEXT, expires REAL, approved_hash TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS attempts (caller TEXT, key TEXT, quote_id TEXT, result TEXT, PRIMARY KEY(caller,key))")
            # Migrate previous demo state without forgetting unanswered writes.
            columns = {r["name"] for r in db.execute("PRAGMA table_info(quotes)")}
            if "trip" not in columns:
                db.execute("ALTER TABLE quotes ADD COLUMN trip TEXT NOT NULL DEFAULT 'primary'")
            if "closed" not in columns:
                db.execute("ALTER TABLE quotes ADD COLUMN closed INTEGER NOT NULL DEFAULT 0")
            db.execute("CREATE INDEX IF NOT EXISTS quote_attempts ON attempts(caller,quote_id)")

    def caller(self, scope):
        caller = verify_token(self.token, self.signing_key, scope)
        self.limiter.check(caller.subject)
        return caller.subject

    def search(self, origin, destination, departure_date, passengers):
        caller = self.caller("flights:read")
        try:
            query = SearchInput(origin=origin, destination=destination, departure_date=departure_date, passengers=passengers)
        except ValueError:
            raise DomainError("INVALID_INPUT", "Use distinct uppercase IATA codes, a future ISO date and 1-6 passengers.") from None
        rows = self.adapter.search(query.model_dump(), caller)
        with connect(self.db_path) as db:
            for offer in rows:
                db.execute("INSERT OR REPLACE INTO offers VALUES (?,?,?)", (caller, offer["offer_id"], json.dumps(offer)))
        return {"offers": rows, "synthetic": True, "instruction": "Search prices are not booking quotes. Reprice before approval; do not infer missing baggage or connection protection."}

    def prepare(self, offer_id, max_total_minor):
        caller = self.caller("flights:read")
        if isinstance(max_total_minor, bool) or not isinstance(max_total_minor, int) or max_total_minor <= 0:
            raise DomainError("INVALID_INPUT", "max_total_minor must be a positive integer in EUR cents.")
        with connect(self.db_path) as db:
            row = db.execute("SELECT offer FROM offers WHERE caller=? AND id=?", (caller, offer_id)).fetchone()
        if not row:
            raise DomainError("OFFER_NOT_FOUND", "Search for this offer using the same caller first.")
        offer = self.adapter.reprice(json.loads(row["offer"]), caller)
        if offer["total_minor"] > max_total_minor:
            raise DomainError("PRICE_LIMIT", "The repriced total exceeds the explicitly supplied budget.")
        quote_id, fingerprint = secrets.token_hex(16), digest(offer)
        expires = self.clock() + 120
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO quotes (id,caller,offer,hash,expires,trip) VALUES (?,?,?,?,?,?)",
                       (quote_id, caller, json.dumps(offer), fingerprint, expires, self.trip_id))
            active = active_attempt(db, caller, self.trip_id)
        return {"quote_id": quote_id, "quote_hash": fingerprint, "expires_at": expires,
                "trip_id": self.trip_id, "prior_quote_id": active["id"] if active else None,
                "offer": offer, "approval_required": True, "instruction": (
                    "Another attempt exists. Check get_booking_status before asking for approval."
                    if active else "Show the exact price, baggage and self-transfer warnings. Only the trusted host can approve.")}

    def book(self, quote_id, idempotency_key):
        caller = self.caller("booking:write")
        if not isinstance(idempotency_key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", idempotency_key):
            raise DomainError("INVALID_INPUT", "Use a stable 8-64 character booking idempotency key.")
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM attempts WHERE caller=? AND key=?", (caller, idempotency_key)).fetchone()
            if prior and prior["quote_id"] != quote_id:
                raise DomainError("IDEMPOTENCY_CONFLICT", "This key already identifies a different quote.")
            row = db.execute("SELECT * FROM quotes WHERE caller=? AND trip=? AND id=?",
                             (caller, self.trip_id, quote_id)).fetchone()
            if not row:
                raise DomainError("QUOTE_NOT_FOUND", "Quote not found for this caller.")
            if prior and prior["result"]:
                return json.loads(prior["result"])
            require_available(db, row)
            active = active_attempt(db, caller, self.trip_id)
            if active and active["result"]:
                # Bind a new client key to this same receipt, even if the supplier is offline.
                db.execute("INSERT OR IGNORE INTO attempts VALUES (?,?,?,?)",
                           (caller, idempotency_key, quote_id, active["result"]))
                return json.loads(active["result"])
            if row["expires"] <= self.clock():
                if active:
                    raise DomainError("BOOKING_PENDING", "The fare expired. Use resolve_booking to check the original attempt.")
                raise DomainError("QUOTE_EXPIRED", "Prepare and approve a fresh quote.")
            offer = json.loads(row["offer"])
            if digest(offer) != row["hash"] or row["approved_hash"] != row["hash"]:
                raise DomainError("APPROVAL_REQUIRED", "An unchanged quote needs independent host approval.")
            # One stable partner idempotency key per quote, including across concurrent calls
            # that supply different client keys. A quote must never issue two bookings.
            db.execute("INSERT OR IGNORE INTO attempts VALUES (?,?,?,NULL)", (caller, idempotency_key, quote_id))
        partner_key = digest({"caller": caller, "quote_id": quote_id})
        try:
            reply = self.adapter.request("/book", {"offer": offer, "key": partner_key,
                                         "expires_at": row["expires"]}, caller, write=True)
        except DomainError as exc:
            if exc.code in ("OFFER_CHANGED", "SOLD_OUT", "QUOTE_EXPIRED", "ATTEMPT_CLOSED"):
                self._settle(caller, quote_id, None)
            raise
        result = validate_receipt(reply, offer)
        self._settle(caller, quote_id, result)
        return result

    def _settle(self, caller, quote_id, booking):
        with connect(self.db_path) as db:
            if booking is None:
                db.execute("BEGIN IMMEDIATE")
                closed = db.execute("UPDATE quotes SET closed=1 WHERE id=? AND caller=? AND trip=? AND closed=0",
                                    (quote_id, caller, self.trip_id))
                if closed.rowcount:
                    # A second tab may have obtained approval before the first
                    # attempt. Require fresh pricing and consent after closure.
                    db.execute("""UPDATE quotes SET closed=1 WHERE caller=? AND trip=? AND closed=0
                                  AND NOT EXISTS (SELECT 1 FROM attempts WHERE quote_id=quotes.id)""",
                               (caller, self.trip_id))
            else:
                db.execute("UPDATE attempts SET result=? WHERE caller=? AND quote_id=?",
                           (json.dumps(booking), caller, quote_id))

    def status(self, quote_id=None):
        """Observe only. An absent supplier record is not a negative confirmation."""
        return self._inspect(quote_id, resolve=False)

    def resolve(self, quote_id):
        """Recover a receipt or retire one expired operation. Never place an order."""
        return self._inspect(quote_id, resolve=True)

    def _inspect(self, quote_id, *, resolve):
        caller = self.caller("booking:write")
        with connect(self.db_path) as db:
            if quote_id is None and not resolve:
                row = active_attempt(db, caller, self.trip_id)
                if row is None:
                    return {"state": "not_started", "trip_id": self.trip_id}
            else:
                row = db.execute("""
                    SELECT q.*,a.result,a.key AS attempt FROM quotes q LEFT JOIN attempts a
                      ON a.caller=q.caller AND a.quote_id=q.id
                    WHERE q.id=? AND q.caller=? AND q.trip=?
                    ORDER BY a.result IS NOT NULL DESC LIMIT 1
                """, (quote_id, caller, self.trip_id)).fetchone()
                if not row:
                    raise DomainError("QUOTE_NOT_FOUND", "Quote not found for this trip.")
                if row["closed"]:
                    return {"state": "closed", "trip_id": self.trip_id, "quote_id": quote_id}
                if not row["attempt"]:
                    return {"state": "not_started", "trip_id": self.trip_id, "quote_id": quote_id}
        qid = row["id"]
        info = {"trip_id": self.trip_id, "quote_id": qid}
        offer = json.loads(row["offer"])
        if digest(offer) != row["hash"] or row["hash"] != row["approved_hash"]:
            raise DomainError("APPROVAL_REJECTED", "Review the original approval with the host.")
        if row["result"]:
            return {**info, "state": "confirmed", "booking": validate_receipt(json.loads(row["result"]), offer)}
        key = digest({"caller": caller, "quote_id": qid})
        close = resolve and row["expires"] <= self.clock()
        pending = {**info, "state": "pending", "instruction":
                   "Keep the original attempt open. Check again or contact support before another purchase."}
        try:
            reply = self.adapter.request("/resolve" if close else "/status", {"key": key}, caller, write=close)
        except DomainError as exc:
            if exc.code == "PARTNER_UNAVAILABLE":
                return pending
            raise
        if not isinstance(reply, dict) or reply.get("key") != key:
            raise DomainError("PARTNER_SCHEMA", "Cannot establish the original booking status.")
        if reply.get("state") == "pending":
            return pending
        if reply.get("state") == "closed" and set(reply) == {"key", "state"}:
            if resolve:
                self._settle(caller, qid, None)
                return {**info, "state": "closed"}
            return {**info, "state": "closed", "instruction":
                    "Call resolve_booking on this quote to record closure before getting a new quote."}
        if reply.get("state") == "confirmed" and digest(reply.get("offer")) == row["hash"]:
            result = validate_receipt(reply.get("booking"), offer)
            if resolve:
                self._settle(caller, qid, result)
            return {**info, "state": "confirmed", "booking": result}
        raise DomainError("PARTNER_SCHEMA", "The supplier did not reconcile the approved quote.")

    def invoke(self, operation, **kwargs):
        start = time.perf_counter()
        try:
            result = {"status": "ok", "data": getattr(self, operation)(**kwargs)}
            code = "OK"
            return result
        except DomainError as exc:
            code = exc.code
            return {"status": "error", "data": {}, "code": exc.code, "message": exc.message, "retryable": exc.retryable}
        finally:
            # No tokens, request text, traveler data or offer contents in logs.
            logger.info(json.dumps({"operation": operation, "code": locals().get("code", "INTERNAL"),
                                    "duration_ms": round((time.perf_counter()-start)*1000, 3)}))

