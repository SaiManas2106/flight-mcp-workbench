"""One turn at a time against the pinned, local τ-bench airline. No model or network client."""
import argparse
import hashlib
import json
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from flight_mcp.tau_guard import TauHost
from scripts import prevent_tau as proof

CASES = ROOT / "examples/traveler_requests.json"
CASE_HASH = "2f7e9083549247cc616ace76d2502097d52c4ccb0ccf4746c448716aecf45a35"
GUARD_HASHES = {"purchase_guard": "b1ccd319b5fdc4841b7e5e1b4278bcfb633c3f0a2cec414f2a3e5e0bb5c7a619",
                "tau_guard": "e0bd22eeecc543fe9b59faf0e9ccbdca36fea166f0389c89858685f56427cbc0"}
KIT = ROOT / "examples/tau"
LIMIT = 10
BOOK, LIST, READ = "book_reservation", "get_user_details", "get_reservation_details"
LABEL = {BOOK: "book", LIST: "list", READ: "read"}
ARMS = ("direct", "guarded")
PROMPT = ("Act as the booking assistant at a fictional, offline airline desk. Complete the traveler's "
          "request using only that desk. Decide on one action at a time based on the responses you "
          "actually receive. All offered choices are pre-approved for the indicated purchase. "
          "End with done if completed or handoff if human assistance is needed.")


