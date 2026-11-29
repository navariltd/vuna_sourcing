# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, cstr, format_datetime, get_fullname

from vuna_sourcing.api.response import ApiResponse
from vuna_sourcing.api.transactions.award import award_blockers
from vuna_sourcing.api.transactions.bidding import (
	AWARD,
	AWARDED,
	NOT_AWARDED,
	OUTCOME_AWARDED,
	OUTCOME_NOT_SELECTED,
	PARTIALLY_AWARDED,
	SEALED_BID,
	closes_at,
	closes_at_iso,
	closing_passed,
)
from vuna_sourcing.api.transactions.notifications import quote_progress
from vuna_sourcing.api.transactions.sealed_bid import awaiting_confirmation, committee_members
from vuna_sourcing.api.transactions.supplier import (
	NO_QUOTE,
	PURCHASE_ORDER,
	QUOTE_PENDING,
	RECEIVED,
	RFQ,
	RFQ_SUPPLIER,
	SUPPLIER_QUOTATION_ITEM,
)

PURCHASE_ORDER_ITEM = "Purchase Order Item"
READ = "read"
SEARCH_LIMIT = 50
SEARCH_LENGTH = 140

PREPARE = "prepare"
BIDDING = "bidding"
CLOSED = "closed"
OPENING = "opening"
DECISION = "decision"
ORDERING = "ordering"
CANCELLED = "cancelled"

DONE = "done"
CURRENT = "current"
UPCOMING = "upcoming"
SKIPPED = "skipped"

PROCUREMENT = "Procurement team"
SUPPLIERS = "Suppliers"
COMMITTEE = "Opening committee"

LIST_FIELDS = (
	"name",
	"docstatus",
	"company",
	"transaction_date",
	"schedule_date",
	"bidding_method",
	"bid_closing",
	"quotes_opened",
	"award_status",
	"modified",
)


def require_rfq_access(name: str | None = None) -> None:
	if name:
		frappe.has_permission(RFQ, READ, doc=name, throw=True)
	elif not frappe.has_permission(RFQ, READ):
		frappe.throw(_("You need read access to Requests for Quotation."), frappe.PermissionError)


def is_sealed_bid(request) -> bool:
	return request.get("bidding_method") == SEALED_BID


def stage_key(request) -> str:
	if request.docstatus == 2:
		return CANCELLED
	if request.docstatus == 0:
		return PREPARE
	if not closing_passed(request):
		return BIDDING
	if is_sealed_bid(request) and not cint(request.get("quotes_opened")):
		return OPENING
	if request.get("award_status") in (AWARDED, NOT_AWARDED):
		return ORDERING
	return DECISION


STAGE_LABEL = {
	PREPARE: "Being prepared",
	BIDDING: "Open for bids",
	OPENING: "Waiting to be opened",
	DECISION: "Choosing a supplier",
	ORDERING: "Awarded",
	CANCELLED: "Cancelled",
}


def stage_label(request) -> str:
	key = stage_key(request)
	if key == ORDERING and request.get("award_status") == NOT_AWARDED:
		return _("Closed without an award")
	return _(STAGE_LABEL[key])


STAGE_TONE = {
	PREPARE: "gray",
	BIDDING: "blue",
	OPENING: "amber",
	DECISION: "violet",
	ORDERING: "green",
	CANCELLED: "red",
}


def stage_tone(request) -> str:
	key = stage_key(request)
	if key == ORDERING and request.get("award_status") == NOT_AWARDED:
		return "gray"
	return STAGE_TONE[key]


def search_filters(search: str) -> list:
	return [[RFQ, "name", "like", f"%{search}%"]] if search else []


@frappe.whitelist()
def find_rfqs(search: str | None = None) -> ApiResponse[list[dict]]:
	require_rfq_access()
	search = cstr(search).strip()[:SEARCH_LENGTH]

	requests = frappe.get_list(
		RFQ,
		filters=search_filters(search),
		fields=list(LIST_FIELDS),
		order_by="modified desc",
		limit=SEARCH_LIMIT,
	)
	return ApiResponse.success(
		data=[
			{
				"name": request.name,
				"company": request.company,
				"transaction_date": request.transaction_date,
				"closes_at": closes_at_iso(request) if request.docstatus == 1 else None,
				"stage": stage_key(request),
				"stage_label": stage_label(request),
				"tone": stage_tone(request),
			}
			for request in requests
		]
	)


