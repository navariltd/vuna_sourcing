<script setup lang="ts">
import { money } from "@/data/purchase";
import type { TaxSummary } from "@/data/selling";

defineProps<{
	summary: TaxSummary;
	grandTotal: number | null;
	currency: string | null;
}>();
</script>

<template>
	<div class="border-t px-4 pb-3 pt-3">
		<dl class="space-y-1.5 text-base">
			<template v-if="summary.taxes.length">
				<div class="flex items-center justify-between gap-3 text-ink-gray-7">
					<dt>{{ summary.prices_include_tax ? "Amount before VAT" : "Subtotal" }}</dt>
					<dd>{{ money(summary.net_total, currency) }}</dd>
				</div>
				<div
					v-for="(tax, index) in summary.taxes"
					:key="index"
					class="flex items-center justify-between gap-3 text-ink-gray-7"
				>
					<dt>
						{{ tax.label }}
						<span v-if="tax.included" class="text-ink-gray-5"
							>(included in prices)</span
						>
					</dt>
					<dd>{{ money(tax.amount, currency) }}</dd>
				</div>
			</template>

			<div class="flex items-end justify-between gap-3 font-semibold text-ink-gray-9">
				<dt>Total</dt>
				<dd
					class="min-w-32 text-right"
					:class="{ 'border-t border-outline-gray-4 pt-1.5': summary.taxes.length }"
				>
					{{ money(grandTotal, currency) }}
				</dd>
			</div>
		</dl>
		<p v-if="summary.prices_include_tax" class="mt-2 text-p-sm text-ink-gray-6">
			Item prices include VAT. The total above is what you pay; VAT is shown for your
			records.
		</p>
	</div>
</template>
