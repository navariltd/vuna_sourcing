import { createResource } from "frappe-ui";
import type { ApiResponse } from "@/types/api";

export type PayableDocumentType = "Sales Order" | "Sales Invoice" | "Customer";

export interface PaymentGatewayOption {
  gateway: string;
  label: string;
}

export interface PaymentOptions {
  document_type: PayableDocumentType;
  name: string;
  currency: string | null;
  amount_due: number | null;
  payable: boolean;
  reason: string | null;
  phone_number: string | null;
  gateways: PaymentGatewayOption[];
}

export interface PaymentPrompt {
  phone_number: string;
  amount: number;
  currency: string | null;
  tracking: string | null;
}

export type PaymentState = "waiting" | "paid" | "failed" | "untracked";

export interface PaymentStatus {
  state: PaymentState;
}

export interface PaymentRequest {
  customer: string;
  document_type: PayableDocumentType;
  name: string | null;
  gateway: string;
  phone_number: string;
  amount: number | null;
}

export const PAYMENT_EXPLAINER = {
  title: "How paying from the portal works",
  description:
    "Choose how to pay, check the phone number and amount, then tap Pay. You get a prompt on that phone: enter your PIN to approve it. The payment shows here once it is confirmed, usually within a minute.",
};

export const PAY_BUTTON_CLASS =
  "dark:bg-surface-green-4 dark:text-ink-gray-9 dark:hover:bg-surface-green-5 dark:active:bg-surface-green-6";

export const PAYMENT_WAIT_SECONDS = 120;
export const PAYMENT_CHECK_SECONDS = 4;

export const ACCOUNT_PAYMENT_EXPLAINER = {
  title: "Paying onto your account",
  description:
    "Pay any amount towards what you owe. It is held on your account as a payment in advance, and our accounts team matches it to your invoices.",
};

const PAYMENTS = "vuna_sourcing.api.transactions.payments";

export function localPhone(phone: string | null) {
  return phone?.startsWith("254") ? `0${phone.slice(3)}` : phone || "";
}

export function fetchPaymentOptions(
  customer: string,
  documentType: PayableDocumentType,
  name: string | null,
): Promise<ApiResponse<PaymentOptions>> {
  return createResource({ url: `${PAYMENTS}.get_payment_options` }).fetch({
    customer,
    document_type: documentType,
    name,
  });
}

export function requestPayment(payload: PaymentRequest): Promise<ApiResponse<PaymentPrompt>> {
  return createResource({ url: `${PAYMENTS}.request_payment`, method: "POST" }).submit(payload);
}

export function fetchPaymentStatus(tracking: string): Promise<ApiResponse<PaymentStatus>> {
  return createResource({ url: `${PAYMENTS}.get_payment_status` }).fetch({ tracking });
}