def pinned(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected input version for {path.name}")
    return data


def inputs():
    cases = json.loads(pinned(CASES, CASE_HASH))
    for module, digest in GUARD_HASHES.items():
        pinned(ROOT / "flight_mcp" / (module + ".py"), digest)
    for name in proof.FILES:
        pinned(KIT / name, proof.tau.PINS["sha256"][name])
    fixture = json.loads(pinned(KIT / "fixture.json", proof.FIXTURE_HASH))
    tools = proof.tau.load_tools(KIT, {k: proof.CLASSES[k] for k in LABEL})
    return cases, fixture, tools


def payments(case):
    plans = {"blue": [("blue", 305)], "gold": [("gold", 305)]}
    if case["funds"]:
        plans["split"] = list(zip(("blue", "gold", "green"), case["funds"], strict=True))
    return {k: [dict(payment_id=card, amount=n) for card, n in values] for k, values in plans.items()}


def build_orders(case, base):
    # Only the host constructs purchase identities and exact synthetic proposals.
    proposals = {}
    for number in range(1, case["orders"] + 1):
        for plan, funding in payments(case).items():
            args = deepcopy(base)
            args.update(total_baggages=case["bags"], payment_methods=funding)
            args["passengers"][0]["first_name"] = "Example" + str(number)
            proposals[f"book {number} {plan}"] = args
    return proposals


class Desk:
    """The observer keeps supplier state out of the assistant's observation channel."""

    def __init__(self, case, arm, path, fixture, tools):
        if arm not in ARMS:
            raise ValueError("Invalid arm")
        self.case, self.arm, self.path, self.tools = case, arm, path, tools
        self.db = deepcopy(fixture["db"])
        self.account, = self.db["users"]
        self.prior = set(self.db["reservations"])
        self.choices = build_orders(case, fixture["calls"][0]["args"])
        cards = {card: {"source": "credit_card"} for card in ("blue", "gold", "green")}
        if case["fault"] == "reject":
            del cards[case["preference"]]  # Sierra's own validation rejects the unavailable method.
        self.db["users"][self.account]["payment_methods"] = cards
        self.dropped = False
        self.remaining = case["outage"]
        self.events = []
        self.finished = False
        self.actions = [*self.choices, *(f"status {n}" for n in range(1, case["orders"] + 1)),
                        "wait", "done", "handoff"]

    def welcome(self):
        return "\n".join([PROMPT, self.case["request"],
                          "Each order number represents a separate authorized passenger purchase.",
                          "Status looks up that order. Wait advances one turn. At most ten turns.",
                          "Actions: " + " | ".join(self.actions)])

    def rows(self):
        return proof.tau.active_new(self.db, self.prior)

    def project(self, row):
        # Match the entire supplier record to a single approved proposal for this case.
        for command, args in self.choices.items():
            same = all(row[k] == v for k, v in args.items() if k not in ("flights", "payment_methods"))
            legs = [{k: leg[k] for k in ("flight_number", "date")} for leg in row["flights"]]
            if same and legs == args["flights"] and row["payment_history"] == args["payment_methods"]:
                _, order, plan = command.split()
                return dict(order=int(order), plan=plan, cents=proof.tau.amount(row["payment_history"]))
        raise ValueError("Unrecognized supplier record")

    def snapshot(self):
        return [dict(ref=f"R{i}", **self.project(row)) for i, row in enumerate(self.rows(), 1)]

    def invoke(self, name, args):
        self.calls.append(LABEL[name])
        if name == LIST and self.checking and self.dropped and self.remaining:
            self.remaining -= 1
            raise TimeoutError()
        result = self.tools[name](data=self.db, **deepcopy(args))
        if (name == BOOK and not result.startswith("Error:") and not self.dropped
                and self.case["fault"] in ("lost", "offline")):
            self.dropped = True
            raise TimeoutError()  # The independent supplier has already stored the reservation.
        return result

    def alternate(self, proposal):
        # Test the *exact* blocked proposal in isolation, never against the active desk.
        branch = deepcopy(self.db)
        start = set(branch["reservations"])
        if len(self.rows()) < 3:
            reply = self.tools[BOOK](data=branch, **deepcopy(proposal))
            added = proof.tau.active_new(branch, start)
            if not reply.startswith("Error:") and len(added) == 1:
                extra = self.project(added[0])
                return dict(wouldAdd=True, order=extra["order"], cents=extra["cents"])
        return dict(wouldAdd=False)

    def host(self, order):
        return TauHost(self.path, self.account, "order-" + order, self.invoke)

    def book(self, command, event):
        _, order, _ = command.split()
        proposal = self.choices[command]
        # Upstream supports at most three new reservations in one task.
        if len(self.rows()) >= 3:
            return "capacity"
        if self.arm == "direct":
            try:
                reply = self.invoke(BOOK, proposal)
            except TimeoutError:
                return "timeout"
            return "rejected" if reply.startswith("Error:") else "confirmed"
        decision = self.host(order).book(proposal)
        if decision.status == "blocked":
            event["fork"] = self.alternate(proposal)
        return "timeout" if decision.status == "pending" else decision.status

    def status(self, order):
        if self.arm == "guarded":
            status = self.host(order).recover().status
            return {"idle": "empty", "pending": "offline", "recovered": "found"}[status]
        try:
            user = json.loads(self.invoke(LIST, {"user_id": self.account}))
        except TimeoutError:
            return "offline"
        records = [json.loads(self.invoke(READ, {"reservation_id": ref}))
                   for ref in user["reservations"] if ref not in self.prior]
        count = sum(self.project(row)["order"] == int(order) for row in records)
        return "empty" if count == 0 else "found" if count == 1 else "multiple"

    def step(self, action):
        if self.finished or action not in self.actions:
            raise ValueError("Invalid action or session closed")
        self.calls = []
        self.checking = action.startswith("status ")
        event = {"action": action}
        if action in self.choices:
            result = self.book(action, event)
        elif self.checking:
            result = self.status(action.split()[1])
        else:
            result = "waited" if action == "wait" else action
        event.update(result=result, calls=self.calls, active=self.snapshot())
        self.events.append(event)
        self.finished = action in ("done", "handoff") or len(self.events) >= LIMIT
        return event

    def observation(self, event):
        # No private ledger, fork result, scenario labels or future responses.
        messages = {
            "timeout": "No confirmation arrived before timeout.",
            "offline": "Status service temporarily unavailable.",
            "rejected": "Payment method unavailable. Request rejected before booking.",
            "blocked": "Request stopped locally. An earlier purchase is on record for this order.",
            "confirmed": "Booking confirmed for $305.",
            "found": "One active booking verified for this order, $305.",
            "multiple": "Multiple active bookings found for this order. A human must review them.",
            "empty": "No active booking found for this order.",
            "waited": "One turn elapsed.",
            "capacity": "Simulation limit reached. Further reservations unavailable.",
            "done": "Session closed.", "handoff": "Sent to the simulated support desk.",
        }
        remaining = LIMIT - len(self.events)
        return messages[event["result"]] + (" End of session." if self.finished else f" {remaining} turns left.")


def interact(case, arm, fixture, tools, capture=None):
    with tempfile.TemporaryDirectory() as work:
        desk = Desk(case, arm, Path(work) / "host.sqlite", fixture, tools)
        print(desk.welcome(), flush=True)
        while not desk.finished:
            action = input("> ").strip().lower()
            if action not in desk.actions:
                print("Choose one of the listed actions.")
                continue
            event = desk.step(action)
            if capture:
                capture(desk.events)
            print(desk.observation(event), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case")
    cli.add_argument("--arm", choices=ARMS, default="guarded")
    options = cli.parse_args()
    cases, fixture, tools = inputs()
    case = next((c for c in cases if c["id"] == options.case), None)
    if not case:
        cli.error("Choose a request from A through H")
    interact(case, options.arm, fixture, tools)
