<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Alert, Badge, Button, ErrorMessage, Progress, Spinner, TextInput } from "frappe-ui";
import { ListView } from "frappe-ui/experimental";

const props = defineProps({
	route: { type: Array, default: () => [] },
	query: { type: Object, default: () => ({}) },
});

const emit = defineEmits(["title", "actions"]);

const frappe = window.frappe;
const __ = window.__;

const RFQ = "Request for Quotation";
const PURCHASE_ORDER = "Purchase Order";
const API = "vuna_sourcing.api.rfq_tracker";
const PAGE_NAME = "rfq-tracker";
const SEARCH_DELAY_MS = 250;
const LOAD_DELAY_MS = 250;

const RESPONSES = [
	{ label: "Awarded", theme: "green", bar: "bg-surface-green-3" },
	{ label: "Quoted", theme: "blue", bar: "bg-surface-blue-3" },
	{ label: "Not selected", theme: "gray", bar: "bg-surface-gray-5" },
	{ label: "Drafting", theme: "amber", bar: "bg-surface-amber-3" },
	{ label: "Declined", theme: "red", bar: "bg-surface-red-3" },
	{ label: "No response", theme: "gray", bar: "bg-surface-gray-3" },
];
const RESPONSE_THEME = Object.fromEntries(RESPONSES.map((row) => [row.label, row.theme]));

const can_read = frappe.model.can_read(RFQ);

const selected = ref(null);
const search = ref("");
const requests = ref([]);
const searching = ref(false);
const searched = ref(false);

const COLUMNS = [
	{ label: __("Request"), key: "name", width: 2 },
	{ label: __("Company"), key: "company", width: 2 },
	{ label: __("Stage"), key: "stage_label", width: 2 },
	{ label: __("Bids close"), key: "closes_at", width: 1.5 },
	{ label: __("Date"), key: "transaction_date", width: 1 },
];

const PHONE_COLUMNS = ["name", "stage_label"];
const phone_query = window.matchMedia("(max-width: 640px)");
const is_phone = ref(phone_query.matches);
const on_phone_change = (event) => (is_phone.value = event.matches);
phone_query.addEventListener("change", on_phone_change);
onBeforeUnmount(() => phone_query.removeEventListener("change", on_phone_change));

const columns = computed(() =>
	is_phone.value ? COLUMNS.filter((column) => PHONE_COLUMNS.includes(column.key)) : COLUMNS
);

const LIST_OPTIONS = {
	selectable: false,
	showTooltip: false,
	onRowClick: (row) => choose(row.name),
	emptyState: {
		title: __("No requests found"),
		description: __("Try another number, or clear the search."),
	},
};

const progress = ref(null);
const loading = ref(false);
const error = ref(null);

const data = computed(() => progress.value);
const response_bar = computed(() => {
	const total = data.value?.suppliers.length || 0;
	if (!total) return [];
	return RESPONSES.map((row) => ({
		...row,
		count: data.value.responses[row.label] || 0,
	}))
		.filter((row) => row.count)
		.map((row) => ({ ...row, width: `${(row.count / total) * 100}%` }));
});
const items_percent = computed(() => {
	const items = data.value?.items;
	return items?.total ? Math.round((items.decided / items.total) * 100) : 0;
});

function call(method, args) {
	return frappe.xcall(`${API}.${method}`, args, "GET");
}

function server_message(failure) {
	return (
		failure?.message ||
		__("This request could not be loaded. Check that it exists and that you can view it.")
	);
}

function find(text) {
	const request = ++latest_search;
	searching.value = true;
	return call("find_rfqs", { search: text || "" })
		.then((response) => {
			if (request === latest_search) requests.value = response?.data || [];
		})
		.catch(() => {
			if (request === latest_search) requests.value = [];
		})
		.finally(() => {
			if (request !== latest_search) return;
			searching.value = false;
			searched.value = true;
		});
}

let search_timer = null;
let latest_search = 0;
watch(search, (text) => {
	clearTimeout(search_timer);
	search_timer = setTimeout(() => find(text), SEARCH_DELAY_MS);
});

