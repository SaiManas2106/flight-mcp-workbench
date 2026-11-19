"""Protocol demonstration with an explicit trusted-host confirmation step."""
import asyncio
import json
import secrets
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from flight_mcp.security import DemoAuthorizationCodes, pkce_challenge
from flight_mcp.service import approve_quote


async def demo():
    key, partner_key = secrets.token_hex(32), secrets.token_hex(32)
    verifier = secrets.token_urlsafe(40)
    auth = DemoAuthorizationCodes(key)
    client = {"client_id":"local-host", "redirect_uri":"http://127.0.0.1/callback"}
    code = auth.authorize("demo-traveler", pkce_challenge(verifier), approved=True, **client)
    token = auth.exchange(code, verifier, **client)
    with tempfile.TemporaryDirectory() as folder:
        config = StdioServerParameters(command=sys.executable, args=["-m","flight_mcp.server"],
            cwd=str(Path(__file__).resolve().parents[1]), env={"FLIGHT_SIGNING_KEY":key, "FLIGHT_PARTNER_KEY":partner_key,
            "FLIGHT_ACCESS_TOKEN":token, "FLIGHT_STATE_DIR":folder})
        async with stdio_client(config) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("search_flights", {"origin":"GOT", "destination":"LHR", "departure_date":(date.today()+timedelta(days=30)).isoformat()})
                offers = result.structuredContent["data"]["offers"]
                print(json.dumps({"stage":"compare", "offers":offers}, indent=2))
                quote = (await session.call_tool("prepare_booking", {"offer_id":offers[1]["offer_id"], "max_total_minor":20000})).structuredContent["data"]
                args = {"quote_id":quote["quote_id"], "idempotency_key":"demo-booking-key"}
                denied = (await session.call_tool("book_confirmed_quote", args)).structuredContent
                print("Before host approval:", denied["code"])
                print(json.dumps(quote, indent=2))
                if input("Type APPROVE to simulate independent human confirmation: ") != "APPROVE":
                    print("Not approved. No booking created."); return
                approve_quote(str(Path(folder)/"host.sqlite"), quote["quote_id"], quote["quote_hash"])
                result = (await session.call_tool("book_confirmed_quote", args)).structuredContent
                replay = (await session.call_tool("book_confirmed_quote", args)).structuredContent
                print(json.dumps({"booking":result, "same_result_on_retry":result==replay}, indent=2))


if __name__ == "__main__":
    asyncio.run(demo())

