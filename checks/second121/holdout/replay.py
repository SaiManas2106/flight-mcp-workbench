"""Reproduce the task-disjoint study using the first study's pinned τ² inputs."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent / "study"
sys.dont_write_bytecode = True
sys.path.insert(0, str(STUDY))
from replay_tau2 import BOOK, CANCEL, PINS, DATA, READ, load_sources, simulator, pairs, require, cents

TASKS = {0, 1, 3, 4, 5, 6, 10, 13, 26, 28, 31, 34, 36, 41, 43, 45, 46, 47, 48, 49}
WRITE = {BOOK, CANCEL, "send_certificate", "update_reservation_flights",
         "update_reservation_baggages", "update_reservation_passengers"}


def replay(writes, original, fresh):
    if not writes:
        return [], 0
    sim = fresh()
    events, receipts, aliases = [], {}, {}
    old = set(original.reservations)
    for index, call, reply in writes:
        name = call["name"]
        require(name in WRITE, "Unknown operation")
        try:
            result = getattr(sim, name)(**call["arguments"])
        except ValueError as exc:
            require(reply["error"] and reply["content"] == f"Error: {exc}", "Rejected reply mismatch")
            if name in {BOOK, CANCEL}:
                events.append([index, "reject-book" if name == BOOK else "reject-cancel"])
            continue
        require(not reply["error"], "Unexpected success")
        if name == "send_certificate":
            require(reply["content"] == result, "Certificate reply mismatch")
            continue
        require(result.model_dump() == json.loads(reply["content"]), "Write mismatch")
        rid = result.reservation_id
        receipts[rid] = result.model_dump()
        if name == BOOK:
            require(rid not in old and rid not in aliases and result.status is None, "Reused reservation")
            aliases[rid] = f"N{len(aliases.keys() - old) + 1}"
            events.append([index, "book", aliases[rid], cents(result)])
        if name == CANCEL:
            require(result.status == "cancelled" and rid == call["arguments"]["reservation_id"],
                    "Cancellation mismatch")
            if rid in old:
                require(original.reservations[rid].status is None, "Previously cancelled")
                if rid not in aliases:
                    aliases[rid] = f"P{1 + len(old.intersection(aliases))}"
            events.append([index, "cancel", aliases[rid]])
    changes = {key: item.model_dump() for key, item in sim.db.reservations.items()
               if item != original.reservations.get(key)}
    require(changes == receipts and old <= sim.db.reservations.keys(), "Final state mismatch")
    prior = sum(k in old and value["status"] == "cancelled" for k, value in changes.items())
    return events, prior


def run(root):
    require(hashlib.sha256((HERE / "plan.md").read_bytes()).hexdigest() ==
            "c2712d94ce9c8a02e759757d3ffeb826842209c3cd8b49da7266b81829fa88d0", "Design changed")
    sources = load_sources(root)
    Database, Tools = simulator(sources)
    original = Database.model_validate_json(sources[DATA])

    def fresh():
        return Tools(Database.model_validate_json(sources[DATA]))

    rows = []
    for path, data in sources.items():
        if "/results/final/" not in path:
            continue
        archive = json.loads(data)
        model = archive["info"]["agent_info"]["llm"]
        eligible = {int(t["id"]) for t in archive["tasks"] if t["initial_state"] is None and
                    all(a["name"] in READ for a in t["evaluation_criteria"]["actions"])}
        require(eligible == TASKS, "Task cohort changed")
        for r in sorted(archive["simulations"], key=lambda s: (int(s["task_id"]), s["trial"])):
            task = int(r["task_id"])
            if task not in TASKS:
                continue
            require(r["termination_reason"] == "user_stop", "Interrupted session")
            writes = [(n, a, b) for n, a, b in pairs(r["messages"]) if a["name"] not in READ]
            try:
                events, prior = replay(writes, original, fresh)
            except RuntimeError as err:
                print(model, task, r["trial"], str(err), file=sys.stderr)
                events, prior = None, None
            rows.append(dict(model=model, task=task, trial=r["trial"], writes=len(writes),
                             events=events, priorCancelled=prior,
                             dbMatch=r["reward_info"]["db_check"]["db_match"]))
    return {"commit": PINS["commit"], "rows": rows}


if __name__ == "__main__":
    try:
        report = run(Path(sys.argv[1]))
    except Exception:
        sys.exit("Check pinned inputs and write formats. Raw data omitted.")
    lines = [json.dumps(row, separators=(",", ":")) for row in report.pop("rows")]
    text = json.dumps(report, indent=2)[:-2] + ',\n  "rows": [\n    ' + ',\n    '.join(lines) + '\n  ]\n}\n'
    fixture = HERE / "holdout.json"
    if sys.argv[2:] == ["--write"]:
        fixture.write_text(text, encoding="utf-8")
    elif fixture.read_text(encoding="utf-8") != text:
        sys.exit("Replay differs from checked-in record")
    print(f"{len(lines)} held-out sessions")
