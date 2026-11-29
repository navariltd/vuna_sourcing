from unittest.mock import MagicMock, patch

import frappe
from frappe.core.doctype.user.user import update_password
from frappe.utils import now_datetime, sha256_hash

STRONG_PASSWORD = "Greenfield-Traders-2026!"


def make_test_user(roles=(), **fields):
	in_import = frappe.flags.in_import
	frappe.flags.in_import = True
	try:
		return frappe.get_doc(
			{
				"doctype": "User",
				"email": f"{frappe.generate_hash(length=10)}@example.com",
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in roles],
				**fields,
			}
		).insert(ignore_permissions=True)
	finally:
		frappe.flags.in_import = in_import


def landing_after_setting_password(user: str) -> str:
	key = frappe.generate_hash(length=32)
	frappe.db.set_value(
		"User",
		user,
		{"reset_password_key": sha256_hash(key), "last_reset_password_key_generated_on": now_datetime()},
	)
	with patch.object(frappe.local, "login_manager", MagicMock(), create=True):
		return update_password(STRONG_PASSWORD, key=key)
