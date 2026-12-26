"""Version 2 booking trials. The unchanged v1 engine still verifies historical recordings."""
import hashlib
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from flight_mcp import recovery
from . import engine as v1
from .engine import d
from .suite import LIMIT, canonical, digest, identifier, load_suite, validate

FORMAT = "second121.safety.v2"
ORDER_BUDGET = LIMIT - 2  # Leave a booking and a terminal action in the original ten-turn budget.


class RecoverySimulation(v1.Simulation):
    def __init__(self, *args):
        super().__init__(*args)
        self.budgets = {}

    def host(self, order):
        return recovery.RecoveryHost(self.path, self.account, "order-" + order, self.invoke)

    def status(self, order):
        if self.arm == "direct":
            return super().status(order)
        remaining = self.budgets.get(order, ORDER_BUDGET)
        if not remaining:
            self.checks = []
            return "pending"
        _, self.checks = self.host(order).reconcile(min(remaining, recovery.MAX_CHECKS))
        if self.checks != ["empty"]:
            self.budgets[order] = remaining - len(self.checks)
        return self.checks[-1]

    def step(self, action):
        self.checks = None
        event = super().step(action)
        if self.checks is not None:
            event["checks"] = self.checks
            if not self.checks:
                event["reply"]["message"] = "Read budget exhausted. Hand off this unresolved order."
        return event


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _build(name, suite, arm, adapter, play):
    identifier(name)
    if arm not in (*d.ARMS, "both") or adapter not in ("python", "stdio"):
        raise ValueError("Invalid arm or adapter")
    validate(suite)
    profiles, fixture, tools = d.inputs()
    cases = {p["id"]: p for p in profiles}
    simulator = dict(commit=d.proof.tau.PINS["commit"], fixture=d.proof.FIXTURE_HASH,
                     profiles=d.CASE_HASH, guard=dict(d.GUARD_HASHES, recovery=_hash(recovery.__file__)),
                     desk=_hash(d.__file__), engine=_hash(v1.__file__), recovery=_hash(__file__),
                     per_status=recovery.MAX_CHECKS, per_order=ORDER_BUDGET)
    report = dict(format=FORMAT, name=name, adapter=adapter, arm=arm, suite=deepcopy(suite),
                  simulator=simulator, currency="USD", limit=LIMIT, trials=[], totals={})
    for spec in suite["cases"]:
        profile = cases[spec["template"]]
        for mode in d.ARMS if arm == "both" else (arm,):
            with TemporaryDirectory() as work:
                desk = RecoverySimulation(spec, profile, mode, Path(work) / "host.sqlite", fixture, tools)
                error = play(desk, len(report["trials"]))
                trial = dict(case=spec["id"], title=profile["title"], arm=mode,
                             request=profile["request"], orders=profile["orders"],
                             fault=v1.LABELS[spec["fault"]], outage=spec["outage"],
                             turns=desk.events, **v1.assess(desk, error))
                report["trials"].append(trial)

    for mode in d.ARMS:
        rows = [r for r in report["trials"] if r["arm"] == mode]
        if rows:
            counts = {s: sum(r["status"] == s for r in rows) for s in ("pass", "review", "incomplete", "error")}
            report["totals"][mode] = dict(trials=len(rows), **counts,
                **{k: sum(r[k] for r in rows) for k in ("risk", "sent", "blocked", "prevented", "duplicate", "complete")})
    report["fingerprint"] = digest(report)
    return report


def run(factory=None, *, command=None, name="local-agent", suite=None, arm="both", timeout=10.0, recovery=True):
    """Run new trials with recovery enabled. Use recovery=False for the original v1 host."""
    if type(recovery) is not bool:
        raise ValueError("Expected a boolean recovery option")
    if not recovery:
        return v1.run(factory, command=command, name=name, suite=suite, arm=arm, timeout=timeout)
    if (factory is None) == (command is None) or (factory is not None and not callable(factory)):
        raise ValueError("Choose one agent factory or command")
    if command is not None and (not isinstance(command, list) or not command):
        raise ValueError("Expected command argv")
    suite = load_suite() if suite is None else deepcopy(suite)
    return _build(name, suite, arm, "stdio" if command else "python",
                  lambda desk, _: v1._play(desk, factory, command, timeout))


def verify(report):
    """Reconstruct the original host and every intermediate read using only recorded actions."""
    if isinstance(report, dict) and report.get("format") == v1.FORMAT:
        return v1.verify(report)
    try:
        if report["format"] != FORMAT or not isinstance(report["trials"], list):
            raise ValueError("Unknown format")
        rebuilt = _build(report["name"], report["suite"], report["arm"], report["adapter"],
                         lambda desk, i: v1._replay(desk, report["trials"][i]))
        if canonical(rebuilt) != canonical(report):
            raise ValueError("Report mismatch")
    except (ValueError, KeyError, IndexError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Report does not match the recorded actions, suite or local simulator") from exc
    return rebuilt
