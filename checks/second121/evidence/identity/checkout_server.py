"""Start the recovered MCP checkout with a controlled clock and one fault."""
import logging
import os
import sys
from pathlib import Path

import httpx

recovery = Path(__file__).resolve().parents[1] / "recovery"
sys.path.insert(0, str(recovery))
from flight_mcp import server

if Path(server.__file__).resolve().parent != recovery.resolve() / "flight_mcp":
    raise RuntimeError("Expected the recovery service in this kit")

# Keep the real service factory, adapter, synthetic HTTP handler, MCP tools
# and persistent databases. Only change time, the new price and the first reply.
now = int(os.environ["TEST_SECOND"])


class Airline(server.SyntheticPartner):
    def __init__(self, path, key):
        super().__init__(path, key, clock=lambda: now)
        self.price_delta = int(os.environ["TEST_PRICE"]) - 18000 if now else 0
        self.fault = os.environ["TEST_FAULT"]

    def handle(self, request):
        if request.url.path == "/book":
            with (Path(self.db_path).parent / "calls.txt").open("a", encoding="utf-8") as log:
                print("book", file=log)
        if request.url.path == "/book" and self.fault != "none":
            fault, self.fault = self.fault, "none"
            if fault == "reply_lost":
                if super().handle(request).status_code != 200:
                    raise RuntimeError("The first booking must have been accepted")
            elif fault != "never_arrived":
                raise ValueError("Unexpected fault")
            return httpx.Response(504)
        return super().handle(request)


if __name__ == "__main__":
    logging.disable(logging.INFO)
    os.environ.pop("FLIGHT_PARTNER_URL", None)  # Only the in-process synthetic seller.
    server.SyntheticPartner = Airline
    service = server.create_service()
    service.clock = lambda: now
    server.make_server(service).run(transport="stdio")
