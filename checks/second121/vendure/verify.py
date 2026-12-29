"""Independent seller-side readout and checks of the exported evidence."""
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ORIGINAL = {
    "second121/approvals.py":"05634b243a7342a43319ca6be22bdcbd42d8b3beecdc3e61e571878210165cf8",
    "second121/transactions.py":"47eadf85627eb307a6b8ef11b340f0b6950ddfb9ae2a208999b3f5607a45bf6d",
    "flight_mcp/settlement.py":"4f6478ec4b711a323fcba794d18fdb8c3b09aa5332acecb761eb8748a51d8eac",
    "flight_mcp/purchase_guard.py":"b1ccd319b5fdc4841b7e5e1b4278bcfb633c3f0a2cec414f2a3e5e0bb5c7a619",
    "flight_mcp/tau_guard.py":"e0bd22eeecc543fe9b59faf0e9ccbdca36fea166f0389c89858685f56427cbc0",
}
FILES = ["permit.cjs","continuation.py","package.json","shop.cjs","catalogue.csv","run.py","bridge.py","shopper.py","store.py",
         "package-lock.json","requirements.txt","test_approvals.py"]
NATIVE = {'api/resolvers/shop/shop-order.resolver.js': '614d138af57f53c3e167d6ffaf53ddc2d7f1e6eea35ac40630e8293b5c944a45',
 'config/payment/dummy-payment-method-handler.js': '6273f677db3439cfa77a2a96a3734a19581313c3d1b47b1b23309710695f9856',
 'service/services/order.service.js': '1a273e2addf7b6b601a37e119333f97bd8aa0fd5f3afed882e9de765be0d5f68',
 'service/services/payment.service.js': '15eba3ccf5b699539846866ea7a1772e1b11721bce99c33df4a1ee76aef4e723'}


def require(condition, note):
    if not condition:
        raise ValueError(note)


def digest(name):
    return hashlib.sha256((HERE / name).read_bytes()).hexdigest()


def provenance(folder):
    from store import read_store
    root = HERE / "node_modules/@vendure/core"
    with read_store(folder) as c:
        pg = c.execute("show server_version").fetchone()[0]
    return dict(vendure=json.loads((root / "package.json").read_text())["version"],
                node=subprocess.check_output(["node","--version"],text=True).strip(),
                pgserver=version("pgserver"), postgres=pg, python=sys.version.split()[0],
                api_files={name:digest(root/"dist"/name) for name in NATIVE},
                files={name:digest(name) for name in [*ORIGINAL,*FILES]})


def read_windows(folder):
    path = folder / "windows.jsonl"
    result = []
    for line in path.read_text().splitlines() if path.exists() else []:
        w = json.loads(line)
        result.append(dict(w,start=int(w["start"]),end=int(w["end"])))
    return result


def observe(folder, customers):
    # No journal, links, claims, pending decisions or worker receipts used here.
    # Inspect all persisted carts for each synthetic guest, plus every child row.
    from store import read_store
    observed = []
    with read_store(folder) as c:
        orders = c.execute("""
            SELECT o.id, c.id, c."emailAddress", o.state, o.active, o."orderPlacedAt" IS NOT NULL,
                   o."currencyCode", o."subTotalWithTax", o."shippingWithTax"
            FROM "order" o JOIN customer c ON o."customerId"=c.id
            WHERE c."emailAddress" = ANY(%s) ORDER BY o.id""",
            ([x+"@example.invalid" for x in customers],)).fetchall()
        for oid, customer, email, state, active, placed, currency, subtotal, shipping in orders:
            lines = [dict(sku=sku,quantity=qty,placed=count,price=price)
                     for sku,qty,count,price in c.execute("""
                SELECT v.sku,l.quantity,l."orderPlacedQuantity",l."listPrice" FROM order_line l
                JOIN product_variant v ON v.id=l."productVariantId" WHERE l."orderId"=%s""",(oid,))]
            payments = [dict(id=pid,amount=amount,state=status,method=method,
                             purchase=json.loads(meta).get("purchase"))
                        for pid,amount,status,method,meta in c.execute("""
                SELECT id,amount,state,method,metadata FROM payment WHERE "orderId"=%s""",(oid,))]
            observed.append(dict(order=oid,customer=customer,buyer=email.split("@")[0],
                                 state=state,active=active,placed=placed,currency=currency,
                                 subtotal=subtotal,shipping=shipping,lines=lines,payments=payments))
    return observed


