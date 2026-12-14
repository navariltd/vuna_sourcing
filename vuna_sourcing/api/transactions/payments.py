# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, flt, fmt_money
from payments.utils import get_payment_gateway_controller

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
PHONE_PROMPT_METHOD = "request_for_payment"
CURRENCY_CHECK_METHOD = "validate_transaction_currency"
UNPAYABLE_ORDER_STATUSES = ("Closed", "Completed", "On Hold")
PHONE_INPUT_LENGTH = 20
KENYAN_MOBILE = re.compile(r"254[17]\d{8}")
PROMPT_COOLDOWN_SECONDS = 60
PROMPTS_PER_USER_PER_MINUTE = 5
STATUS_CHECKS_PER_USER_PER_MINUTE = 40
TRACKING_SECONDS = 15 * 60
TRACKING_TOKEN_LENGTH = 24
PROMPT_STATUS_FIELD = "status"
PROMPT_AMOUNT_FIELD = "amount"
PROMPT_REASON_FIELD = "result_description"
PAID_STATUSES = ("Completed",)
FAILED_STATUSES = ("Failed", "Cancelled", "Expired")
PAID = "paid"
FAILED = "failed"
WAITING = "waiting"
UNTRACKED = "untracked"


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


def requested_amount(payable: Payable, amount: float | str | None) -> float:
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


def prompt_key(payable: Payable) -> str:
	return frappe.cache.make_key(f"vuna_sourcing:payment_prompt:{payable.document_type}:{payable.name}")


def claim_prompt(payable: Payable) -> bool:
	key = prompt_key(payable)
	# nosemgrep: frappe-cache-breaks-multitenancy
	claimed = frappe.cache.set(key, 1, ex=PROMPT_COOLDOWN_SECONDS, nx=True)
	return bool(claimed)


def release_prompt(payable: Payable) -> None:
	frappe.cache.delete(prompt_key(payable))


def gateway_unavailable():
	frappe.throw(_("This way to pay is not available right now. Choose another or contact us."))


def phone_prompt_controller(payment_gateway: str, currency: str | None):
	try:
		controller = get_payment_gateway_controller(payment_gateway)
	except frappe.ValidationError:
		frappe.log_error(title=f"Portal payments: gateway {payment_gateway} is not set up")
		gateway_unavailable()

	if not callable(getattr(controller, PHONE_PROMPT_METHOD, None)):
		gateway_unavailable()

	validate_currency = getattr(controller, CURRENCY_CHECK_METHOD, None)
	if callable(validate_currency):
		validate_currency(currency)
	return controller


def prompt_arguments(payable: Payable, payment_gateway: str, phone: str, amount: float) -> dict:
	return {
		"reference_doctype": payable.document_type,
		"reference_docname": payable.name,
		"payment_reference": payable.name,
		"party_type": CUSTOMER,
		"party": payable.customer,
		"request_amount": amount,
		"currency": payable.currency,
		"payment_gateway": payment_gateway,
		"phone_number": phone,
		"sender": phone,
	}


def submitted_prompts(result) -> list[tuple[str, str]]:
	items = result if isinstance(result, list | tuple) else [result]
	return [
		(item.doctype, item.name)
		for item in items
		if isinstance(item, Document) and item.name and item.meta.has_field(PROMPT_STATUS_FIELD)
	]


def prompt_rows(prompts: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
	names_by_doctype: dict[str, list[str]] = {}
	for doctype, name in prompts:
		names_by_doctype.setdefault(doctype, []).append(name)

	rows = {}
	for doctype, names in names_by_doctype.items():
		fields = ["name", PROMPT_STATUS_FIELD, PROMPT_AMOUNT_FIELD]
		if frappe.get_meta(doctype).has_field(PROMPT_REASON_FIELD):
			fields.append(PROMPT_REASON_FIELD)
		for row in frappe.get_all(doctype, filters={"name": ("in", names)}, fields=fields):
			rows[(doctype, row.name)] = row

	return rows


def prompt_states(prompts: list[tuple[str, str]]) -> list[dict]:
	rows = prompt_rows(prompts)
	return [prompt_state(rows.get(prompt)) for prompt in prompts]


def prompt_state(row) -> dict:
	status = row.get(PROMPT_STATUS_FIELD) if row else None
	state = PAID if status in PAID_STATUSES else FAILED if status in FAILED_STATUSES else WAITING
	return {
		"state": state,
		"amount": flt(row.get(PROMPT_AMOUNT_FIELD)) if row else 0,
		"reason": row.get(PROMPT_REASON_FIELD) if row else None,
	}


def overall_state(states: list[dict]) -> str:
	if not states:
		return UNTRACKED
	if any(state["state"] == FAILED for state in states):
		return FAILED
	if all(state["state"] == PAID for state in states):
		return PAID
	return WAITING


def tracking_key(token: str) -> str:
	return f"vuna_sourcing:payment_tracking:{cstr(token)[:TRACKING_TOKEN_LENGTH]}"


def start_tracking(customer: str, prompts: list[tuple[str, str]]) -> str | None:
	if not prompts:
		return None

	token = frappe.generate_hash(length=TRACKING_TOKEN_LENGTH)
	frappe.cache.set_value(
		tracking_key(token),
		{"customer": customer, "prompts": prompts},
		user=frappe.session.user,
		expires_in_sec=TRACKING_SECONDS,
	)
	return token


def log_rejected_prompts(payable: Payable, payment_gateway: str, states: list[dict]) -> None:
	frappe.log_error(
		title=f"Portal payments: {payment_gateway} rejected the prompt for {payable.document_type} {payable.name}",
		message="\n".join(cstr(state["reason"]) for state in states if state["state"] == FAILED),
	)


def options_view(settings, payable: Payable) -> dict:
	return {
		"document_type": payable.document_type,
		"name": payable.name,
		"currency": payable.currency,
		"amount_due": payable.amount_due,
		"payable": not payable.reason,
		"reason": payable.reason,
		"phone_number": primary_mobile(payable.customer),
		"gateways": offered_gateways(settings),
	}


@frappe.whitelist()
def get_payment_options(customer: str, document_type: str, name: str | None = None) -> ApiResponse[dict]:
	get_current_user()
	settings = ensure_enabled(document_type)
	payable = find_payable(customer, document_type, name)
	return ApiResponse.success(data=options_view(settings, payable))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=PROMPTS_PER_USER_PER_MINUTE, seconds=60, ip_based=False, user_based=True)
