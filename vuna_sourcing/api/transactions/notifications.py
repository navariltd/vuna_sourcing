# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

from collections import Counter, defaultdict

import frappe

from vuna_sourcing.api.portal import get_current_user
from vuna_sourcing.api.response import ApiResponse
from vuna_sourcing.api.transactions.bidding import closes_at_iso, is_closed
from vuna_sourcing.api.transactions.branches import PORTAL_USER, customer_scope_filters
from vuna_sourcing.api.transactions.common import all_of, party_scope
from vuna_sourcing.api.transactions.customer_orders import (
	FROM_PORTAL_FIELD,
	ORDER_PENDING,
	PORTAL_STATUS_FIELD,
	SALES_ORDER,
	orders_enabled,
)
from vuna_sourcing.api.transactions.rights import READ, can
from vuna_sourcing.api.transactions.supplier import (
	DRAFT,
	INVITED,
	NO_QUOTE,
	QUOTE_PENDING,
	RECEIVED,
	RFQ,
	RFQ_ITEM,
	RFQ_SUPPLIER,
	SUBMISSION_STATUS_FIELD,
	SUPPLIER_QUOTATION,
	SUPPLIER_QUOTATION_ITEM,
	supplier_scope,
)
from vuna_sourcing.utils import CUSTOMER, SUPPLIER
from vuna_sourcing.vuna_sourcing.doctype.party_onboarding_request.party_onboarding_request import (
	DOCTYPE as APPLICATION,
)
from vuna_sourcing.vuna_sourcing.doctype.party_onboarding_request.party_onboarding_request import (
	RETURNED,
)

NOTIFICATIONS_CHANGED = "sourcing_notifications_changed"
RFQ_AWAITING_BID = "rfq_awaiting_bid"
ORDER_DRAFT = "order_draft"
APPLICATION_TO_FINISH = "application_to_finish"
MAX_NOTIFICATIONS = 50
ANSWERED = (RECEIVED, NO_QUOTE)
UNSENT = "Draft"
SORT_KEY = "at"


def open_invitations(suppliers: list[str]) -> list:
	return [
		row
		for row in frappe.get_all(
			RFQ_SUPPLIER,
			filters={"parenttype": RFQ, "supplier": ("in", suppliers)},
			fields=["parent", "supplier", "supplier_name", "quote_status"],
		)
		if row.quote_status not in ANSWERED
	]


def quote_progress(requests: list[str], suppliers: list[str]) -> dict[tuple[str, str], set[str]]:
	quotation = frappe.qb.DocType(SUPPLIER_QUOTATION)
	item = frappe.qb.DocType(SUPPLIER_QUOTATION_ITEM)
	rows = (
		frappe.qb.from_(item)
		.join(quotation)
		.on(quotation.name == item.parent)
		.select(item.request_for_quotation, quotation.supplier, quotation[SUBMISSION_STATUS_FIELD])
		.where(item.request_for_quotation.isin(requests))
		.where(quotation.supplier.isin(suppliers))
		.where(quotation.docstatus < 2)
		.distinct()
	).run(as_dict=True)

	progress = defaultdict(set)
	for row in rows:
		progress[(row.request_for_quotation, row.supplier)].add(row.get(SUBMISSION_STATUS_FIELD))
	return progress


def bid_state(submission_statuses: set[str] | None) -> str | None:
	if not submission_statuses:
		return INVITED
	if submission_statuses == {QUOTE_PENDING}:
		return DRAFT
	return None


