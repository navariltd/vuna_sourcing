<script setup lang="ts">
import { computed } from "vue";

type NoticeTheme = "blue" | "amber" | "red" | "green";

const props = withDefaults(
	defineProps<{
		title: string;
		description?: string;
		theme?: NoticeTheme;
		icon?: string;
	}>(),
	{ description: "", theme: "blue", icon: "" }
);

const THEMES: Record<NoticeTheme, { box: string; icon: string; defaultIcon: string }> = {
	blue: {
		box: "border-outline-blue-3 bg-surface-blue-1",
		icon: "text-ink-blue-7",
		defaultIcon: "lucide-info",
	},
	amber: {
		box: "border-outline-amber-3 bg-surface-amber-1",
		icon: "text-ink-amber-7",
		defaultIcon: "lucide-triangle-alert",
	},
	red: {
		box: "border-outline-red-3 bg-surface-red-1",
		icon: "text-ink-red-7",
		defaultIcon: "lucide-circle-alert",
	},
	green: {
		box: "border-outline-green-3 bg-surface-green-1",
		icon: "text-ink-green-7",
		defaultIcon: "lucide-circle-check",
	},
};

const look = computed(() => THEMES[props.theme]);
</script>

<template>
	<div
		class="flex flex-col gap-3 rounded-8 border p-3 sm:flex-row sm:items-center sm:justify-between sm:p-4"
		:class="look.box"
		:role="theme === 'red' ? 'alert' : 'status'"
	>
		<div class="flex min-w-0 items-start gap-2.5">
			<i
				class="mt-0.5 size-5 shrink-0"
				:class="[icon || look.defaultIcon, look.icon]"
				aria-hidden="true"
			/>
			<div class="min-w-0">
				<p class="text-base font-semibold text-ink-gray-9">{{ title }}</p>
				<p v-if="description" class="mt-0.5 text-p-sm text-ink-gray-7">
					{{ description }}
				</p>
				<slot />
			</div>
		</div>
		<div v-if="$slots.actions" class="flex shrink-0 flex-wrap gap-2">
			<slot name="actions" />
		</div>
	</div>
</template>