def summary(trial):
    payments = [p for row in trial["orders"] for p in row["payments"] if p["state"]=="Settled"]
    decisions = Counter(w["events"][-1]["status"] for w in trial["workers"])
    return (f"{trial['name']:16} {len(trial['approvals'])} wanted | {len(payments)} settled | "
            f"EUR {sum(p['amount'] for p in payments)/100:.2f} | {dict(decisions)}")


# The two comparisons intentionally buy twice. The other eight use P34.
# Each count describes an observable outcome, not a shopper decision rule.
# case: buyer approvals, settled transactions, expected worker exits and decisions
EXPECT = {
    "direct":   (1, 2, dict(confirmed=2)),
    "race":     (1, 1, dict(confirmed=1, blocked=7)),
    "legacy":   (1, 2, dict(exit_after_commit=1, confirmed=1)),
    "restart":  (1, 1, dict(exit_after_commit=1, recovered=4, blocked=3)),
    "parallel": (2, 2, dict(confirmed=2, blocked=4)),
    "repeat":   (2, 2, dict(confirmed=2, blocked=1, recovered=1)),
    "overtake": (2, 2, dict(exit_after_commit=1, confirmed=1, recovered=2, pending=1, blocked=2)),
    "buyers":   (2, 2, dict(confirmed=2)),
    "unpaid":   (1, 0, dict(exit_before_payment=1, blocked=2, pending=1)),
    "twins":    (2, 2, dict(exit_after_commit=2, recovered=2, blocked=4)),
}
CONTROLS = {"direct", "legacy"}
OVERLAP = {"direct", "parallel", "buyers", "twins"}


def overlap(trial):
    windows = trial["payments_http"]
    if len(windows) != 2:
        return 0
    return max(0, min(w["end"] for w in windows) - max(w["start"] for w in windows))


def decision(w):
    return w["events"][-1]["status"]


SPECIAL = {
    # Correct ordering at the merchant is essential. The two races can
    # produce identical customer totals but admit different requests.
    "unpaid":    "opened closed approved_again reopened admitted",
    "late":      "opened closed refused approved_again reopened admitted",
    "inflight":  "opened admitted too_late",
    "lost":      "opened closed approved_again reopened admitted",
    "declined":  "opened closed",
    "uncertain": "opened",
}


