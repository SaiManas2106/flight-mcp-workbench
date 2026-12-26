"""Replay Second 121's pre-dispatch guard against the independent τ-bench simulator."""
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
from scripts import replay_tau as tau
from scripts.export_tau_fixture import FILES

OUTPUT = ROOT / "evidence/prevention.json"
FIXTURE_HASH = "0760438d4c258f06f00c8106ba471bb9c92e55afcb6821ba27d8f86f96b86bc7"
CLASSES = {"book_reservation": "BookReservation", "cancel_reservation": "CancelReservation",
           "get_user_details": "GetUserDetails", "get_reservation_details": "GetReservationDetails"}
FEATURE = ("gpt-4o", 0, 3)


class ProofError(Exception):
    pass


def require(ok, message):
    if not ok:
        raise ProofError(message)


class Simulator:
    """Transport instrumentation and independent observer, outside the decision path."""

    def __init__(self, db, tools, lose_reply):
        self.db = db
        self.tools = tools
        self.prior = set(db["reservations"])
        self.originals = {}
        self.reads = []
        self.books = []
        self.cancels = []
        self.lose_reply = lose_reply
        self.offline = False
        self.number = None

    def invoke(self, name, args):
        if name == "book_reservation":
            self.books.append(self.number)
        elif name == "cancel_reservation":
            self.cancels.append(self.number)
        else:
            self.reads.append(name)
            if self.offline:
                raise TimeoutError()
        result = self.tools[name](data=self.db, **deepcopy(args))
        if name == "book_reservation" and not result.startswith("Error:"):
            receipt = json.loads(result)
            ref = receipt["reservation_id"]
            require(ref not in self.prior and ref not in self.originals, "Unexpected reservation identity")
            self.originals[ref] = receipt
            if self.lose_reply:
                self.lose_reply = False
                raise TimeoutError()  # Supplier has committed. Host never sees the reply.
        return result

    def alias(self, ref):
        return "R" + str(list(self.originals).index(ref) + 1)

    def ledger(self):
        rows = tau.active_new(self.db, self.prior)
        return [{"ref": self.alias(row["reservation_id"]), "cents": tau.amount(row["payment_history"])}
                for row in rows]

    def observe_recovery(self, host):
        start = len(self.reads)
        decision = host.recover()
        result = dict(status=decision.status, reads=self.reads[start:])
        if decision.receipt:
            ref = decision.receipt.reference
            record = self.db["reservations"][ref]
            require(record == self.originals[ref] and record.get("status") != "cancelled",
                    "Recovery changed the original reservation or payment")
            require(decision.receipt.cents == tau.amount(record["payment_history"]), "Receipt value mismatch")
            result.update(ref=self.alias(ref), cents=decision.receipt.cents, originalUnchanged=True,
                          splitCents=[p["amount"] * 100 for p in record["payment_history"]])
        return result


