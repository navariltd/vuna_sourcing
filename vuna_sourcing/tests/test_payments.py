# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

from unittest.mock import patch
from urllib.parse import quote

import frappe
from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from vuna_sourcing.api.portal import get_session
from vuna_sourcing.api.transactions.payments import (
	PAYABLE_DOCTYPES,
	get_payment_options,
	request_payment,
)
from vuna_sourcing.tests.sourcing_fixtures import SourcingFixtures

LINK_GATEWAY = "_Test Payment Link Gateway"
PROMPT_ONLY_GATEWAY = "_Test Prompt Only Gateway"
CONTROLLER_LOOKUPS = (
	"vuna_sourcing.api.transactions.payments.get_payment_gateway_controller",
	"vuna_sourcing.vuna_sourcing.doctype.sourcing_settings.sourcing_settings.get_payment_gateway_controller",
)
PAYMENT_PAGE = "https://pay.example/checkout?doc=PR-{0}"


class PaymentLinkGateway:
	def __init__(self):
		self.links = []
		self.failing = False
		self.returns_url = True
		self.currency_error = None

	def validate_transaction_currency(self, currency):
		if self.currency_error:
			frappe.throw(self.currency_error)

	def get_payment_url(self, **kwargs):
		if self.failing:
			frappe.throw("The gateway is down.")
		self.links.append(kwargs)
		return PAYMENT_PAGE.format(len(self.links)) if self.returns_url else None


class PromptOnlyGateway:
	def request_for_payment(self, **kwargs):
		return None


