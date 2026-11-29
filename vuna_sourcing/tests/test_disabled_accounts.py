# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from vuna_sourcing.api.portal import get_party, get_session
from vuna_sourcing.api.transactions.customer import get_quotation, get_quotations
from vuna_sourcing.api.transactions.supplier import get_rfq, get_rfqs
from vuna_sourcing.tests.sourcing_fixtures import SourcingFixtures


class TestDisabledAccounts(SourcingFixtures, IntegrationTestCase):
	"""Disabling a customer or supplier closes its documents on the portal."""

	def make_quotation(self, customer):
		doc = frappe.get_doc(
			{
				"doctype": "Quotation",
				"quotation_to": "Customer",
				"party_name": customer,
				"company": self.company,
				"transaction_date": nowdate(),
				"valid_till": add_days(nowdate(), 30),
				"currency": frappe.get_cached_value("Company", self.company, "default_currency"),
				"conversion_rate": 1,
				"items": [
					{"item_code": self.item, "qty": 5, "rate": 100, "uom": "Nos", "conversion_factor": 1}
				],
			}
		)
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert()
		doc.submit()
		return doc

	def disable(self, doctype, name):
		frappe.db.set_value(doctype, name, "disabled", 1)

	def test_a_disabled_customer_no_longer_sees_its_documents(self):
		"""Lists come back empty and opening a document explains the account is disabled."""
		customer, user = self.make_customer()
		quotation = self.make_quotation(customer)
		self.disable("Customer", customer)

		with self.set_user(user):
			self.assertEqual(get_quotations()["rows"], [])
			self.assertRaises(frappe.PermissionError, get_quotation, quotation.name)
			self.assertRaisesRegex(frappe.PermissionError, "disabled", get_party, "Customer", customer)

	def test_the_generic_api_hides_a_disabled_customers_documents(self):
		"""The permission hooks drop the disabled account too, not only the portal endpoints."""
		customer, user = self.make_customer()
		self.make_quotation(customer)
		self.disable("Customer", customer)

		with self.set_user(user):
			self.assertEqual(frappe.get_list("Quotation", pluck="name"), [])

	def test_the_session_still_lists_a_disabled_account(self):
		"""The portal needs to know the account exists so it can say it was disabled."""
		customer, user = self.make_customer()
		self.disable("Customer", customer)

		with self.set_user(user):
			parties = get_session()["parties"]

		self.assertEqual([(party["name"], party["disabled"]) for party in parties], [(customer, True)])

	def test_other_accounts_keep_working(self):
		"""Someone acting for two customers keeps the one that is still enabled."""
		disabled, user = self.make_customer()
		active, _ = self.make_customer()
		doc = frappe.get_doc("Customer", active)
		doc.append("portal_users", {"user": user})
		doc.save(ignore_permissions=True)
		kept = self.make_quotation(active)
		self.make_quotation(disabled)
		self.disable("Customer", disabled)

		with self.set_user(user):
			self.assertEqual([row["name"] for row in get_quotations()["rows"]], [kept.name])

	def test_a_disabled_supplier_no_longer_sees_its_requests(self):
		"""A disabled supplier loses its quotation requests on the portal."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		self.disable("Supplier", supplier)

		with self.set_user(user):
			self.assertEqual(get_rfqs()["rows"], [])
			self.assertRaises(frappe.PermissionError, get_rfq, rfq.name)

	def test_enabling_again_restores_access(self):
		"""Disabling hides documents; it does not remove them."""
		customer, user = self.make_customer()
		quotation = self.make_quotation(customer)
		self.disable("Customer", customer)
		frappe.db.set_value("Customer", customer, "disabled", 0)

		with self.set_user(user):
			self.assertEqual([row["name"] for row in get_quotations()["rows"]], [quotation.name])
