<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Button } from "frappe-ui";
import NotificationList from "@/components/NotificationList.vue";
import { useNotifications } from "@/composables/useNotifications";

const props = defineProps<{ triggerId: string }>();

const { open } = useNotifications();
const panel = ref<HTMLElement | null>(null);

function trigger() {
	return document.getElementById(props.triggerId);
}

function close(returnFocus = true) {
	open.value = false;
	if (returnFocus) nextTick(() => trigger()?.focus());
}

function onKeydown(event: KeyboardEvent) {
	if (event.key === "Escape") close();
}

function onPointerDown(event: PointerEvent) {
	const target = event.target as Node | null;
	if (!target || panel.value?.contains(target) || trigger()?.contains(target)) return;
	if ((target as Element).closest?.("[data-reka-popper-content-wrapper], [role='dialog']"))
		return;
	close(false);
}

function listen(isOpen: boolean) {
	if (isOpen) {
		document.addEventListener("keydown", onKeydown);
		document.addEventListener("pointerdown", onPointerDown, true);
	} else {
		document.removeEventListener("keydown", onKeydown);
		document.removeEventListener("pointerdown", onPointerDown, true);
	}
}

watch(open, (isOpen) => {
	listen(isOpen);
	if (isOpen) nextTick(() => panel.value?.focus());
});

onBeforeUnmount(() => listen(false));
</script>

<template>
	<Transition name="notifications-panel">
		<aside
			v-if="open"
			id="portal-notifications"
			ref="panel"
			tabindex="-1"
			role="region"
			aria-labelledby="portal-notifications-title"
			class="notifications-panel absolute inset-y-0 left-full z-30 flex w-[360px] max-w-[calc(100vw-16px)] flex-col border-r border-outline-gray-1 bg-surface-base outline-none"
		>
			<header class="flex shrink-0 items-center justify-between gap-2 px-4 pb-2 pt-3.5">
				<h2 id="portal-notifications-title" class="text-lg font-semibold text-ink-gray-8">
					Notifications
				</h2>
				<Button
					variant="ghost"
					icon="lucide-x"
					aria-label="Close notifications"
					@click="close()"
				/>
			</header>
			<NotificationList @navigate="close(false)" />
		</aside>
	</Transition>
</template>

<style scoped>
.notifications-panel {
	box-shadow: 8px 0 8px rgb(0 0 0 / 0.1);
}

.notifications-panel-enter-active,
.notifications-panel-leave-active {
	transition: opacity 180ms ease, transform 220ms cubic-bezier(0.32, 0.72, 0, 1);
}

.notifications-panel-enter-from,
.notifications-panel-leave-to {
	opacity: 0;
	transform: translateX(-12px);
}

@media (prefers-reduced-motion: reduce) {
	.notifications-panel-enter-active,
	.notifications-panel-leave-active {
		transition: none;
	}
}
</style>