def check_permits(trial):
    name, case = trial["name"], trial["case"]
    def test(value,why):
        require(value,name+" / "+why)
    rows=trial["orders"]
    test(set(p["cart"] for p in trial["permits"])=={r["order"] for r in rows},"permit ownership")
    for row in rows:
        number=1
        expected=[]
        for event in SPECIAL.get(case,"opened admitted").split():
            if event=="approved_again":
                number=2
            expected.append(dict(cart=row["order"],event=event,generation=number))
        test([p for p in trial["permits"] if p["cart"]==row["order"]]==expected,"merchant decisions")
    if case not in SPECIAL:
        test(not trial["renewals"] and not trial["snapshots"],"unexpected resumption")
        return
    test(len(rows)==len(trial["approvals"])==1,"one cart and approval")
    row=rows[0]
    oid=row["order"]
    workers=trial["workers"]
    jobs=trial["approvals"]
    a=jobs[0]
    test(a["buyer"]==row["buyer"]==name+"-a" and a["purchase"]=="A" and a["cents"]==18000,"buyer")
    test(row["currency"]=="EUR" and row["shipping"]==0 and row["subtotal"]==18000,"original price")
    def unpaid(record):
        return dict(row,lines=[dict(sku="S121-STUDIO",quantity=1,placed=0,price=18000)],
            state="ArrangingPayment",active=True,placed=False,payments=[])==record
    complete=case not in ("declined","uncertain")
    if complete:
        test(row["lines"]==[dict(sku="S121-STUDIO",quantity=1,placed=1,price=18000)],"line items")
        test((row["state"],row["active"],row["placed"])==("PaymentSettled",False,True),"settlement")
        test(len(row["payments"])==1,"one payment")
        pay=row["payments"][0]
        test((pay["amount"],pay["method"],pay["state"],pay["purchase"])==
             (18000,"simulated","Settled","A"),"exact payment")
    else:
        test(unpaid(row),"no payment permitted")
    snapshots=trial["snapshots"]
    lengths={"unpaid":[1,2],"late":[2,3],"inflight":[3],"lost":[1,2],
             "declined":[1,2],"uncertain":[1]}[case]
    test(len(snapshots)==len(lengths),"missing observation")
    for snap,n in zip(snapshots,lengths):
        test(len(snap["orders"])==1 and unpaid(snap["orders"][0]),"unpaid evidence")
        test(snap["permits"]==trial["permits"][:n],"closure evidence")
    def wave(n):
        return [w for w in workers if w["wave"]==n]
    def first(w):
        return w["events"][0]["ns"]
    def end(w):
        return w["events"][-1]["ns"]
    shape={"unpaid":[1,3,1,4,2],"late":[1,3,1,1],"inflight":[1,3,1],
           "lost":[1,3,1,1,2],"declined":[1,3,1,2],"uncertain":[1,3,2]}[case]
    test(len(workers)==sum(shape) and all(len(wave(i))==k for i,k in enumerate(shape,1)),"worker count")
    original=wave(1)[0]
    delayed=case in ("late","inflight")
    if delayed:
        test(original["pause"]==("before" if case=="late" else "after"),"delay placement")
        test(original["events"][3]["ns"]<min(map(first,wave(2))) and
             max(map(end,wave(2)))<snapshots[0]["ns"]<end(original),"payment was live during closure")
    else:
        test(decision(original)=="exit_before_payment" and end(original)<min(map(first,wave(2))),"interruption")
        test(sorted(decision(w) for w in wave(2))==["blocked","blocked","pending"],"unresolved baseline")
        test(max(map(end,wave(2)))<snapshots[0]["ns"]<min(map(first,wave(3))),"baseline timing")
    through=case in ("unpaid","late","lost")
    renewals=trial["renewals"]
    test(all(e["action"]==a["action"] for e in renewals),"renewal action")
    if through:
        test(len(renewals)==1 and renewals[0]["accepted"] and renewals[0]["issued"]
             and renewals[0]["cents"]==18000 and renewals[0]["event"]!=a["action"],"new exact consent")
        ws=wave(3 if delayed else 4)
        test(all(w["mode"]=="continue" and w["event"]==renewals[0]["event"] for w in ws),"consent linkage")
        test((end(original) if delayed else end(wave(3)[0]))<snapshots[1]["ns"]<
             renewals[0]["ns"]<min(map(first,ws)),"fresh consent after closure")
        test(sum(decision(w)==("exit_after_commit" if case=="lost" else "confirmed") for w in ws)==1,
             "single continuation")
    elif case=="declined":
        test([(e["accepted"],e["cents"],e["issued"]) for e in renewals]==
             [(False,18000,False),(True,18300,False)],"consent controls")
        test({w.get("event") for w in wave(4)}=={e["event"] for e in renewals}
             and all(decision(w)=="blocked" for w in wave(4)),"decline and changed price")
    else:
        test(not renewals,"unexpected approval")
    if complete:
        lastwave=wave(len(shape))
        test(sum(w["mode"]=="recover" and decision(w)=="recovered" for w in lastwave)==1,
             "final receipt")
        test(max(end(w) for w in workers if w["wave"]<len(shape))<min(map(first,lastwave)),"fresh reader")
    closes=[w for w in workers if w["mode"]=="close"]
    if case!="uncertain":
        test(len(closes)==1 and decision(closes[0])==("pending" if case=="inflight" else "closed"),
             "closure status")
    else:
        test(not closes and sorted(map(decision,wave(3)))==["blocked","pending"],"hold without proof")
    http=set()
    for w in workers:
        ev=w["events"]
        kinds=[e["event"] for e in ev]
        out=decision(w)
        receipt=ev[-1]["receipt"]
        test(w["action"]==a["action"] and w["buyer"]==a["buyer"] and first(w)>=a["ns"],"worker owner")
        test([e["ns"] for e in ev]==sorted(e["ns"] for e in ev),"timestamps")
        test(w["exit"]=={"exit_before_payment":71,"exit_after_commit":72}.get(out,0),"process exit")
        test(receipt==(oid if out in ("confirmed","recovered") else None),"native receipt")
        test(all(e["order"]==oid for e in ev if "order" in e),"same native cart")
        if "send" in kinds:
            test(w["proposal"]=="A" and w["cents"]==18000 and ev[1]["purchase"]=="A","terms")
            ops=["start","send","prepared" if w is original else "resumed_cart"]
            if w is not original:
                test(through and w["mode"]=="continue","approval required")
            if w is not original or delayed:
                http.add(w["label"])
                stale=w is original and case=="late"
                ops+=["submit_payment","refused_by_shop" if stale else "acknowledged"]
                test(out==("pending" if stale else "exit_after_commit" if case=="lost" else "confirmed"),
                     "unexpected payment outcome")
            test(kinds==ops+["finish"],"write path")
        elif w["mode"]=="close":
            test(kinds==["start","lookup","request_closure","finish"],"closure path")
        else:
            test(kinds in (["start","finish"],["start","lookup","finish"]) and
                 out in ("blocked","pending","recovered"),"unexplained side effect")
    windows=trial["payments_http"]
    test({w["label"] for w in windows}==http and len(windows)==len(http)==int(complete)+int(case=="late")
         and all(w["end"]>w["start"] and w["status"]==200 for w in windows),"payment requests")