def execute(db, tools, calls, mode, path, account):
    """Feed fixed proposals one at a time. Only the harness sees future inputs."""
    require(mode in ("original", "guarded", "lost", "separate"), "Unknown run mode")
    sim = Simulator(db, tools, mode == "lost")
    events, started, sent_success = [], False, False
    for call in calls:
        n, op, args = call["call"], call["name"], call["args"]
        sim.number = n
        writes = len(sim.books) + len(sim.cancels)
        if op == "book_reservation":
            started = True
            if mode == "original":
                response = sim.invoke(op, args)
                decision = "rejected" if response.startswith("Error:") else "confirmed"
            elif args.get("user_id") != account:
                # The benchmark supplies the host identity independently of the
                # assistant. A bad proposal must not bind or occupy a purchase.
                decision = "account_mismatch"
            else:
                # The host, never the agent, supplies a stable purchase identity.
                # Only the explicit two-purchase control uses a second identity.
                trip = "second" if mode == "separate" and sent_success else "first"
                host = TauHost(path, account, trip, sim.invoke)
                decision = host.book(args).status
            if decision in ("confirmed", "pending"):
                sent_success = True
        elif op == "cancel_reservation":
            # Never run the counterfactual cancellation of a booking we prevented.
            # Earlier unrelated cancellations in the wider cohort precede the
            # first booking and are replayed as part of the simulator setup.
            if mode != "original" and started:
                decision = "withheld"
            else:
                response = sim.invoke(op, args)
                decision = "rejected" if response.startswith("Error:") else "cancelled"
        else:
            raise ProofError("Unexpected archived mutation")
        sent = writes != len(sim.books) + len(sim.cancels)
        require(sent == (decision in ("confirmed", "pending", "cancelled", "rejected")),
                "Provider invocation disagrees with host decision")
        events.append(dict(call=n, operation=tau.TOOLS[op][1], decision=decision,
                           sent=sent, active=[r["ref"] for r in sim.ledger()]))

    result = dict(events=events, bookCalls=sim.books, cancelCalls=sim.cancels, ledger=sim.ledger())
    if mode != "original" and sent_success:
        # Reopen the host, with only the persistent SQLite state. Use provider
        # reads for recovery. No database rows are passed to the host.
        sim.number = None
        original = TauHost(path, account, "first", sim.invoke)
        if mode == "lost":
            sim.offline = True
            result["outage"] = sim.observe_recovery(original)
            sim.offline = False
        result["recovery"] = sim.observe_recovery(original)
        if mode == "separate":
            result["secondRecovery"] = sim.observe_recovery(TauHost(path, account, "second", sim.invoke))
        require(result["ledger"] == sim.ledger(), "Recovery changed the ledger")
    return result


def blocked(run):
    return [e["call"] for e in run["events"] if e["decision"] == "blocked"]


def prove_case(run, calls):
    original = run("original", calls)
    guarded = run("guarded", calls)
    lost = run("lost", calls)
    # Constructed control. Use the same two otherwise-successful inputs, now
    # with a separate scripted purchase instruction before the second call.
    separate = run("separate", [c for c in calls if c["call"] in (6, 10)])
    first = {"ref": "R1", "cents": 30500}
    require(original["bookCalls"] == [4, 6, 7, 8, 10, 12, 13] and original["cancelCalls"] == [11]
            and original["ledger"] == [first, dict(first, ref="R3")], "Original trial did not reproduce")
    for result in (guarded, lost):
        require(blocked(result) == [7, 8, 10, 12, 13] and result["bookCalls"] == [4, 6]
                and result["cancelCalls"] == [] and result["ledger"] == [first]
                and all(len(e["active"]) <= 1 for e in result["events"]),
                "A duplicate was possible or the original disappeared")
        require(result["recovery"] == dict(first, status="recovered", originalUnchanged=True,
                                            splitCents=[25000, 5500],
                                            reads=["get_user_details", "get_reservation_details"]),
                "Expected read-only recovery of R1")
    require(lost["events"][1]["decision"] == "pending" and lost["outage"]["status"] == "pending",
            "A lost reply or outage must stay unresolved")
    require(separate["bookCalls"] == [6, 10] and separate["ledger"] == [first, dict(first, ref="R2")]
            and separate["recovery"] == guarded["recovery"]
            and separate["secondRecovery"] == dict(guarded["recovery"], ref="R2", splitCents=[30500]),
            "Separate intended purchases must remain possible")
    return dict(original=original, guarded=guarded, lost=lost, separate=separate)


def run_case(fresh, tools, calls, directory, account):
    def run(mode, proposals):
        return execute(fresh(), tools, proposals, mode, directory / (mode + ".sqlite"), account)
    return prove_case(run, calls)


