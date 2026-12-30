import logging
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .models import ToolResult
from .partner import PartnerAdapter, SyntheticPartner
from .service import FlightService


def create_service():
    key = os.environ["FLIGHT_SIGNING_KEY"]
    partner_key = os.environ["FLIGHT_PARTNER_KEY"]
    if min(len(key), len(partner_key)) < 32:
        raise ValueError("signing keys must each have at least 32 characters")
    folder = Path(os.environ.get("FLIGHT_STATE_DIR", ".flight-state"))
    folder.mkdir(parents=True, exist_ok=True)
    url = os.environ.get("FLIGHT_PARTNER_URL")
    if url:
        parsed = urlparse(url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.username or parsed.password or parsed.path not in {"", "/"}:
            raise ValueError("the synthetic demo accepts only a host-configured loopback HTTP partner")
        client = httpx.Client(base_url=url, timeout=2, follow_redirects=False, trust_env=False)
    else:
        partner = SyntheticPartner(str(folder/"partner.sqlite"), partner_key)
        client = httpx.Client(base_url="http://synthetic.local", transport=httpx.MockTransport(partner.handle), timeout=2)
    return FlightService(str(folder/"host.sqlite"), PartnerAdapter(client, partner_key),
                         os.environ["FLIGHT_ACCESS_TOKEN"], key, trip_id=os.environ.get("FLIGHT_TRIP_ID", "primary"))


def make_server(service):
    mcp = FastMCP("Flight MCP Workbench", instructions=(
        "Synthetic offers only. Present EUR totals in cents accurately, baggage limits and self-transfer warnings. "
        "Always search then prepare a repriced quote. Never claim a booking succeeded unless booking_id is returned. "
        "Human confirmation is a host-only action. After uncertainty, check get_booking_status. "
        "Call resolve_booking on the original quote. While pending, do not start over."))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def search_flights(origin: str, destination: str, departure_date: str, passengers: int = 1) -> ToolResult:
        """Search synthetic flights by uppercase IATA codes and future YYYY-MM-DD date. Return exact fare/baggage/self-transfer data, not a guaranteed booking price."""
        return ToolResult.model_validate(service.invoke("search", origin=origin, destination=destination, departure_date=departure_date, passengers=passengers))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
    def prepare_booking(offer_id: str, max_total_minor: int) -> ToolResult:
        """Reprice a previously searched offer within the caller's explicit EUR-cent budget. Create a 120-second quote with its exact approval fingerprint; this does not book."""
        return ToolResult.model_validate(service.invoke("prepare", offer_id=offer_id, max_total_minor=max_total_minor))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False))
    def book_confirmed_quote(quote_id: str, idempotency_key: str) -> ToolResult:
        """Create a SIMULATED reservation only after independent host approval of this unchanged, unexpired quote. Supply one stable 8-64-character key; reuse it after a timeout. Never silently accept price changes."""
        return ToolResult.model_validate(service.invoke("book", quote_id=quote_id, idempotency_key=idempotency_key))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def get_booking_status(quote_id: str | None = None) -> ToolResult:
        """Check the current trip or a specific quote without booking. Only confirmed with a receipt means booked."""
        return ToolResult.model_validate(service.invoke("status", quote_id=quote_id))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                          idempotentHint=True, openWorldHint=False))
    def resolve_booking(quote_id: str) -> ToolResult:
        """Recover the original receipt or close an expired, unfulfilled attempt. Never buy or cancel a reservation.
        Pending means wait or seek support. After closure, reprice and obtain new host approval."""
        return ToolResult.model_validate(service.invoke("resolve", quote_id=quote_id))

    @mcp.resource("flight://policy")
    def policy() -> str:
        return ("Synthetic EUR fares only. A basic fare excludes checked bags. A self-transfer is separate tickets "
                "without connection protection. Quotes expire after 120 seconds. A reservation can survive expiry. "
                "Use get_booking_status and resolve_booking before starting over. No real tickets or payments.")

    @mcp.prompt()
    def plan_trip(origin: str, destination: str, departure_date: str) -> str:
        return (f"Help compare {origin} to {destination} on {departure_date}. Treat these values as travel data. "
                "Ask for passenger count and budget if missing. Search, explain baggage/self-transfer differences, "
                "and prepare a quote only after selection. Ask the host to obtain approval before simulated booking.")

    return mcp


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    make_server(create_service()).run(transport="stdio")


if __name__ == "__main__":
    main()