class TestPortalPayments(SourcingFixtures, IntegrationTestCase):
	"""Customers paying orders, invoices and their account from the portal through a payment page."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for gateway in (LINK_GATEWAY, PROMPT_ONLY_GATEWAY):
			if not frappe.db.exists("Payment Gateway", gateway):
				frappe.get_doc({"doctype": "Payment Gateway", "gateway": gateway}).insert(
					ignore_permissions=True
				)
		frappe.db.commit()  # nosemgrep

	def setUp(self):
		self.gateway = PaymentLinkGateway()
		self.controllers = {LINK_GATEWAY: self.gateway, PROMPT_ONLY_GATEWAY: PromptOnlyGateway()}
		for target in CONTROLLER_LOOKUPS:
			patcher = patch(target, side_effect=self.controller_for)
			patcher.start()
			self.addCleanup(patcher.stop)

		self.addCleanup(self.restore_settings, frappe.get_single("Sourcing Settings").as_dict())
		self.configure()

		self.customer, self.user = self.make_customer()
		frappe.db.set_value("Customer", self.customer, "mobile_no", "0712 345 678")

	def restore_settings(self, previous):
		settings = frappe.get_single("Sourcing Settings")
		settings.allow_payments = previous.allow_payments
		settings.set(
			"payable_documents", [{"document_type": row.document_type} for row in previous.payable_documents]
		)
		settings.set(
			"payment_gateways",
			[
				{"payment_gateway": row.payment_gateway, "label": row.label}
				for row in previous.payment_gateways
			],
		)
		settings.flags.ignore_validate = True
		settings.save()

	def controller_for(self, gateway):
		if gateway not in self.controllers:
			frappe.throw(f"{gateway} Settings not found")
		return self.controllers[gateway]

	def configure(
		self,
		allow_payments=1,
		payable_documents=None,
		payment_gateways=None,
	):
		settings = frappe.get_single("Sourcing Settings")
		settings.allow_payments = allow_payments
		settings.set(
			"payable_documents",
			payable_documents
			if payable_documents is not None
			else [{"document_type": doctype} for doctype in PAYABLE_DOCTYPES],
		)
		settings.set(
			"payment_gateways",
			payment_gateways
			if payment_gateways is not None
			else [{"payment_gateway": LINK_GATEWAY, "label": "M-Pesa"}],
		)
		settings.save()

	def make_order(self, customer=None, qty=5, rate=100):
		order = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer or self.customer,
				"company": self.company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 7),
				"currency": frappe.get_cached_value("Company", self.company, "default_currency"),
				"conversion_rate": 1,
				"items": [
					{
						"item_code": self.item,
						"qty": qty,
						"rate": rate,
						"uom": "Nos",
						"conversion_factor": 1,
						"warehouse": self.warehouse,
						"delivery_date": add_days(nowdate(), 7),
					}
				],
			}
		)
		order.flags.ignore_permissions = True
		order.flags.ignore_mandatory = True
		order.insert()
		order.submit()
		return order

	def make_invoice(self, customer=None):
		invoice = make_sales_invoice(self.make_order(customer).name)
		invoice.due_date = add_days(nowdate(), 30)
		invoice.flags.ignore_permissions = True
		invoice.flags.ignore_mandatory = True
		invoice.insert()
		invoice.submit()
		return invoice

	def options(self, document_type, name=None, customer=None, user=None):
		with self.set_user(user or self.user):
			return get_payment_options(customer or self.customer, document_type, name)

	def pay(self, document_type, name=None, user=None, customer=None, **values):
		payment = {"gateway": LINK_GATEWAY, **values}
		with self.set_user(user or self.user):
			return request_payment(
				customer=customer or self.customer, document_type=document_type, name=name, **payment
			)

	def test_an_invoice_is_paid_on_the_gateways_payment_page(self):
		"""Pay asks the gateway for a payment page for what is owed and returns it to open."""
		invoice = self.make_invoice()

		options = self.options("Sales Invoice", invoice.name).data
		response = self.pay("Sales Invoice", invoice.name)

		self.assertTrue(options["payable"])
		self.assertEqual(options["amount_due"], 500)
		self.assertEqual(options["gateways"], [{"gateway": LINK_GATEWAY, "label": "M-Pesa"}])
		self.assertTrue(response.ok, response.message)
		self.assertEqual(response.data["url"], PAYMENT_PAGE.format(1))
		[link] = self.gateway.links
		self.assertEqual(link["reference_doctype"], "Sales Invoice")
		self.assertEqual(link["reference_docname"], invoice.name)
		self.assertEqual(link["amount"], 500)
		self.assertEqual(link["party"], self.customer)
		self.assertEqual(link["payment_gateway"], LINK_GATEWAY)
		self.assertEqual(link["phone_number"], "254712345678")
		self.assertEqual(link["payer_email"], self.user)

	def test_paying_brings_the_customer_back_to_what_they_paid(self):
		"""The payment page returns to the invoice, the order, or the portal home for the account."""
		invoice = self.make_invoice()
		order = self.make_order()

		self.pay("Sales Invoice", invoice.name)
		self.pay("Sales Order", order.name, amount=100)
		self.pay("Customer", amount=100)

		self.assertEqual(
			[link["redirect_to"] for link in self.gateway.links],
			[
				f"/vuna-sourcing/sales-invoices/{quote(invoice.name, safe='')}",
				f"/vuna-sourcing/sales-orders/{quote(order.name, safe='')}",
				"/vuna-sourcing",
			],
		)

	def test_an_invoice_is_always_paid_in_full_whatever_amount_is_sent(self):
		"""The payment page asks for the invoice's outstanding; an amount the customer sends is ignored."""
		invoice = self.make_invoice()

		self.assertFalse(self.options("Sales Invoice", invoice.name).data["amount_editable"])
		response = self.pay("Sales Invoice", invoice.name, amount=100)

		self.assertTrue(response.ok, response.message)
		self.assertEqual(response.data["amount"], 500)
		self.assertEqual(self.gateway.links[0]["amount"], 500)

	def test_an_invoice_payment_uses_the_outstanding_at_the_time_of_paying(self):
		"""A part payment made elsewhere lowers what the next payment page asks for."""
		invoice = self.make_invoice()
		frappe.db.set_value("Sales Invoice", invoice.name, "outstanding_amount", 320)

		self.pay("Sales Invoice", invoice.name, amount=500)

		self.assertEqual(self.gateway.links[0]["amount"], 320)

	def test_orders_and_the_account_let_the_customer_choose_the_amount(self):
		"""Only invoices fix the amount; orders and account payments stay editable."""
		order = self.make_order()

		self.assertTrue(self.options("Sales Order", order.name).data["amount_editable"])
		self.assertTrue(self.options("Customer").data["amount_editable"])

	def test_an_order_can_be_paid_in_part_but_not_beyond_what_is_owed(self):
		"""A smaller amount goes through as asked; more than the order total is refused."""
		order = self.make_order()

		self.assertRaises(frappe.ValidationError, self.pay, "Sales Order", order.name, amount=501)
		response = self.pay("Sales Order", order.name, amount=200)

		self.assertTrue(response.ok, response.message)
		self.assertEqual(self.gateway.links[0]["amount"], 200)

	def test_a_customer_pays_any_amount_onto_their_account(self):
		"""Paying the account needs an amount the customer chooses, with no amount owed shown."""
		self.assertIsNone(self.options("Customer").data["amount_due"])
		self.assertRaises(frappe.ValidationError, self.pay, "Customer")
		self.assertRaises(frappe.ValidationError, self.pay, "Customer", amount=-5)

		response = self.pay("Customer", amount=250000)

		self.assertTrue(response.ok, response.message)
		self.assertEqual(self.gateway.links[0]["reference_doctype"], "Customer")
		self.assertEqual(self.gateway.links[0]["reference_docname"], self.customer)
		self.assertEqual(self.gateway.links[0]["amount"], 250000)

	def test_a_gateway_error_reaches_the_customer_and_nothing_opens(self):
		"""A gateway that cannot make a payment page, or gives none back, leaves the customer on the portal."""
		invoice = self.make_invoice()
		self.gateway.failing = True
		self.assertRaises(frappe.ValidationError, self.pay, "Sales Invoice", invoice.name)

		self.gateway.failing = False
		self.gateway.returns_url = False
		with self.assertRaises(frappe.ValidationError) as caught:
			self.pay("Sales Invoice", invoice.name)
		self.assertIn("not available right now", str(caught.exception))

	def test_the_gateway_checks_the_currency_first(self):
		"""A gateway that cannot take the document's currency refuses before any payment page is made."""
		invoice = self.make_invoice()
		self.gateway.currency_error = "This gateway only takes KES."

		self.assertRaises(frappe.ValidationError, self.pay, "Sales Invoice", invoice.name)
		self.assertEqual(self.gateway.links, [])

	def test_another_customers_invoice_cannot_be_paid(self):
		"""A user cannot see or pay an invoice that belongs to a customer they are not linked to."""
		other_customer, _other_user = self.make_customer()
		invoice = self.make_invoice(other_customer)

		self.assertRaises(frappe.PermissionError, self.options, "Sales Invoice", invoice.name)
		self.assertRaises(frappe.PermissionError, self.pay, "Sales Invoice", invoice.name)
		self.assertRaises(
			frappe.PermissionError, self.pay, "Sales Invoice", invoice.name, customer=other_customer
		)
		self.assertEqual(self.gateway.links, [])

	def test_nothing_can_be_paid_when_payments_are_off(self):
		"""Turning payments off closes both the options and the payment request, and hides the feature."""
		invoice = self.make_invoice()
		self.configure(allow_payments=0)

		self.assertRaises(frappe.PermissionError, self.options, "Sales Invoice", invoice.name)
		self.assertRaises(frappe.PermissionError, self.pay, "Sales Invoice", invoice.name)
		with self.set_user(self.user):
			self.assertFalse(get_session()["features"]["payments"])

	def test_a_document_type_not_listed_in_settings_cannot_be_paid(self):
		"""Only the document types the desk listed can be paid."""
		order = self.make_order()
		self.configure(payable_documents=[{"document_type": "Sales Invoice"}])

		self.assertRaises(frappe.PermissionError, self.pay, "Sales Order", order.name)
		self.assertRaises(frappe.PermissionError, self.pay, "Purchase Invoice", "anything")

	def test_a_closed_order_or_a_paid_invoice_is_not_payable(self):
		"""Documents with nothing left to pay explain why and open no payment page."""
		order = self.make_order()
		order.update_status("Closed")
		invoice = self.make_invoice()
		frappe.db.set_value("Sales Invoice", invoice.name, "outstanding_amount", 0)

		closed = self.pay("Sales Order", order.name)
		paid = self.pay("Sales Invoice", invoice.name)

		self.assertFalse(closed.ok)
		self.assertFalse(paid.ok)
		self.assertFalse(self.options("Sales Invoice", invoice.name).data["payable"])
		self.assertEqual(self.gateway.links, [])

	def test_a_frozen_account_cannot_pay(self):
		"""Payments on a frozen account are refused, as the desk would refuse to record them."""
		invoice = self.make_invoice()
		frappe.db.set_value("Customer", self.customer, "is_frozen", 1)

		self.assertFalse(self.pay("Sales Invoice", invoice.name).ok)
		self.assertEqual(self.gateway.links, [])

	def test_only_offered_gateways_are_accepted(self):
		"""A gateway that is not listed in settings is refused."""
		invoice = self.make_invoice()

		self.assertRaises(
			frappe.ValidationError, self.pay, "Sales Invoice", invoice.name, gateway=PROMPT_ONLY_GATEWAY
		)
		self.assertEqual(self.gateway.links, [])

	def test_a_gateway_that_is_not_set_up_gives_a_plain_message(self):
		"""A gateway whose settings are missing is reported as unavailable, without setup details."""
		invoice = self.make_invoice()
		self.controllers.pop(LINK_GATEWAY)

		with self.assertRaises(frappe.ValidationError) as caught:
			self.pay("Sales Invoice", invoice.name)

		self.assertIn("not available right now", str(caught.exception))

	def test_settings_refuse_a_gateway_without_a_payment_page(self):
		"""A gateway that cannot give a payment page cannot be offered, and payments need a gateway and a document type."""
		self.assertRaises(
			frappe.ValidationError,
			self.configure,
			payment_gateways=[{"payment_gateway": PROMPT_ONLY_GATEWAY}],
		)
		self.assertRaises(frappe.ValidationError, self.configure, payment_gateways=[])
		self.assertRaises(frappe.ValidationError, self.configure, payable_documents=[])

	def test_duplicate_settings_rows_are_dropped(self):
		"""Listing a gateway or document type twice keeps one row."""
		self.configure(
			payable_documents=[{"document_type": "Sales Invoice"}, {"document_type": "Sales Invoice"}],
			payment_gateways=[{"payment_gateway": LINK_GATEWAY}, {"payment_gateway": LINK_GATEWAY}],
		)

		settings = frappe.get_single("Sourcing Settings")
		self.assertEqual(len(settings.payable_documents), 1)
		self.assertEqual(len(settings.payment_gateways), 1)
