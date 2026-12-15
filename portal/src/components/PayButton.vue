<script setup lang="ts">
import { ref } from "vue";
import { Button, Dialog } from "frappe-ui";
import PaymentForm from "@/components/PaymentForm.vue";
import type { PayableDocumentType } from "@/data/payments";

withDefaults(
	defineProps<{
		customer: string;
		documentType: PayableDocumentType;
		name?: string | null;
	}>(),
	{ name: null }
);

const open = ref(false);

function close() {
	open.value = false;
}
</script>

<template>
	<Button
		variant="solid"
		size="md"
		icon-left="lucide-smartphone"
		label="Pay"
		@click="open = true"
	/>

	<Dialog
		:open="open"
		title="Pay"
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
				@close="close"
			/>
		</template>
	</Dialog>
</template>
