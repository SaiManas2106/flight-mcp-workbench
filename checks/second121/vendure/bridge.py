"""Second 121 callbacks, guest sessions, approval binding and worker exits."""
from dataclasses import replace
import json
import os
import time

from second121.approvals import ApprovedPurchase
from second121.transactions import Adapter
from shopper import Basket, require, terms
from continuation import register, lookup, close_unspent, continue_purchase, reopen, provision

EXIT_BEFORE=71
EXIT_AFTER=72


def adapter(folder, send, lookup):
    return Adapter(folder / "claims.sqlite", "vendure-local", send, lookup)


def worker(folder, task, start, pay_gate=None, held=None, resume=None):
    label=task["label"]
    events=[]
    output=folder/(label+".json")

    def mark(event, **fields):
        events.append({"event":event,"ns":time.monotonic_ns(), **fields})

    def finish(status,receipt=None,*,code=None):
        mark("finish",status=status,receipt=receipt)
        output.write_text(json.dumps({**task,"events":events}))
        if code is not None:
            os._exit(code)

    def send(req):
        mark("send",purchase=req.order.purchase)
        session=Basket(folder)
        if task["mode"]=="continue":
            saved=reopen(folder,req,task["action"],task["event"])
            if not saved:
                return None
            session.session,ready=saved
            cart=int(ready["id"])
            mark("resumed_cart",order=cart)
        else:
            ready=session.prepare(req.order)
            register(folder,req,ready,session.session)
            cart=int(ready["id"])
            mark("prepared",order=cart)
        if task["fault"]=="before":
            finish("exit_before_payment",code=EXIT_BEFORE)
        if held is not None:
            mark("held")
            held.set()
            require(resume.wait(50),"Unreleased checkout")
            mark("resumed")
        if pay_gate is not None:
            pay_gate.wait(timeout=30)
        pause=task.get("pause")
        if pause:
            (folder/f"{cart}-{pause}.arm").touch()
            (folder/(label+".cart")).write_text(str(cart))
        mark("submit_payment")
        try:
            session.complete(req,ready,label)
        except RuntimeError as err:
            if "This attempt has no payment permission" not in str(err):
                raise
            mark("refused_by_shop",order=cart)
            return None
        mark("acknowledged",order=cart)
        if task["fault"]=="after":
            finish("exit_after_commit",code=EXIT_AFTER)
        return lookup(folder,req)

    def find(req):
        mark("lookup")
        return lookup(folder,req)

    def close(req):
        mark("request_closure")
        return close_unspent(folder,req)

    api=adapter(folder,send,find)
    if task["mode"]=="close":
        api=replace(api,seal=close)
    bound=ApprovedPurchase(api,task["buyer"],task["action"])
    proposal=replace(terms(task["buyer"],task["proposal"]), cents=task["cents"])
    start.wait(timeout=40)
    mark("start")
    if task["mode"] in ("close","recover"):
        decision=bound.recover()
    elif task["mode"]=="continue":
        decision=continue_purchase(folder,bound,task["event"])
    else:
        require(task["mode"]=="submit","Unknown operation")
        decision=bound.submit(proposal)
    finish(decision.status,int(decision.receipt.reference) if decision.receipt else None)
