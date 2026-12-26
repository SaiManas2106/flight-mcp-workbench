"""Replay the two services against their checked-in seller records."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def run(folder, *args):
    cwd = ROOT / folder
    env = dict(os.environ, PYTHONPATH=str(cwd), PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONOPTIMIZE", None)
    cmd = [sys.executable, "-B"]
    result = subprocess.run(cmd + ["-c", "import flight_mcp;print(flight_mcp.__file__)"],
                            cwd=cwd, env=env, capture_output=True, text=True, check=True)
    if Path(result.stdout.strip()).resolve().parent != cwd / "flight_mcp":
        raise RuntimeError("Wrong service import")
    result = subprocess.run(cmd + list(args), cwd=cwd, env=env,
                            capture_output=True, text=True, timeout=220)
    if result.returncode:
        raise RuntimeError(result.stdout[-1500:] + result.stderr[-1500:])
    return result.stdout


def check(folder, script, name, *args):
    actual = json.loads(run(folder, script, *args))
    expected = ROOT / "recovery" / "evidence" / name
    if actual != json.loads(expected.read_text(encoding="utf-8")):
        raise RuntimeError("Unexpected result for " + name)
    return actual


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without optimization.")
    info = run("original", "-m", "pytest", "-q", "-p", "no:cacheprovider")
    if "44 passed" not in info:
        raise RuntimeError(info)
    print(info.strip(), flush=True)
    print("Allow about 125 seconds for both quote expiries on loopback.", flush=True)
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(check, "original", "transport.py", "before.json")
        b = pool.submit(check, "recovery", "scripts/second_121_mcp.py", "mcp.json")
        control = check("recovery", "scripts/prove_purchases.py", "separate.json", "--json")
        old, new = a.result(), b.result()
    def receipts(rows, name):
        return next(r for r in rows if r["case"] == name)["reservations"]
    if (receipts(old, "reply_lost"), receipts(new, "reply_lost"),
        receipts(old, "never_arrived"), receipts(new, "never_arrived"),
        [(r["trip_id"],r["reservations"]) for r in control]) != (
        [18000, 18300], [18000], [18300], [18300],
        [("primary",[18000]),("second",[18300])]):
        raise RuntimeError("Reservation check failed")
    print("One request, reply lost      old EUR 180 + 183    recovered EUR 180")
    print("One request, never arrived   old EUR 183          recovered EUR 183")
    print("Two requests, separate control                     EUR 180 + 183")
    print("All recordings match. All purchases are simulated.")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write("""
### Second 121 · The airline’s records

44 tests passed on the original code. The additional lost-confirmation test reproduced the duplicate.

| What the buyer asked for | Original | Recovery |
| --- | ---: | ---: |
| One ticket, seller saved it but the reply was lost | €180 + €183 | €180 |
| One ticket, first request never reached seller | €183 | €183 |
| Two separate orders | Separate control | €180 + €183 |

Both MCP versions waited for real fare expiry against simulated airlines. The two-order control used a test clock.
No real tickets or payments.
""")

