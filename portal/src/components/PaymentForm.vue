<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Button, ErrorMessage, FormControl, Spinner } from "frappe-ui";
import ExplainerAccordion from "@/components/ExplainerAccordion.vue";
import NoticeBanner from "@/components/NoticeBanner.vue";
import { money } from "@/data/purchase";
import { errorText } from "@/data/orders";
import {
	PAY_BUTTON_CLASS,
	PAYMENT_CHECK_SECONDS,
	PAYMENT_EXPLAINER,
	PAYMENT_WAIT_SECONDS,
	fetchPaymentOptions,
	fetchPaymentStatus,
	localPhone,
	requestPayment,
} from "@/data/payments";
import type {
	PayableDocumentType,
	PaymentOptions,
	PaymentPrompt,
	PaymentState,
} from "@/data/payments";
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
const emit = defineEmits<{ paid: []; close: [] }>();

const options = ref<PaymentOptions | null>(null);
const loading = ref(false);
const loadError = ref<string | null>(null);

const gateway = ref<string | null>(null);
const phone = ref("");
const amount = ref("");
const paying = ref(false);
const payError = ref<string | null>(null);

const prompt = ref<PaymentPrompt | null>(null);
const promptMessage = ref<string | null>(null);
const state = ref<PaymentState>("waiting");
const outcomeMessage = ref<string | null>(null);
const waitedSeconds = ref(0);
let checkTimer: ReturnType<typeof setInterval> | null = null;

const timedOut = computed(
	() => state.value === "waiting" && waitedSeconds.value >= PAYMENT_WAIT_SECONDS
);
const amountHint = computed(() => {
	const current = options.value;
	if (!current || current.amount_due === null) return "";
	return `Still owed: ${money(current.amount_due, current.currency)}`;
});
const canPay = computed(
	() => !!gateway.value && phone.value.trim().length >= 9 && Number(amount.value) > 0
);

function stopChecking() {
	if (checkTimer) clearInterval(checkTimer);
	checkTimer = null;
}

function resetForm(current: PaymentOptions) {
	gateway.value = current.gateways.length === 1 ? current.gateways[0].gateway : null;
	phone.value = localPhone(current.phone_number);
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

async function checkStatus(tracking: string) {
	waitedSeconds.value += PAYMENT_CHECK_SECONDS;
	if (waitedSeconds.value >= PAYMENT_WAIT_SECONDS) stopChecking();
	try {
		const response = await fetchPaymentStatus(tracking);
		if (!isOk(response)) {
			stopChecking();
			state.value = "failed";
			outcomeMessage.value = response.message;
			return;
		}
		if (response.data.state === "waiting") return;
		stopChecking();
		state.value = response.data.state;
		outcomeMessage.value = response.message;
		if (response.data.state === "paid") emit("paid");
	} catch {
		return;
	}
}

function startChecking(tracking: string) {
	stopChecking();
	waitedSeconds.value = 0;
	checkTimer = setInterval(() => checkStatus(tracking), PAYMENT_CHECK_SECONDS * 1000);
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
			phone_number: phone.value.trim(),
			amount: Number(amount.value),
		});
		if (!isOk(response)) {
			payError.value = response.message || "We could not send the payment prompt.";
			return;
		}
		prompt.value = response.data;
		promptMessage.value = response.message;
		outcomeMessage.value = null;
		if (response.data.tracking) {
			state.value = "waiting";
			startChecking(response.data.tracking);
		} else {
			state.value = "untracked";
		}
	} catch (error) {
		payError.value = errorText(error, "We could not send the payment prompt.");
	} finally {
		paying.value = false;
	}
}

function tryAgain() {
	stopChecking();
	prompt.value = null;
	promptMessage.value = null;
	outcomeMessage.value = null;
	payError.value = null;
	loadOptions();
}

onMounted(loadOptions);
onBeforeUnmount(stopChecking);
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

		<div v-else-if="options && prompt" class="space-y-3 py-2 text-center" aria-live="polite">
			<template v-if="state === 'paid'">
				<i
					class="lucide-circle-check mx-auto block size-10 text-ink-green-3"
					aria-hidden="true"
				/>
				<p class="text-lg font-semibold text-ink-gray-9">Payment received</p>
				<p class="text-p-base text-ink-gray-7">
					{{ outcomeMessage || "Thank you. Your payment has been received." }}
				</p>
			</template>

			<template v-else-if="state === 'failed'">
				<i
					class="lucide-circle-x mx-auto block size-10 text-ink-red-4"
					aria-hidden="true"
				/>
				<p class="text-lg font-semibold text-ink-gray-9">Payment not completed</p>
				<p class="text-p-base text-ink-gray-7">
					{{ outcomeMessage || "The payment did not go through. Please try again." }}
				</p>
			</template>

			<template v-else>
				<i
					class="lucide-smartphone mx-auto block size-10 text-ink-gray-6"
					aria-hidden="true"
				/>
				<p class="text-p-base text-ink-gray-8">{{ promptMessage }}</p>
				<div
					v-if="state === 'waiting' && !timedOut"
					class="flex items-center justify-center gap-2 text-p-sm text-ink-gray-5"
				>
					<Spinner class="size-4" />
					<span>Waiting for you to approve it on your phone…</span>
				</div>
				<p v-else-if="timedOut" class="text-p-sm text-ink-gray-5">
					We have not heard back yet. If you approved the payment, it will show here
					shortly.
				</p>
				<p v-else class="text-p-sm text-ink-gray-5">
					Once it is confirmed, the payment shows on your account.
				</p>
			</template>

			<div class="flex flex-wrap justify-center gap-2 pt-2">
				<Button
					v-if="state === 'failed' || timedOut"
					variant="solid"
					theme="green"
					:class="PAY_BUTTON_CLASS"
					label="Try again"
					@click="tryAgain"
				/>
				<Button
					v-if="cancellable || state !== 'failed'"
					:variant="state === 'failed' ? 'subtle' : 'solid'"
					label="Done"
					@click="emit('close')"
				/>
			</div>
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
						class="flex min-h-12 items-center gap-3 rounded-6 border px-3 py-2 text-left text-base text-ink-gray-8 transition-colors hover:bg-surface-gray-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4"
						:class="
							gateway === option.gateway
								? 'border-outline-green-2 bg-surface-green-1'
								: 'border-outline-gray-2'
						"
						@click="gateway = option.gateway"
					>
						<i
							:class="
								gateway === option.gateway
									? 'lucide-circle-check text-ink-green-3'
									: 'lucide-circle text-ink-gray-5'
							"
							class="size-4 shrink-0"
							aria-hidden="true"
						/>
						<span class="min-w-0 truncate">{{ option.label }}</span>
					</button>
				</div>
			</fieldset>

			<FormControl
				v-model="phone"
				type="tel"
				label="Phone number to prompt"
				placeholder="0712 345 678"
				autocomplete="tel"
				inputmode="tel"
				maxlength="20"
				description="The prompt goes to this phone. It starts as your account's mobile number."
				required
			/>

			<FormControl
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
					theme="green"
					icon-left="lucide-smartphone"
					:class="PAY_BUTTON_CLASS"
					:label="`Pay ${money(Number(amount) || 0, options.currency)}`"
					:disabled="!canPay"
					:loading="paying"
				/>
			</div>
		</form>
	</div>
</template>
