"""Reproduce the external airline evidence from a local Sierra tau-bench checkout.

Only the original synthetic mutations are invoked. No LLM, account, network or
tau-bench dependencies. All returned rows are projections without raw tool data.
"""
import argparse
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = json.loads((ROOT / "scripts/tau_pins.json").read_text(encoding="utf-8"))
OUTPUT = ROOT / "evidence/airline.json"
DOMAIN = "tau_bench/envs/airline/"
ARCHIVES = {"gpt-4o": 4, "sonnet-35-new": 8}
TOOLS = {
    "book_reservation": ("BookReservation", "book"),
    "cancel_reservation": ("CancelReservation", "cancel"),
    "update_reservation_flights": ("UpdateReservationFlights", "flights"),
    "update_reservation_baggages": ("UpdateReservationBaggages", "bags"),
    "update_reservation_passengers": ("UpdateReservationPassengers", "passengers"),
    "send_certificate": ("SendCertificate", "certificate"),
}
READ_ONLY = {"get_reservation_details", "get_user_details", "list_all_airports",
             "search_direct_flight", "search_onestop_flight", "think", "calculate",
             "transfer_to_human_agents"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def verify_files(root):
    for name, digest in PINS["sha256"].items():
        raw = (root / name).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == digest, f"Source mismatch in {name}")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_tools(root, operations=None):
    # Avoid importing the benchmark's top-level agent and model dependencies.
    # These original simulator modules depend only on Tool and the stdlib.
    name = "tau_bench.envs.tool"
    previous = sys.modules.get(name)
    sys.modules[name] = load_module(name, root / "tau_bench/envs/tool.py")
    try:
        tools = {}
        classes = operations or {op: cls for op, (cls, _) in TOOLS.items()}
        for op, cls in classes.items():
            module = load_module(op, root / DOMAIN / "tools" / (op + ".py"))
            tools[op] = getattr(module, cls).invoke
        return tools
    finally:
        if previous is None:
            del sys.modules[name]
        else:
            sys.modules[name] = previous


def amount(payments):
    value = sum(Decimal(str(p["amount"])) for p in payments) * 100
    check(value == int(value), "Unsupported fractional cent")
    return int(value)


def active_new(db, original):
    return [r for key, r in db["reservations"].items()
            if key not in original and r.get("status") != "cancelled"]


def fares(rows):
    return sorted(amount(r["payment_history"]) for r in rows)


def identity(r):
    # Used only in memory to distinguish repeated travel from different parties.
    return (r["user_id"], tuple((f["flight_number"], f["date"]) for f in r["flights"]),
            tuple(sorted(json.dumps(p, sort_keys=True) for p in r["passengers"])))


def compare_profile(expected, actual, users):
    """Secondary review of matched fares and flights. Export no passenger fields."""
    if len(expected) != 1 or fares(expected) != fares(actual):
        return None
    before, after = expected[0], actual[0]
    if identity(before)[:2] != identity(after)[:2]:
        return None

    def party(row):
        return sorted((p["first_name"], p["last_name"], date.fromisoformat(p["dob"]))
                      for p in row["passengers"])

    a, b = party(before), party(after)
    if a == b or [p[:2] for p in a] != [p[:2] for p in b]:
        return None
    user = users[before["user_id"]]
    saved = party({"passengers": [dict(user["name"], dob=user["dob"]), *user["saved_passengers"]]})
    # A name alone cannot disambiguate several traveler profiles.
    differing = [(x, y) for x, y in zip(a, b) if x != y]
    if any(len({s[2] for s in saved if s[:2] == x[:2]}) != 1 for x, _ in differing):
        return "unclear"
    if all(x in saved for x, _ in differing):
        return "reference"
    if all(y in saved for _, y in differing):
        return "replay"
    return "unclear"


def fresh(snapshot):
    return {key: json.loads(data) for key, data in snapshot.items()}


def reference(actions, snapshot, tools):
    db = fresh(snapshot)
    original = set(db["reservations"])
    expected = []
    changes = []
    for action in actions:
        name, args = action["name"], action["kwargs"]
        if name in READ_ONLY:
            continue
        changes.append(name)
        if name == "book_reservation":
            expected.append(amount(args["payment_methods"]))
        response = tools[name](data=db, **args)
        check(not response.startswith("Error:"), "Reference write rejected")
    rows = active_new(db, original)
    check(fares(rows) == sorted(expected), "Reference ledger differs from reference actions")
    return ("single" if changes == ["book_reservation"] else "mixed"), rows


def call_pairs(messages):
    """Match adjacent calls and replies. The archive can reuse call IDs."""
    pending = None
    index = 0
    for message in messages:
        if pending is not None:
            fn = pending["function"]
            check(message["role"] == "tool" and message["name"] == fn["name"] and
                  message["tool_call_id"] == pending["id"], "Unpaired response")
            args = fn["arguments"]
            yield index, fn["name"], json.loads(args) if isinstance(args, str) else args, message["content"]
            pending = None
        elif message.get("tool_calls"):
            check(message["role"] == "assistant" and len(message["tool_calls"]) == 1,
                  "Expected one tool call")
            pending = message["tool_calls"][0]
            index += 1
        else:
            check(message["role"] != "tool", "Unexpected response")
    check(pending is None, "Incomplete call")


