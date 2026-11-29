import { createResource } from "frappe-ui";
import type { RouteLocationRaw } from "vue-router";
import type { BadgeTheme } from "@/data/application";
import { LOOKS } from "@/data/accents";
import type { DocumentLook } from "@/data/accents";
import type { PartyType } from "@/stores/portal";

const NOTIFICATIONS = "vuna_sourcing.api.transactions.notifications";

export const NOTIFICATIONS_CHANGED = "sourcing_notifications_changed";

interface NotificationBase {
  name: string;
  party_type: PartyType | null;
  party: string | null;
  party_name: string | null;
  date: string;
}

export interface RfqAwaitingBid extends NotificationBase {
  kind: "rfq_awaiting_bid";
  status: "Invited" | "Draft";
  company: string;
  closes_at: string | null;
  items: number;
}

export interface OrderDraft extends NotificationBase {
  kind: "order_draft";
  status: "Draft";
  company: string;
  amount: number;
  currency: string;
}

export interface ApplicationToFinish extends NotificationBase {
  kind: "application_to_finish";
  status: "Draft" | "Returned for Correction";
}

export type PortalNotification = RfqAwaitingBid | OrderDraft | ApplicationToFinish;

export type NotificationKind = PortalNotification["kind"];

export interface NotificationFeed {
  count: number;
  rows: PortalNotification[];
}

export const NOTIFICATION_LOOK: Record<NotificationKind, DocumentLook> = {
  rfq_awaiting_bid: LOOKS.rfq,
  order_draft: LOOKS.salesOrder,
  application_to_finish: LOOKS.application,
};

export function notificationLabel(row: PortalNotification) {
  if (row.kind === "rfq_awaiting_bid") return row.status === "Draft" ? "Draft not sent" : "New request";
  if (row.kind === "order_draft") return "Not sent";
  return row.status === "Draft" ? "Not submitted" : "Needs changes";
}

export function notificationTheme(row: PortalNotification): BadgeTheme {
  if (row.kind === "rfq_awaiting_bid" && row.status === "Invited") return "blue";
  if (row.kind === "application_to_finish" && row.status !== "Draft") return "red";
  return "amber";
}

export function notificationRoute(row: PortalNotification): RouteLocationRaw {
  if (row.kind === "rfq_awaiting_bid") return { name: "RfqDetail", params: { name: row.name } };
  if (row.kind === "order_draft") return { name: "SalesOrderEdit", params: { name: row.name } };
  return { name: "ApplicationForm", query: { name: row.name } };
}

export function createNotificationsResource() {
  return createResource({
    url: `${NOTIFICATIONS}.get_notifications`,
    auto: false,
  });
}

const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;

export function closingLabel(closesAt: string | null, now = Date.now()) {
  if (!closesAt) return null;
  const remaining = new Date(closesAt).getTime() - now;
  if (remaining <= 0) return "Bidding closed";
  if (remaining < HOUR) return "Closes in under an hour";
  if (remaining < DAY) {
    const hours = Math.floor(remaining / HOUR);
    return `Closes in ${hours} ${hours === 1 ? "hour" : "hours"}`;
  }
  const days = Math.floor(remaining / DAY);
  return `Closes in ${days} ${days === 1 ? "day" : "days"}`;
}

export function closingSoon(closesAt: string | null, now = Date.now()) {
  return !!closesAt && new Date(closesAt).getTime() - now < DAY;
}

export function badgeCount(count: number) {
  return count > 99 ? "99+" : String(count);
}
