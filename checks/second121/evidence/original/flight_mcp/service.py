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


def approve_quote(db_path, quote_id, expected_hash, clock=time.time):
    """Trusted-host operation. Deliberately never registered as an MCP tool."""
    with connect(db_path) as db:
        row = db.execute("SELECT * FROM quotes WHERE id=?", (quote_id,)).fetchone()
        if not row or row["expires"] <= clock() or row["hash"] != expected_hash:
            raise DomainError("APPROVAL_REJECTED", "Quote missing, expired or fingerprint mismatch.")
        if digest(json.loads(row["offer"])) != expected_hash:
            raise DomainError("APPROVAL_REJECTED", "Quote content was modified.")
        db.execute("UPDATE quotes SET approved_hash=? WHERE id=?", (expected_hash, quote_id))


class FlightService:
    def __init__(self, db_path, adapter, token, signing_key, *, clock=time.time, limiter=None):
        self.db_path, self.adapter, self.token, self.signing_key = db_path, adapter, token, signing_key
        self.clock, self.limiter = clock, limiter or RateLimiter()
        with connect(db_path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS offers (caller TEXT, id TEXT, offer TEXT, PRIMARY KEY(caller,id))")
            db.execute("CREATE TABLE IF NOT EXISTS quotes (id TEXT PRIMARY KEY, caller TEXT, offer TEXT, hash TEXT, expires REAL, approved_hash TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS attempts (caller TEXT, key TEXT, quote_id TEXT, result TEXT, PRIMARY KEY(caller,key))")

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
            db.execute("INSERT INTO quotes VALUES (?,?,?,?,?,NULL)", (quote_id, caller, json.dumps(offer), fingerprint, expires))
        return {"quote_id": quote_id, "quote_hash": fingerprint, "expires_at": expires,
                "offer": offer, "approval_required": True, "instruction": "Show the exact price, baggage and self-transfer warnings to the human. Only the trusted host can approve this fingerprint."}

    def book(self, quote_id, idempotency_key):
        caller = self.caller("booking:write")
        if not isinstance(idempotency_key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", idempotency_key):
            raise DomainError("INVALID_INPUT", "Use a stable 8-64 character booking idempotency key.")
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM attempts WHERE caller=? AND key=?", (caller, idempotency_key)).fetchone()
            if prior and prior["quote_id"] != quote_id:
                raise DomainError("IDEMPOTENCY_CONFLICT", "This key already identifies a different quote.")
            if prior and prior["result"]:
                return json.loads(prior["result"])
            row = db.execute("SELECT * FROM quotes WHERE caller=? AND id=?", (caller, quote_id)).fetchone()
            if not row:
                raise DomainError("QUOTE_NOT_FOUND", "Quote not found for this caller.")
            if row["expires"] <= self.clock():
                raise DomainError("QUOTE_EXPIRED", "Prepare and approve a fresh quote.")
            offer = json.loads(row["offer"])
            if digest(offer) != row["hash"] or row["approved_hash"] != row["hash"]:
                raise DomainError("APPROVAL_REQUIRED", "An unchanged quote needs independent host approval.")
            # One stable partner idempotency key per quote, including across concurrent calls
            # that supply different client keys. A quote must never issue two bookings.
            db.execute("INSERT OR IGNORE INTO attempts VALUES (?,?,?,NULL)", (caller, idempotency_key, quote_id))
        partner_key = digest({"caller": caller, "quote_id": quote_id})
        result = self.adapter.request("/book", {"offer": offer, "key": partner_key}, caller, write=True)
        if (not isinstance(result, dict) or not isinstance(result.get("booking_id"), str)
                or result.get("simulated") is not True or type(result.get("total_minor")) is not int
                or result["total_minor"] != offer["total_minor"] or result.get("currency") != offer["currency"]):
            raise DomainError("PARTNER_SCHEMA", "Booking response was not recognized; retain the same key when retrying.")
        with connect(self.db_path) as db:
            db.execute("UPDATE attempts SET result=? WHERE caller=? AND key=?", (json.dumps(result), caller, idempotency_key))
        return result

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