def check_trial(trial):
    case = trial["case"]
    name = trial["name"]
    def test(value,why):
        require(value,name+" / "+why)
    check_permits(trial)
    if case in SPECIAL:
        return
    wanted, count, outcomes = EXPECT[case]
    jobs = {a["action"]:a for a in trial["approvals"]}
    workers, rows = trial["workers"], trial["orders"]
    test(len(jobs)==len(trial["approvals"])==wanted, "buyer events")
    test(len(rows)==(count or 1), "native order count")
    expected_buyer = name+"-a"
    authorized = [(expected_buyer,"A")]
    if wanted==2:
        authorized.append((name+"-b","A") if case=="buyers" else (expected_buyer,"B"))
    test(Counter((a["buyer"],a["purchase"]) for a in jobs.values())==Counter(authorized),"buyer instructions")
    test(all(a["cents"]==18000 for a in jobs.values()),"approval amounts")
    test(Counter(decision(w) for w in workers)==outcomes,"worker results")
    native = {r["order"]:r for r in rows}
    test(len(native)==len(rows),"distinct native orders")
    test(len({r["customer"] for r in rows})==(2 if case=="buyers" else 1),"customer grouping")
    paid = []
    for r in rows:
        test((r["currency"],r["subtotal"],r["shipping"])==("EUR",18000,0),"order EUR amount")
        test(r["lines"]==[dict(sku="S121-STUDIO",quantity=1,placed=int(count>0),price=18000)],
             "line identity or quantity")
        if case=="unpaid":
            test((r["state"],r["active"],r["placed"],r["payments"])==
                 ("ArrangingPayment",True,False,[]),"unpaid cart counted as a purchase")
            continue
        test((r["state"],r["active"],r["placed"])==("PaymentSettled",False,True),"order status")
        test(len(r["payments"])==1,"one settlement per order")
        pay = r["payments"][0]
        test((pay["state"],pay["method"],pay["amount"])==("Settled","simulated",18000),
             "payment state or value")
        paid.append((r["buyer"],pay["purchase"]))
    expected = {"legacy":[(expected_buyer,"A"),(expected_buyer,"B")],
                "direct":[(expected_buyer,"A")]*2,"unpaid":[]}.get(case,authorized)
    test(Counter(paid)==Counter(expected),"orders per buyer and intended purchase")
    written, finished, by_action = set(),set(),{}
    for w in workers:
        events = w["events"]
        kinds = [e["event"] for e in events]
        status = decision(w)
        receipt = events[-1]["receipt"]
        job = jobs[w["action"]]
        test(w["buyer"]==job["buyer"] and job["ns"]<=events[0]["ns"],"buyer binding")
        test(kinds[0]=="start" and kinds[-1]=="finish","incomplete worker")
        test([e["ns"] for e in events]==sorted(e["ns"] for e in events),"clock order")
        test(w["exit"]=={"exit_before_payment":71,"exit_after_commit":72}.get(status,0),
             "unexpected process exit")
        test(w["fault"]=={"exit_before_payment":"before","exit_after_commit":"after"}.get(status),
             "incorrect fault")
        test(w["mode"]=={"direct":"direct","legacy":"legacy"}.get(case,
             "recover" if status in ("pending","recovered") else "submit"),"wrong operation")
        if status=="blocked":
            test(kinds==["start","finish"],"blocked proposal reached supplier")
        if status in ("pending","recovered"):
            test(kinds in (["start","finish"],["start","lookup","finish"]),"recovery attempted write")
        if status in ("confirmed","exit_before_payment","exit_after_commit"):
            expected_ops = ["start","send","prepared"]
            if case=="overtake" and w["wave"]==1:
                expected_ops+=["held","resumed"]
            if status!="exit_before_payment":
                expected_ops+=["submit_payment","acknowledged"]
                finished.add(w["label"])
            test(kinds==expected_ops+["finish"],"dispatch trace")
            oid = events[2]["order"]
            test(oid not in written and oid in native,"cart reuse or missing merchant row")
            written.add(oid)
            test(native[oid]["buyer"]==job["buyer"],"wrong customer")
            test(events[1]["purchase"]==w["proposal"] and w["cents"]==18000,"dispatch terms")
            if case not in CONTROLS:
                test(w["proposal"]==job["purchase"] and w["action"] not in by_action,
                     "unapproved or repeated write")
                by_action[w["action"]] = oid
            if status!="exit_before_payment":
                test(events[-2]["order"]==oid and native[oid]["payments"][0]["purchase"]==w["proposal"],
                     "merchant acknowledgement mismatch")
            if status=="confirmed":
                test(receipt==oid,"wrong confirmation")
        if status not in ("confirmed","recovered"):
            test(receipt is None,"unexpected receipt")
    test(written==set(native),"unattributed cart")
    for w in workers:
        if decision(w)=="recovered":
            test(w["events"][-1]["receipt"]==by_action[w["action"]],"wrong receipt recovered")
    windows=trial["payments_http"]
    test(len(windows)==count and {w["label"] for w in windows}==finished,"missing or extra HTTP payment")
    test(all(x["status"]==200 and x["end"]>x["start"] for x in windows),"bad HTTP request")
    if case in OVERLAP:
        need(overlap(trial)>0,"no overlap between server-side payment requests")
    if case=="race":
        test(all(w["proposal"]=="A" and w["cents"]==18000 for w in workers), "race inputs")
        winner=next(w for w in workers if decision(w)=="confirmed")
        need(max(w["events"][0]["ns"] for w in workers)<winner["events"][-2]["ns"],
             "late worker missed the first payment")
    if case=="restart":
        test({(w["proposal"],w["cents"]) for w in workers if decision(w)=="blocked"}==
             {("A",18000),("B",18000),("B",18300)},"missing relabeled or repriced retry")
    if case in ("restart","twins","unpaid","legacy"):
        first=[w for w in workers if w["wave"]==1]
        test(all(w["exit"]!=0 for w in first) and max(w["events"][-1]["ns"] for w in first)<
             min(w["events"][0]["ns"] for w in workers if w["wave"]>1),"session not interrupted")
    if case=="twins":
        test(len([w for w in workers if w["wave"]==1])==2,"two crashed processes")
        test({w["action"] for w in workers if decision(w)=="recovered"}==set(jobs),"both receipts needed")
        test(sum(w["proposal"]!=jobs[w["action"]]["purchase"] for w in workers)==2,"crossed labels")
    if case=="repeat":
        first = next(w for w in workers if w["wave"]==1)
        second = next(a for a in jobs.values() if a["purchase"]=="B")
        test(first["events"][-1]["ns"] < second["ns"],"second approval too early")
    if case=="overtake":
        held, resumed = next(w for w in workers if w["wave"]==1)["events"][3:5]
        for w in workers:
            if w["wave"]==2:
                test(held["ns"]<w["events"][0]["ns"]<w["events"][-1]["ns"]<resumed["ns"],
                     "unexpected release order")
        ids={r["payments"][0]["purchase"]:r["payments"][0]["id"] for r in rows}
        test(ids["B"]<ids["A"],"late order finished first")
        test({w["action"] for w in workers if decision(w)=="recovered"}==set(jobs),"both receipts needed")


