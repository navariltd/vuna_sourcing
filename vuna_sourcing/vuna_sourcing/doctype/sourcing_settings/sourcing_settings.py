# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr, flt
from payments.utils import get_payment_gateway_controller

from vuna_sourcing.vuna_sourcing.doctype.sourcing_order_field.sourcing_order_field import (
	validate_order_fields,
)

EMAIL_ACCOUNT = "Email Account"


def unique_rows(rows: list, field: str) -> list:
	seen = set()
	kept = []
	for row in rows or []:
		value = row.get(field)
		if value and value not in seen:
			seen.add(value)
			kept.append(row)
	for idx, row in enumerate(kept, start=1):
		row.idx = idx
	return kept


class SourcingSettings(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from vuna_sourcing.vuna_sourcing.doctype.sourcing_order_field.sourcing_order_field import (
			SourcingOrderField,
		)
		from vuna_sourcing.vuna_sourcing.doctype.sourcing_payable_document.sourcing_payable_document import (
			SourcingPayableDocument,
		)
		from vuna_sourcing.vuna_sourcing.doctype.vuna_sourcing_payment_gateway_item.vuna_sourcing_payment_gateway_item import (
			VunaSourcingPaymentGatewayItem,
		)

		accept_customer_applications: DF.Check
		accept_supplier_applications: DF.Check
		allow_any_member_to_open: DF.Check
		allow_customer_credit_requests: DF.Check
		allow_customer_sales_orders: DF.Check
		allow_customer_team_management: DF.Check
		allow_opening_before_bids_close: DF.Check
		allow_opening_below_minimum: DF.Check
		allow_payments: DF.Check
		allowed_file_types: DF.Data | None
		brand_logo: DF.AttachImage | None
		brand_name: DF.Data | None
		contact_email: DF.Data | None
		create_address_on_approval: DF.Check
		create_contact_on_approval: DF.Check
		create_purchase_orders_on_award: DF.Check
		default_customer_group: DF.Link | None
		default_ordering_company: DF.Link | None
		default_supplier_group: DF.Link | None
		default_territory: DF.Link | None
		invitation_validity_days: DF.Int
		link_portal_user_on_approval: DF.Check
		max_file_size_mb: DF.Float
		notification_email_account: DF.Link | None
		notify_applicant: DF.Check
		notify_customer_of_credit_decisions: DF.Check
		notify_reviewers: DF.Check
		payable_documents: DF.Table[SourcingPayableDocument]
		payment_gateways: DF.Table[VunaSourcingPaymentGatewayItem]
		portal_order_fields: DF.Table[SourcingOrderField]
		registration_mode: DF.Literal["Invitation Only", "Open to Public"]
		require_branch_for_branch_customers: DF.Check
		require_po_document: DF.Check
		require_po_number: DF.Check
		reviewer_role: DF.Link | None
		show_customer_credit_limits: DF.Check
	# end: auto-generated types

	def validate(self):
		validate_order_fields(self)

		if flt(self.max_file_size_mb) < 0:
			frappe.throw(_("Maximum File Size (MB) cannot be negative."))

		if cint(self.invitation_validity_days) < 0:
			frappe.throw(_("Invitation Valid For (Days) cannot be negative."))

		self.normalise_allowed_file_types()
		self.validate_brand_logo()
		self.validate_notification_email_account()
		self.validate_payments()

		if not (self.accept_supplier_applications or self.accept_customer_applications):
			frappe.msgprint(
				_(
					"Neither supplier nor customer applications are accepted, so the portal will not offer an application form."
				),
				indicator="orange",
				alert=True,
			)

	def validate_notification_email_account(self):
		if not self.notification_email_account:
			return

		if not frappe.db.get_value(EMAIL_ACCOUNT, self.notification_email_account, "enable_outgoing"):
			frappe.throw(
				_("{0} cannot send email. Choose an Email Account with Enable Outgoing on.").format(
					frappe.bold(self.notification_email_account)
				),
				title=_("Not an Outgoing Email Account"),
			)

	def validate_payments(self):
		from vuna_sourcing.api.transactions.payments import PAYABLE_DOCTYPES, PHONE_PROMPT_METHOD

		self.set("payable_documents", unique_rows(self.payable_documents, "document_type"))
		self.set("payment_gateways", unique_rows(self.payment_gateways, "payment_gateway"))
		for row in self.payment_gateways:
			row.label = cstr(row.label).strip() or None

		unknown = [
			row.document_type for row in self.payable_documents if row.document_type not in PAYABLE_DOCTYPES
		]
		if unknown:
			frappe.throw(
				_("Customers cannot pay {0} on the portal.").format(
					", ".join(frappe.bold(document_type) for document_type in unknown)
				)
			)

		if not cint(self.allow_payments):
			return

		if not self.payable_documents:
			frappe.throw(_("Add at least one document customers can pay."), title=_("Payments Incomplete"))
		if not self.payment_gateways:
			frappe.throw(_("Add at least one payment gateway."), title=_("Payments Incomplete"))

		for row in self.payment_gateways:
			controller = get_payment_gateway_controller(row.payment_gateway)
			if not callable(getattr(controller, PHONE_PROMPT_METHOD, None)):
				frappe.throw(
					_("{0} cannot send a payment prompt to a phone, so customers cannot use it here.").format(
						frappe.bold(row.payment_gateway)
					),
					title=_("Unsupported Payment Gateway"),
				)

	def validate_brand_logo(self):
		self.brand_name = (self.brand_name or "").strip() or None
		if self.brand_logo and self.brand_logo.startswith("/private/"):
			frappe.throw(
				_(
					"The brand logo is a private file, so visitors to the sign-up page cannot see it. Upload it again and leave Is Private unticked."
				),
				title=_("Logo Must Be Public"),
			)

	def normalise_allowed_file_types(self):
		if not self.allowed_file_types:
			return

		extensions = [
			part.strip().lower().lstrip(".")
			for part in self.allowed_file_types.replace("|", ",").split(",")
			if part.strip()
		]
		self.allowed_file_types = ", ".join(dict.fromkeys(extensions))

	def get_upload_rules(self, document_type: str | None = None) -> dict:
		allowed = self.allowed_file_types
		max_size = self.max_file_size_mb

		if document_type:
			override = frappe.db.get_value(
				"Party Document Type",
				document_type,
				["allowed_file_types", "max_file_size_mb"],
				as_dict=True,
			)
			if override:
				allowed = override.allowed_file_types or allowed
				max_size = override.max_file_size_mb or max_size

		return {
			"allowed_file_types": [ext.strip() for ext in (allowed or "").split(",") if ext.strip()],
			"max_file_size_mb": max_size,
		}

	@frappe.whitelist()
	def get_signup_page(self) -> dict:
		from frappe.utils import get_url

		from vuna_sourcing.api.signup import registration_is_open
		from vuna_sourcing.utils import get_open_party_types

		return {
			"url": get_url("/vuna-sourcing/signup"),
			"is_open": registration_is_open(),
			"registration_mode": self.registration_mode,
			"party_types": get_open_party_types(),
		}