def request_payment(
	customer: str,
	document_type: str,
	gateway: str,
	phone_number: str,
	name: str | None = None,
	amount: float | None = None,
) -> ApiResponse[dict]:
	get_current_user()
	settings = ensure_enabled(document_type)
	payable = find_payable(customer, document_type, name)
	if payable.reason:
		return ApiResponse.error(payable.reason)

	payment_gateway = offered_gateway(settings, gateway)
	phone = kenyan_mobile(phone_number)
	if not phone:
		frappe.throw(_("Enter a Kenyan mobile number, such as 0712 345 678."))

	value = requested_amount(payable, amount)
	controller = phone_prompt_controller(payment_gateway, payable.currency)

	if not claim_prompt(payable):
		return ApiResponse.error(
			_("A payment prompt was sent for this a moment ago. Check your phone, or try again in a minute.")
		)

	try:
		result = getattr(controller, PHONE_PROMPT_METHOD)(
			**prompt_arguments(payable, payment_gateway, phone, value)
		)
	except Exception:
		release_prompt(payable)
		raise

	prompts = submitted_prompts(result)
	states = prompt_states(prompts)
	sent = [prompt for prompt, state in zip(prompts, states, strict=True) if state["state"] != FAILED]
	if prompts and not sent:
		release_prompt(payable)
		log_rejected_prompts(payable, payment_gateway, states)
		return ApiResponse.error(
			_(
				"We could not send the payment prompt. Try again in a few minutes, or contact us if it keeps happening."
			)
		)

	sent_amount = flt(sum(state["amount"] for state in states if state["state"] != FAILED)) or value
	message = _("We sent a payment prompt to {0}. Enter your PIN on that phone to pay {1}.").format(
		phone, fmt_money(sent_amount, currency=payable.currency)
	)
	if len(sent) < len(prompts):
		log_rejected_prompts(payable, payment_gateway, states)
		message = _(
			"We could only send prompts for {0} of {1} to {2}. Enter your PIN for those, then pay the rest."
		).format(
			fmt_money(sent_amount, currency=payable.currency),
			fmt_money(value, currency=payable.currency),
			phone,
		)

	return ApiResponse.success(
		message,
		data={
			"phone_number": phone,
			"amount": sent_amount,
			"currency": payable.currency,
			"tracking": start_tracking(payable.customer, sent),
		},
	)


@frappe.whitelist()
@rate_limit(limit=STATUS_CHECKS_PER_USER_PER_MINUTE, seconds=60, ip_based=False, user_based=True)
def get_payment_status(tracking: str) -> ApiResponse[dict]:
	get_current_user()
	ensure_enabled()
	tracked = frappe.cache.get_value(tracking_key(tracking), user=frappe.session.user)
	if not tracked:
		return ApiResponse.error(
			_("We lost track of this payment. Refresh the page to see whether it went through.")
		)

	paying_customer(tracked["customer"])
	states = prompt_states(tracked["prompts"])
	state = overall_state(states)
	reason = next((row["reason"] for row in states if row["state"] == FAILED and row["reason"]), None)

	message = None
	if state == PAID:
		message = _("Payment received. Thank you.")
	elif state == FAILED:
		message = (
			_("The payment was not completed: {0}").format(reason)
			if reason
			else _("The payment was not completed.")
		)

	return ApiResponse.success(message, data={"state": state})