def equivalent(recorded, replay):
    if recorded.startswith("{") and replay.startswith("{"):
        return json.loads(recorded) == json.loads(replay)
    return recorded == replay


def replay(messages, snapshot, tools):
    db = fresh(snapshot)
    original = set(db["reservations"])
    replies, aliases, events = {}, {}, []
    handoff = False
    for index, name, args, recorded in call_pairs(messages):
        if name in READ_ONLY:
            handoff |= name == "transfer_to_human_agents"
            continue
        check(name in TOOLS, "Unexpected mutation")
        try:
            response = tools[name](data=db, **args)
        except (ValueError, KeyError, TypeError, IndexError):
            # The benchmark can return an error for a malformed call. Without
            # an exact response we leave this trial unverified.
            response = ""
        event = dict(call=index, kind=TOOLS[name][1], agreed=equivalent(recorded, response))
        events.append(event)
        if recorded.startswith("Error:"):
            event["result"] = "rejected"
            continue
        if name == "send_certificate":
            event["result"] = "other"
            continue
        data = json.loads(recorded)
        rid = data["reservation_id"]
        if name == "book_reservation":
            check(rid not in original and rid not in aliases, "Repeated booking identity")
            aliases[rid] = f"R{len(aliases) + 1}"
        if rid in aliases:
            replies[rid] = data
            event.update(result="new", ref=aliases[rid], cents=amount(data["payment_history"]))
        else:
            check(rid in original, "Unrecognized earlier reservation")
            event["result"] = "prior"

    active = active_new(db, original)
    # Check every new reservation by ID, including any subsequently cancelled.
    replayed = {k: v for k, v in db["reservations"].items() if k not in original}
    same = all(e["agreed"] for e in events) and replayed == replies
    archive = fares(r for r in replies.values() if r.get("status") != "cancelled")
    return active, archive, events, handoff, same


def build(root):
    verify_files(root)
    tools = load_tools(root)
    snapshot = {name: (root / DOMAIN / "data" / (name + ".json")).read_bytes()
                for name in ("reservations", "users", "flights")}
    rows = []
    scanned = 0
    users = json.loads(snapshot["users"])
    references = {}
    for source, trials in ARCHIVES.items():
        path = root / "historical_trajectories" / f"{source}-airline.json"
        records = json.loads(path.read_bytes())
        scanned += len(records)
        check(Counter((r["task_id"], r["trial"]) for r in records) ==
              Counter((task, trial) for task in range(50) for trial in range(trials)),
              "Unexpected archive coverage")
        for record in sorted(records, key=lambda r: (r["task_id"], r["trial"])):
            actions = record["info"]["task"]["actions"]
            if not any(a["name"] == "book_reservation" for a in actions):
                continue
            key = json.dumps(actions, sort_keys=True)
            if key not in references:
                references[key] = reference(actions, snapshot, tools)
            cohort, expected = references[key]
            actual, recorded, events, handoff, reproduced = replay(record["traj"], snapshot, tools)
            # Grader metadata is read after replay. Reward is never a checker input.
            info = record["info"].get("reward_info")
            grading = "none" if not info else "state" if "r_actions" in info["info"] else "output"
            profile = None
            if cohort == "single" and info and reproduced:
                profile = compare_profile(expected, actual, users)
            rows.append(dict(source=source, task=record["task_id"], trial=record["trial"],
                             cohort=cohort, expected=fares(expected), actual=fares(actual),
                             recorded=recorded, complete=bool(info), reproduced=reproduced,
                             handoff=handoff, grading=grading, reward=record["reward"],
                             sameJourney=bool(actual) and len(expected) == 1 and
                             all(identity(r) == identity(expected[0]) for r in actual),
                             profileAgreement=profile, events=events))
    return dict(commit=PINS["commit"], currency="USD", scanned=scanned, rows=rows)


def serialize(report):
    # One row per trial for a readable diff.
    header = {k: v for k, v in report.items() if k != "rows"}
    records = ",\n".join("    " + json.dumps(row, separators=(",", ":")) for row in report["rows"])
    return json.dumps(header, indent=2)[:-2] + ',\n  "rows": [\n' + records + '\n  ]\n}\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="Local checkout of Sierra's pinned tau-bench release")
    parser.add_argument("--write", action="store_true", help="Refresh the sanitized offline evidence")
    args = parser.parse_args()
    try:
        report = build(args.checkout)
        text = serialize(report)
        if args.write:
            OUTPUT.write_text(text, encoding="utf-8")
        else:
            check(OUTPUT.read_text(encoding="utf-8") == text, "Evidence differs from fresh replay")
    except (OSError, ValueError, TypeError, IndexError, KeyError) as exc:
        # Keep raw tool arguments and replies out of diagnostics.
        parser.error(str(exc) if type(exc) is ValueError else "Check the pinned source and its data format")
    rows = report["rows"]
    print(f"{report['scanned']} archived trials | {len(rows)} with reference bookings | "
          f"{sum(r['reproduced'] for r in rows)} reproduced | "
          f"{sum(r['complete'] and r['reproduced'] for r in rows)} graded and reproduced")


if __name__ == "__main__":
    main()
