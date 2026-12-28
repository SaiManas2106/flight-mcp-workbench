"""Negative checks for the saved evidence. Standard library only."""
import copy
import json
from pathlib import Path
import unittest

from verify import check, decision

SAVED = json.loads((Path(__file__).parent / "report.json").read_text())


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.data = copy.deepcopy(SAVED)

    def case(self, name):
        return next(t for t in self.data["scenarios"] if t["case"] == name)

    def rejected(self):
        with self.assertRaises(ValueError):
            check(self.data)

    def test_reference(self):
        check(SAVED)

    def test_missing_trial(self):
        self.data["scenarios"].pop()
        self.rejected()

    def test_swapped_equal_price_receipts(self):
        left, right = [w["events"][-1] for w in self.case("twins")["workers"]
                       if decision(w) == "recovered"]
        left["receipt"], right["receipt"] = right["receipt"], left["receipt"]
        self.rejected()

    def test_wrong_buyer(self):
        rows = self.case("buyers")["orders"]
        rows[0]["buyer"], rows[1]["buyer"] = rows[1]["buyer"], rows[0]["buyer"]
        self.rejected()

    def test_hidden_extra_payment(self):
        self.data["shop_totals"]["payment"] += 1
        self.rejected()

    def test_cart_mistaken_for_payment(self):
        self.case("uncertain")["orders"][0]["placed"] = True
        self.rejected()

    def test_price_disagreement(self):
        self.case("race")["orders"][0]["payments"][0]["amount"] += 1
        self.rejected()

    def test_lost_concurrency(self):
        first, second = self.case("parallel")["payments_http"]
        second["start"] = first["end"] + 1
        second["end"] = second["start"] + 100
        self.rejected()

    def test_exit_not_observed(self):
        next(w for w in self.case("restart")["workers"] if w["exit"])["exit"] = 0
        self.rejected()

    def test_incomplete_quantity(self):
        self.case("repeat")["orders"][0]["lines"][0]["quantity"] = 2
        self.rejected()



    def test_receipt_switched_on_resumption(self):
        t=self.case('unpaid')
        t["workers"][-2]["events"][-1]["receipt"]=999
        self.rejected()

    def test_deleted_snapshot(self):
        self.case('unpaid')['snapshots'].pop()
        self.rejected()

    def test_cart_was_already_paid(self):
        t=self.case('unpaid')
        t['snapshots'][0]['orders']=t['orders']
        self.rejected()

    def test_second_payment(self):
        t=self.case('unpaid')
        t['orders'][0]['payments']*=2
        self.rejected()

    def test_new_cart(self):
        t=self.case('unpaid')
        next(e for w in t['workers'] for e in w['events'] if e['event']=='resumed_cart')['order']+=1
        self.rejected()

    def test_approval_before_closure(self):
        self.case('late')['renewals'][0]['ns']=0
        self.rejected()

    def test_approval_amount_changed(self):
        self.case('unpaid')['renewals'][0]['cents']=18300
        self.rejected()

    def test_grant_missing(self):
        self.case('unpaid')['renewals'][0]['issued']=False
        self.rejected()

    def test_renamed_approval(self):
        self.case('lost')['renewals'][0]['action']='other'
        self.rejected()

    def test_permit_order(self):
        events=self.case('inflight')['permits']
        events[1],events[2]=events[2],events[1]
        self.rejected()

    def test_old_permit_used(self):
        self.case('unpaid')['permits'][-1]['generation']=1
        self.rejected()

    def test_late_payment_allowed(self):
        self.case('late')['permits'][2]['event']='admitted'
        self.rejected()

    def test_missing_merchant_request(self):
        self.case('late')['payments_http'].pop()
        self.rejected()

    def test_declined_but_granted(self):
        self.case('declined')['renewals'][0]['issued']=True
        self.rejected()


if __name__=="__main__":
    unittest.main()
