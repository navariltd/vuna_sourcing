# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

"""Custom fields desk users add to the onboarding doctypes.

The rule: a custom field at permlevel 0, in a section the applicant fills in, appears on
the portal. Permlevel 1 (or any other section) keeps it internal.
"""

from unittest.mock import patch

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_field

from vuna_sourcing.api.onboarding import (
	get_application,
	get_application_fields,
	get_application_progress,
	get_link_options,
	save_application,
	submit_application,
)
from vuna_sourcing.tests.test_portal_application import REQUEST, ApplicationFixtures

CONTACT = "Party Onboarding Contact"
ADDRESS = "Party Onboarding Address"


class TestPortalCustomFields(ApplicationFixtures):
	def add_field(self, doctype, insert_after, fieldname=None, **df):
		fieldname = fieldname or "portal_" + frappe.generate_hash(length=8).lower()
		create_custom_field(
			doctype,
			{
				"fieldname": fieldname,
				"label": fieldname.replace("_", " ").title(),
				"fieldtype": "Data",
				"insert_after": insert_after,
				**df,
			},
		)
		frappe.clear_cache(doctype=doctype)
		self.addCleanup(self.drop_field, doctype, fieldname)
		return fieldname

	@staticmethod
	def drop_field(doctype, fieldname):
		# Cleanups run after the test's rollback, and deleting a Custom Field keeps its
		# column: drop both, or every run widens the table until MariaDB refuses.
		frappe.delete_doc("Custom Field", f"{doctype}-{fieldname}", force=True, ignore_missing=True)
		frappe.db.commit()
		if frappe.db.has_column(doctype, fieldname):
			frappe.db.sql_ddl(f"ALTER TABLE `tab{doctype}` DROP COLUMN `{fieldname}`")
		frappe.clear_cache(doctype=doctype)

	def fill_desk_only_fields(self, name, skip=()):
		"""The site may have its own mandatory desk-only fields; fill them like a reviewer would."""
		for df in frappe.get_meta(REQUEST).get_high_permlevel_fields():
			if not df.reqd or df.fieldname in skip or frappe.db.get_value(REQUEST, name, df.fieldname):
				continue
			if df.fieldtype in ("Link", "Dynamic Link"):
				value = frappe.get_all(df.options, limit=1, pluck="name")[0]
			elif df.fieldtype in ("Int", "Float", "Currency", "Percent", "Check"):
				value = 1
			elif df.fieldtype == "Date":
				value = frappe.utils.today()
			else:
				value = "Filled by reviewer"
			frappe.db.set_value(REQUEST, name, df.fieldname, value)

	def offered(self, applicant, where):
		with self.set_user(applicant):
			return [field["fieldname"] for field in get_application_fields()[where]]

	def test_a_permlevel_0_custom_field_reaches_the_portal_and_back(self):
		county = self.add_field(REQUEST, "website")
		applicant = self.make_applicant()

		self.assertIn(county, self.offered(applicant, "application"))

		with self.set_user(applicant):
			saved = save_application({**self.base_values(), county: "Kiambu"})

		self.assertEqual(saved[county], "Kiambu")
		self.assertEqual(frappe.db.get_value(REQUEST, saved["name"], county), "Kiambu")

	def test_internal_custom_fields_stay_off_the_portal(self):
		desk_only = self.add_field(REQUEST, "website", permlevel=1)
		in_review = self.add_field(REQUEST, "review_remarks")
		hidden = self.add_field(REQUEST, "website", hidden=1)
		applicant = self.make_applicant()

		offered = self.offered(applicant, "application")
		for fieldname in (desk_only, in_review, hidden):
			self.assertNotIn(fieldname, offered)

		with self.set_user(applicant):
			saved = save_application({**self.base_values(), desk_only: "x", in_review: "y", hidden: "z"})

		for fieldname in (desk_only, in_review, hidden):
			self.assertNotIn(fieldname, saved, "never sent to the applicant")
			self.assertIsNone(frappe.db.get_value(REQUEST, saved["name"], fieldname))

	def test_a_reviewers_value_survives_the_applicants_next_save(self):
		desk_only = self.add_field(REQUEST, "website", permlevel=1)
		applicant = self.make_applicant()
		values = self.base_values()

		with self.set_user(applicant):
			saved = save_application(values)
		frappe.db.set_value(REQUEST, saved["name"], desk_only, "Reviewer note")

		with self.set_user(applicant):
			save_application({**values, desk_only: "Overwritten"}, saved["name"])

		self.assertEqual(frappe.db.get_value(REQUEST, saved["name"], desk_only), "Reviewer note")

	def test_permlevel_guards_the_field_even_if_it_slips_into_the_contract(self):
		"""The Frappe reset is a second line: a bug that lists a permlevel 1 field still writes nothing."""
		desk_only = self.add_field(REQUEST, "website", permlevel=1)
		applicant = self.make_applicant()

		with (
			patch(
				"vuna_sourcing.api.onboarding.portal_fieldnames",
				side_effect=lambda doctype: (desk_only,) if doctype == REQUEST else (),
			),
			self.set_user(applicant),
		):
			saved = save_application({**self.base_values(), desk_only: "Sneaked in"})

		self.assertIsNone(frappe.db.get_value(REQUEST, saved["name"], desk_only))

	def test_contact_and_address_custom_fields_follow_their_rows(self):
		department = self.add_field(CONTACT, "mobile_no")
		estate = self.add_field(ADDRESS, "country")
		internal = self.add_field(CONTACT, "contact")
		applicant = self.make_applicant()

		self.assertIn(department, self.offered(applicant, "contact"))
		self.assertIn(estate, self.offered(applicant, "address"))
		self.assertNotIn(internal, self.offered(applicant, "contact"), "Created Record is the desk's")

		values = {
			**self.base_values(),
			"contacts": [self.contact(**{department: "Procurement"})],
			"addresses": [self.address(**{estate: "Westlands"})],
		}
		with self.set_user(applicant):
			saved = save_application(values)

		self.assertEqual(saved["contacts"][0][department], "Procurement")
		self.assertEqual(saved["addresses"][0][estate], "Westlands")

	def test_a_mandatory_custom_field_must_be_filled_before_submitting(self):
		county = self.add_field(REQUEST, "website", reqd=1, label="County")
		applicant = self.make_applicant()
		saved = self.complete(applicant)

		with self.set_user(applicant):
			self.assertIn("County", get_application_progress(saved["name"])["missing_details"])
			self.assertRaises(frappe.ValidationError, submit_application, saved["name"])

			save_application({county: "Kiambu"}, saved["name"])
			submitted = submit_application(saved["name"])

		self.assertEqual(submitted["onboarding_status"], "Pending Review")

	def test_a_mandatory_child_custom_field_names_the_row(self):
		self.add_field(ADDRESS, "country", reqd=1, label="Estate")
		applicant = self.make_applicant()
		saved = self.complete(applicant)

		with self.set_user(applicant):
			missing = get_application_progress(saved["name"])["missing_details"]

		self.assertIn("Billing address: Estate", missing)

	def test_a_desk_only_mandatory_field_waits_for_the_reviewer(self):
		risk = self.add_field(REQUEST, "website", permlevel=1, reqd=1, label="Risk Rating")
		applicant = self.make_applicant()

		submitted = self.complete_and_submit(applicant)
		self.assertEqual(submitted["onboarding_status"], "Pending Review", "the applicant is not blocked")

		self.fill_desk_only_fields(submitted["name"], skip=(risk,))
		self.assertRaises(frappe.MandatoryError, frappe.get_doc(REQUEST, submitted["name"]).approve)

		frappe.db.set_value(REQUEST, submitted["name"], risk, "Low")
		frappe.get_doc(REQUEST, submitted["name"]).approve()
		self.assertEqual(frappe.db.get_value(REQUEST, submitted["name"], "onboarding_status"), "Approved")

	def test_approval_carries_custom_values_onto_the_party_and_address(self):
		field = "portal_" + frappe.generate_hash(length=8).lower()
		self.add_field(REQUEST, "website", fieldname=field)
		self.add_field("Supplier", "supplier_name", fieldname=field)
		estate = "portal_" + frappe.generate_hash(length=8).lower()
		self.add_field(ADDRESS, "country", fieldname=estate)
		self.add_field("Address", "country", fieldname=estate)

		applicant = self.make_applicant()
		submitted = self.complete_and_submit(
			applicant,
			extra={field: "Kiambu", "addresses": [self.address(**{estate: "Westlands"})]},
		)
		self.fill_desk_only_fields(submitted["name"])
		party = frappe.get_doc(REQUEST, submitted["name"]).approve()

		self.assertEqual(frappe.db.get_value("Supplier", party, field), "Kiambu")
		address = frappe.get_doc(REQUEST, submitted["name"]).addresses[0].address
		self.assertEqual(frappe.db.get_value("Address", address, estate), "Westlands")

	def test_link_fields_only_point_where_the_applicant_may_look(self):
		country = self.add_field(REQUEST, "website", fieldtype="Link", options="Country")
		invoice = self.add_field(REQUEST, "website", fieldtype="Link", options="Sales Invoice")
		applicant = self.make_applicant()

		offered = self.offered(applicant, "application")
		self.assertIn(country, offered)
		self.assertNotIn(invoice, offered, "a doctype the applicant cannot read is never offered")

	def test_a_permitted_lookup_only_returns_what_the_applicant_may_see(self):
		"""Every user may select from User, but only their own record comes back."""
		applicant = self.make_applicant()

		with self.set_user(applicant):
			names = [row["value"] for row in get_link_options("User")]

		self.assertEqual(names, [applicant])

	def test_a_link_value_must_be_one_the_applicant_could_pick(self):
		referee = self.add_field(REQUEST, "website", fieldtype="Link", options="User")
		applicant = self.make_applicant()
		someone_else = self.make_applicant()

		with self.set_user(applicant):
			self.assertRaises(
				frappe.ValidationError,
				save_application,
				{**self.base_values(), referee: someone_else},
			)
			saved = save_application({**self.base_values(), referee: applicant})

		self.assertEqual(saved[referee], applicant)

	def test_the_applicant_sees_custom_values_on_their_application(self):
		county = self.add_field(REQUEST, "website")
		applicant = self.make_applicant()

		with self.set_user(applicant):
			saved = save_application({**self.base_values(), county: "Kiambu"})
			self.assertEqual(get_application(saved["name"])[county], "Kiambu")