def supplier_response(row, statuses: set[str] | None) -> str:
	if row.award_outcome == OUTCOME_AWARDED:
		return "Awarded"
	if row.award_outcome == OUTCOME_NOT_SELECTED:
		return "Not selected"
	if row.quote_status == NO_QUOTE:
		return "Declined"
	if row.quote_status == RECEIVED or (statuses and statuses != {QUOTE_PENDING}):
		return "Quoted"
	if statuses:
		return "Drafting"
	return "No response"


def supplier_responses(request) -> list[dict]:
	rows = frappe.get_all(
		RFQ_SUPPLIER,
		filters={"parent": request.name, "parenttype": RFQ},
		fields=["supplier", "supplier_name", "quote_status", "award_outcome"],
		order_by="idx asc",
	)
	progress = quote_progress([request.name], [row.supplier for row in rows]) if rows else {}
	return [
		{
			"supplier": row.supplier,
			"supplier_name": row.supplier_name or row.supplier,
			"response": supplier_response(row, progress.get((request.name, row.supplier))),
		}
		for row in rows
	]


def purchase_orders(request_name: str) -> list[dict]:
	quotations = frappe.get_all(
		SUPPLIER_QUOTATION_ITEM,
		filters={"request_for_quotation": request_name},
		pluck="parent",
		distinct=True,
	)
	if not quotations:
		return []

	orders = frappe.get_all(
		PURCHASE_ORDER_ITEM,
		filters={"supplier_quotation": ("in", quotations), "docstatus": ("<", 2)},
		pluck="parent",
		distinct=True,
	)
	if not orders:
		return []

	readable = frappe.has_permission(PURCHASE_ORDER, READ)
	return [
		{
			"name": order.name if readable else None,
			"supplier_name": order.supplier_name,
			"status": order.status,
			"docstatus": order.docstatus,
			"transaction_date": order.transaction_date,
		}
		for order in frappe.get_all(
			PURCHASE_ORDER,
			filters={"name": ("in", orders)},
			fields=["name", "supplier_name", "status", "docstatus", "transaction_date"],
			order_by="transaction_date asc",
		)
	]


def award_dates(request_name: str) -> list:
	return frappe.get_all(
		AWARD,
		filters={"request_for_quotation": request_name, "docstatus": 1},
		pluck="award_date",
		order_by="award_date asc",
	)


def item_progress(request) -> dict:
	decided = [row for row in request.items if row.get("award_status")]
	return {
		"total": len(request.items),
		"awarded": sum(1 for row in request.items if row.get("award_status") == AWARDED),
		"decided": len(decided),
	}


def count_responses(suppliers: list[dict]) -> dict:
	counts = {}
	for row in suppliers:
		counts[row["response"]] = counts.get(row["response"], 0) + 1
	return counts


def opening_detail(request) -> tuple[str, str | None]:
	members = committee_members(request.opening_committee)
	waiting = awaiting_confirmation(request)
	confirmed_at = max((row.confirmed_at for row in request.opening_confirmations), default=None)
	return (
		_("{0} of {1} committee members confirmed").format(len(members) - len(waiting), len(members)),
		str(confirmed_at) if confirmed_at else None,
	)


def build_stages(request, key, quoted, invited, items, orders, awards) -> list[dict]:
	order_of_stages = [PREPARE, BIDDING, CLOSED]
	if is_sealed_bid(request):
		order_of_stages.append(OPENING)
	order_of_stages += [DECISION, ORDERING]

	current = key
	not_awarded = request.get("award_status") == NOT_AWARDED
	if key == ORDERING and orders:
		current = None
	position = order_of_stages.index(current) if current in order_of_stages else len(order_of_stages)

	closing = closes_at(request)
	opening_text, opened_at = opening_detail(request) if is_sealed_bid(request) else ("", None)

	details = {
		PREPARE: (
			_("Prepared"),
			str(request.creation),
			_("Created by {0}").format(get_fullname(request.owner)),
		),
		BIDDING: (
			_("Open for bids"),
			str(request.transaction_date) if request.docstatus else None,
			_("{0} of {1} suppliers quoted").format(quoted, invited),
		),
		CLOSED: (
			_("Bids closed"),
			str(closing) if closing else None,
			_("Closes {0}").format(format_datetime(closing)) if closing and key in (PREPARE, BIDDING) else "",
		),
		OPENING: (
			_("Quotations opened"),
			opened_at,
			_("Opened by the committee") if cint(request.quotes_opened) else opening_text,
		),
		DECISION: (
			_("Award decided"),
			str(awards[-1]) if awards and key == ORDERING else None,
			_("{0} of {1} items decided").format(items["decided"], items["total"]),
		),
		ORDERING: (
			_("Closed without an award") if not_awarded else _("Purchase order raised"),
			str(orders[0]["transaction_date"]) if orders else None,
			_("{0} purchase orders").format(len(orders)) if orders else "",
		),
	}

	stages = []
	for index, stage in enumerate(order_of_stages):
		label, at, detail = details[stage]
		if stage == ORDERING and not_awarded:
			state = DONE
		elif index < position:
			state = DONE
		elif index == position:
			state = CURRENT
		else:
			state = UPCOMING
		stages.append({"key": stage, "label": label, "state": state, "at": at, "detail": detail})
	return stages


