import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flight_mcp.partner import PartnerAdapter, SyntheticPartner
from flight_mcp.security import issue_token
from flight_mcp.service import FlightService, approve_quote

KEY = "local-test-jwt-key-" + "x" * 32
PARTNER_KEY = "local-test-partner-key-" + "y" * 32
FUTURE = (date.today() + timedelta(days=30)).isoformat()


@pytest.fixture
def env(tmp_path):
    partner = SyntheticPartner(str(tmp_path/"partner.sqlite"), PARTNER_KEY)
    client = httpx.Client(base_url="http://synthetic.local", transport=httpx.MockTransport(partner.handle))
    adapter = PartnerAdapter(client, PARTNER_KEY)
    db = str(tmp_path/"host.sqlite")
    service = FlightService(db, adapter, issue_token(KEY), KEY)
    yield SimpleNamespace(service=service, partner=partner, adapter=adapter, db=db, tmp=tmp_path)
    client.close()


def quote(env, transfer=False):
    data = env.service.search("GOT", "LHR", FUTURE, 1)
    selected = next(x for x in data["offers"] if x["self_transfer"] == transfer)
    return env.service.prepare(selected["offer_id"], 100000)


def approved(env):
    result = quote(env)
    approve_quote(env.db, result["quote_id"], result["quote_hash"])
    return result

