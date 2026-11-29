# Copyright (c) 2026, Vuna Technologies and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from vuna_sourcing.api.transactions.notifications import NOTIFICATIONS_CHANGED, get_notifications
from vuna_sourcing.api.transactions.supplier import decline_quote, get_rfq, save_quote, send_quote
from vuna_sourcing.tests.sourcing_fixtures import SourcingFixtures


class TestPortalNotifications(SourcingFixtures, IntegrationTestCase):
	"""The portal bell: documents waiting on the portal user, such as requests to bid on, unsent orders and applications."""

	def notifications(self, user):
		with self.set_user(user):
			return get_notifications().data

	def awaiting(self, user):
		return [row["name"] for row in self.notifications(user)["rows"]]

	def queries_for(self, user):
		real_sql = frappe.db.sql
		with patch.object(frappe.db, "sql", wraps=real_sql) as sql:
			self.notifications(user)
		return sql.call_count

	def test_a_new_request_rings_the_bell(self):
		"""A request sent to the supplier is counted and listed until they reply."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])

		data = self.notifications(user)

		self.assertEqual(data["count"], 1)
		row = data["rows"][0]
		self.assertEqual(
			(row["kind"], row["name"], row["party"], row["status"]),
			("rfq_awaiting_bid", rfq.name, supplier, "Invited"),
		)
		self.assertEqual(row["items"], 1)
		self.assertTrue(row["closes_at"])

	def test_a_saved_draft_still_needs_a_bid(self):
		"""A draft has not reached the buyer, so the request stays on the bell as a draft."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		with self.set_user(user):
			save_quote(rfq.name, items=self.lines(get_rfq(rfq.name), rate=0))

		self.assertEqual(self.notifications(user)["rows"][0]["status"], "Draft")

	def test_sending_a_quote_clears_the_request(self):
		"""Once the quote is sent there is nothing left to do, so the bell drops it."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		with self.set_user(user):
			send_quote(rfq.name, items=self.lines(get_rfq(rfq.name)), valid_till=add_days(nowdate(), 30))

		self.assertEqual(self.notifications(user)["count"], 0)

	def test_declining_clears_the_request(self):
		"""A supplier who said they will not quote is not reminded about it."""
		supplier, user = self.make_supplier()
		rfq = self.make_rfq([supplier])
		with self.set_user(user):
			decline_quote(rfq.name, "Out of stock")

		self.assertEqual(self.awaiting(user), [])

	def test_a_closed_request_is_not_counted(self):
		"""Requests past their closing time, or already opened, can no longer be bid on."""
		supplier, user = self.make_supplier()
		self.make_rfq([supplier], required_by=add_days(nowdate(), -1))
		opened = self.make_rfq([supplier])
		self.open_bids(opened)

		self.assertEqual(self.notifications(user)["count"], 0)

	def test_another_suppliers_request_is_not_shown(self):
		"""A supplier only hears about requests that were sent to them."""
		invited, _user = self.make_supplier()
		_other, outsider = self.make_supplier()
		self.make_rfq([invited])

		self.assertEqual(self.notifications(outsider), {"count": 0, "rows": []})

	def test_a_disabled_supplier_is_not_asked_to_bid(self):
		"""A disabled supplier is closed on the portal, so its requests are left off the bell."""
		supplier, user = self.make_supplier()
		self.make_rfq([supplier])
		frappe.db.set_value("Supplier", supplier, "disabled", 1)

		self.assertEqual(self.notifications(user)["count"], 0)

	def test_a_user_for_several_suppliers_sees_each_ones_requests(self):
		"""Someone acting for two suppliers sees both, newest first, labelled with the supplier."""
		first, user = self.make_supplier()
		second, _ = self.make_supplier()
		second_doc = frappe.get_doc("Supplier", second)
		second_doc.append("portal_users", {"user": user})
		second_doc.save(ignore_permissions=True)
		older = self.make_rfq([first])
		newer = self.make_rfq([second])

		rows = self.notifications(user)["rows"]

		self.assertEqual([row["name"] for row in rows], [newer.name, older.name])
		self.assertEqual([row["party"] for row in rows], [second, first])

	def test_a_guest_is_turned_away(self):
		"""The bell is for signed-in portal users."""
		with self.set_user("Guest"):
			self.assertRaises(frappe.PermissionError, get_notifications)

	def test_a_customer_with_nothing_unsent_has_an_empty_bell(self):
		"""A customer with no unsent orders or unfinished applications has nothing to count."""
		_customer, user = self.make_customer()

		self.assertEqual(self.notifications(user)["count"], 0)

	def test_an_unsent_portal_order_rings_the_bell(self):
		"""A draft order the customer saved but has not sent to us is listed for them to send."""
		self.use_orders(1)
		customer, user = self.make_customer()
		draft = self.portal_order(customer)

		row = self.notifications(user)["rows"][0]

		self.assertEqual(
			(row["kind"], row["name"], row["party"], row["status"]), ("order_draft", draft, customer, "Draft")
		)

	def test_a_sent_order_or_a_desk_draft_is_not_listed(self):
		"""Only drafts waiting on the customer count, not orders already sent or drafts made on the desk."""
		self.use_orders(1)
		customer, user = self.make_customer()
		self.portal_order(customer, status="Submitted")
		self.portal_order(customer, from_portal=0)

		self.assertEqual(self.notifications(user)["count"], 0)

	def test_unsent_orders_are_quiet_when_portal_ordering_is_off(self):
		"""With ordering switched off the customer cannot send the draft, so it is not counted."""
		self.use_orders(0)
		customer, user = self.make_customer()
		self.portal_order(customer)

		self.assertEqual(self.notifications(user)["count"], 0)

	def test_another_customers_unsent_order_is_not_shown(self):
		"""A customer only hears about their own drafts."""
		self.use_orders(1)
		customer, _owner = self.make_customer()
		_other, outsider = self.make_customer()
		self.portal_order(customer)

		self.assertEqual(self.notifications(outsider)["count"], 0)

	def test_an_unfinished_or_returned_application_rings_the_bell(self):
		"""Applications not yet sent, or sent back for changes, wait on the applicant."""
		_customer, user = self.make_customer()
		frappe.get_doc("User", user).add_roles("Sourcing Portal User")
		unsent = self.application(user, docstatus=0)
		returned = self.application(user, docstatus=1, onboarding_status="Returned for Correction")
		self.application(user, docstatus=1, onboarding_status="Pending Review")
		self.application(self.make_customer()[1], docstatus=0)

		rows = {row["name"]: row["status"] for row in self.notifications(user)["rows"]}

		self.assertEqual(rows, {unsent: "Draft", returned: "Returned for Correction"})

	def use_orders(self, enabled):
		current = frappe.db.get_single_value("Sourcing Settings", "allow_customer_sales_orders")
		self.addCleanup(
			frappe.db.set_single_value, "Sourcing Settings", "allow_customer_sales_orders", current
		)
		frappe.db.set_single_value("Sourcing Settings", "allow_customer_sales_orders", enabled)

	def portal_order(self, customer, status="Pending", from_portal=1):
		doc = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": self.company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 7),
				"currency": frappe.get_cached_value("Company", self.company, "default_currency"),
				"conversion_rate": 1,
				"created_from_portal": from_portal,
				"portal_submission_status": status,
				"items": [
					{
						"item_code": self.item,
						"qty": 2,
						"rate": 100,
						"uom": "Nos",
						"conversion_factor": 1,
						"warehouse": self.warehouse,
						"delivery_date": add_days(nowdate(), 7),
					}
				],
			}
		)
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert()
		return doc.name

	def application(self, owner, **fields):
		doc = frappe.get_doc(
			{
				"doctype": "Party Onboarding Request",
				"name": "_Test Application " + frappe.generate_hash(length=8),
				"party_type": "Customer",
				"party_name": "Greenfield Traders Ltd",
				**fields,
			}
		)
		doc.db_insert()
		frappe.db.set_value(doc.doctype, doc.name, "owner", owner, update_modified=False)
		return doc.name

	def test_the_bell_does_not_query_once_per_request(self):
		"""The query count stays flat as a supplier is sent more requests."""
		supplier, user = self.make_supplier()
		self.make_rfq([supplier])
		self.notifications(user)
		few = self.queries_for(user)
		for _ in range(11):
			self.make_rfq([supplier])

		self.assertEqual(self.notifications(user)["count"], 12)
		self.assertEqual(self.queries_for(user), few)

	def test_submitting_a_request_tells_the_invited_suppliers_users(self):
		"""Suppliers' portal users get a live nudge to refresh the bell; others do not."""
		supplier, user = self.make_supplier()
		_other, outsider = self.make_supplier()

		with patch("frappe.publish_realtime") as publish:
			rfq = self.make_rfq([supplier])

		nudged = {
			call.kwargs["user"]
			for call in publish.call_args_list
			if call.args and call.args[0] == NOTIFICATIONS_CHANGED
		}
		self.assertEqual(nudged, {user})
		self.assertNotIn(outsider, nudged)
		self.assertTrue(rfq.name)