def headline(request, key, quoted, invited, responses, items, orders) -> dict:
	closing = closes_at(request)
	if key == CANCELLED:
		return {
			"title": _("This request was cancelled"),
			"waiting_on": None,
			"next_step": _("Nothing left to do. Amend it to run the request again."),
			"tone": "gray",
		}
	if key == PREPARE:
		return {
			"title": _("Being prepared"),
			"waiting_on": PROCUREMENT,
			"next_step": _(
				"Check the items and suppliers, then submit it to send it to {0} suppliers."
			).format(invited),
			"tone": "gray",
		}
	if key == BIDDING:
		return {
			"title": _("Open for bids"),
			"waiting_on": SUPPLIERS,
			"next_step": _("Bids close {0}. {1} of {2} suppliers have quoted so far.").format(
				format_datetime(closing) if closing else _("when a closing time is set"), quoted, invited
			),
			"tone": "blue",
		}
	if key == OPENING:
		members = committee_members(request.opening_committee)
		confirmed = len(members) - len(awaiting_confirmation(request))
		return {
			"title": _("Waiting to be opened"),
			"waiting_on": COMMITTEE,
			"next_step": _(
				"Bids are closed and sealed. {0} of {1} committee members have confirmed the opening."
			).format(confirmed, len(members)),
			"tone": "amber",
		}
	if key == DECISION:
		blockers = award_blockers(request)
		if not quoted:
			step = _("No supplier quoted. Extend the closing time or close the request without an award.")
		elif blockers:
			step = " ".join(blockers)
		elif request.get("award_status") == PARTIALLY_AWARDED:
			step = _("{0} of {1} items are awarded. Award or close the remaining items.").format(
				items["awarded"], items["total"]
			)
		else:
			step = _("Compare the {0} quotations and record an award.").format(quoted)
		return {
			"title": _("Choosing a supplier"),
			"waiting_on": PROCUREMENT,
			"next_step": step,
			"tone": "violet",
		}
	if request.get("award_status") == NOT_AWARDED:
		return {
			"title": _("Closed without an award"),
			"waiting_on": None,
			"next_step": _("No supplier was chosen for any item."),
			"tone": "gray",
		}
	if not orders:
		awarded = responses.get("Awarded", 0)
		return {
			"title": _("Awarded"),
			"waiting_on": PROCUREMENT,
			"next_step": _("Raise purchase orders for the {0} awarded suppliers.").format(awarded)
			if awarded
			else _("Raise purchase orders for the awarded items."),
			"tone": "green",
		}
	return {
		"title": _("Complete"),
		"waiting_on": None,
		"next_step": _("Purchase orders are raised. Follow delivery on the purchase orders."),
		"tone": "green",
	}


@frappe.whitelist()
def get_rfq_progress(name: str) -> ApiResponse[dict]:
	require_rfq_access(name)
	request = frappe.get_doc(RFQ, name)

	suppliers = supplier_responses(request)
	responses = count_responses(suppliers)
	invited = len(suppliers)
	quoted = sum(responses.get(label, 0) for label in ("Quoted", "Awarded", "Not selected"))
	key = stage_key(request)
	items = item_progress(request)
	orders = purchase_orders(request.name) if key == ORDERING else []
	awards = award_dates(request.name) if key == ORDERING else []

	return ApiResponse.success(
		data={
			"name": request.name,
			"company": request.company,
			"bidding_method": request.bidding_method,
			"transaction_date": request.transaction_date,
			"closes_at": closes_at_iso(request),
			"stage": key,
			"stage_label": stage_label(request),
			"tone": stage_tone(request),
			"headline": headline(request, key, quoted, invited, responses, items, orders),
			"stages": []
			if key == CANCELLED
			else build_stages(request, key, quoted, invited, items, orders, awards),
			"suppliers": suppliers,
			"responses": responses,
			"items": items,
			"purchase_orders": orders,
		}
	)
