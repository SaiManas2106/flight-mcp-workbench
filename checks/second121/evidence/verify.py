"""Run the repository's original checkout and the recovery implementation side by side."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parents[2]
RECOVERY = HERE / "recovery"


def run(cwd, *args, expected=0):
    # The same package name exists in both implementations. Verify the import
    # before allowing a client to start a server in this working directory.
    env = dict(os.environ, PYTHONPATH=str(cwd), PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONOPTIMIZE", None)
    cmd = [sys.executable, "-B"]
    origin = subprocess.check_output(
        cmd + ["-c", "import flight_mcp; print(flight_mcp.__file__)"],
        cwd=cwd, env=env, text=True,
    )
    if Path(origin.strip()).resolve().parent != cwd / "flight_mcp":
        raise RuntimeError(f"Wrong service import for {cwd.name}")
    result = subprocess.run(cmd + list(args), cwd=cwd, env=env, capture_output=True,
                            text=True, timeout=240)
    if result.returncode != expected:
        raise RuntimeError(f"{args[0]} returned {result.returncode}, expected {expected}\n"
                           + result.stdout[-1500:] + result.stderr[-1500:])
    return result.stdout


def replay(cwd, script, name, *args):
    actual = json.loads(run(cwd, script, *args))
    expected = json.loads((RECOVERY / "evidence" / name).read_text(encoding="utf-8"))
    if actual != expected:
        raise RuntimeError(f"Seller records differ from {name}")
    return actual


def check_identity():
    control = HERE / "identity" / "check.py"
    print(run(RECOVERY, control).strip(), flush=True)
    # A crash can also exit 1. Require the precise changed-order failure and receipts.
    broken = json.loads(run(RECOVERY, control, "--mutate", expected=1))
    row = json.loads(control.with_name("results.json").read_text(encoding="utf-8"))["changed_id_on_retry"]
    if (broken != {"changed_id_on_retry": row} or row["total_cents"] != 36300
            or row["findings"] != ["RETRY_CHANGED_ORDER", "EXTRA_TICKET", "UNRECOVERED_RECEIPT"]):
        raise RuntimeError("The deliberately broken retry did not produce the expected findings")
    print("Broken caller rejected with exit 1 and all three findings.", flush=True)


def check_original(xml):
    print(run(ORIGINAL, "-m", "pytest", "-q", "-p", "no:cacheprovider",
              f"--junitxml={xml}").strip(), flush=True)
    cases = ElementTree.parse(xml).findall(".//testcase")
    if len(cases) < 44 or any(case.find(tag) is not None for case in cases
                              for tag in ("failure", "error", "skipped")):
        raise RuntimeError("Expected the full original suite with no skips or failures")
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junitxml", type=Path, help="Keep the original pytest report")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        count = check_original(args.junitxml.resolve() if args.junitxml else Path(temp) / "tests.xml")

    print("Waiting for both 120-second offers to expire on loopback.", flush=True)
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(replay, ORIGINAL, HERE / "transport.py", "before.json")
        b = pool.submit(replay, RECOVERY, "scripts/second_121_mcp.py", "mcp.json")
        control = replay(RECOVERY, "scripts/prove_purchases.py", "separate.json", "--json")
        check_identity()
        old, new = a.result(), b.result()

    def receipts(rows, name):
        return next(r for r in rows if r["case"] == name)["reservations"]

    if (receipts(old, "reply_lost"), receipts(new, "reply_lost"),
        receipts(old, "never_arrived"), receipts(new, "never_arrived"),
        [(r["trip_id"], r["reservations"]) for r in control]) != (
        [18000, 18300], [18000], [18300], [18300],
        [("primary", [18000]), ("second", [18300])]):
        raise RuntimeError("Unexpected reservation counts or amounts")

    summary = f"""### Second 121 · One request, two tickets

The original Python checkout passed **{count} tests**. A new lost-reply test reproduced the duplicate.

| Buyer request | Original service | Recovery service |
| --- | ---: | ---: |
| One ticket, saved but the reply was lost | €180 + €183 = €363 | €180 |
| One ticket, first attempt never arrived | €183 | €183 with fresh approval |
| Two separate orders | Separate control | €180 + €183 = €363 |

Six controls passed. Changing the order ID on retry recreated the duplicate and the checker rejected it with exit 1.
The buyer's instruction must retain its ID across retries.

Both services waited for the offer to expire. The two-order and identity controls used test clocks.
All transactions were simulated.
"""
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(summary)


if __name__ == "__main__":
    main()
