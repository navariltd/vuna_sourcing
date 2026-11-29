# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from vuna_sourcing.api.rfq_tracker import find_rfqs, get_rfq_progress
from vuna_sourcing.api.transactions.supplier import decline_quote, get_rfq, save_quote, send_quote
from vuna_sourcing.tests import make_test_user
from vuna_sourcing.tests.sourcing_fixtures import SourcingFixtures


class TestRfqTracker(SourcingFixtures, IntegrationTestCase):
	"""The desk RFQ Tracker: where a request is, who it waits on and what comes next."""

	def setUp(self):
		self.buyer = make_test_user(["Purchase User"], first_name="Jane", last_name="Doe").name

	def progress(self, rfq, user=None):
		with self.set_user(user or self.buyer):
			return get_rfq_progress(rfq.name).data

	def states(self, data):
		return {stage["key"]: stage["state"] for stage in data["stages"]}

	def draft_rfq(self, supplier):
		doc = frappe.copy_doc(self.make_rfq([supplier]))
		doc.docstatus = 0
		doc.insert(ignore_permissions=True)
		return doc

	def test_a_draft_is_being_prepared_by_procurement(self):
		"""A draft waits on the procurement team to submit it."""
		supplier, _user = self.make_supplier()
		data = self.progress(self.draft_rfq(supplier))

		self.assertEqual(data["stage"], "prepare")
		self.assertEqual(data["headline"]["waiting_on"], "Procurement team")
		self.assertEqual(self.states(data)["prepare"], "current")
		self.assertEqual(self.states(data)["bidding"], "upcoming")

	def test_an_open_request_waits_on_suppliers_and_counts_replies(self):
		"""While bids are open, the tracker shows who has replied and how."""
		quoting, quoting_user = self.make_supplier()
		drafting, drafting_user = self.make_supplier()
		declining, declining_user = self.make_supplier()
		silent, _ = self.make_supplier()
		rfq = self.make_rfq([quoting, drafting, declining, silent])

		with self.set_user(quoting_user):
			send_quote(rfq.name, items=self.lines(get_rfq(rfq.name)), valid_till=add_days(nowdate(), 30))
		with self.set_user(drafting_user):
			save_quote(rfq.name, items=self.lines(get_rfq(rfq.name), rate=0))
		with self.set_user(declining_user):
			decline_quote(rfq.name, "Out of stock")

		data = self.progress(rfq)

		self.assertEqual(data["stage"], "bidding")
		self.assertEqual(data["headline"]["waiting_on"], "Suppliers")
		self.assertIn("1 of 4 suppliers have quoted", data["headline"]["next_step"])
		self.assertEqual(
			{row["supplier"]: row["response"] for row in data["suppliers"]},
			{quoting: "Quoted", drafting: "Drafting", declining: "Declined", silent: "No response"},
		)
		self.assertEqual(self.states(data)["prepare"], "done")
		self.assertEqual(self.states(data)["bidding"], "current")

	def test_a_closed_sealed_bid_waits_on_the_committee(self):
		"""After closing, a sealed bid waits for the opening committee."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		self.close_bids(rfq)

		data = self.progress(rfq)

		self.assertEqual(data["stage"], "opening")
		self.assertEqual(data["headline"]["waiting_on"], "Opening committee")
		self.assertEqual(self.states(data)["closed"], "done")
		self.assertEqual(self.states(data)["opening"], "current")

	def test_an_opened_sealed_bid_moves_to_choosing_a_supplier(self):
		"""Once opened, procurement compares quotations and awards."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		self.close_bids(rfq)
		self.open_bids(rfq)

		data = self.progress(rfq)

		self.assertEqual(data["stage"], "decision")
		self.assertEqual(data["headline"]["waiting_on"], "Procurement team")
		self.assertEqual(self.states(data)["opening"], "done")

	def test_an_open_bid_has_no_opening_step(self):
		"""Open bids are visible while they run, so there is nothing to open."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier], bidding_method="Open Bid")
		self.close_bids(rfq)

		data = self.progress(rfq)

		self.assertEqual(data["stage"], "decision")
		self.assertNotIn("opening", self.states(data))

	def test_an_awarded_request_waits_for_purchase_orders(self):
		"""With every item decided and no purchase order yet, procurement raises the orders."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		self.close_bids(rfq)
		self.open_bids(rfq)
		rfq.db_set("award_status", "Awarded")

		data = self.progress(rfq)

		self.assertEqual(data["stage"], "ordering")
		self.assertIn("Raise purchase orders", data["headline"]["next_step"])
		self.assertEqual(self.states(data)["decision"], "done")
		self.assertEqual(self.states(data)["ordering"], "current")

	def test_a_request_closed_without_an_award_is_finished(self):
		"""Not awarding anything ends the request with nothing waiting."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		self.close_bids(rfq)
		self.open_bids(rfq)
		rfq.db_set("award_status", "Not Awarded")

		data = self.progress(rfq)

		self.assertEqual(data["stage_label"], "Closed without an award")
		self.assertEqual(data["tone"], "gray", "not awarding is an ending, not a success")
		self.assertIsNone(data["headline"]["waiting_on"])
		self.assertTrue(all(state == "done" for state in self.states(data).values()))

	def test_a_cancelled_request_has_no_stages(self):
		"""A cancelled request says so and stops."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		rfq.cancel()

		data = self.progress(rfq)

		self.assertEqual((data["stage"], data["stages"]), ("cancelled", []))

	def test_find_searches_requests_by_number(self):
		"""The picker finds a request by part of its number and labels its stage."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier])

		with self.set_user(self.buyer):
			rows = find_rfqs(rfq.name[-5:]).data

		self.assertIn((rfq.name, "Open for bids"), [(row["name"], row["stage_label"]) for row in rows])

	def test_someone_without_rfq_access_is_refused(self):
		"""The page and its data need read access to Requests for Quotation."""
		supplier, _user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		outsider = make_test_user(["Sales User"], first_name="John", last_name="Doe").name

		with self.set_user(outsider):
			self.assertRaises(frappe.PermissionError, get_rfq_progress, rfq.name)
			self.assertRaises(frappe.PermissionError, find_rfqs)

	def test_a_supplier_cannot_read_another_suppliers_request_through_the_tracker(self):
		"""Read access is checked on the request itself, not only on the doctype."""
		invited, _ = self.make_supplier()
		_other, outsider = self.make_supplier()
		rfq = self.make_rfq([invited])

		with self.set_user(outsider):
			self.assertRaises(frappe.PermissionError, get_rfq_progress, rfq.name)

	def test_the_page_is_limited_to_buying_roles(self):
		"""The desk page itself is only offered to roles that work with requests."""
		roles = set(
			frappe.get_all("Has Role", filters={"parent": "rfq-tracker", "parenttype": "Page"}, pluck="role")
		)

		self.assertIn("Purchase User", roles)
		self.assertNotIn("Supplier", roles)
		self.assertNotIn("Customer", roles)
