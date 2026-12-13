# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from vuna_sourcing.api.portal import get_session
from vuna_sourcing.api.transactions.payments import (
	PAYABLE_DOCTYPES,
	find_payable,
	get_payment_options,
	get_payment_status,
	release_prompt,
	request_payment,
)
from vuna_sourcing.tests.sourcing_fixtures import SourcingFixtures

PHONE_GATEWAY = "_Test Phone Prompt Gateway"
REDIRECT_GATEWAY = "_Test Redirect Gateway"
CONTROLLER_LOOKUPS = (
	"vuna_sourcing.api.transactions.payments.get_payment_gateway_controller",
	"vuna_sourcing.vuna_sourcing.doctype.sourcing_settings.sourcing_settings.get_payment_gateway_controller",
)


PROMPT_DOCTYPE = "_Test Prompt"
PROMPT_LOOKUPS = "vuna_sourcing.api.transactions.payments"


class PhonePromptGateway:
	def __init__(self):
		self.prompts = []
		self.rows = {}
		self.failing = False
		self.returns_requests = True
		self.initial_status = "Pending"
		self.initial_reason = None

	def validate_transaction_currency(self, currency):
		pass

	def request_for_payment(self, **kwargs):
		if self.failing:
			frappe.throw("The gateway is down.")
		self.prompts.append(kwargs)
		name = f"PROMPT-{len(self.prompts)}"
		self.rows[name] = frappe._dict(
			name=name,
			status=self.initial_status,
			amount=kwargs["request_amount"],
			result_description=self.initial_reason,
		)
		return [name] if self.returns_requests else None

	def settle(self, status, reason=None):
		for row in self.rows.values():
			row.status = status
			row.result_description = reason


class RedirectOnlyGateway:
	def validate_transaction_currency(self, currency):
		pass

	def get_payment_url(self, **kwargs):
		return "/pay"