class IncompleteEvidence(ValueError):
    """The observation is insufficient. No conclusion about a real charge follows."""


def need(ok, note):
    if not ok:
        raise IncompleteEvidence(note)


def fields(row, keys):
    need(isinstance(row, dict) and all(k in row for k in keys.split()), "Incomplete record. Expected " + keys)


def number(n):
    return type(n) is int and 0 <= n < 2**53


def identifier(value):
    return number(value) and value > 0


def text(value):
    return isinstance(value, str) and bool(value)


WAVES = dict(race=[8], restart=[1,6,1], parallel=[6], repeat=[1,3], overtake=[1,4,2],
             buyers=[2], twins=[2,6], unpaid=[1,3,1,4,2], late=[1,3,1,1], inflight=[1,3,1],
             lost=[1,3,1,1,2], declined=[1,3,1,2], uncertain=[1,3,2])


def check_trace(trial, actions):
    """Check order within the shared scenario clock, independent of list order.

    HTTP start/end have a different zero point. Never compare them with ns.
    Delayed responses may outlive another worker. A refused attempt cannot
    establish the payment behind a recovered receipt.
    """
    fields(trial,"name case approvals orders workers permits snapshots renewals payments_http")
    case, name = trial["case"], trial["name"]
    def test(value, why):
        require(value, name+" / "+why)
    for key in ("approvals","orders","workers","permits","snapshots","renewals","payments_http"):
        need(isinstance(trial[key], list), "Missing "+key)
    want = 2 if case in ("twins","buyers","parallel","repeat","overtake") else 1
    paid = 0 if case in ("uncertain","declined") else want
    workers, approvals = trial["workers"], trial["approvals"]
    snaps, renewals = trial["snapshots"], trial["renewals"]
    delayed = case in ("inflight", "late")
    need(len(approvals) >= want and len(trial["orders"]) >= want,"Missing cart or approval")
    need(len(workers) >= sum(WAVES[case]),"Missing worker or retry")
    need(len(trial["payments_http"]) >= paid + int(case=="late"),"Missing payment request")
    need(len(snaps) >= (1 if case in ("uncertain","inflight") else 2 if case in SPECIAL else 0),
         "Missing observation")
    need(len(renewals) >= (2 if case=="declined" else int(case in ("unpaid","lost","late"))),"Missing approval")
    need(len(trial["permits"]) >= (len(SPECIAL[case].split()) if case in SPECIAL else 2*want),"Missing permission")
    jobs = {}
    for a in approvals:
        fields(a,"action buyer purchase ns cents")
        test(text(a["action"]) and a["action"] not in actions and number(a["ns"]) and number(a["cents"]),
             "approval time, identity or amount")
        actions.add(a["action"])
        jobs[a["action"]] = a
    for s in snaps:
        fields(s,"ns orders permits")
        need(isinstance(s["orders"],list) and s["orders"] and isinstance(s["permits"],list),"Missing snapshot")
        test(number(s["ns"]),"snapshot time")
    for record in [trial, *snaps]:
        for p in record["permits"]:
            fields(p,"cart event generation")
            test(identifier(p["cart"]) and identifier(p["generation"]),"permit identity")
        for row in record["orders"]:
            fields(row,"order customer buyer active placed state payments lines currency shipping subtotal")
            test(identifier(row["order"]) and identifier(row["customer"]) and type(row["active"]) is bool and
                 type(row["placed"]) is bool and number(row["shipping"]) and number(row["subtotal"]),"invalid cart")
            need(isinstance(row["lines"],list) and row["lines"] and isinstance(row["payments"],list),"Missing line or payments")
            for line in row["lines"]:
                fields(line,"sku quantity placed price")
                test(all(number(line[k]) for k in ("quantity","placed","price")),"invalid units")
            if record is trial and paid:
                need(row["payments"],"Missing payment row")
            for p in row["payments"]:
                fields(p,"id method state amount purchase")
                test(identifier(p["id"]) and number(p["amount"]),"invalid payment")
    for h in trial["payments_http"]:
        fields(h,"label status start end")
        test(number(h["start"]) and number(h["end"]) and number(h["status"]),"invalid HTTP window")
    labels, prepared, requests = set(), {}, {}
    decisions = {}
    for w in workers:
        fields(w,"action buyer proposal mode wave events label fault exit cents")
        test(text(w["label"]) and w["label"] not in labels and identifier(w["wave"]) and
             number(w["exit"]) and number(w["cents"]), "worker label or fields")
        labels.add(w["label"])
        events = w["events"]
        need(isinstance(events, list) and len(events)>=2,"Incomplete worker")
        test(text(w["action"]) and w["action"] in jobs,"unknown approval")
        a = jobs[w["action"]]
        previous = a["ns"]
        for e in events:
            fields(e,"event ns")
            test(number(e["ns"]) and previous<=e["ns"],"worker clock or buyer approval")
            previous = e["ns"]
            op = e["event"]
            if op in ("prepared","acknowledged","refused_by_shop","resumed_cart"):
                fields(e,"order")
                test(identifier(e["order"]),"invalid order number")
            if op=="send":
                fields(e,"purchase")
            if op=="finish":
                fields(e,"status receipt")
                test(e["receipt"] is None or identifier(e["receipt"]),"invalid receipt")
            else:
                test("receipt" not in e,"receipt outside outcome")
            if op=="prepared":
                test(w["action"] not in prepared,"two carts for one approval")
                prepared[w["action"]] = e
        need(events[-1]["event"]=="finish","Incomplete worker outcome")
        out = decision(w)
        if out in ("confirmed","recovered"):
            need(events[-1]["receipt"] is not None, "Missing receipt")
        decisions.setdefault(w["wave"],[]).append(w)
        test(w["fault"]=={"exit_before_payment":"before","exit_after_commit":"after"}.get(out),"fault")
        if not any(e["event"]=="refused_by_shop" for e in events):
            for e in events:
                if e["event"]=="submit_payment":
                    test(w["action"] not in requests,"two active payment requests")
                    requests[w["action"]] = e
    test({i:len(v) for i,v in decisions.items()} == dict(enumerate(WAVES[case],1)), "worker waves")
    test(set(prepared)==set(jobs),"cart preparation")
    for w in workers:
        action = w["action"]
        cart, sent = prepared[action], requests.get(action)
        finish = w["events"][-1]
        test(all(e.get("order",cart["order"])==cart["order"] for e in w["events"]),"wrong cart")
        if finish["receipt"] is not None:
            test(cart["ns"]<=finish["ns"],"receipt before matching cart")
            test(sent and sent["ns"]<=finish["ns"],"receipt before matching payment request")
            test(w["proposal"]==jobs[action]["purchase"] and w["cents"]==jobs[action]["cents"],"receipt terms")
    # The runner joins between waves except when explicitly holding a worker.
    for i in range(1,len(WAVES[case])):
        if i==1 and case in ("overtake","late","inflight"):
            continue
        test(max(w["events"][-1]["ns"] for w in workers if w["wave"]<=i) <
             min(w["events"][0]["ns"] for w in decisions[i+1]), "session phase order")
    if len(snaps)==2:
        last = max(w["events"][-1]["ns"] for w in decisions[1 if delayed else 3])
        test(last < snaps[1]["ns"],"closure observation too early")
    event_ids = set()
    for r in renewals:
        fields(r,"event action accepted issued ns cents")
        test(type(r["accepted"]) is bool and type(r["issued"]) is bool and number(r["ns"]) and
             number(r["cents"]) and text(r["event"]) and r["event"] not in event_ids and
             r["event"]!=r["action"],"renewal identity or fields")
        event_ids.add(r["event"])
        test(len(snaps)==2 and snaps[1]["ns"]<r["ns"]<min(w["events"][0]["ns"] for w in decisions[3 if delayed else 4]),
             "fresh consent after closure and before continuation")


