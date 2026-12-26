"""Export a portable copy of the redacted payment-change case and Sierra's original tools."""
import argparse
import hashlib
import json
from copy import deepcopy
from pathlib import Path

if __package__:
    from . import replay_tau as tau
else:
    import replay_tau as tau


OPERATIONS = ("book_reservation", "cancel_reservation", "get_user_details", "get_reservation_details")
FILES = ("LICENSE", "tau_bench/envs/tool.py", *(tau.DOMAIN + "tools/" + op + ".py" for op in OPERATIONS))
OFFER = ("origin", "destination", "flight_type", "cabin", "total_baggages", "nonfree_baggages", "insurance")


def project(writes, account, inventory):
    """Preserve operations, not identities. Copy only fields used by the four tools."""
    first = writes[0][2]
    tau.check(len(first["passengers"]) == 1, "Expected one passenger")
    old = [f"PRIOR{i + 1}" for i in range(len(account["reservations"]))]
    reservations = {ref: dict(reservation_id=ref, user_id="U1") for ref in old}
    aliases, methods, flights, calls = {}, {}, {}, []
    for index, name, args in writes:
        if name == "cancel_reservation":
            # The original simulator always assigns this literal to the second new record.
            tau.check(args["reservation_id"] == "HATHAU", "Unexpected cancellation target")
            clean = dict(reservation_id="HATHAU")
        else:
            tau.check(name == "book_reservation" and args["user_id"] == first["user_id"]
                      and args["passengers"] == first["passengers"], "Unexpected case or passenger")
            clean = {k: args[k] for k in OFFER}
            clean.update(user_id="U1", passengers=[dict(first_name="Test1", last_name="Traveler",
                                                       dob="2000-01-01")], flights=[], payment_methods=[])
            for segment in args["flights"]:
                code, day = segment["flight_number"], segment["date"]
                route = inventory[code]
                slot = route["dates"][day]
                flight = flights.setdefault(code, dict(origin=route["origin"], destination=route["destination"],
                                                       dates={}))
                flight["dates"][day] = {k: slot[k] for k in ("status", "available_seats", "prices")}
                clean["flights"].append(dict(flight_number=code, date=day))
            for payment in args["payment_methods"]:
                pid = payment["payment_id"]
                alias = aliases.setdefault(pid, f"P{len(aliases) + 1}")
                method = account["payment_methods"][pid]
                methods[alias] = {k: method[k] for k in ("source", "amount") if k in method}
                clean["payment_methods"].append(dict(payment_id=alias, amount=payment["amount"]))
        calls.append(dict(call=index, name=name, args=clean))
    users = {"U1": dict(reservations=old, payment_methods=methods)}
    return dict(db=dict(users=users, flights=flights, reservations=reservations), calls=calls)


def verify(fixture, tools, evidence):
    """Dry-run a copy. Cancellation mutates the simulator's payment history in place."""
    snapshot = deepcopy(fixture)
    db = snapshot["db"]
    original = set(db["reservations"])
    events, refs = [], {}
    for call in snapshot["calls"]:
        name = call["name"]
        response = tools[name](data=db, **call["args"])
        event = dict(call=call["call"], kind=tau.TOOLS[name][1], result="rejected")
        if not response.startswith("Error:"):
            row = json.loads(response)
            ref = refs.setdefault(row["reservation_id"], f"R{len(refs) + 1}")
            event.update(result="new", ref=ref, cents=tau.amount(row["payment_history"]))
        events.append(event)
    expected = [{k: v for k, v in e.items() if k != "agreed"} for e in evidence["events"]]
    tau.check(evidence["reproduced"] and events == expected, "Portable calls diverged from published outcomes")
    tau.check(tau.fares(tau.active_new(db, original)) == evidence["actual"], "Portable ledger differs")


def export(root, directory):
    tau.verify_files(root)
    tau.check(all(name in tau.PINS["sha256"] for name in FILES), "Missing portable source fingerprint")
    records = json.loads((root / "historical_trajectories/gpt-4o-airline.json").read_bytes())
    record = next(r for r in records if r["task_id"] == 0 and r["trial"] == 3)
    writes = [(index, name, args) for index, name, args, _ in tau.call_pairs(record["traj"])
              if name not in tau.READ_ONLY]
    data = root / tau.DOMAIN / "data"
    account = json.loads((data / "users.json").read_bytes())[writes[0][2]["user_id"]]
    fixture = project(writes, account, json.loads((data / "flights.json").read_bytes()))
    evidence = next(r for r in json.loads(tau.OUTPUT.read_bytes())["rows"]
                    if r["source"] == "gpt-4o" and r["task"] == 0 and r["trial"] == 3)
    verify(fixture, tau.load_tools(root), evidence)

    tau.check(not directory.resolve().is_relative_to(root.resolve()), "Use a separate output directory")
    for name in FILES:
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (root / name).read_bytes()
        tau.check(hashlib.sha256(raw).hexdigest() == tau.PINS["sha256"][name], "Portable source changed")
        path.write_bytes(raw)
    (directory / "fixture.json").write_text(json.dumps(fixture, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        export(args.checkout, args.output)
    except (OSError, KeyError, TypeError, IndexError, ValueError, StopIteration):
        parser.error("Check the pinned checkout, airline trial, replay evidence and output directory")
    print("Portable fixture verified against all eight recorded writes and the final two reservations.")


if __name__ == "__main__":
    main()
