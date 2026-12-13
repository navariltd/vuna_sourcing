# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _

from vuna_sourcing.api.transactions.account_status import account_status, hold_release_date, status_fields
from vuna_sourcing.utils import (
	CUSTOMER,
	PARTY_TYPES,
	SUPPLIER,
	get_open_party_types,
	get_portal_branding,
	help_desk_url,
)

PARTY_ROLE = {SUPPLIER: "Supplier", CUSTOMER: "Customer"}


def get_current_user() -> str:
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw(_("Please sign in to use the portal."), frappe.PermissionError)

	return user


def get_linked_parties(user: str | None = None, include_disabled: bool = False) -> list[dict]:
	user = user or get_current_user()
	roles = set(frappe.get_roles(user))

	portal_user = frappe.qb.DocType("Portal User")
	parties = []

	for party_type in PARTY_TYPES:
		if PARTY_ROLE[party_type] not in roles:
			continue

		names = (
			frappe.qb.from_(portal_user)
			.select(portal_user.parent)
			.where(portal_user.user == user)
			.where(portal_user.parenttype == party_type)
		).run(pluck=True)

		if not names:
			continue

		filters = {"name": ("in", names)}
		if not include_disabled:
			filters["disabled"] = 0

		for record in frappe.get_all(
			party_type,
			filters=filters,
			fields=[
				"name",
				f"{party_type.lower()}_name as title",
				"image",
				"disabled",
				*status_fields(party_type),
			],
			order_by="modified desc",
		):
			parties.append(
				{
					"party_type": party_type,
					"name": record.name,
					"title": record.title or record.name,
					"image": record.image,
					"disabled": bool(record.disabled),
					"status": account_status(party_type, record),
					"hold_until": hold_release_date(party_type, record),
				}
			)

	return parties


def check_party_access(party_type: str, party: str, user: str | None = None):
	user = user or get_current_user()

	if party_type not in PARTY_TYPES:
		frappe.throw(_("{0} is not a portal party type.").format(party_type), frappe.PermissionError)

	linked = next(
		(
			p
			for p in get_linked_parties(user, include_disabled=True)
			if p["party_type"] == party_type and p["name"] == party
		),
		None,
	)
	if not linked:
		frappe.throw(
			_("You do not have access to {0} {1}.").format(_(party_type), party),
			frappe.PermissionError,
		)

	if linked["disabled"]:
		frappe.throw(
			account_disabled_message(linked["title"]), frappe.PermissionError, title=_("Account disabled")
		)


def account_disabled_message(title: str) -> str:
	return _(
		"{0} has been disabled, so its documents are no longer available here. Please contact us."
	).format(title)


@frappe.whitelist()
def get_session() -> dict:
	from vuna_sourcing.api.transactions.access import portal_rights
	from vuna_sourcing.api.transactions.branches import branch_restrictions
	from vuna_sourcing.api.transactions.credit_limits import credit_limits_enabled
	from vuna_sourcing.api.transactions.credit_requests import credit_requests_enabled
	from vuna_sourcing.api.transactions.customer import etims_signing_available
	from vuna_sourcing.api.transactions.customer_orders import orders_enabled
	from vuna_sourcing.api.transactions.payments import payments_enabled, portal_payable_types
	from vuna_sourcing.api.transactions.team import admin_customers, team_management_enabled

	user = get_current_user()

	profile = frappe.db.get_value(
		"User", user, ["full_name", "user_image", "email", "user_type"], as_dict=True
	)
	parties = get_linked_parties(user, include_disabled=True)
	restricted = branch_restrictions(user)
	managed = admin_customers(user) if team_management_enabled() else set()
	for party in parties:
		if party["party_type"] == CUSTOMER:
			party["all_branches"] = party["name"] not in restricted
			party["can_manage_team"] = party["name"] in managed and not party["disabled"]
	roles = frappe.get_roles(user)
	open_party_types = get_open_party_types()

	return {
		"user": {
			"name": user,
			"full_name": profile.full_name,
			"email": profile.email,
			"image": profile.user_image,
			"is_website_user": profile.user_type == "Website User",
		},
		"parties": parties,
		"roles": roles,
		"open_party_types": open_party_types,
		"can_apply": bool(open_party_types),
		"is_applicant": not parties,
		"features": {
			"customer_orders": orders_enabled(),
			"credit_requests": credit_requests_enabled(),
			"credit_limits": credit_limits_enabled(),
			"etims_signing": etims_signing_available(),
			"payments": payments_enabled(),
		},
		"branding": get_portal_branding(),
		"help_url": help_desk_url(),
		"payable_documents": portal_payable_types(),
		"permissions": portal_rights({party["party_type"] for party in parties}, user),
	}


@frappe.whitelist()
def get_party(party_type: str, party: str) -> dict:
	check_party_access(party_type, party)

	doc = frappe.get_doc(party_type, party)
	details = {
		"party_type": party_type,
		"name": doc.name,
		"title": doc.get(f"{party_type.lower()}_name") or doc.name,
		"image": doc.image,
		"disabled": bool(doc.disabled),
		"country": doc.get("country"),
		"default_currency": doc.get("default_currency"),
		"tax_id": doc.get("tax_id"),
		"website": doc.get("website"),
	}

	if party_type == SUPPLIER:
		details["group"] = doc.supplier_group
		details["entity_type"] = doc.supplier_type
	else:
		details["group"] = doc.customer_group
		details["entity_type"] = doc.customer_type
		details["territory"] = doc.territory

	return details
