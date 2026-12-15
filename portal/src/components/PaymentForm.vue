<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Button, ErrorMessage, FormControl, Spinner } from "frappe-ui";
import ExplainerAccordion from "@/components/ExplainerAccordion.vue";
import NoticeBanner from "@/components/NoticeBanner.vue";
import { money } from "@/data/purchase";
import { errorText } from "@/data/orders";
import { PAYMENT_EXPLAINER, fetchPaymentOptions, requestPayment } from "@/data/payments";
import type { PayableDocumentType, PaymentOptions } from "@/data/payments";
import { isOk } from "@/types/api";

const props = withDefaults(
	defineProps<{
		customer: string;
		documentType: PayableDocumentType;
		name?: string | null;
		cancellable?: boolean;
	}>(),
	{ name: null, cancellable: false }
);
const emit = defineEmits<{ close: [] }>();

const options = ref<PaymentOptions | null>(null);
const loading = ref(false);
const loadError = ref<string | null>(null);

const gateway = ref<string | null>(null);
const amount = ref("");
const paying = ref(false);
const leaving = ref(false);
const payError = ref<string | null>(null);

const amountHint = computed(() => {
	const current = options.value;
	if (!current || current.amount_due === null) return "";
	return `Still owed: ${money(current.amount_due, current.currency)}`;
});
const canPay = computed(() => !!gateway.value && Number(amount.value) > 0);

function resetForm(current: PaymentOptions) {
	gateway.value = current.gateways.length === 1 ? current.gateways[0].gateway : null;
	amount.value = current.amount_due !== null ? String(current.amount_due) : "";
}

async function loadOptions() {
	loading.value = true;
	loadError.value = null;
	try {
		const response = await fetchPaymentOptions(props.customer, props.documentType, props.name);
		if (!isOk(response)) {
			loadError.value = response.message || "We cannot take a payment for this right now.";
			return;
		}
		options.value = response.data;
		resetForm(response.data);
	} catch (error) {
		loadError.value = errorText(error, "We cannot take a payment for this right now.");
	} finally {
		loading.value = false;
	}
}

async function pay() {
	const current = options.value;
	if (!current || !gateway.value || paying.value) return;

	paying.value = true;
	payError.value = null;
	try {
		const response = await requestPayment({
			customer: props.customer,
			document_type: props.documentType,
			name: props.name,
			gateway: gateway.value,
			amount: current.amount_editable ? Number(amount.value) : null,
		});
		if (!isOk(response)) {
			payError.value = response.message || "We could not open the payment page.";
			return;
		}
		leaving.value = true;
		window.location.assign(response.data.url);
	} catch (error) {
		payError.value = errorText(error, "We could not open the payment page.");
	} finally {
		paying.value = false;
	}
}

onMounted(loadOptions);
</script>

<template>
	<div class="space-y-4">
		<div v-if="loading && !options" class="flex justify-center py-10">
			<Spinner class="size-5" />
		</div>

		<ErrorMessage v-else-if="loadError" :message="loadError" />

		<NoticeBanner
			v-else-if="options && !options.payable"
			theme="amber"
			title="This cannot be paid here"
			:description="options.reason || undefined"
		/>

		<div
			v-else-if="leaving"
			class="flex flex-col items-center gap-3 py-10 text-center"
			aria-live="polite"
		>
			<Spinner class="size-5" />
			<p class="text-p-base text-ink-gray-7">Opening the payment page…</p>
		</div>

		<form v-else-if="options" class="space-y-4" @submit.prevent="pay">
			<fieldset class="space-y-2">
				<legend class="mb-2 text-p-sm text-ink-gray-6">Pay with</legend>
				<div role="radiogroup" aria-label="Pay with" class="grid gap-2 sm:grid-cols-2">
					<button
						v-for="option in options.gateways"
						:key="option.gateway"
						type="button"
						role="radio"
						:aria-checked="gateway === option.gateway"
						class="flex min-h-12 items-center gap-3 rounded-6 border px-3 py-2 text-left text-base transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4"
						:class="
							gateway === option.gateway
								? 'border-outline-blue-5 bg-surface-blue-2 font-medium text-ink-gray-9 ring-1 ring-outline-blue-5'
								: 'border-outline-gray-2 text-ink-gray-8 hover:bg-surface-gray-1'
						"
						@click="gateway = option.gateway"
					>
						<i
							:class="
								gateway === option.gateway
									? 'lucide-circle-check text-ink-blue-6'
									: 'lucide-circle text-ink-gray-5'
							"
							class="size-5 shrink-0"
							aria-hidden="true"
						/>
						<span class="min-w-0 truncate">{{ option.label }}</span>
					</button>
				</div>
			</fieldset>

			<div
				v-if="!options.amount_editable"
				class="card-muted flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3"
			>
				<div class="min-w-0">
					<p class="text-base font-medium text-ink-gray-8">Amount to pay</p>
					<p class="text-p-sm text-ink-gray-5">
						The full amount still owed on this invoice.
					</p>
				</div>
				<p class="text-2xl font-semibold tabular-nums text-ink-gray-9">
					{{ money(Number(amount) || 0, options.currency) }}
				</p>
			</div>

			<FormControl
				v-else
				v-model="amount"
				type="number"
				:label="`Amount to pay${options.currency ? ` (${options.currency})` : ''}`"
				min="1"
				step="0.01"
				:max="options.amount_due ?? undefined"
				:description="amountHint"
				required
			/>

			<ErrorMessage v-if="payError" :message="payError" />

			<ExplainerAccordion
				:question="PAYMENT_EXPLAINER.title"
				:answer="PAYMENT_EXPLAINER.description"
				icon="lucide-circle-help"
			/>

			<div class="flex flex-wrap justify-end gap-2">
				<Button v-if="cancellable" label="Cancel" @click="emit('close')" />
				<Button
					type="submit"
					variant="solid"
					label="Pay"
					:disabled="!canPay"
					:loading="paying"
				/>
			</div>
		</form>
	</div>
</template>
