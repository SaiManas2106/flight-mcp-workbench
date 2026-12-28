"""Run the frozen Second 121 approval module against a fresh local Vendure shop."""
import argparse
import json
import multiprocessing as mp
from pathlib import Path
import random
import time

from bridge import adapter, provision, worker, EXIT_BEFORE, EXIT_AFTER
from second121.approvals import record_approval, ApprovedPurchase
from dataclasses import replace
from continuation import record_renewal, ledger
from shopper import require, terms, PRICE
from store import shop, read_store
from verify import check, observe, provenance, read_windows, summary

# Expected outcomes are checked by the parent only. No worker gets a verdict.
SCENARIOS = (
    "race", "restart", "parallel", "repeat", "overtake", "buyers", "unpaid", "twins",
    "late", "inflight", "lost", "declined", "uncertain"
)
CTX = mp.get_context("spawn")


def guests(trial):
    return [trial + "-a", trial + "-b"] if trial.endswith("-buyers") else [trial + "-a"]


class Trial:
    def __init__(self, path, run, case, rng):
        self.path, self.rng = path, rng
        self.name = f"r{run}-{case}"
        self.case = case
        self.customers = guests(self.name)
        self.trace, self.actions, self.children = [], [], []
        self.wave_index = 0
        self.sync = []
        self.renewals, self.snapshots = [], []

    def approve(self, purchase, buyer=0):
        customer = self.customers[buyer]
        action = self.name + "-choice-" + str(len(self.actions)+1)
        order = terms(customer, purchase)
        # One distinct synthetic buyer event. The caller, not the shopper, chooses it.
        if self.case in SCENARIOS:
            def never(req):
                raise AssertionError("Approval must not contact the supplier")
            record_approval(adapter(self.path, never, never), action, order)
        self.actions.append(dict(action=action, buyer=customer, purchase=purchase,
                                 cents=order.cents, ns=time.monotonic_ns()))
        return self.actions[-1]

    def task(self, choice, mode="submit", *, label=None, cents=PRICE, fault=None):
        return dict(buyer=choice["buyer"], action=choice["action"], mode=mode,
                    proposal=label or choice["purchase"], cents=cents, fault=fault)

    def launch(self, tasks, *, payments=0, hold=False):
        self.wave_index += 1
        self.rng.shuffle(tasks)
        start = CTX.Barrier(len(tasks))
        gate = CTX.Barrier(payments) if payments else None
        held = CTX.Event() if hold else None
        release = CTX.Event() if hold else None
        # Spawned processes must open the named synchronization objects before
        # the parent can dispose of them. Hold these through every join.
        self.sync.append((start, gate, held, release))
        workers = []
        for i, task in enumerate(tasks):
            label = f"{self.name}-w{self.wave_index}-{i}"
            task = dict(task, label=label, wave=self.wave_index)
            child = CTX.Process(target=worker, args=(self.path,task,start,gate,held,release))
            child.start()
            self.children.append(child)
            workers.append((child,task))
        if hold:
            require(held.wait(35), "Checkout did not reach the pre-payment boundary")
        return workers, release

    def join(self, workers):
        deadline = time.monotonic()+80
        for child, task in workers:
            child.join(max(0,deadline-time.monotonic()))
            expected = {"before":EXIT_BEFORE,"after":EXIT_AFTER}.get(task["fault"],0)
            require(child.exitcode == expected,
                    f"{task['label']} exit {child.exitcode}, expected {expected}")
            path = self.path / (task["label"] + ".json")
            record = json.loads(path.read_text())
            record["exit"] = child.exitcode
            self.trace.append(record)

    def wave(self, *tasks, payments=0):
        workers, _ = self.launch(list(tasks), payments=payments)
        self.join(workers)

    def run(self):
        try:
            self.exercise()
        finally:
            for proc in self.children:
                if proc.is_alive():
                    proc.terminate()
                    proc.join(5)
                proc.close()
        rows = observe(self.path, self.customers)
        labels = {w["label"] for w in self.trace}
        timings = [w for w in read_windows(self.path) if w["label"] in labels]
        # Clocks have separate zero points. Compare only readings from the same clock.
        stamps = self.actions + self.renewals + self.snapshots + [e for w in self.trace for e in w["events"]]
        base = min(t["ns"] for t in stamps)
        for t in stamps:
            t["ns"] -= base
        if timings:
            base = min(w["start"] for w in timings)
            for w in timings:
                w["start"] -= base
                w["end"] -= base
        return dict(name=self.name, case=self.case, approvals=self.actions, orders=rows,
                    renewals=self.renewals, snapshots=self.snapshots, permits=self.history(),
                    workers=sorted(self.trace,key=lambda w:w["label"]), payments_http=timings)

    def history(self):
        with ledger(self.path) as db:
            return [dict(row) for c in self.customers for row in db.execute("""
                SELECT h.cart,h.event,h.generation FROM history h
                JOIN permits p USING(cart) WHERE p.buyer=? ORDER BY h.seq""",(c,))]

    def snapshot(self):
        self.snapshots.append(dict(ns=time.monotonic_ns(),orders=observe(self.path,self.customers),
                                   permits=self.history()))

    def consent(self, choice, *, cents=PRICE, accepted=True):
        # A separate, scripted buyer decision, made only after the closure check.
        event=self.name+"-consent-"+str(len(self.renewals)+1)
        def never(req):
            raise AssertionError("Approval must not contact the supplier")
        host=ApprovedPurchase(adapter(self.path,never,never),choice["buyer"],choice["action"])
        approved=replace(terms(choice["buyer"],choice["purchase"]),cents=cents)
        issued=accepted and record_renewal(self.path,host,event,approved)
        self.renewals.append(dict(event=event,action=choice["action"],cents=cents,
                                  accepted=accepted,issued=issued,ns=time.monotonic_ns()))
        return event

    def delayed(self,a):
        pause="before" if self.case=="late" else "after"
        jobs,_=self.launch([dict(self.task(a),pause=pause)])
        label=jobs[0][1]["label"]
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            cartfile=self.path/(label+".cart")
            if cartfile.exists() and cartfile.stat().st_size:
                cart=int(cartfile.read_text())
                if (self.path/f"{cart}-{pause}.held").exists():
                    break
            time.sleep(.01)
        else:
            raise TimeoutError("Payment did not reach test latch")
        try:
            self.wave(self.task(a,"close"),self.task(a),self.task(a,label="B"))
            self.snapshot()
        finally:
            (self.path/f"{cart}-{pause}.release").touch()
        self.join(jobs)
        if self.case=="late":
            self.snapshot()
            event=self.consent(a)
            self.wave(dict(self.task(a,"continue"),event=event))
        self.wave(self.task(a,"recover"))

    def exercise(self):
        task, wave = self.task, self.wave
        a = self.approve("A")
        if self.case in ("late","inflight"):
            self.delayed(a)
        elif self.case == "race":
            wave(*(task(a) for _ in range(8)))
        elif self.case == "restart":
            wave(task(a,fault="after"))
            wave(task(a), task(a,label="B"), task(a,label="B",cents=18300),
                 *(task(a,"recover") for _ in range(3)))
            wave(task(a,"recover"))
        elif self.case == "parallel":
            b = self.approve("B")
            wave(*(task(choice) for choice in (a,b) for _ in range(3)), payments=2)
        elif self.case == "repeat":
            wave(task(a))
            b = self.approve("B")
            wave(task(b), task(a,label="B"), task(a,"recover"))
        elif self.case == "buyers":
            b = self.approve("A",buyer=1)
            wave(task(a), task(b), payments=2)
        elif self.case == "overtake":
            # A is paused with an unpaid native cart. B is intentionally
            # approved and finishes first. Then A settles and its worker dies.
            delayed, release = self.launch([task(a,fault="after")], hold=True)
            try:
                b = self.approve("B")
                wave(task(a,"recover"), task(a), task(a,label="B"), task(b))
            finally:
                release.set()
            self.join(delayed)
            wave(task(a,"recover"), task(b,"recover"))
        elif self.case == "twins":
            # Two distinct approvals, same buyer, same price, simultaneous
            # commits, then both processes die before updating the journal.
            b = self.approve("B")
            wave(task(a,fault="after"), task(b,fault="after"), payments=2)
            wave(task(a,"recover"), task(b,"recover"), task(a), task(b),
                 task(a,label="B"), task(b,label="A"))
        elif self.case in ("unpaid","lost","uncertain","declined"):
            wave(task(a,fault="before"))
            wave(task(a), task(a,label="B"), task(a,"recover"))
            self.snapshot()
            if self.case=="uncertain":
                # This host has only read access. It cannot revoke a payment.
                wave(task(a,"recover"),dict(task(a,"continue"),event="missing"))
                return
            wave(task(a,"close"))
            self.snapshot()
            if self.case=="declined":
                no=self.consent(a,accepted=False)
                changed=self.consent(a,cents=18300)
                wave(dict(task(a,"continue"),event=no),dict(task(a,"continue"),event=changed))
                return
            event=self.consent(a)
            if self.case=="lost":
                wave(dict(task(a,"continue",fault="after"),event=event))
            else:
                wave(*(dict(task(a,"continue"),event=event) for _ in range(4)))
            wave(task(a,"recover"),task(a,label="B",cents=18300))

        else:
            raise ValueError(self.case)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds",type=int,default=3,choices=range(1,21),metavar="1..20")
    parser.add_argument("--seed",type=int,default=121)
    parser.add_argument("--out",type=Path,default=Path("result.json"))
    args=parser.parse_args()
    require(not args.out.exists(), "Use a new --out path to keep earlier evidence")
    rng = random.Random(args.seed)
    names = [f"r{i}-{s}" for i in range(1,args.rounds+1) for s in SCENARIOS]
    all_buyers = {b for n in names for b in guests(n)}
    result = dict(seed=args.seed,rounds=args.rounds,scenarios=[])
    with shop(all_buyers) as folder:
        provision(folder)
        result["versions"] = provenance(folder)
        for i in range(1,args.rounds+1):
            scheduled = list(SCENARIOS)
            rng.shuffle(scheduled)
            for case in scheduled:
                trial = Trial(folder,i,case,rng).run()
                result["scenarios"].append(trial)
                print(summary(trial),flush=True)
        result["shop_totals"] = {}
        with read_store(folder) as c:
            for table in ("order","order_line","payment"):
                result["shop_totals"][table] = c.execute(
                    'SELECT count(*) FROM "' + table + '"').fetchone()[0]
        result["shop_totals"]["payment_requests"] = len(read_windows(folder))
    # Write observed evidence even if expected invariants fail.
    with args.out.open("x") as stream:
        json.dump(result,stream,sort_keys=True,indent=2)
        stream.write("\n")
    print("Records written. Run python verify.py", args.out, "to check outcomes.")


if __name__ == "__main__":
    main()
