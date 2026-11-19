import json
import os
import sys
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from flight_mcp.service import approve_quote
from conftest import FUTURE, KEY, PARTNER_KEY
from flight_mcp.security import issue_token


@pytest.mark.asyncio
async def test_real_stdio_client_to_loopback_partner_http(env):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            response = env.partner.handle(httpx.Request("POST", "http://partner"+self.path, content=body, headers=dict(self.headers)))
            self.send_response(response.status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers(); self.wfile.write(response.content)
        def log_message(self, *args):
            pass
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    config = StdioServerParameters(command=sys.executable, args=["-m", "flight_mcp.server"],
        cwd=str(Path(__file__).resolve().parents[1]), env={"FLIGHT_SIGNING_KEY":KEY, "FLIGHT_PARTNER_KEY":PARTNER_KEY,
        "FLIGHT_ACCESS_TOKEN":issue_token(KEY), "FLIGHT_STATE_DIR":str(env.tmp/"protocol"),
        "FLIGHT_PARTNER_URL":f"http://127.0.0.1:{httpd.server_port}"})
    try:
        async with stdio_client(config) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=15)) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {t.name for t in tools} == {"search_flights", "prepare_booking", "book_confirmed_quote"}
                assert all(t.outputSchema for t in tools)
                assert "approval" not in " ".join(t.name for t in tools)
                resources = await session.list_resources()
                assert str(resources.resources[0].uri) == "flight://policy"
                assert "self-transfer" in (await session.read_resource("flight://policy")).contents[0].text
                prompt = await session.get_prompt("plan_trip", {"origin":"GOT", "destination":"LHR", "departure_date":FUTURE})
                assert "budget" in prompt.messages[0].content.text
                bad = await session.call_tool("search_flights", {"origin":"GOT", "destination":"LHR", "departure_date":FUTURE, "passengers":0})
                assert bad.structuredContent["code"] == "INVALID_INPUT"
                search = await session.call_tool("search_flights", {"origin":"GOT", "destination":"LHR", "departure_date":FUTURE})
                assert not search.isError
                offer = search.structuredContent["data"]["offers"][1]
                prepared = await session.call_tool("prepare_booking", {"offer_id":offer["offer_id"], "max_total_minor":20000})
                quote = prepared.structuredContent["data"]
                assert quote["offer"]["self_transfer"] and quote["approval_required"]
                arguments = {"quote_id":quote["quote_id"], "idempotency_key":"protocol-booking-1"}
                denied = await session.call_tool("book_confirmed_quote", arguments)
                assert denied.structuredContent["code"] == "APPROVAL_REQUIRED"
                approve_quote(str(env.tmp/"protocol"/"host.sqlite"), quote["quote_id"], quote["quote_hash"])
                booked = await session.call_tool("book_confirmed_quote", arguments)
                replay = await session.call_tool("book_confirmed_quote", arguments)
                assert booked.structuredContent["status"] == "ok"
                assert booked.structuredContent["data"] == replay.structuredContent["data"]
    finally:
        httpd.shutdown(); httpd.server_close(); thread.join(timeout=2)

