# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, flt, fmt_money
from payments.utils import get_payment_gateway_controller

from vuna_sourcing.api.permission import PORTAL_HOME_PAGE
from vuna_sourcing.api.portal import get_current_user
from vuna_sourcing.api.response import ApiResponse
from vuna_sourcing.api.transactions.account_status import (
	FROZEN,
	account_status,
	blocked_message,
	status_fields,
)
from vuna_sourcing.api.transactions.common import company_currency, party_scope
from vuna_sourcing.api.transactions.customer import (
	SALES_INVOICE,
	SALES_ORDER,
	customer_document,
	customer_order,
)
from vuna_sourcing.api.transactions.rights import READ, require
from vuna_sourcing.utils import CUSTOMER, SOURCING_SETTINGS

ALLOW_FIELD = "allow_payments"
GATEWAYS_FIELD = "payment_gateways"
DOCUMENTS_FIELD = "payable_documents"
CONTACT = "Contact"
USER = "User"
PAYMENT_URL_METHOD = "get_payment_url"
CURRENCY_CHECK_METHOD = "validate_transaction_currency"
UNPAYABLE_ORDER_STATUSES = ("Closed", "Completed", "On Hold")
PHONE_INPUT_LENGTH = 20
KENYAN_MOBILE = re.compile(r"254[17]\d{8}")
LINKS_PER_USER_PER_MINUTE = 5
PORTAL_BASE = "/" + PORTAL_HOME_PAGE
RETURN_ROUTES = {SALES_INVOICE: "/sales-invoices", SALES_ORDER: "/sales-orders"}


@dataclass
class Payable:
	document_type: str
	name: str
	customer: str
	currency: str | None
	amount_due: float | None
	reason: str | None = None


def ensure_enabled(document_type: str | None = None):
	settings = frappe.get_cached_doc(SOURCING_SETTINGS)
	if not cint(settings.get(ALLOW_FIELD)):
		frappe.throw(_("Payments on the portal are turned off."), frappe.PermissionError)

	if document_type is not None and document_type not in payable_types(settings):
		frappe.throw(_("This document cannot be paid on the portal."), frappe.PermissionError)

	return settings


def payments_enabled() -> bool:
	return bool(cint(frappe.db.get_single_value(SOURCING_SETTINGS, ALLOW_FIELD)))


def payable_types(settings) -> list[str]:
	return [row.document_type for row in settings.get(DOCUMENTS_FIELD) or [] if row.document_type in PAYABLES]


def portal_payable_types() -> list[str]:
	settings = frappe.get_cached_doc(SOURCING_SETTINGS)
	return payable_types(settings) if cint(settings.get(ALLOW_FIELD)) else []


def offered_gateways(settings) -> list[dict]:
	return [
		{"gateway": row.payment_gateway, "label": row.label or row.payment_gateway}
		for row in settings.get(GATEWAYS_FIELD) or []
		if row.payment_gateway
	]


def offered_gateway(settings, gateway: str | None) -> str:
	if not any(option["gateway"] == gateway for option in offered_gateways(settings)):
		frappe.throw(_("Choose one of the ways to pay that are offered."))

	return gateway


def paying_customer(customer: str | None) -> str:
	if not customer:
		frappe.throw(_("Choose the customer account you are paying for."))

	party_scope(CUSTOMER, customer)
	return customer


def frozen_reason(customer: str) -> str | None:
	record = frappe.db.get_value(
		CUSTOMER, customer, ["customer_name as title", *status_fields(CUSTOMER)], as_dict=True
	)
	if account_status(CUSTOMER, record) != FROZEN:
		return None

	return blocked_message(record.title or customer, FROZEN, record.release_date)


def in_document_currency(amount: float, doc) -> float:
	if doc.party_account_currency and doc.party_account_currency != doc.currency and flt(doc.conversion_rate):
		return flt(amount) / flt(doc.conversion_rate)

	return flt(amount)


def order_payable(customer: str, name: str | None) -> Payable:
	doc = customer_order(name, customer)
	require(SALES_ORDER, READ)

	due = flt(
		flt(doc.rounded_total or doc.grand_total) - in_document_currency(doc.advance_paid, doc),
		doc.precision("grand_total"),
	)
	reason = None
	if doc.docstatus != 1:
		reason = _("This order has not been confirmed yet, so it cannot be paid.")
	elif doc.status in UNPAYABLE_ORDER_STATUSES:
		reason = _("This order is {0}, so it cannot be paid.").format(_(doc.status).lower())
	elif flt(doc.per_billed) >= 100:
		reason = _("This order has been invoiced. Pay the invoice instead.")
	elif due <= 0:
		reason = _("This order is already paid.")

	return Payable(SALES_ORDER, doc.name, doc.customer, doc.currency, max(due, 0), reason)


def invoice_payable(customer: str, name: str | None) -> Payable:
	doc = customer_document(SALES_INVOICE, name, customer)
	require(SALES_INVOICE, READ)

	due = flt(in_document_currency(doc.outstanding_amount, doc), doc.precision("grand_total"))
	reason = None
	if doc.is_return:
		reason = _("A credit note cannot be paid.")
	elif due <= 0:
		reason = _("This invoice is already paid.")

	return Payable(SALES_INVOICE, doc.name, doc.customer, doc.currency, max(due, 0), reason)


def account_payable(customer: str, name: str | None) -> Payable:
	require(SALES_INVOICE, READ)
	currency = frappe.db.get_value(CUSTOMER, customer, "default_currency") or company_currency()
	return Payable(CUSTOMER, customer, customer, currency, None)


