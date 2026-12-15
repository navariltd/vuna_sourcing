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
  amount_editable: boolean;
  payable: boolean;
  reason: string | null;
  gateways: PaymentGatewayOption[];
}

export interface PaymentLink {
  url: string;
  amount: number;
  currency: string | null;
}

export interface PaymentRequest {
  customer: string;
  document_type: PayableDocumentType;
  name: string | null;
  gateway: string;
  amount: number | null;
}

export const PAYMENT_EXPLAINER = {
  title: "How paying from the portal works",
  description:
    "Choose how to pay and tap Pay. We open a secure payment page where you finish paying, for example by entering your M-Pesa PIN. When you are done, you come back here and the payment shows once it is confirmed.",
};

export const ACCOUNT_PAYMENT_EXPLAINER = {
  title: "Paying onto your account",
  description:
    "Pay any amount towards what you owe. It is held on your account as a payment in advance, and our accounts team matches it to your invoices.",
};

const PAYMENTS = "vuna_sourcing.api.transactions.payments";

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

export function requestPayment(payload: PaymentRequest): Promise<ApiResponse<PaymentLink>> {
  return createResource({ url: `${PAYMENTS}.request_payment`, method: "POST" }).submit(payload);
}
