<script setup lang="ts">
import { computed } from "vue";
import { FormControl } from "frappe-ui";
import LinkSelect from "@/components/LinkSelect.vue";
import type { PortalField, PortalFieldValue } from "@/data/application";

const props = defineProps<{
	field: PortalField;
	disabled?: boolean;
}>();

const model = defineModel<PortalFieldValue>({ default: null });

const isNumber = computed(() =>
	["Int", "Float", "Currency", "Percent"].includes(props.field.fieldtype)
);
const isLongText = computed(() =>
	["Small Text", "Text", "Long Text"].includes(props.field.fieldtype)
);

const textValue = computed({
	get: () => (model.value === null || model.value === undefined ? "" : String(model.value)),
	set: (value: string) => {
		if (value === "") model.value = null;
		else if (isNumber.value && !Number.isNaN(Number(value))) model.value = Number(value);
		else model.value = value;
	},
});

const checked = computed({
	get: () => !!Number(model.value ?? 0),
	set: (value: boolean) => {
		model.value = value ? 1 : 0;
	},
});

const linkValue = computed({
	get: () => (model.value === null || model.value === undefined ? null : String(model.value)),
	set: (value: string | null) => {
		model.value = value || null;
	},
});

const selectOptions = computed(() => [
	{ label: "Choose…", value: "" },
	...(Array.isArray(props.field.options) ? props.field.options : []).map((choice) => ({
		label: choice,
		value: choice,
	})),
]);

const description = computed(() => props.field.description ?? undefined);
</script>

<template>
	<FormControl
		v-if="field.fieldtype === 'Check'"
		v-model="checked"
		type="checkbox"
		:label="field.label"
		:description="description"
		:disabled="disabled"
	/>
	<LinkSelect
		v-else-if="field.fieldtype === 'Link'"
		v-model="linkValue"
		:doctype="String(field.options)"
		:label="field.label"
		:description="description"
		:required="field.reqd"
	/>
	<FormControl
		v-else-if="field.fieldtype === 'Select'"
		v-model="textValue"
		type="select"
		:options="selectOptions"
		:label="field.label"
		:description="description"
		:required="field.reqd"
		:disabled="disabled"
	/>
	<FormControl
		v-else-if="field.fieldtype === 'Date'"
		v-model="textValue"
		type="date"
		:label="field.label"
		:description="description"
		:required="field.reqd"
		:disabled="disabled"
	/>
	<FormControl
		v-else-if="isNumber"
		v-model="textValue"
		type="number"
		inputmode="decimal"
		:step="field.fieldtype === 'Int' ? 1 : 'any'"
		:label="field.label"
		:description="description"
		:required="field.reqd"
		:disabled="disabled"
	/>
	<FormControl
		v-else
		v-model="textValue"
		:type="isLongText ? 'textarea' : 'text'"
		:label="field.label"
		:description="description"
		:required="field.reqd"
		:disabled="disabled"
		:maxlength="field.length ?? (isLongText ? undefined : 140)"
		:class="isLongText ? 'sm:col-span-2' : undefined"
	/>
</template>