PAYABLES: dict[str, Callable[[str, str | None], Payable]] = {
	SALES_ORDER: order_payable,
	SALES_INVOICE: invoice_payable,
	CUSTOMER: account_payable,
}
PAYABLE_DOCTYPES = tuple(PAYABLES)
FULL_AMOUNT_DOCTYPES = frozenset({SALES_INVOICE})


def find_payable(customer: str | None, document_type: str, name: str | None) -> Payable:
	customer = paying_customer(customer)
	payable = PAYABLES[document_type](customer, name)
	payable.reason = payable.reason or frozen_reason(customer)
	return payable


def kenyan_mobile(value: str | None) -> str | None:
	digits = re.sub(r"\D", "", cstr(value)[:PHONE_INPUT_LENGTH])
	if digits.startswith("0"):
		digits = "254" + digits[1:]
	elif len(digits) == 9:
		digits = "254" + digits

	return digits if KENYAN_MOBILE.fullmatch(digits) else None


def primary_mobile(customer: str) -> str | None:
	record = frappe.db.get_value(CUSTOMER, customer, ["mobile_no", "customer_primary_contact"], as_dict=True)
	mobile = kenyan_mobile(record.mobile_no)
	if not mobile and record.customer_primary_contact:
		mobile = kenyan_mobile(frappe.db.get_value(CONTACT, record.customer_primary_contact, "mobile_no"))

	return mobile or kenyan_mobile(frappe.db.get_value(USER, frappe.session.user, "mobile_no"))


def amount_editable(payable: Payable) -> bool:
	return payable.document_type not in FULL_AMOUNT_DOCTYPES


def requested_amount(payable: Payable, amount: float | str | None) -> float:
	if not amount_editable(payable):
		return payable.amount_due

	if amount in (None, ""):
		if payable.amount_due is None:
			frappe.throw(_("Enter the amount you want to pay."))
		return payable.amount_due

	value = flt(amount)
	if not math.isfinite(value) or value <= 0:
		frappe.throw(_("Enter an amount greater than zero."))

	value = flt(value, 2)
	if payable.amount_due is not None and value > payable.amount_due:
		frappe.throw(
			_("You can pay at most {0} here.").format(
				fmt_money(payable.amount_due, currency=payable.currency)
			)
		)

	return value


def gateway_unavailable():
	frappe.throw(_("This way to pay is not available right now. Choose another or contact us."))


def payment_link_controller(payment_gateway: str, currency: str | None):
	try:
		controller = get_payment_gateway_controller(payment_gateway)
	except frappe.ValidationError:
		frappe.log_error(title=f"Portal payments: gateway {payment_gateway} is not set up")
		gateway_unavailable()

	if not callable(getattr(controller, PAYMENT_URL_METHOD, None)):
		gateway_unavailable()

	validate_currency = getattr(controller, CURRENCY_CHECK_METHOD, None)
	if callable(validate_currency):
		validate_currency(currency)
	return controller


def return_path(payable: Payable) -> str:
	route = RETURN_ROUTES.get(payable.document_type)
	if route is None:
		return PORTAL_BASE
	return f"{PORTAL_BASE}{route}/{quote(payable.name, safe='')}"


def payment_link_arguments(payable: Payable, payment_gateway: str, amount: float) -> dict:
	customer_name = frappe.db.get_value(CUSTOMER, payable.customer, "customer_name") or payable.customer
	return {
		"amount": amount,
		"currency": payable.currency,
		"title": customer_name,
		"description": _("Payment for {0} {1}").format(_(payable.document_type), payable.name),
		"reference_doctype": payable.document_type,
		"reference_docname": payable.name,
		"party_type": CUSTOMER,
		"party": payable.customer,
		"payer_name": customer_name,
		"payer_email": frappe.session.user,
		"phone_number": primary_mobile(payable.customer),
		"payment_gateway": payment_gateway,
		"redirect_to": return_path(payable),
	}


def options_view(settings, payable: Payable) -> dict:
	return {
		"document_type": payable.document_type,
		"name": payable.name,
		"currency": payable.currency,
		"amount_due": payable.amount_due,
		"amount_editable": amount_editable(payable),
		"payable": not payable.reason,
		"reason": payable.reason,
		"gateways": offered_gateways(settings),
	}


@frappe.whitelist()
def get_payment_options(customer: str, document_type: str, name: str | None = None) -> ApiResponse[dict]:
	get_current_user()
	settings = ensure_enabled(document_type)
	payable = find_payable(customer, document_type, name)
	return ApiResponse.success(data=options_view(settings, payable))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=LINKS_PER_USER_PER_MINUTE, seconds=60, ip_based=False, user_based=True)
def request_payment(
	customer: str,
	document_type: str,
	gateway: str,
	name: str | None = None,
	amount: float | None = None,
) -> ApiResponse[dict]:
	get_current_user()
	settings = ensure_enabled(document_type)
	payable = find_payable(customer, document_type, name)
	if payable.reason:
		return ApiResponse.error(payable.reason)

	payment_gateway = offered_gateway(settings, gateway)
	value = requested_amount(payable, amount)
	controller = payment_link_controller(payment_gateway, payable.currency)
	url = getattr(controller, PAYMENT_URL_METHOD)(**payment_link_arguments(payable, payment_gateway, value))
	if not url:
		frappe.log_error(title=f"Portal payments: {payment_gateway} returned no payment link")
		gateway_unavailable()

	return ApiResponse.success(data={"url": url, "amount": value, "currency": payable.currency})