let load_timer = null;
let latest_request = 0;

function fetch_progress(name) {
	const request = ++latest_request;
	loading.value = true;
	call("get_rfq_progress", { name })
		.then((response) => {
			if (request === latest_request) progress.value = response?.data || null;
		})
		.catch((failure) => {
			if (request !== latest_request) return;
			progress.value = null;
			error.value = server_message(failure);
		})
		.finally(() => {
			if (request === latest_request) loading.value = false;
		});
}

function load(name) {
	clearTimeout(load_timer);
	latest_request++;
	error.value = null;
	if (progress.value?.name !== name) progress.value = null;
	if (!name) {
		loading.value = false;
		return;
	}
	loading.value = true;
	load_timer = setTimeout(() => fetch_progress(name), LOAD_DELAY_MS);
}

function route_to(name) {
	if ((name || null) === (props.query?.rfq || null)) return;
	frappe.route_options = name ? { rfq: name } : null;
	frappe.set_route(PAGE_NAME);
}

watch(
	() => props.query?.rfq || null,
	(name) => {
		selected.value = name;
		load(name);
		report_chrome();
	},
	{ immediate: true }
);

function choose(name) {
	route_to(name);
}

function open_rfq() {
	frappe.set_route("Form", RFQ, selected.value);
}

function open_order(name) {
	frappe.set_route("Form", PURCHASE_ORDER, name);
}

function report_chrome() {
	emit("title", __("RFQ Tracker"));
	emit(
		"actions",
		selected.value
			? [
					{
						label: __("Refresh"),
						icon: "lucide-refresh-cw",
						onClick: () => fetch_progress(selected.value),
					},
					{ label: __("Open the request"), icon: "lucide-file-text", onClick: open_rfq },
					{
						label: __("Select another request"),
						icon: "lucide-list",
						onClick: () => choose(null),
					},
			  ]
			: []
	);
}

function short_date(value) {
	return value ? frappe.datetime.str_to_user(value).split(" ")[0] : "";
}

function closing_text(value) {
	return value ? frappe.datetime.prettyDate(value) : "—";
}

function stage_dot(stage) {
	if (stage.state === "done") return "border-transparent bg-surface-green-2 text-ink-green-7";
	if (stage.state === "current") return "border-outline-gray-4 bg-surface-base text-ink-gray-9";
	return "border-outline-gray-2 bg-surface-base text-ink-gray-4";
}

onMounted(() => {
	report_chrome();
	if (!can_read) return;
	find("");
});
</script>

