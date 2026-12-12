# Copyright (c) 2026, Vuna Technologies and Contributors
# See license.txt

import frappe

from vuna_sourcing.api.onboarding import (
	accept_application_terms,
	get_application,
	get_application_progress,
	get_application_terms,
	save_application,
	submit_application,
)
from vuna_sourcing.tests.test_portal_application import SUPPLIER_TEMPLATE, ApplicationFixtures

TERMS = "_Portal Supplier Terms"
NEWER_TERMS = "_Portal Supplier Terms v2"


class TestApplicationTerms(ApplicationFixtures):
	"""An onboarding type's terms must be read and accepted by the applicant before submitting."""

	def setUp(self):
		super().setUp()
		for title, body in (
			(TERMS, "<p>Deliver on time.</p><script>alert(1)</script>"),
			(NEWER_TERMS, "<p>Deliver on time, every time.</p>"),
		):
			if not frappe.db.exists("Terms and Conditions", title):
				frappe.get_doc({"doctype": "Terms and Conditions", "title": title, "terms": body}).insert()
		self.use_terms(TERMS)

	@classmethod
	def tearDownClass(cls):
		# The fixtures' uploads commit mid-test, so the terms can outlive a rollback.
		frappe.db.rollback()
		frappe.db.set_value("Party Onboarding Template", SUPPLIER_TEMPLATE, "terms_and_conditions", None)
		for title in (TERMS, NEWER_TERMS):
			frappe.db.delete("Terms and Conditions", {"name": title})
		frappe.db.commit()
		super().tearDownClass()

	def use_terms(self, terms):
		frappe.db.set_value("Party Onboarding Template", SUPPLIER_TEMPLATE, "terms_and_conditions", terms)

	def test_terms_come_from_the_onboarding_type_and_block_submission_until_accepted(self):
		applicant = self.make_applicant()
		saved = self.complete(applicant)

		self.assertEqual(saved["terms"]["name"], TERMS)
		self.assertFalse(saved["terms"]["accepted"])
		with self.set_user(applicant):
			progress = get_application_progress(saved["name"])
			self.assertFalse(progress["can_submit"])
			self.assertIn("Read and accept the terms and conditions", progress["missing_details"])
			self.assertRaises(frappe.ValidationError, submit_application, saved["name"])

	def test_accepting_records_when_and_lets_the_application_through(self):
		applicant = self.make_applicant()
		saved = self.complete(applicant)

		with self.set_user(applicant):
			accepted = accept_application_terms(saved["name"])
			submitted = submit_application(saved["name"])

		self.assertTrue(accepted["terms"]["accepted"])
		self.assertTrue(accepted["terms"]["accepted_on"])
		self.assertEqual(submitted["docstatus"], 1)

	def test_the_applicant_gets_the_text_without_scripts(self):
		applicant = self.make_applicant()
		saved = self.complete(applicant)

		with self.set_user(applicant):
			terms = get_application_terms(saved["name"])

		self.assertEqual(terms["title"], TERMS)
		self.assertIn("Deliver on time.", terms["html"])
		self.assertNotIn("<script", terms["html"])

	def test_nobody_else_can_read_or_accept_an_applicants_terms(self):
		saved = self.complete(self.make_applicant())

		with self.set_user(self.make_applicant()):
			self.assertRaises(frappe.PermissionError, get_application_terms, saved["name"])
			self.assertRaises(frappe.PermissionError, accept_application_terms, saved["name"])

	def test_new_terms_on_the_type_must_be_accepted_again(self):
		applicant = self.make_applicant()
		saved = self.complete(applicant)
		with self.set_user(applicant):
			accept_application_terms(saved["name"])

		self.use_terms(NEWER_TERMS)
		with self.set_user(applicant):
			resaved = save_application(self.base_values(), saved["name"])

		self.assertEqual(resaved["terms"]["name"], NEWER_TERMS)
		self.assertFalse(resaved["terms"]["accepted"])

	def test_a_type_without_terms_asks_for_none(self):
		self.use_terms(None)
		applicant = self.make_applicant()
		saved = self.complete(applicant)

		self.assertIsNone(saved["terms"])
		with self.set_user(applicant):
			self.assertTrue(get_application_progress(saved["name"])["can_submit"])
			self.assertIsNone(get_application(saved["name"])["terms"])
