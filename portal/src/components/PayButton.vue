<script setup lang="ts">
import { computed, ref } from "vue";
import { Button, Dialog } from "frappe-ui";
import PaymentForm from "@/components/PaymentForm.vue";
import { money } from "@/data/purchase";
import { PAY_BUTTON_CLASS } from "@/data/payments";
import type { PayableDocumentType } from "@/data/payments";

const props = withDefaults(
	defineProps<{
		customer: string;
		documentType: PayableDocumentType;
		name?: string | null;
		amount?: number | null;
		currency?: string | null;
	}>(),
	{ name: null, amount: null, currency: null }
);
const emit = defineEmits<{ paid: [] }>();

const open = ref(false);
const paid = ref(false);

const label = computed(() =>
	props.amount ? `Pay ${money(props.amount, props.currency)}` : "Pay now"
);

function close() {
	open.value = false;
	if (paid.value) emit("paid");
	paid.value = false;
}
</script>

<template>
	<Button
		variant="solid"
		theme="green"
		size="md"
		icon-left="lucide-smartphone"
		:class="PAY_BUTTON_CLASS"
		:label="label"
		@click="open = true"
	/>

	<Dialog
		:open="open"
		title="Pay by phone"
		size="lg"
		@update:open="(value: boolean) => !value && close()"
	>
		<template #default>
			<PaymentForm
				v-if="open"
				:customer="customer"
				:document-type="documentType"
				:name="name"
				cancellable
				@paid="paid = true"
				@close="close"
			/>
		</template>
	</Dialog>
</template>
