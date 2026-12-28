"""Direct tests of the trusted host interface with no external service."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from bridge import adapter
from continuation import (provision,ledger,register,record_renewal,close_unspent,
                          reopen,continue_purchase)
from second121.approvals import ApprovedPurchase,record_approval
from second121.transactions import Closed,Request
from shopper import terms


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        provision(self.root)
        def fail(_):
            self.fail('Unauthorized supplier access')
        self.api=adapter(self.root,fail,fail)
        self.order=terms("guest","A")
        record_approval(self.api,"action",self.order)
        self.bound=ApprovedPurchase(self.api,"guest","action")
        self.request=Request(self.order,"first")
        self.next=Request(self.order,"next")
        self.ready=dict(id='14',code='sample')
        with patch("continuation.inspect",return_value=(2,3,None)):
            register(self.root,self.request,self.ready,"dummy")

    def close(self):
        self.assertEqual(close_unspent(self.root,self.request),Closed("first"))

    def authorize(self):
        self.close()
        self.assertTrue(record_renewal(self.root,self.bound,"renew",self.order))

    def test_premature_reapproval(self):
        self.assertFalse(record_renewal(self.root,self.bound,"renew",self.order))

    def test_fresh_event(self):
        self.close()
        self.assertFalse(record_renewal(self.root,self.bound,"action",self.order))
        self.assertFalse(record_renewal(self.root,self.bound," ",self.order))

    def test_wrong_buyer_or_provider(self):
        self.close()
        for bound in [replace(self.bound,buyer="other"),
                      replace(self.bound,adapter=replace(self.api,provider="another"))]:
            self.assertFalse(record_renewal(self.root,bound,"renew",self.order))

    def test_exact_consent(self):
        self.close()
        for edit in [dict(currency="USD"), dict(terms="shipping"), dict(purchase="B"),
                     dict(cents=18300),dict(item="second-pair")]:
            self.assertFalse(record_renewal(self.root,self.bound,"renew",replace(self.order,**edit)))

    def test_renewal_cannot_be_substituted(self):
        self.authorize()
        self.assertTrue(record_renewal(self.root,self.bound,"renew",self.order))
        self.assertFalse(record_renewal(self.root,self.bound,"different",self.order))
        self.assertEqual(continue_purchase(self.root,self.bound,"different").status,"blocked")

    def test_stale_closer_cannot_touch_new_permission(self):
        self.authorize()
        with patch("continuation.inspect",return_value=(2,3,None)):
            self.assertEqual(reopen(self.root,self.next,"action","renew"),("dummy",self.ready))
            self.close()
            self.assertIsNone(close_unspent(self.root,self.next))
            self.assertIsNone(reopen(self.root,self.next,"action","renew"))
        with ledger(self.root) as db:
            self.assertEqual(tuple(db.execute("SELECT generation,state FROM permits").fetchone()),(2,"ready"))

    def test_spent_cannot_close_even_if_database_still_empty(self):
        with ledger(self.root) as db:
            db.execute("UPDATE permits SET state='claimed'")
        self.assertIsNone(close_unspent(self.root,self.request))
        self.assertFalse(record_renewal(self.root,self.bound,"renew",self.order))

    def test_no_assumption_on_missing_record(self):
        self.assertIsNone(close_unspent(self.root,Request(self.order,"unknown")))
        self.assertIsNone(close_unspent(self.root,Request(replace(self.order,cents=18300),"first")))
        self.assertIsNone(reopen(self.root,self.next,"action","renew"))

    def test_changed_cart(self):
        self.authorize()
        for observed in [None,(1,3,None),(2,9,None),(2,3,dict(attempt="first"))]:
            with patch("continuation.inspect",return_value=observed):
                self.assertIsNone(reopen(self.root,self.next,"action","renew"))

    def test_missing_session(self):
        self.authorize()
        with ledger(self.root) as db:
            db.execute("DELETE FROM sessions")
        self.assertIsNone(reopen(self.root,self.next,"action","renew"))


if __name__=="__main__":
    unittest.main()
