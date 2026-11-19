"""Synthetic partner HTTP contract and an adapter that normalizes failures."""
import hashlib
import json
import secrets
import sqlite3
import time

import httpx
from pydantic import ValidationError

from .models import DomainError, Offer
from .security import SignatureVerifier, signature


def connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    return db


class SyntheticPartner:
    def __init__(self, db_path: str, key: str):
        self.db_path, self.verifier = db_path, SignatureVerifier(key)
        self.price_delta = 0
        self.available = True
        with connect(db_path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS bookings (caller TEXT, key TEXT, payload TEXT, response TEXT, PRIMARY KEY(caller,key))")

    def handle(self, request: httpx.Request):
        try:
            caller = self.verifier.verify(request)
        except DomainError:
            return httpx.Response(401, json={"code": "AUTH"})
        try:
            body = json.loads(request.content)
            path = request.url.path
            if path == "/search":
                offers = [self.offer(body, False), self.offer(body, True)]
                return httpx.Response(200, json={"offers": offers})
            if path == "/reprice":
                return httpx.Response(200, json={"offer": self.offer(body["offer"], body["offer"]["self_transfer"])})
            if path == "/book":
                return self.book(caller, body)
            return httpx.Response(404, json={"code": "NOT_FOUND"})
        except (ValueError, KeyError, TypeError):
            return httpx.Response(400, json={"code": "BAD_PAYLOAD"})

    def offer(self, query, transfer):
        total = (18000 if transfer else 26000) * query["passengers"] + self.price_delta
        identity = f'{query["origin"]}:{query["destination"]}:{query["departure_date"]}:{query["passengers"]}:{transfer}'
        return {"offer_id": hashlib.sha256(identity.encode()).hexdigest()[:20],
                "origin": query["origin"], "destination": query["destination"],
                "departure_date": query["departure_date"], "passengers": query["passengers"],
                "total_minor": total, "currency": "EUR", "version": 1 + self.price_delta,
                "fare_brand": "Synthetic Basic" if transfer else "Synthetic Flex",
                "cabin_bag_kg": 8, "checked_bag_kg": 0 if transfer else 23,
                "self_transfer": transfer, "connection_minutes": 75 if transfer else None,
                "refundable": not transfer,
                "warnings": ["Separate tickets: connection protection is not included.",
                             "Checked baggage is not included; transfer requirements must be checked."] if transfer else []}

    def book(self, caller, body):
        payload = json.dumps(body["offer"], sort_keys=True)
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM bookings WHERE caller=? AND key=?", (caller, body["key"])).fetchone()
            if row:
                if row["payload"] != payload:
                    return httpx.Response(409, json={"code": "IDEMPOTENCY_CONFLICT"})
                return httpx.Response(200, json=json.loads(row["response"]))
            current = self.offer(body["offer"], body["offer"]["self_transfer"])
            if not self.available:
                return httpx.Response(409, json={"code": "SOLD_OUT"})
            if current != body["offer"]:
                return httpx.Response(409, json={"code": "OFFER_CHANGED"})
            result = {"booking_id": "SIM-" + secrets.token_hex(6).upper(), "simulated": True,
                      "total_minor": current["total_minor"], "currency": "EUR"}
            db.execute("INSERT INTO bookings VALUES (?,?,?,?)", (caller, body["key"], payload, json.dumps(result)))
            return httpx.Response(200, json=result)


class PartnerAdapter:
    def __init__(self, client: httpx.Client, signing_key: str, max_read_attempts=2):
        self.client, self.key, self.max_read_attempts = client, signing_key, max_read_attempts

    def request(self, path, payload, caller, *, write=False):
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        for attempt in range(1 if write else self.max_read_attempts):
            stamp, nonce = str(int(time.time())), secrets.token_hex(16)
            headers = {"content-type": "application/json", "x-caller": caller, "x-timestamp": stamp, "x-nonce": nonce,
                       "x-signature": signature(self.key, "POST", path, encoded, stamp, nonce, caller)}
            try:
                response = self.client.post(path, content=encoded, headers=headers)
                if response.status_code in (429, 502, 503, 504):
                    raise httpx.ReadTimeout("partner unavailable")
                if response.status_code == 409:
                    code = response.json().get("code", "PARTNER_CONFLICT")
                    raise DomainError(code, "The offer or booking request changed; do not silently substitute it.")
                if response.status_code != 200:
                    raise DomainError("PARTNER_REJECTED", "The partner rejected this request.")
                return response.json()
            except (httpx.TimeoutException, httpx.NetworkError):
                if attempt + 1 == (1 if write else self.max_read_attempts):
                    raise DomainError("PARTNER_UNAVAILABLE", "The partner did not confirm a result. Retry with the same booking key if applicable.", True) from None
            except (ValueError, TypeError):
                raise DomainError("PARTNER_SCHEMA", "The partner returned an invalid response.") from None

    def search(self, query, caller):
        try:
            rows = self.request("/search", query, caller)["offers"]
            if not isinstance(rows, list) or len(rows) > 20:
                raise ValueError()
            return [Offer.model_validate(x).model_dump() for x in rows]
        except (KeyError, ValidationError, TypeError, ValueError):
            raise DomainError("PARTNER_SCHEMA", "The partner offer schema is invalid.") from None

    def reprice(self, offer, caller):
        try:
            updated = Offer.model_validate(self.request("/reprice", {"offer": offer}, caller)["offer"]).model_dump()
            if any(updated[k] != offer[k] for k in ["offer_id", "origin", "destination", "departure_date", "passengers", "self_transfer"]):
                raise ValueError("partner substituted itinerary")
            return updated
        except (KeyError, ValidationError, TypeError, ValueError):
            raise DomainError("PARTNER_SCHEMA", "The repriced offer schema is invalid.") from None

