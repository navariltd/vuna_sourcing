<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { Badge, Button, ErrorMessage, Spinner } from "frappe-ui";
import EmptyState from "@/components/EmptyState.vue";
import { useNotifications } from "@/composables/useNotifications";
import { usePartySwitch } from "@/composables/usePartySwitch";
import { partyKey, usePortalStore } from "@/stores/portal";
import { ACCENTS } from "@/data/accents";
import { money, shortDate } from "@/data/purchase";
import {
	NOTIFICATION_LOOK,
	closingLabel,
	closingSoon,
	notificationLabel,
	notificationRoute,
	notificationTheme,
} from "@/data/notifications";
import type { PortalNotification } from "@/data/notifications";

const emit = defineEmits<{ navigate: [] }>();

const portal = usePortalStore();
const router = useRouter();
const { setActiveParty } = usePartySwitch();
const { rows, count, loaded, loading, error, refresh } = useNotifications();

const hidden = computed(() => Math.max(count.value - rows.value.length, 0));

function title(row: PortalNotification) {
	return row.kind === "application_to_finish" ? row.party_name || row.name : row.name;
}

function detail(row: PortalNotification) {
	const forParty = portal.isMultiParty && row.party_name ? row.party_name : null;
	if (row.kind === "rfq_awaiting_bid")
		return [forParty, `${row.items} ${row.items === 1 ? "item" : "items"}`]
			.filter(Boolean)
			.join(" · ");
	if (row.kind === "order_draft")
		return [forParty, money(row.amount, row.currency)].filter(Boolean).join(" · ");
	return `${row.party_type} application`;
}

function openRow(row: PortalNotification) {
	const party = portal.parties.find(
		(candidate) => candidate.party_type === row.party_type && candidate.name === row.party
	);
	if (party && portal.activeParty && partyKey(portal.activeParty) !== partyKey(party))
		setActiveParty(party);
	emit("navigate");
	router.push(notificationRoute(row));
}
</script>

<template>
	<div class="flex min-h-0 flex-1 flex-col">
		<div v-if="!loaded && loading" class="flex flex-1 items-center justify-center py-16">
			<Spinner class="size-5 text-ink-gray-5" />
		</div>

		<div v-else-if="error && !rows.length" class="flex flex-col gap-3 px-4">
			<ErrorMessage :message="error" />
			<Button label="Try again" class="self-start" :loading="loading" @click="refresh()" />
		</div>

		<EmptyState
			v-else-if="!rows.length"
			class="mx-4"
			:dashed="false"
			icon="lucide-bell-off"
			title="You are all caught up"
		/>

		<ul
			v-else
			class="min-h-0 flex-1 overflow-y-auto px-2 pb-2"
			aria-label="Needs your attention"
		>
			<li v-for="row in rows" :key="`${row.kind}:${row.name}`">
				<button
					type="button"
					class="row-interactive flex w-full items-start gap-3 px-2 py-2.5 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4"
					@click="openRow(row)"
				>
					<span
						class="mt-0.5 grid size-8 shrink-0 place-items-center rounded-6"
						:class="ACCENTS[NOTIFICATION_LOOK[row.kind].accent].tile"
					>
						<i
							:class="[NOTIFICATION_LOOK[row.kind].icon, 'size-4']"
							aria-hidden="true"
						/>
					</span>
					<span class="min-w-0 flex-1">
						<span class="flex items-center gap-2">
							<span
								class="min-w-0 flex-1 truncate text-base font-medium text-ink-gray-8"
							>
								{{ title(row) }}
							</span>
							<Badge
								:theme="notificationTheme(row)"
								variant="subtle"
								size="sm"
								:label="notificationLabel(row)"
							/>
						</span>
						<span class="mt-0.5 block truncate text-p-sm text-ink-gray-5">
							{{ detail(row) }}
						</span>
						<span
							v-if="row.kind === 'rfq_awaiting_bid' && row.closes_at"
							class="mt-0.5 block text-p-xs"
							:class="
								closingSoon(row.closes_at) ? 'text-ink-red-6' : 'text-ink-gray-5'
							"
						>
							{{ closingLabel(row.closes_at) }}
						</span>
						<span v-else class="mt-0.5 block text-p-xs text-ink-gray-5">
							{{ shortDate(row.date) }}
						</span>
					</span>
				</button>
			</li>
			<li v-if="hidden" class="px-2 py-2 text-center text-p-sm text-ink-gray-5">
				And {{ hidden }} more
			</li>
		</ul>
	</div>
</template>
