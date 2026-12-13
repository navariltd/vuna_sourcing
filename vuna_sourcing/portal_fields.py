# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

"""Custom fields that desk users add to the onboarding doctypes, shown on the portal.

The rule desk users follow: a custom field at permlevel 0, placed in a section the
applicant fills in, is shown to and editable by applicants. Set permlevel 1 (or put
the field in another section) to keep it internal.

The portal API saves with ignore_permissions, so Frappe's own permlevel checks do not
run there. Everything here is the substitute: only registered doctypes are read, only
fields that pass `is_portal_field` are sent or accepted, and Link fields only point at
doctypes the applicant may already look up.
"""

import frappe
from frappe import _
from frappe.model import display_fieldtypes, table_fields
from frappe.permissions import has_permission
from frappe.utils import cstr, strip_html

REQUEST_DOCTYPE = "Party Onboarding Request"
CONTACT_DOCTYPE = "Party Onboarding Contact"
ADDRESS_DOCTYPE = "Party Onboarding Address"

# The only doctypes whose custom fields can reach the portal, and the sections in each
# that belong to the applicant. "" is the unnamed first section of a doctype.
PORTAL_FIELD_DOCTYPES = {
	REQUEST_DOCTYPE: ("section_party",),
	CONTACT_DOCTYPE: ("", "section_role"),
	ADDRESS_DOCTYPE: ("", "section_use"),
}

SUPPORTED_FIELDTYPES = (
	"Data",
	"Small Text",
	"Text",
	"Long Text",
	"Select",
	"Int",
	"Float",
	"Currency",
	"Percent",
	"Date",
	"Check",
	"Link",
)

# Reference data any signed-in applicant may search, whatever their roles.
LINK_OPTION_DOCTYPES = ("Country",)
LINK_OPTION_LIMIT = 50


def portal_fields(doctype: str) -> list:
	sections = PORTAL_FIELD_DOCTYPES.get(doctype)
	if sections is None:
		frappe.throw(_("{0} has no portal fields.").format(doctype), frappe.PermissionError)

	fields = []
	section = ""
	for df in frappe.get_meta(doctype).fields:
		if df.fieldtype in ("Section Break", "Tab Break"):
			section = df.fieldname
			continue
		if section in sections and is_portal_field(df):
			fields.append(df)

	return fields


def portal_fieldnames(doctype: str) -> tuple[str, ...]:
	return tuple(df.fieldname for df in portal_fields(doctype))


def is_portal_field(df) -> bool:
	return bool(
		getattr(df, "is_custom_field", False)
		and not (df.permlevel or 0)
		and not df.hidden
		and not df.read_only
		and not df.is_virtual
		and df.fieldtype in SUPPORTED_FIELDTYPES
		and (df.fieldtype != "Link" or can_look_up(df.options))
	)


def describe(df) -> dict:
	options = df.options
	if df.fieldtype == "Select":
		options = [line.strip() for line in cstr(df.options).splitlines() if line.strip()]

	return {
		"fieldname": df.fieldname,
		"label": _(df.label or df.fieldname, context=df.parent),
		"fieldtype": df.fieldtype,
		"options": options,
		"reqd": bool(df.reqd),
		"description": _(df.description) if df.description else None,
		"length": df.length or None,
	}


def describe_portal_fields() -> dict[str, list[dict]]:
	return {
		"application": [describe(df) for df in portal_fields(REQUEST_DOCTYPE)],
		"contact": [describe(df) for df in portal_fields(CONTACT_DOCTYPE)],
		"address": [describe(df) for df in portal_fields(ADDRESS_DOCTYPE)],
	}


def can_look_up(doctype: str | None) -> bool:
	"""Whether the applicant may search `doctype`: reference data, or a doctype their
	roles already let them select from (which they could read over REST anyway)."""
	if not doctype:
		return False
	if doctype in LINK_OPTION_DOCTYPES:
		return True

	found = frappe.db.get_value(
		"DocType", doctype, ["name", "istable", "issingle", "is_virtual"], as_dict=True
	)
	# The database match is case-insensitive; only the exact name counts.
	if not found or found.name != doctype or found.istable or found.issingle or found.is_virtual:
		return False

	return has_permission(doctype, "select", print_logs=False)


def link_options(doctype: str, search: str | None = None) -> list[dict]:
	if not can_look_up(doctype):
		frappe.throw(_("That cannot be looked up from the portal."), frappe.PermissionError)

	filters = {"name": ("like", f"%{search}%")} if search else {}
	if doctype in LINK_OPTION_DOCTYPES:
		names = frappe.get_all(
			doctype, filters=filters, pluck="name", order_by="name asc", limit=LINK_OPTION_LIMIT
		)
	else:
		# get_list, not get_all: applies the applicant's own record-level restrictions.
		names = frappe.get_list(
			doctype, filters=filters, pluck="name", order_by="name asc", limit=LINK_OPTION_LIMIT
		)

	return [{"label": name, "value": name} for name in names]


def check_link_values(row, fields) -> None:
	"""A Link value must be a record the applicant could have picked."""
	for df in fields:
		if df.fieldtype != "Link":
			continue

		value = row.get(df.fieldname)
		if not value or df.options in LINK_OPTION_DOCTYPES:
			continue

		if not frappe.db.exists(df.options, value) or not has_permission(
			df.options, "select", doc=value, print_logs=False
		):
			frappe.throw(
				_("{0}: choose one of the options offered.").format(_(df.label)),
				title=_("Not Available"),
			)


def missing_portal_fields(doc) -> list[str]:
	missing = []

	for df in portal_fields(REQUEST_DOCTYPE):
		if df.reqd and is_empty(doc, df):
			missing.append(_(df.label))

	for table, doctype, describe_row in (
		("contacts", CONTACT_DOCTYPE, contact_label),
		("addresses", ADDRESS_DOCTYPE, address_label),
	):
		required = [df for df in portal_fields(doctype) if df.reqd]
		if not required:
			continue
		for row in doc.get(table):
			for df in required:
				if is_empty(row, df):
					missing.append(_("{0}: {1}").format(describe_row(row), _(df.label)))

	return missing


def is_empty(row, df) -> bool:
	if df.fieldtype == "Check":
		return False
	return not strip_html(cstr(row.get(df.fieldname))).strip()


def contact_label(row) -> str:
	if row.is_primary_contact:
		return _("Primary contact")
	if row.is_billing_contact:
		return _("Billing contact")
	return _("Contact #{0}").format(row.idx)


def address_label(row) -> str:
	if row.is_primary_address:
		return _("Billing address")
	return _("Delivery address #{0}").format(row.idx)


def custom_values_for(source, target_doctype: str) -> dict:
	"""Custom field values of an onboarding row that the target record also has a field for.

	Desk-only custom fields carry over as well: a reviewer may fill them in before approving.
	"""
	target = frappe.get_meta(target_doctype)
	values = {}
	for df in source.meta.get_custom_fields():
		if df.fieldtype in display_fieldtypes or df.fieldtype in table_fields:
			continue
		if not target.has_field(df.fieldname):
			continue
		value = source.get(df.fieldname)
		if value not in (None, ""):
			values[df.fieldname] = value
	return values
