<script setup lang="ts">
import { computed } from "vue";
import { Button } from "frappe-ui";
import EmptyState from "@/components/EmptyState.vue";
import { usePartySwitch } from "@/composables/usePartySwitch";
import { usePortalStore } from "@/stores/portal";

const portal = usePortalStore();
const { setActiveParty } = usePartySwitch();

const name = computed(() => portal.activeParty?.title ?? "This account");
const otherAccount = computed(() => portal.parties.find((party) => !party.disabled) ?? null);
</script>

<template>
	<div class="flex min-h-full items-center justify-center p-6">
		<EmptyState
			:dashed="false"
			icon="lucide-ban"
			:title="`${name} has been disabled`"
			description="Its documents are no longer available here. Please contact us if you think this is a mistake."
		>
			<Button v-if="portal.helpUrl" label="Contact us" :href="portal.helpUrl" />
			<Button
				v-if="otherAccount"
				variant="solid"
				:label="`Switch to ${otherAccount.title}`"
				@click="setActiveParty(otherAccount)"
			/>
		</EmptyState>
	</div>
</template>
