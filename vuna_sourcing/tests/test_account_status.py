# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from vuna_sourcing.api.portal import get_session
from vuna_sourcing.api.transactions.credit_requests import (
	resubmit_credit_request,
	submit_credit_request,
	withdraw_credit_request,
)
from vuna_sourcing.api.transactions.customer import get_quotations
from vuna_sourcing.api.transactions.customer_orders import (
	attach_po_document,
	clear_order,
	delete_order,
	save_order,
	submit_order,
	withdraw_order,
)
from vuna_sourcing.api.transactions.supplier import (
	decline_quote,
	get_rfq,
	get_rfqs,
	save_quote,
	send_quote,
)
from vuna_sourcing.tests.sourcing_fixtures import SourcingFixtures

SETTINGS = "Sourcing Settings"
UNKNOWN = "_Test Not A Real Document"


class TestAccountStatus(SourcingFixtures, IntegrationTestCase):
	"""Frozen and on-hold customers and suppliers keep reading the portal but cannot act on it."""

	def setUp(self):
		for field in ("allow_customer_sales_orders", "allow_customer_credit_requests"):
			current = frappe.db.get_single_value(SETTINGS, field)
			self.addCleanup(frappe.db.set_single_value, SETTINGS, field, current)
			frappe.db.set_single_value(SETTINGS, field, 1)

	def customer_actions(self, customer):
		def upload_po_document():
			frappe.form_dict.customer = customer
			self.addCleanup(frappe.form_dict.pop, "customer", None)
			return attach_po_document()

		return {
			"save an order": lambda: save_order(customer, items=[]),
			"send an order": lambda: submit_order(customer, items=[]),
			"clear an order": lambda: clear_order(customer, UNKNOWN),
			"delete an order": lambda: delete_order(customer, UNKNOWN),
			"withdraw an order": lambda: withdraw_order(customer, UNKNOWN),
			"attach an LPO": upload_po_document,
			"request a credit note": lambda: submit_credit_request(customer, UNKNOWN),
			"resubmit a credit request": lambda: resubmit_credit_request(customer, UNKNOWN),
			"withdraw a credit request": lambda: withdraw_credit_request(customer, UNKNOWN),
		}

	def supplier_actions(self, rfq):
		return {
			"save a draft quote": lambda: save_quote(rfq.name, items=[]),
			"send a quote or bid": lambda: send_quote(rfq.name, items=[]),
			"decline to quote": lambda: decline_quote(rfq.name, "Out of stock"),
		}

	def assert_blocked(self, user, actions, pattern):
		with self.set_user(user):
			for label, action in actions.items():
				with self.subTest(action=label):
					self.assertRaisesRegex(frappe.ValidationError, pattern, action)

	def assert_not_blocked_by_status(self, user, actions):
		with self.set_user(user):
			for label, action in actions.items():
				with self.subTest(action=label):
					try:
						action()
					except (frappe.ValidationError, frappe.PermissionError) as error:
						self.assertNotRegex(str(error), "frozen|on hold")

	def test_a_frozen_customer_cannot_act(self):
		"""Every order and credit request action is refused with a plain explanation."""
		customer, user = self.make_customer()
		frappe.db.set_value("Customer", customer, "is_frozen", 1)

		self.assert_blocked(user, self.customer_actions(customer), "is frozen")

	def test_a_frozen_customer_still_sees_its_documents(self):
		"""Freezing stops changes, not reading."""
		customer, user = self.make_customer()
		frappe.db.set_value("Customer", customer, "is_frozen", 1)

		with self.set_user(user):
			self.assertEqual(get_quotations()["total"], 0)

	def test_a_customer_on_hold_cannot_act(self):
		"""A blocked customer with no release date is held indefinitely."""
		customer, user = self.make_customer()
		frappe.db.set_value("Customer", customer, {"on_hold": 1, "release_date": None})

		self.assert_blocked(user, self.customer_actions(customer), "is on hold, so")

	def test_a_customer_on_hold_is_told_when_it_ends(self):
		"""A hold with a future release date names that date."""
		customer, user = self.make_customer()
		frappe.db.set_value("Customer", customer, {"on_hold": 1, "release_date": add_days(nowdate(), 5)})

		self.assert_blocked(user, self.customer_actions(customer), "is on hold until")

	def test_a_hold_that_has_ended_no_longer_blocks(self):
		"""Once the release date passes, the customer can act again."""
		customer, user = self.make_customer()
		frappe.db.set_value("Customer", customer, {"on_hold": 1, "release_date": add_days(nowdate(), -1)})

		self.assert_not_blocked_by_status(user, self.customer_actions(customer))

	def test_an_active_customer_is_not_blocked(self):
		"""The check only refuses frozen or held accounts."""
		customer, user = self.make_customer()

		self.assert_not_blocked_by_status(user, self.customer_actions(customer))

	def test_a_frozen_supplier_cannot_quote_bid_or_decline(self):
		"""Quotes, bids and declines are all refused for a frozen supplier."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		frappe.db.set_value("Supplier", supplier, "is_frozen", 1)

		self.assert_blocked(user, self.supplier_actions(rfq), "is frozen")

	def test_a_frozen_supplier_still_sees_its_requests(self):
		"""Freezing stops changes, not reading."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		frappe.db.set_value("Supplier", supplier, "is_frozen", 1)

		with self.set_user(user):
			self.assertEqual([row["name"] for row in get_rfqs()["rows"]], [rfq.name])
			self.assertEqual(get_rfq(rfq.name)["name"], rfq.name)

	def test_a_supplier_held_for_everything_cannot_quote(self):
		"""A hold of type All covers quotations, as it does on the desk."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		frappe.db.set_value("Supplier", supplier, {"on_hold": 1, "hold_type": "All", "release_date": None})

		self.assert_blocked(user, self.supplier_actions(rfq), "is on hold")

	def test_a_supplier_held_for_invoices_or_payments_can_still_quote(self):
		"""Invoice and payment holds stop billing on the desk, not quoting."""
		for hold_type in ("Invoices", "Payments"):
			with self.subTest(hold_type=hold_type):
				supplier, user = self.make_supplier()
				rfq = self.make_rfq([supplier])
				frappe.db.set_value("Supplier", supplier, {"on_hold": 1, "hold_type": hold_type})

				with self.set_user(user):
					decline_quote(rfq.name, "Out of stock")

	def test_a_disabled_account_cannot_act_either(self):
		"""Disabled accounts are refused as having no access, before any status check."""
		customer, customer_user = self.make_customer()
		supplier, supplier_user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		frappe.db.set_value("Customer", customer, "disabled", 1)
		frappe.db.set_value("Supplier", supplier, "disabled", 1)

		for user, actions in (
			(customer_user, self.customer_actions(customer)),
			(supplier_user, self.supplier_actions(rfq)),
		):
			with self.set_user(user):
				for label, action in actions.items():
					with self.subTest(action=label):
						self.assertRaises(frappe.PermissionError, action)

	def test_the_session_reports_each_accounts_status(self):
		"""The portal is told which accounts are frozen or on hold, and until when."""
		frozen, user = self.make_customer()
		held, _ = self.make_customer()
		doc = frappe.get_doc("Customer", held)
		doc.append("portal_users", {"user": user})
		doc.save(ignore_permissions=True)
		release = add_days(nowdate(), 3)
		frappe.db.set_value("Customer", frozen, "is_frozen", 1)
		frappe.db.set_value("Customer", held, {"on_hold": 1, "release_date": release})

		with self.set_user(user):
			parties = {party["name"]: party for party in get_session()["parties"]}

		self.assertEqual((parties[frozen]["status"], parties[frozen]["hold_until"]), ("Frozen", None))
		self.assertEqual((parties[held]["status"], parties[held]["hold_until"]), ("On Hold", release))