<template>
	<div class="h-full overflow-y-auto">
		<div class="mx-auto flex max-w-5xl flex-col gap-5 px-4 pb-12 pt-5 sm:px-6">
			<Alert
				v-if="!can_read"
				theme="red"
				:title="__('You cannot view Requests for Quotation')"
				:description="
					__('Ask your administrator for read access to Requests for Quotation.')
				"
			/>

			<template v-else>
				<section
					v-if="!selected"
					class="flex flex-col gap-3"
					aria-labelledby="list-heading"
				>
					<header class="flex flex-wrap items-end justify-between gap-3">
						<div class="min-w-0">
							<h1 id="list-heading" class="text-xl font-semibold text-ink-gray-9">
								{{ __("Where is my RFQ?") }}
							</h1>
							<p class="mt-1 text-base text-ink-gray-6">
								{{
									__(
										"Open a request to see its stage, who it is waiting on and what comes next."
									)
								}}
							</p>
						</div>
						<TextInput
							v-model="search"
							class="w-full sm:w-72"
							type="search"
							:placeholder="__('Search by RFQ number')"
							:aria-label="__('Search by RFQ number')"
						>
							<template #prefix>
								<i
									class="lucide-search size-4 text-ink-gray-5"
									aria-hidden="true"
								/>
							</template>
						</TextInput>
					</header>

					<div v-if="!searched" class="flex justify-center py-16">
						<Spinner class="size-6 text-ink-gray-5" />
					</div>
					<div v-else class="overflow-hidden rounded-6 border border-outline-gray-2">
						<ListView
							class="max-h-[70vh]"
							:columns="columns"
							:rows="requests"
							:options="LIST_OPTIONS"
							row-key="name"
						>
							<template #cell="{ item, row, column }">
								<Badge
									v-if="column.key === 'stage_label'"
									:theme="row.tone"
									variant="subtle"
									:label="item"
								/>
								<span
									v-else-if="column.key === 'name'"
									class="truncate font-medium text-ink-gray-8"
								>
									{{ item }}
								</span>
								<span
									v-else-if="column.key === 'closes_at'"
									class="truncate text-ink-gray-6"
								>
									{{ closing_text(item) }}
								</span>
								<span
									v-else-if="column.key === 'transaction_date'"
									class="truncate text-ink-gray-6"
								>
									{{ short_date(item) }}
								</span>
								<span v-else class="truncate text-ink-gray-7">{{ item }}</span>
							</template>
						</ListView>
					</div>
				</section>

				<div v-else-if="loading && !data" class="flex justify-center py-20">
					<Spinner class="size-6 text-ink-gray-5" />
				</div>

				<ErrorMessage v-else-if="error" :message="error" />

				<template v-else-if="data">
					<section
						class="rounded-6 border border-outline-gray-2 bg-surface-base p-5"
						aria-live="polite"
					>
						<div class="flex flex-wrap items-start justify-between gap-3">
							<div class="min-w-0">
								<p class="text-sm text-ink-gray-5">
									{{ data.name }} · {{ data.company }}
									<span v-if="data.bidding_method">
										· {{ __(data.bidding_method) }}</span
									>
								</p>
								<h2
									class="mt-1 flex items-center gap-2 text-2xl font-semibold text-ink-gray-9"
								>
									{{ data.headline.title }}
								</h2>
							</div>
							<Button
								:label="__('Open the request')"
								icon-left="lucide-file-text"
								@click="open_rfq"
							/>
						</div>
						<div class="mt-4 grid gap-3 sm:grid-cols-[auto,1fr] sm:items-start">
							<div
								v-if="data.headline.waiting_on"
								class="inline-flex items-center gap-2 rounded-full bg-surface-gray-2 px-3 py-1 text-sm text-ink-gray-8"
							>
								<i
									class="lucide-hourglass size-4 text-ink-gray-6"
									aria-hidden="true"
								/>
								{{ __("Waiting on {0}", [__(data.headline.waiting_on)]) }}
							</div>
							<p class="text-base text-ink-gray-7">
								<span class="font-medium text-ink-gray-8">{{ __("Next:") }}</span>
								{{ data.headline.next_step }}
							</p>
						</div>
					</section>

					<Alert
						v-if="data.stage === 'cancelled'"
						theme="red"
						:title="__('This request was cancelled')"
						:description="__('It no longer moves through the stages below.')"
					/>

					<section v-if="data.stages.length" aria-label="Stages">
						<ol class="grid gap-0 md:grid-flow-col md:auto-cols-fr">
							<li
								v-for="(stage, index) in data.stages"
								:key="stage.key"
								class="relative flex gap-3 pb-6 md:flex-col md:items-center md:gap-2 md:px-2 md:pb-0 md:text-center"
								:aria-current="stage.state === 'current' ? 'step' : undefined"
							>
								<span
									v-if="index < data.stages.length - 1"
									class="absolute left-[15px] top-8 h-[calc(100%-2rem)] w-0.5 md:left-[calc(50%+18px)] md:top-[15px] md:h-0.5 md:w-[calc(100%-36px)]"
									:class="
										stage.state === 'done'
											? 'bg-surface-green-3'
											: 'bg-surface-gray-3'
									"
									aria-hidden="true"
								/>
								<span
									class="relative z-10 grid size-8 shrink-0 place-items-center rounded-full border-2"
									:class="stage_dot(stage)"
								>
									<i
										v-if="stage.state === 'done'"
										class="lucide-check size-4"
										aria-hidden="true"
									/>
									<span
										v-else-if="stage.state === 'current'"
										class="size-2.5 animate-pulse rounded-full bg-surface-gray-9"
										aria-hidden="true"
									/>
									<span v-else class="text-xs">{{ index + 1 }}</span>
								</span>
								<span class="min-w-0">
									<span
										class="block text-base"
										:class="
											stage.state === 'upcoming'
												? 'text-ink-gray-5'
												: 'font-medium text-ink-gray-9'
										"
									>
										{{ stage.label }}
									</span>
									<span v-if="stage.at" class="block text-sm text-ink-gray-5">
										{{ short_date(stage.at) }}
									</span>
									<span
										v-if="stage.detail && stage.state !== 'upcoming'"
										class="block text-sm text-ink-gray-6"
									>
										{{ stage.detail }}
									</span>
								</span>
							</li>
						</ol>
					</section>

					<div class="grid gap-5 md:grid-cols-2">
						<section
							class="rounded-6 border border-outline-gray-2 p-4"
							aria-labelledby="suppliers-heading"
						>
							<div class="flex items-baseline justify-between">
								<h3
									id="suppliers-heading"
									class="text-base font-semibold text-ink-gray-8"
								>
									{{ __("Suppliers") }}
								</h3>
								<span class="text-sm text-ink-gray-5">
									{{ __("{0} invited", [data.suppliers.length]) }}
								</span>
							</div>
							<div
								v-if="response_bar.length"
								class="mt-3 flex h-2 overflow-hidden rounded-full bg-surface-gray-2"
								aria-hidden="true"
							>
								<span
									v-for="part in response_bar"
									:key="part.label"
									:class="part.bar"
									:style="{ width: part.width }"
								/>
							</div>
							<p
								v-if="!data.suppliers.length"
								class="mt-3 text-base text-ink-gray-5"
							>
								{{ __("No suppliers added yet.") }}
							</p>
							<ul class="mt-3 flex flex-col gap-2">
								<li
									v-for="row in data.suppliers"
									:key="row.supplier"
									class="flex items-center justify-between gap-3"
								>
									<span class="min-w-0 truncate text-base text-ink-gray-8">{{
										row.supplier_name
									}}</span>
									<Badge
										:theme="RESPONSE_THEME[row.response]"
										variant="subtle"
										:label="__(row.response)"
									/>
								</li>
							</ul>
						</section>

						<section class="flex flex-col gap-5">
							<div class="rounded-6 border border-outline-gray-2 p-4">
								<div class="flex items-baseline justify-between">
									<h3 class="text-base font-semibold text-ink-gray-8">
										{{ __("Items decided") }}
									</h3>
									<span class="text-sm text-ink-gray-5">
										{{
											__("{0} of {1}", [
												data.items.decided,
												data.items.total,
											])
										}}
									</span>
								</div>
								<Progress class="mt-3" :value="items_percent" />
								<p class="mt-2 text-sm text-ink-gray-5">
									{{ __("{0} awarded", [data.items.awarded]) }}
								</p>
							</div>

							<div
								v-if="data.purchase_orders.length"
								class="rounded-6 border border-outline-gray-2 p-4"
							>
								<h3 class="text-base font-semibold text-ink-gray-8">
									{{ __("Purchase orders") }}
								</h3>
								<ul class="mt-3 flex flex-col gap-2">
									<li
										v-for="(order, index) in data.purchase_orders"
										:key="order.name || index"
										class="flex items-center justify-between gap-3"
									>
										<button
											v-if="order.name"
											type="button"
											class="min-w-0 truncate text-left text-base text-ink-gray-8 underline-offset-2 hover:underline"
											@click="open_order(order.name)"
										>
											{{ order.name }} · {{ order.supplier_name }}
										</button>
										<span
											v-else
											class="min-w-0 truncate text-base text-ink-gray-8"
										>
											{{ order.supplier_name }}
										</span>
										<Badge variant="subtle" :label="__(order.status)" />
									</li>
								</ul>
							</div>
						</section>
					</div>
				</template>
			</template>
		</div>
	</div>
</template>
