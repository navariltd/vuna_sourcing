<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import { Button, Dialog, LoadingIndicator } from "frappe-ui";
import RichText from "@/components/RichText.vue";
import { acceptApplicationTerms, fetchApplicationTerms } from "@/data/application";
import type { Application, TermsText } from "@/data/application";

const props = defineProps<{ application: string; accepted: boolean }>();
const emit = defineEmits<{ accepted: [application: Application] }>();
const open = defineModel<boolean>("open", { default: false });

const terms = ref<TermsText | null>(null);
const loadError = ref<string | null>(null);
const accepting = ref(false);
const acceptError = ref<string | null>(null);
const readToEnd = ref(false);
const scroller = ref<HTMLElement | null>(null);

function checkScrolled() {
	const el = scroller.value;
	if (el && el.scrollTop + el.clientHeight >= el.scrollHeight - 8) readToEnd.value = true;
}

// Immediate: the form may mount this already open.
watch(
	open,
	async (isOpen) => {
		if (!isOpen) return;
		readToEnd.value = props.accepted;
		acceptError.value = null;
		if (terms.value) {
			await nextTick();
			checkScrolled();
			return;
		}
		loadError.value = null;
		try {
			terms.value = await fetchApplicationTerms(props.application);
			await nextTick();
			checkScrolled(); // short terms fit without scrolling
		} catch (error: any) {
			loadError.value =
				error?.messages?.[0] || error?.message || "Could not load the terms.";
		}
	},
	{ immediate: true }
);

async function accept() {
	accepting.value = true;
	acceptError.value = null;
	try {
		emit("accepted", await acceptApplicationTerms(props.application));
		open.value = false;
	} catch (error: any) {
		acceptError.value =
			error?.messages?.[0] || error?.message || "Could not accept the terms.";
	} finally {
		accepting.value = false;
	}
}
</script>

<template>
	<Dialog v-model:open="open" :title="terms?.title ?? 'Terms and conditions'" size="3xl">
		<template #default>
			<div v-if="loadError" class="text-p-base text-ink-red-4">{{ loadError }}</div>
			<div v-else-if="!terms" class="flex justify-center py-10">
				<LoadingIndicator class="size-5 text-ink-gray-5" />
			</div>
			<div
				v-else
				ref="scroller"
				class="max-h-[60vh] overflow-y-auto rounded-6 border px-4 py-3"
				@scroll.passive="checkScrolled"
			>
				<RichText :html="terms.html" />
			</div>
		</template>

		<template #actions>
			<div class="space-y-2">
				<p v-if="acceptError" class="text-p-sm text-ink-red-4">{{ acceptError }}</p>
				<p v-else-if="terms && !readToEnd" class="text-p-sm text-ink-gray-6">
					Scroll to the end to accept.
				</p>
				<div class="flex justify-end gap-2">
					<Button label="Close" @click="open = false" />
					<Button
						v-if="!accepted"
						variant="solid"
						label="I accept"
						:disabled="!terms || !readToEnd"
						:loading="accepting"
						@click="accept"
					/>
				</div>
			</div>
		</template>
	</Dialog>
</template>
