# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, formatdate, getdate, nowdate

from vuna_sourcing.utils import SUPPLIER

ACTIVE = "Active"
FROZEN = "Frozen"
ON_HOLD = "On Hold"
HOLD_ALL = "All"

STATUS_FIELDS = ("is_frozen", "on_hold", "release_date")
SUPPLIER_STATUS_FIELDS = (*STATUS_FIELDS, "hold_type")


def status_fields(party_type: str) -> tuple[str, ...]:
	return SUPPLIER_STATUS_FIELDS if party_type == SUPPLIER else STATUS_FIELDS


def hold_in_force(release_date) -> bool:
	return not release_date or getdate(nowdate()) < getdate(release_date)


def account_status(party_type: str, record) -> str:
	if cint(record.get("is_frozen")):
		return FROZEN

	holds_everything = party_type != SUPPLIER or record.get("hold_type") in (HOLD_ALL, None, "")
	if cint(record.get("on_hold")) and holds_everything and hold_in_force(record.get("release_date")):
		return ON_HOLD

	return ACTIVE


def hold_release_date(party_type: str, record) -> str | None:
	if account_status(party_type, record) != ON_HOLD or not record.get("release_date"):
		return None
	return str(record.get("release_date"))


def blocked_message(title: str, status: str, release_date) -> str:
	if status == FROZEN:
		return _(
			"{0} is frozen, so you cannot make changes on the portal right now. You can still view your documents. Please contact us."
		).format(title)

	if release_date:
		return _(
			"{0} is on hold until {1}, so you cannot make changes on the portal until then. You can still view your documents."
		).format(title, formatdate(release_date))

	return _(
		"{0} is on hold, so you cannot make changes on the portal right now. You can still view your documents. Please contact us."
	).format(title)


def ensure_can_act(party_type: str, party: str) -> None:
	record = frappe.db.get_value(
		party_type,
		party,
		[f"{party_type.lower()}_name as title", *status_fields(party_type)],
		as_dict=True,
	)
	status = account_status(party_type, record)
	if status == ACTIVE:
		return

	frappe.throw(
		blocked_message(record.title or party, status, record.release_date),
		title=_("Account on hold"),
	)