def awaiting_bids(suppliers: list[str]) -> list[dict]:
	invitations = open_invitations(suppliers)
	if not invitations:
		return []

	requests = {
		request.name: request
		for request in frappe.get_all(
			RFQ,
			filters={"name": ("in", list({row.parent for row in invitations})), "docstatus": 1},
			fields=[
				"name",
				"company",
				"transaction_date",
				"schedule_date",
				"bid_closing",
				"bidding_method",
				"quotes_opened",
				"creation",
			],
		)
	}
	requests = {name: request for name, request in requests.items() if not is_closed(request)}
	if not requests:
		return []

	progress = quote_progress(list(requests), suppliers)
	items = Counter(frappe.get_all(RFQ_ITEM, filters={"parent": ("in", list(requests))}, pluck="parent"))

	awaiting = []
	for row in invitations:
		request = requests.get(row.parent)
		state = bid_state(progress.get((row.parent, row.supplier))) if request else None
		if not state:
			continue

		awaiting.append(
			{
				"kind": RFQ_AWAITING_BID,
				"name": request.name,
				"party_type": SUPPLIER,
				"party": row.supplier,
				"party_name": row.supplier_name or row.supplier,
				"status": state,
				"date": request.transaction_date,
				"company": request.company,
				"closes_at": closes_at_iso(request),
				"items": items.get(request.name, 0),
				SORT_KEY: request.creation,
			}
		)
	return awaiting


def unsent_orders(customers: list[str]) -> list[dict]:
	if not orders_enabled() or not can(SALES_ORDER, READ):
		return []

	orders = frappe.get_all(
		SALES_ORDER,
		filters=all_of(
			customer_scope_filters(SALES_ORDER, customers),
			{FROM_PORTAL_FIELD: 1, "docstatus": 0, PORTAL_STATUS_FIELD: ORDER_PENDING},
		),
		fields=["name", "customer", "customer_name", "company", "grand_total", "currency", "modified"],
	)
	return [
		{
			"kind": ORDER_DRAFT,
			"name": order.name,
			"party_type": CUSTOMER,
			"party": order.customer,
			"party_name": order.customer_name or order.customer,
			"status": UNSENT,
			"date": order.modified,
			"company": order.company,
			"amount": order.grand_total,
			"currency": order.currency,
			SORT_KEY: order.modified,
		}
		for order in orders
	]


def applications_to_finish(user: str) -> list[dict]:
	applications = frappe.get_all(
		APPLICATION,
		filters={"owner": user, "docstatus": ("<", 2)},
		fields=["name", "party_type", "party_name", "docstatus", "onboarding_status", "modified"],
	)
	return [
		{
			"kind": APPLICATION_TO_FINISH,
			"name": application.name,
			"party_type": application.party_type,
			"party": None,
			"party_name": application.party_name,
			"status": UNSENT if application.docstatus == 0 else RETURNED,
			"date": application.modified,
			SORT_KEY: application.modified,
		}
		for application in applications
		if application.docstatus == 0 or application.onboarding_status == RETURNED
	]


def needing_attention(user: str) -> list[dict]:
	suppliers = supplier_scope() if can(RFQ, READ) else []
	customers = party_scope(CUSTOMER)

	rows = [
		*(awaiting_bids(suppliers) if suppliers else []),
		*(unsent_orders(customers) if customers else []),
		*applications_to_finish(user),
	]
	rows.sort(key=lambda row: row[SORT_KEY], reverse=True)
	for row in rows:
		del row[SORT_KEY]
	return rows


@frappe.whitelist()
def get_notifications() -> ApiResponse[dict]:
	rows = needing_attention(get_current_user())
	return ApiResponse.success(data={"count": len(rows), "rows": rows[:MAX_NOTIFICATIONS]})


def supplier_users(suppliers: list[str]) -> set[str]:
	return set(
		frappe.get_all(
			PORTAL_USER,
			filters={"parenttype": SUPPLIER, "parent": ("in", suppliers or [""])},
			pluck="user",
		)
	)


def notify_invited_suppliers(doc, method: str | None = None) -> None:
	try:
		for user in supplier_users([row.supplier for row in doc.suppliers]):
			frappe.publish_realtime(NOTIFICATIONS_CHANGED, {"rfq": doc.name}, user=user, after_commit=True)
	except Exception:
		doc.log_error("Could not tell suppliers about a new quotation request")
