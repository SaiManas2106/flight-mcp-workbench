"""Re-run the published τ² airline writes with the original synthetic simulator."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
PINS = json.loads((ROOT / "tau2_pins.json").read_bytes())
OUTPUT = ROOT / "tau2.json"
SOURCE = "src/tau2/domains/airline/"
DATA = "data/tau2/domains/airline/db.json"
BOOK, CANCEL = "book_reservation", "cancel_reservation"
READ = {"get_reservation_details", "get_user_details", "search_direct_flight",
        "search_onestop_flight", "list_all_airports", "get_flight_status",
        "calculate", "transfer_to_human_agents"}
TASKS = {"8", "20", "24", "25", "35"}


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def load_sources(checkout):
    sources = {}
    for path, digest in PINS["sha256"].items():
        raw = (checkout / path).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == digest, f"Source mismatch in {path}")
        sources[path] = raw
    return sources


def simulator(sources):
    # Load only the two fingerprinted modules. Skip the agent API, logging,
    # telemetry and tool registration. Keep the models and writes unmodified.
    class Toolkit:
        def __init__(self, db):
            self.db = db

    def discard(*args):
        pass

    names = ("tau2.domains.airline.data_model", "tau2.domains.airline.tools")
    models, methods = map(ModuleType, names)
    modules = {
        "tau2.domains.airline.utils": SimpleNamespace(AIRLINE_DB_PATH=None),
        "tau2.environment.db": SimpleNamespace(DB=BaseModel),
        "tau2.environment.toolkit": SimpleNamespace(
            ToolKitBase=Toolkit, ToolType=SimpleNamespace(READ=1, WRITE=2, GENERIC=3),
            is_tool=lambda _: lambda func: func),
        "loguru": SimpleNamespace(logger=SimpleNamespace(debug=discard, warning=discard, info=discard)),
        models.__name__: models,
        methods.__name__: methods,
    }
    with patch.dict(sys.modules, modules):
        for module in (models, methods):
            path = SOURCE + module.__name__.split(".")[-1] + ".py"
            exec(compile(sources[path], path, "exec", dont_inherit=True), vars(module))
    return models.FlightDB, methods.AirlineTools


def pairs(messages):
    pending, index = {}, 0
    for message in messages:
        if message["role"] == "tool":
            require(message["id"] in pending and message["requestor"] == "assistant", "Orphan receipt")
            key = next(iter(pending))
            require(key == message["id"], "Out-of-order receipt")
            yield *pending.pop(key), message
            continue
        require(not pending, "Missing response")
        for call in message.get("tool_calls") or []:
            require(message["role"] == call["requestor"] == "assistant" and call["id"] not in pending,
                    "Invalid call sequence")
            index += 1
            pending[call["id"]] = (index, call)
    require(not pending, "Incomplete session")


def cents(record):
    amounts = [p.amount for p in record.payment_history]
    require(amounts and all(type(a) in (float, int) and a == int(a) for a in amounts),
            "Expected whole US dollars")
    return sum(map(int, amounts)) * 100


def play(sim, original, messages):
    old = set(original.reservations)
    aliases, events, receipts = {}, [], {}
    handoff = False
    for n, call, reply in pairs(messages):
        name = call["name"]
        if name in READ:
            handoff |= name == "transfer_to_human_agents"
            continue
        require(name in {BOOK, CANCEL}, "Unexpected write")
        try:
            op = sim.book_reservation if name == BOOK else sim.cancel_reservation
            result = op(**call["arguments"])
        except ValueError as exc:
            require(reply["error"] and reply["content"] == f"Error: {exc}", "Rejected reply mismatch")
            events.append([n, "reject-book" if name == BOOK else "reject-cancel"])
            continue
        require(not reply["error"] and result.model_dump() == json.loads(reply["content"]),
                "Write did not reproduce")
        rid = result.reservation_id
        receipts[rid] = result.model_dump()
        if name == BOOK:
            require(rid not in old and rid not in aliases and result.status is None, "Reused booking")
            aliases[rid] = f"N{len(aliases.keys() - old) + 1}"
            events.append([n, "book", aliases[rid], cents(result)])
        else:
            require(result.status == "cancelled" and rid == call["arguments"]["reservation_id"],
                    "Cancellation mismatch")
            if rid in old:
                require(original.reservations[rid].status is None, "Already cancelled before trial")
                if rid not in aliases:
                    aliases[rid] = f"P{1 + len(old.intersection(aliases))}"
            events.append([n, "cancel", aliases[rid]])
    changes = {key: item.model_dump() for key, item in sim.db.reservations.items()
               if item != original.reservations.get(key)}
    require(changes == receipts and old <= sim.db.reservations.keys(), "Final state mismatch")
    actual = sorted(cents(r) for k, r in sim.db.reservations.items() if k not in old and r.status is None)
    prior = sum(k in old and value["status"] == "cancelled" for k, value in changes.items())
    return dict(events=events, actual=actual, priorCancelled=prior, handoff=handoff)


def check_example(messages, ref):
    """Check all public example details without exporting passenger fields."""
    calls = {index: (call, reply) for index, call, reply in pairs(messages)}
    old, new = (json.loads(calls[n][1]["content"]) for n in (3, 6))
    require(old["status"] == "cancelled" and len(old["passengers"]) == 2 and
            (old["origin"], old["destination"]) == ("JFK", "MCO"), "Example cancellation changed")
    require((new["origin"], new["destination"]) == ("JFK", "SFO"), "Example route changed")
    args = calls[6][0]["arguments"]
    require({k for k in ref.keys() | args.keys() if ref.get(k) != args.get(k)} == {"passengers"} and
            len(args["passengers"]) == len(ref["passengers"]) == 1, "Example fields changed")
    left, right = args["passengers"][0], ref["passengers"][0]
    require({k for k in left.keys() | right.keys() if left.get(k) != right.get(k)} == {"dob"},
            "Example discrepancy changed")


def run(checkout):
    sources = load_sources(checkout)
    Database, Tools = simulator(sources)
    original = Database.model_validate_json(sources[DATA])

    def fresh():
        return Tools(Database.model_validate_json(sources[DATA]))

    rows, scanned = [], 0
    for path, data in sources.items():
        if "/results/final/" not in path:
            continue
        archive = json.loads(data)
        model = archive["info"]["agent_info"]["llm"]
        require(Path(path).name.startswith(model + "_airline_"), "Archive metadata mismatch")
        refs, arguments = {}, {}
        for task in archive["tasks"]:
            actions = task["evaluation_criteria"]["actions"] or []
            writes = [a for a in actions if a["name"] not in READ]
            if [a["name"] for a in writes] == [BOOK]:
                require(task["initial_state"] is None, "Unexpected initial state")
                receipt = fresh().book_reservation(**writes[0]["arguments"])
                refs[task["id"]] = cents(receipt)
                arguments[task["id"]] = writes[0]["arguments"]
        sims = archive["simulations"]
        require(set(refs) == TASKS and Counter((r["task_id"], r["trial"]) for r in sims) ==
                Counter((str(t), i) for t in range(50) for i in range(4)), "Unexpected coverage")
        scanned += len(sims)
        for r in sorted(sims, key=lambda x: (int(x["task_id"]), x["trial"])):
            task = r["task_id"]
            if task not in refs:
                continue
            require(r["termination_reason"] == "user_stop", "Interrupted session")
            outcome = play(fresh(), original, r["messages"])
            if (model, task, r["trial"]) == ("claude-3-7-sonnet-20250219", "35", 0):
                check_example(r["messages"], arguments[task])
            rows.append(dict(model=model, task=int(task), trial=r["trial"], expected=[refs[task]],
                             **outcome, dbMatch=r["reward_info"]["db_check"]["db_match"]))
    return {"commit": PINS["commit"], "currency": "USD", "scanned": scanned, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    try:
        report = run(args.checkout)
        rows = report.pop("rows")
        lines = [json.dumps(row, separators=(",", ":")) for row in rows]
        text = json.dumps(report, indent=2)[:-2] + ',\n  "rows": [\n    ' + ',\n    '.join(lines) + '\n  ]\n}\n'
        if args.write:
            OUTPUT.write_text(text, encoding="utf-8")
        else:
            require(OUTPUT.read_text(encoding="utf-8") == text, "Fresh simulation differs")
    except RuntimeError as exc:
        parser.error(str(exc))
    except Exception:
        parser.error("Check the pinned source files and runtime. Raw receipts omitted.")
    print(f"{report['scanned']} archived | {len(rows)} selected | "
          f"{sum(len(row['events']) for row in rows)} write replies reproduced")


if __name__ == "__main__":
    main()
