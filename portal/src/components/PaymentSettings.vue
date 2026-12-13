<script setup lang="ts">
import { computed, ref } from "vue";
import EmptyState from "@/components/EmptyState.vue";
import PaymentForm from "@/components/PaymentForm.vue";
import { ACCOUNT_PAYMENT_EXPLAINER } from "@/data/payments";
import { usePortalStore } from "@/stores/portal";

const portal = usePortalStore();
const formKey = ref(0);

const customer = computed(() =>
	portal.activeParty?.party_type === "Customer" ? portal.activeParty.name : null
);
</script>

<template>
	<EmptyState
		v-if="!customer"
		icon="lucide-store"
		title="Switch to a customer account"
		description="Payments are made for a customer account. Pick it at the top of the sidebar."
	/>

	<div v-else class="space-y-4">
		<div class="rounded-6 border border-outline-gray-2 bg-surface-gray-1 p-3">
			<p class="text-base font-medium text-ink-gray-8">
				{{ ACCOUNT_PAYMENT_EXPLAINER.title }}
			</p>
			<p class="mt-1 text-p-sm text-ink-gray-6">
				{{ ACCOUNT_PAYMENT_EXPLAINER.description }}
			</p>
		</div>

		<PaymentForm
			:key="`${customer}:${formKey}`"
			:customer="customer"
			document-type="Customer"
			@close="formKey += 1"
		/>
	</div>
</template>