class TestPortalPayments(SourcingFixtures, IntegrationTestCase):
	"""Customers paying orders, invoices and their account from the portal with a phone prompt."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for gateway in (PHONE_GATEWAY, REDIRECT_GATEWAY):
			if not frappe.db.exists("Payment Gateway", gateway):
				frappe.get_doc({"doctype": "Payment Gateway", "gateway": gateway}).insert(
					ignore_permissions=True
				)
		frappe.db.commit()  # nosemgrep

	def setUp(self):
		self.gateway = PhonePromptGateway()
		self.controllers = {PHONE_GATEWAY: self.gateway, REDIRECT_GATEWAY: RedirectOnlyGateway()}
		for target in CONTROLLER_LOOKUPS:
			patcher = patch(target, side_effect=self.controller_for)
			patcher.start()
			self.addCleanup(patcher.stop)
		for helper, fake in (
			("submitted_prompts", self.fake_submitted_prompts),
			("prompt_rows", self.fake_prompt_rows),
		):
			patcher = patch(f"{PROMPT_LOOKUPS}.{helper}", side_effect=fake)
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

	def fake_submitted_prompts(self, result):
		return [(PROMPT_DOCTYPE, name) for name in result or []]

	def fake_prompt_rows(self, prompts):
		return {
			(doctype, name): self.gateway.rows[name] for doctype, name in prompts if name in self.gateway.rows
		}

	def status(self, tracking, user=None):
		with self.set_user(user or self.user):
			return get_payment_status(tracking)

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
			else [{"payment_gateway": PHONE_GATEWAY, "label": "M-Pesa"}],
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
		payment = {"gateway": PHONE_GATEWAY, "phone_number": "0712345678", **values}
		with self.set_user(user or self.user):
			response = request_payment(
				customer=customer or self.customer, document_type=document_type, name=name, **payment
			)
		if response.ok:
			self.addCleanup(self.release, document_type, name or self.customer)
		return response

	def release(self, document_type, name):
		with self.set_user(self.user):
			payable = find_payable(self.customer, document_type, name)
		release_prompt(payable)

	def test_an_invoice_is_paid_with_a_prompt_to_the_customers_phone(self):
		"""The customer sees what is owed and their mobile, and the gateway prompts that phone for it."""
		invoice = self.make_invoice()

		options = self.options("Sales Invoice", invoice.name).data
		response = self.pay("Sales Invoice", invoice.name, phone_number=options["phone_number"])

		self.assertTrue(options["payable"])
		self.assertEqual(options["amount_due"], 500)
		self.assertEqual(options["phone_number"], "254712345678")
		self.assertEqual(options["gateways"], [{"gateway": PHONE_GATEWAY, "label": "M-Pesa"}])
		self.assertTrue(response.ok, response.message)
		[prompt] = self.gateway.prompts
		self.assertEqual(prompt["reference_doctype"], "Sales Invoice")
		self.assertEqual(prompt["reference_docname"], invoice.name)
		self.assertEqual(prompt["request_amount"], 500)
		self.assertEqual(prompt["phone_number"], "254712345678")
		self.assertEqual(prompt["sender"], "254712345678")
		self.assertEqual(prompt["party"], self.customer)

	def test_an_order_can_be_paid_in_part_but_not_beyond_what_is_owed(self):
		"""A smaller amount goes through as asked; more than the order total is refused."""
		order = self.make_order()

		self.assertRaises(frappe.ValidationError, self.pay, "Sales Order", order.name, amount=501)
		response = self.pay("Sales Order", order.name, amount=200)

		self.assertTrue(response.ok, response.message)
		self.assertEqual(self.gateway.prompts[0]["request_amount"], 200)

	def test_a_customer_pays_any_amount_onto_their_account(self):
		"""Paying the account needs an amount the customer chooses, with no amount owed shown."""
		self.assertIsNone(self.options("Customer").data["amount_due"])
		self.assertRaises(frappe.ValidationError, self.pay, "Customer")
		self.assertRaises(frappe.ValidationError, self.pay, "Customer", amount=-5)

		response = self.pay("Customer", amount=250000)

		self.assertTrue(response.ok, response.message)
		self.assertEqual(self.gateway.prompts[0]["reference_doctype"], "Customer")
		self.assertEqual(self.gateway.prompts[0]["reference_docname"], self.customer)
		self.assertEqual(self.gateway.prompts[0]["request_amount"], 250000)

	def test_a_prompt_the_gateway_rejects_is_reported_and_can_be_retried(self):
		"""When the gateway rejects every prompt the customer is told, and may try again at once."""
		invoice = self.make_invoice()
		self.gateway.initial_status = "Failed"
		self.gateway.initial_reason = "Bad Request - Invalid CallBackURL"

		rejected = self.pay("Sales Invoice", invoice.name)
		self.gateway.initial_status = "Pending"
		retried = self.pay("Sales Invoice", invoice.name)

		self.assertFalse(rejected.ok)
		self.assertIn("could not send the payment prompt", rejected.message)
		self.assertNotIn("CallBackURL", rejected.message)
		self.assertTrue(retried.ok, retried.message)
		self.assertEqual(len(self.gateway.prompts), 2)

	def test_the_customer_follows_a_prompt_until_it_is_paid(self):
		"""The status moves from waiting to paid once the gateway completes the request."""
		invoice = self.make_invoice()
		tracking = self.pay("Sales Invoice", invoice.name).data["tracking"]

		waiting = self.status(tracking)
		self.gateway.settle("Completed")
		paid = self.status(tracking)

		self.assertEqual(waiting.data["state"], "waiting")
		self.assertEqual(paid.data["state"], "paid")

	def test_a_cancelled_prompt_tells_the_customer_why(self):
		"""A prompt the customer cancels or that times out ends as failed with the gateway's reason."""
		invoice = self.make_invoice()
		tracking = self.pay("Sales Invoice", invoice.name).data["tracking"]

		self.gateway.settle("Cancelled", "Request cancelled by user")
		failed = self.status(tracking)

		self.assertEqual(failed.data["state"], "failed")
		self.assertIn("Request cancelled by user", failed.message)

	def test_only_the_user_who_paid_can_follow_the_payment(self):
		"""Another portal user cannot read the status of someone else's payment."""
		invoice = self.make_invoice()
		tracking = self.pay("Sales Invoice", invoice.name).data["tracking"]
		_other_customer, other_user = self.make_customer()

		self.assertFalse(self.status(tracking, user=other_user).ok)
		self.assertFalse(self.status("made-up-token").ok)

	def test_a_gateway_that_returns_nothing_is_not_followed(self):
		"""Gateways that do not report their requests still send the prompt, without status tracking."""
		invoice = self.make_invoice()
		self.gateway.returns_requests = False

		response = self.pay("Sales Invoice", invoice.name)

		self.assertTrue(response.ok, response.message)
		self.assertIsNone(response.data["tracking"])

	def test_another_customers_invoice_cannot_be_paid(self):
		"""A user cannot see or pay an invoice that belongs to a customer they are not linked to."""
		other_customer, _other_user = self.make_customer()
		invoice = self.make_invoice(other_customer)

		self.assertRaises(frappe.PermissionError, self.options, "Sales Invoice", invoice.name)
		self.assertRaises(frappe.PermissionError, self.pay, "Sales Invoice", invoice.name)
		self.assertRaises(
			frappe.PermissionError, self.pay, "Sales Invoice", invoice.name, customer=other_customer
		)
		self.assertEqual(self.gateway.prompts, [])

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
		"""Documents with nothing left to pay explain why and send no prompt."""
		order = self.make_order()
		order.update_status("Closed")
		invoice = self.make_invoice()
		frappe.db.set_value("Sales Invoice", invoice.name, "outstanding_amount", 0)

		closed = self.pay("Sales Order", order.name)
		paid = self.pay("Sales Invoice", invoice.name)

		self.assertFalse(closed.ok)
		self.assertFalse(paid.ok)
		self.assertFalse(self.options("Sales Invoice", invoice.name).data["payable"])
		self.assertEqual(self.gateway.prompts, [])

	def test_a_frozen_account_cannot_pay(self):
		"""Payments on a frozen account are refused, as the desk would refuse to record them."""
		invoice = self.make_invoice()
		frappe.db.set_value("Customer", self.customer, "is_frozen", 1)

		self.assertFalse(self.pay("Sales Invoice", invoice.name).ok)
		self.assertEqual(self.gateway.prompts, [])

	def test_only_offered_gateways_and_kenyan_mobiles_are_accepted(self):
		"""A gateway not in settings or a phone number that is not a Kenyan mobile is refused."""
		invoice = self.make_invoice()

		self.assertRaises(
			frappe.ValidationError, self.pay, "Sales Invoice", invoice.name, gateway=REDIRECT_GATEWAY
		)
		self.assertRaises(
			frappe.ValidationError, self.pay, "Sales Invoice", invoice.name, phone_number="+1 202 555 0100"
		)
		self.assertEqual(self.gateway.prompts, [])

	def test_a_second_prompt_within_a_minute_is_refused_unless_the_first_failed(self):
		"""A failed prompt can be retried at once; a sent one blocks repeats for a minute."""
		invoice = self.make_invoice()
		self.gateway.failing = True
		self.assertRaises(frappe.ValidationError, self.pay, "Sales Invoice", invoice.name)

		self.gateway.failing = False
		first = self.pay("Sales Invoice", invoice.name)
		second = self.pay("Sales Invoice", invoice.name)

		self.assertTrue(first.ok, first.message)
		self.assertFalse(second.ok)
		self.assertEqual(len(self.gateway.prompts), 1)

	def test_a_gateway_that_is_not_set_up_gives_a_plain_message(self):
		"""A gateway whose settings are missing is reported as unavailable, without setup details."""
		invoice = self.make_invoice()
		self.controllers.pop(PHONE_GATEWAY)

		with self.assertRaises(frappe.ValidationError) as caught:
			self.pay("Sales Invoice", invoice.name)

		self.assertIn("not available right now", str(caught.exception))

	def test_settings_refuse_a_gateway_that_cannot_prompt_a_phone(self):
		"""A redirect-only gateway cannot be offered, and payments need a gateway and a document type."""
		self.assertRaises(
			frappe.ValidationError,
			self.configure,
			payment_gateways=[{"payment_gateway": REDIRECT_GATEWAY}],
		)
		self.assertRaises(frappe.ValidationError, self.configure, payment_gateways=[])
		self.assertRaises(frappe.ValidationError, self.configure, payable_documents=[])

	def test_duplicate_settings_rows_are_dropped(self):
		"""Listing a gateway or document type twice keeps one row."""
		self.configure(
			payable_documents=[{"document_type": "Sales Invoice"}, {"document_type": "Sales Invoice"}],
			payment_gateways=[{"payment_gateway": PHONE_GATEWAY}, {"payment_gateway": PHONE_GATEWAY}],
		)

		settings = frappe.get_single("Sourcing Settings")
		self.assertEqual(len(settings.payable_documents), 1)
		self.assertEqual(len(settings.payment_gateways), 1)