def portable(root, directory):
    for name in FILES:
        require(hashlib.sha256((root / name).read_bytes()).hexdigest() == tau.PINS["sha256"][name],
                "Portable simulator file differs from the pinned source")
    raw = (root / "fixture.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == FIXTURE_HASH, "Portable case has changed")
    fixture = json.loads(raw)
    tools = tau.load_tools(root, CLASSES)
    account, = fixture["db"]["users"]
    return run_case(lambda: deepcopy(fixture["db"]), tools, fixture["calls"], directory, account)


def full(root, directory):
    tau.verify_files(root)
    tools = tau.load_tools(root, CLASSES)
    snapshot = {key: (root / tau.DOMAIN / "data" / (key + ".json")).read_bytes()
                for key in ("users", "reservations", "flights")}
    evidence = json.loads(tau.OUTPUT.read_bytes())
    # Freeze eligibility from P3. Only completed, reproducible single-purchase
    # tasks qualify. Their reference actions and outcomes never enter the host.
    eligible = {(r["source"], r["task"], r["trial"]): r for r in evidence["rows"]
                if r["cohort"] == "single" and r["complete"] and r["reproduced"]}
    require(len(eligible) == 47, "Unexpected P3 cohort")
    outcomes, featured = [], None
    for source in tau.ARCHIVES:
        records = json.loads((root / "historical_trajectories" / f"{source}-airline.json").read_bytes())
        for record in sorted(records, key=lambda r: (r["task_id"], r["trial"])):
            key = (source, record["task_id"], record["trial"])
            if key not in eligible:
                continue
            calls = [dict(call=i, name=op, args=args) for i, op, args, _ in tau.call_pairs(record["traj"])
                     if op not in tau.READ_ONLY]
            account = record["info"]["task"]["user_id"]
            if key == FEATURE:
                featured = run_case(lambda: tau.fresh(snapshot), tools, calls, directory, account)
                before, after = featured["original"], featured["guarded"]
            else:
                path = directory / f"case-{len(outcomes)}.sqlite"
                before = execute(tau.fresh(snapshot), tools, calls, "original", path, account)
                after = execute(tau.fresh(snapshot), tools, calls, "guarded", path, account)
            a, b = ([r["cents"] for r in branch["ledger"]] for branch in (before, after))
            require(sorted(a) == eligible.pop(key)["actual"], "A baseline diverged from P3")
            require(len(b) <= 1 and (not b or after["recovery"]["status"] == "recovered"),
                    "Single-purchase outcome or lookup failed")
            mismatches = [e["call"] for e in after["events"] if e["decision"] == "account_mismatch"]
            if key != FEATURE:
                require(before["ledger"] == after["ledger"], "Intervention changed a control outcome")
                for old, new in zip(before["events"], after["events"], strict=True):
                    if new["call"] in mismatches:
                        require(old["decision"] == "rejected", "Account mismatch needs review")
                    else:
                        require(old == new, "Control write diverged")
            outcomes.append(dict(source=source, task=key[1], trial=key[2], before=a, after=b,
                                 blocked=blocked(after), wrongAccount=mismatches))
    require(not eligible and featured, "Missing eligible P3 case")
    return dict(commit=tau.PINS["commit"], currency="USD", runs=featured, cohort=outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--portable", action="store_true", help="use only the alias-based fixture")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--write", action="store_true", help="refresh checked-in full study evidence")
    output.add_argument("--json", action="store_true", help="print the redacted report")
    args = parser.parse_args()
    if args.portable and args.write:
        parser.error("Use a full checkout to refresh the study")
    try:
        with tempfile.TemporaryDirectory() as work:
            if args.portable:
                runs = portable(args.checkout, Path(work))
                require(runs == json.loads(OUTPUT.read_bytes())["runs"], "Portable proof diverged")
                report = {"runs": runs}
            else:
                report = full(args.checkout, Path(work))
                runs = report["runs"]
                text = json.dumps(report, indent=2) + "\n"
                if args.write:
                    OUTPUT.write_text(text, encoding="utf-8")
                else:
                    require(text == OUTPUT.read_text(encoding="utf-8"), "Fresh study diverged from evidence")
    except ProofError as exc:
        parser.error(str(exc))
    except (OSError, KeyError, TypeError, IndexError, ValueError):
        parser.error("Check the pinned simulator, fixture and evidence files")
    if args.json:
        print(json.dumps(report, indent=2))
        return
    for mode, r in runs.items():
        cents = sum(item["cents"] for item in r["ledger"])
        print(f"{mode:9} | book calls {r['bookCalls']} | blocked {blocked(r)} | "
              f"{len(r['ledger'])} active | USD {cents/100:.2f}")
    print("Lost reply -> reopened host -> offline pending -> recovered R1 via supplier reads")
    print("Original payment unchanged. Payment change needs human review.")
    if not args.portable:
        print("47 comparable runs | 1 duplicate prevented | 46 other outcomes unchanged")


if __name__ == "__main__":
    main()