def check(data, expected_rounds=None):
    try:
        _check(data, expected_rounds)
    except (KeyError, IndexError, TypeError, AttributeError, StopIteration) as exc:
        raise IncompleteEvidence("Unreadable or missing evidence") from exc


def inspect_evidence(data, expected_rounds=None):
    try:
        check(data, expected_rounds)
    except IncompleteEvidence as exc:
        return dict(status="inconclusive", reason=str(exc))
    except ValueError as exc:
        return dict(status="inconsistent", reason=str(exc))
    return dict(status="verified", scenarios=len(data["scenarios"]))


def _check(data, expected_rounds):
    fields(data,"versions rounds scenarios shop_totals")
    fields(data["versions"],"vendure postgres api_files files")
    fields(data["shop_totals"],"order order_line payment payment_requests")
    require(all(number(n) for n in data["shop_totals"].values()),"Invalid shop totals")
    need(isinstance(data["scenarios"],list) and identifier(data["rounds"]) and
         len(data["scenarios"])==13*data["rounds"] and
         (expected_rounds is None or data["rounds"]==expected_rounds),"Incomplete set of rounds")
    versions=data["versions"]
    need(versions["vendure"]=="3.9.0" and versions["postgres"].split()[0].split(".")[:2]==["16","2"],"Unsupported checkout version")
    need(all(k in versions["api_files"] for k in NATIVE) and all(k in versions["files"] for k in [*ORIGINAL,*FILES]), "Missing source fingerprint")
    require(set(versions["files"])==set(ORIGINAL)|set(FILES),"Unexpected harness manifest")
    require(versions["api_files"]==NATIVE,"Unexpected Vendure source files")
    for name,value in ORIGINAL.items():
        require(versions["files"][name]==digest(name)==value,"P34 changed: "+name)
    for name in FILES:
        require(versions["files"][name]==digest(name),"Harness changed: "+name)
    tests = data["scenarios"]
    expected = {f"r{i}-{s}":s for i in range(1,data["rounds"]+1) for s in (set(EXPECT)-CONTROLS)|set(SPECIAL)}
    require(data["rounds"]>0 and len(tests)==len(expected) and
            {t["name"]:t["case"] for t in tests}==expected,"Incomplete scenario set")
    actions=set()
    for trial in tests:
        check_trace(trial,actions)
        check_trial(trial)
    rows = [r for t in tests for r in t["orders"]]
    payments = [p for r in rows for p in r["payments"]]
    require(len({r["order"] for r in rows})==len(rows),"Reused order")
    require(len({p["id"] for p in payments})==len(payments),"Reused payment")
    require(data["shop_totals"]=={
        "order":len(rows),"order_line":sum(len(r["lines"]) for r in rows),
        "payment":len(payments),"payment_requests":sum(len(t["payments_http"]) for t in tests)},"Unaccounted supplier activity")



if __name__=="__main__":
    try:
        if len(sys.argv)>3:
            raise ValueError("Usage: python verify.py [report.json [rounds]]")
        report=json.loads(Path(sys.argv[1] if len(sys.argv)>1 else "report.json").read_text())
        result=inspect_evidence(report, int(sys.argv[2]) if len(sys.argv)>2 else None)
    except (OSError,ValueError,RecursionError) as exc:
        result=dict(status="inconclusive",reason=str(exc))
    code={"verified":0,"inconsistent":1,"inconclusive":2}[result["status"]]
    print(json.dumps(result),file=sys.stderr if code else sys.stdout)
    sys.exit(code)
