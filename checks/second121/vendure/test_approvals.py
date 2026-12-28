"""Regression tests for the reusable, host-bound Python entry point. No Django required."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from second121.approvals import ApprovedPurchase, record_approval
from second121.transactions import Adapter, Order, Paid, Absent


class ApprovalTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sent, self.looked = [], []
        self.order = Order("buyer", "A", "studio", 18000, "EUR", "one-unit")
        self.adapter = Adapter(Path(tmp.name) / "journal.db", "shop", self.send, self.lookup)
        self.handle = ApprovedPurchase(self.adapter, "buyer", "checkout-line-1")

    def send(self, req):
        self.sent.append(req)
        raise TimeoutError

    def lookup(self, req):
        self.looked.append(req)
        return Paid(req.reference, req.order, "saved-" + req.order.purchase)

    def bind(self):
        record_approval(self.adapter, self.handle.action, self.order)

    def test_unknown_action_does_not_create_authority(self):
        self.assertEqual(self.handle.submit(self.order).status, "blocked")
        self.assertEqual(self.handle.recover().status, "blocked")
        self.bind()
        fresh = replace(self.handle, action="checkout-line-2")
        self.assertEqual(fresh.submit(replace(self.order, purchase="B")).status, "blocked")
        self.assertEqual(fresh.recover().status, "blocked")
        self.assertEqual((self.sent, self.looked), ([], []))

    def test_restart_and_changed_id_recovers_only_a(self):
        self.bind()
        self.assertEqual(self.handle.submit(self.order).status, "pending")
        resumed = replace(self.handle, adapter=replace(self.adapter))
        for price in (18000, 18300, 1):
            self.assertEqual(resumed.submit(replace(self.order, purchase="B", cents=price)).status,
                             "blocked")
        receipt = resumed.recover().receipt
        self.assertEqual((receipt.reference, receipt.cents), ("saved-A", 18000))
        self.assertEqual(self.looked, self.sent)
        self.assertEqual(resumed.submit(replace(self.order, purchase="C")).status, "blocked")
        self.assertEqual(len(self.sent), 1)

    def test_changed_proposal_blocked_even_before_claim(self):
        self.bind()
        for diff in (dict(buyer="other"), dict(purchase="B"), dict(item="other"),
                     dict(cents=18001), dict(currency="USD"), dict(terms="two-units")):
            with self.subTest(diff=diff):
                self.assertEqual(self.handle.submit(replace(self.order, **diff)).status, "blocked")
        self.assertEqual(self.handle.submit(None).status, "blocked")
        self.assertFalse(self.sent)
        self.assertEqual(self.handle.submit(self.order).status, "pending")

    def test_wrong_actor_or_provider_cannot_use_an_approval(self):
        self.bind()
        for other in (replace(self.handle, buyer="other"),
                      replace(self.handle, adapter=replace(self.adapter, provider="other"))):
            proposal = replace(self.order, buyer=other.buyer)
            with self.assertRaises(ValueError):
                record_approval(other.adapter, other.action, proposal)
            self.assertEqual(other.submit(proposal).status, "blocked")
            self.assertEqual(other.recover().status, "blocked")
        self.assertFalse(self.sent or self.looked)

    def test_repeated_event_is_idempotent_and_cannot_rebind_either_key(self):
        self.bind()
        self.bind()
        for changed in (dict(purchase="B"), dict(cents=18300), dict(terms="other")):
            with self.assertRaises(ValueError):
                record_approval(self.adapter, self.handle.action, replace(self.order, **changed))
        with self.assertRaises(ValueError):
            record_approval(self.adapter, "other-event", self.order)
        self.assertEqual(self.handle.submit(self.order).status, "pending")
        self.bind()
        self.assertEqual(self.handle.submit(self.order).status, "blocked")
        self.assertEqual(len(self.sent), 1)

    def test_two_approved_identical_items_pending_at_once(self):
        self.bind()
        second = replace(self.handle, action="checkout-line-2")
        order_b = replace(self.order, purchase="B")
        record_approval(self.adapter, second.action, order_b)
        self.assertEqual(self.handle.submit(self.order).status, "pending")
        self.assertEqual(self.handle.submit(order_b).status, "blocked")
        self.assertEqual(second.submit(order_b).status, "pending")
        self.assertEqual(second.recover().receipt.reference, "saved-B")
        self.assertEqual(self.handle.recover().receipt.reference, "saved-A")
        self.assertEqual(len(self.sent), 2)

    def test_unavailable_evidence_never_allows_a_second_write(self):
        self.bind()
        self.handle.submit(self.order)
        other = replace(self.handle, adapter=replace(self.adapter, lookup=lambda r: Absent(r.reference)))
        self.assertEqual(other.recover().status, "pending")
        self.assertEqual(other.submit(self.order).status, "blocked")
        self.assertEqual(other.submit(replace(self.order, purchase="B")).status, "blocked")
        self.assertEqual(len(self.sent), 1)

    def test_concurrent_exact_and_relabeled_submissions(self):
        self.bind()
        gate = Barrier(10)
        def submit(i):
            worker = replace(self.handle, adapter=replace(self.adapter))
            proposal = self.order if i % 2 == 0 else replace(self.order, purchase=f"retry-{i}")
            gate.wait(timeout=10)
            return worker.submit(proposal).status
        with ThreadPoolExecutor(max_workers=10) as pool:
            outcomes = list(pool.map(submit, range(10)))
        self.assertEqual(outcomes.count("pending"), 1)
        self.assertEqual(outcomes.count("blocked"), 9)
        self.assertEqual([r.order for r in self.sent], [self.order])

    def test_conflicting_confirmation_events_are_atomic(self):
        gate = Barrier(2)
        def confirm(label):
            approval = replace(self.order, purchase=label)
            gate.wait(timeout=10)
            try:
                record_approval(self.adapter, self.handle.action, approval)
            except ValueError:
                return None
            return approval
        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [o for o in pool.map(confirm, ["A", "B"]) if o]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.handle.submit(winners[0]).status, "pending")
        self.assertEqual([r.order for r in self.sent], winners)


if __name__ == "__main__":
    unittest.main()
