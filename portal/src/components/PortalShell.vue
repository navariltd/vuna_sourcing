<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
	Avatar,
	Badge,
	BottomSheet,
	Button,
	DesktopShell,
	Dropdown,
	MobileNav,
	MobileNavItem,
	MobileShell,
	Sidebar,
	SidebarHeader,
	SidebarItem,
	SidebarRail,
	SidebarRailItem,
	SidebarSection,
	useKeyboardShortcut,
} from "frappe-ui";
import { useIsMobile } from "@/composables/useViewport";
import { usePageTransition } from "@/composables/usePageTransition";
import { usePortalSettings } from "@/composables/usePortalSettings";
import { shortDate } from "@/data/purchase";
import { useCreditStatus } from "@/composables/useCreditStatus";
import CreditLimitCard from "@/components/CreditLimitCard.vue";
import { usePartySwitch } from "@/composables/usePartySwitch";
import { ACCENTS, LOOKS } from "@/data/accents";
import type { DocumentLook } from "@/data/accents";
import { partyKey, usePortalStore } from "@/stores/portal";
import type { Party, PortalDoctype } from "@/stores/portal";
import { session } from "@/data/session";
import PartySwitcher from "@/components/PartySwitcher.vue";
import BranchFilter from "@/components/BranchFilter.vue";
import PortalSettings from "@/components/PortalSettings.vue";
import LiveBidDock from "@/components/LiveBidDock.vue";
import PortalSearch from "@/components/PortalSearch.vue";
import NotificationsPanel from "@/components/NotificationsPanel.vue";
import NotificationList from "@/components/NotificationList.vue";
import AccountDisabled from "@/components/AccountDisabled.vue";
import NoticeBanner from "@/components/NoticeBanner.vue";
import SideSheet from "@/components/SideSheet.vue";
import { useNotificationFeed, useNotifications } from "@/composables/useNotifications";
import { badgeCount } from "@/data/notifications";
import { appsFor, installedApps } from "@/data/apps";
import type { InstalledApp } from "@/data/apps";
import type { SearchPageLink } from "@/components/PortalSearch.vue";

const portal = usePortalStore();
const route = useRoute();
const router = useRouter();
const { setActiveParty } = usePartySwitch();

const PARTYLESS_ROUTES = ["ApplicationList", "ApplicationForm", "ApplicationDetail"];

const activeDisabled = computed(() => !!portal.activeParty?.disabled);

const showDisabled = computed(
	() => activeDisabled.value && !PARTYLESS_ROUTES.includes(String(route.name))
);

const holdNotice = computed(() => {
	const party = portal.activeParty;
	if (!party || party.disabled || !party.status || party.status === "Active") return null;
	const title =
		party.status === "Frozen"
			? `${party.title} is frozen`
			: party.hold_until
			? `${party.title} is on hold until ${shortDate(party.hold_until)}`
			: `${party.title} is on hold`;
	return {
		title,
		icon: party.status === "Frozen" ? "lucide-snowflake" : "lucide-circle-pause",
		description:
			"You can view your documents, but you cannot make changes for now. Please contact us.",
	};
});

const activeKey = computed(() => (portal.activeParty ? partyKey(portal.activeParty) : null));

const portalTitle = computed(() => portal.branding.title || "Sourcing Portal");

const headerTitle = computed(() =>
	portal.isMultiParty ? portalTitle.value : portal.activeParty?.title ?? portalTitle.value
);

const headerSubtitle = computed(() => {
	if (portal.isMultiParty) return portal.user?.full_name;
	if (portal.activeParty) return portal.activeParty.party_type;
	return portal.isApplicant ? "Application in progress" : portal.user?.full_name;
});

const userMenu = computed(() => [
	{
		label: "Settings",
		icon: "lucide-settings",
		onClick: () => openSettings(),
	},
	{
		label: "Sign out",
		icon: "lucide-log-out",
		onClick: () => session.logout.submit(),
	},
]);

onMounted(() => installedApps.fetch());

const apps = computed(() => appsFor(portal.user?.is_website_user !== false));

function openApp(app: InstalledApp) {
	window.location.href = app.route;
}

function appIcon(app: InstalledApp) {
	if (!app.logo) return "lucide-app-window";
	const logo = app.logo;
	return () => h("img", { src: logo, alt: "", class: "size-4 rounded-[3px] object-contain" });
}

const headerMenu = computed(() => [
	...(apps.value.length
		? [
				{
					label: "Apps",
					icon: "lucide-layout-grid",
					submenu: apps.value.map((app) => ({
						label: app.title,
						icon: appIcon(app),
						onClick: () => openApp(app),
					})),
				},
		  ]
		: []),
	{
		label: "Settings",
		icon: "lucide-settings",
		onClick: () => openSettings(),
	},
	{
		label: "Sign out",
		icon: "lucide-log-out",
		onClick: () => session.logout.submit(),
	},
]);

function switchParty(party: Party) {
	setActiveParty(party);
}

const isMobile = useIsMobile();
const { transitionName, holdLeavingPage } = usePageTransition();

const accountSheet = ref(false);
const portalSettings = usePortalSettings();
const settingsOpen = portalSettings.open;
const credit = useCreditStatus();

function openSettings() {
	portalSettings.show("profile");
}

watch(portalSettings.open, (isOpen) => {
	if (isOpen) accountSheet.value = false;
});

const canApply = computed(() => portal.canApply && portal.partyTypesToJoin.length > 0);

const isSupplier = computed(
	() => portal.activeParty?.party_type === "Supplier" && !activeDisabled.value
);
const isCustomer = computed(
	() => portal.activeParty?.party_type === "Customer" && !activeDisabled.value
);

const NEW_APPLICATION = { new: "1" };

interface NavLink {
	label: string;
	look: DocumentLook;
	route: string;
	query?: Record<string, string>;
	tab?: string;
	doctype?: PortalDoctype;
}

interface NavSection {
	label: string;
	links: NavLink[];
	collapsible: boolean;
}

const BUYING: NavLink[] = [
	{
		label: "Request for Quotation",
		look: LOOKS.rfq,
		route: "RfqList",
		tab: "RFQs",
		doctype: "Request for Quotation",
	},
	{
		label: "Supplier Quotation",
		look: LOOKS.supplierQuotation,
		route: "SupplierQuotationList",
		doctype: "Supplier Quotation",
	},
	{
		label: "Purchase Order",
		look: LOOKS.purchaseOrder,
		route: "PurchaseOrderList",
		tab: "Orders",
		doctype: "Purchase Order",
	},
	{
		label: "Purchase Invoice",
		look: LOOKS.purchaseInvoice,
		route: "PurchaseInvoiceList",
		doctype: "Purchase Invoice",
	},
	{
		label: "Debit Note",
		look: LOOKS.debitNote,
		route: "DebitNoteList",
		doctype: "Purchase Invoice",
	},
	{
		label: "Pending Invoices",
		look: LOOKS.payable,
		route: "SupplierStatement",
		doctype: "Purchase Invoice",
	},
];

const SELLING: NavLink[] = [
	{ label: "Quotation", look: LOOKS.quotation, route: "QuotationList", doctype: "Quotation" },
	{
		label: "Sales Order",
		look: LOOKS.salesOrder,
		route: "SalesOrderList",
		tab: "Orders",
		doctype: "Sales Order",
	},
	{
		label: "Delivery Note",
		look: LOOKS.deliveryNote,
		route: "DeliveryNoteList",
		doctype: "Delivery Note",
	},
	{
		label: "Sales Invoice",
		look: LOOKS.salesInvoice,
		route: "SalesInvoiceList",
		tab: "Invoices",
		doctype: "Sales Invoice",
	},
	{
		label: "Credit Note",
		look: LOOKS.creditNote,
		route: "CreditNoteList",
		doctype: "Sales Invoice",
	},
	{
		label: "Credit Note Request",
		look: LOOKS.creditRequest,
		route: "CreditRequestList",
		doctype: "Sales Invoice",
	},
	{
		label: "Pending Invoices",
		look: LOOKS.receivable,
		route: "CustomerStatement",
		doctype: "Sales Invoice",
	},
];

function readable(link: NavLink) {
	return !link.doctype || portal.can(link.doctype);
}

const buyingLinks = computed(() => BUYING.filter(readable));

const sellingLinks = computed(() =>
	SELLING.filter(
		(link) =>
			readable(link) &&
			(link.route !== "CreditRequestList" || portal.features.credit_requests)
	)
);

const navSections = computed<NavSection[]>(() => {
	const sections: NavSection[] = [];
	if (portal.suppliers.some((party) => !party.disabled))
		sections.push({ label: "Buying", links: buyingLinks.value, collapsible: true });
	if (portal.customers.some((party) => !party.disabled))
		sections.push({ label: "Selling", links: sellingLinks.value, collapsible: true });
	sections.push({
		label: "Onboarding",
		collapsible: false,
		links: [
			...(portal.canApply
				? [
						{
							label: "Onboard",
							look: LOOKS.onboard,
							route: "ApplicationForm",
							query: NEW_APPLICATION,
						},
				  ]
				: []),
			{ label: "My applications", look: LOOKS.application, route: "ApplicationList" },
		],
	});
	return sections;
});

const tabs = computed(() => {
	const side = isSupplier.value ? buyingLinks.value : isCustomer.value ? sellingLinks.value : [];
	return side.filter((link) => link.tab);
});

const moreSheet = ref(false);

const searchOpen = ref(false);

const notifications = useNotifications();
const notificationsOpen = notifications.open;
const notificationCount = notifications.count;
const BELL_ID = "portal-notifications-bell";
useNotificationFeed();

const bellLabel = computed(() =>
	notificationCount.value
		? `Notifications, ${notificationCount.value} need${
				notificationCount.value === 1 ? "s" : ""
		  } your attention`
		: "Notifications"
);

const canSearch = computed(() => portal.hasParties && !activeDisabled.value);

function openSearch() {
	searchOpen.value = true;
}

useKeyboardShortcut([
	{ combo: "Mod+K", description: "Search the portal", allowInInput: true, handler: openSearch },
	{ combo: "Ctrl+K", description: "Search the portal", allowInInput: true, handler: openSearch },
]);

const searchPages = computed<SearchPageLink[]>(() => {
	const side = isSupplier.value ? buyingLinks.value : isCustomer.value ? sellingLinks.value : [];
	return [
		...(portal.hasParties
			? [{ label: "Overview", route: "PortalOverview", look: LOOKS.application }]
			: []),
		...(isCustomer.value &&
		portal.features.customer_orders &&
		portal.can("Sales Order", "create")
			? [{ label: "New order", route: "SalesOrderNew", look: LOOKS.salesOrder }]
			: []),
		...side.map((link) => ({ label: link.label, route: link.route, look: link.look })),
		{ label: "My applications", route: "ApplicationList", look: LOOKS.application },
	];
});

const moreActive = computed(
	() =>
		moreSheet.value ||
		(route.name !== "PortalOverview" &&
			!tabs.value.some((link) => link.route === route.name) &&
			navSections.value.some((section) =>
				section.links.some((link) => link.route === route.name)
			))
);

function goTo(link: NavLink) {
	moreSheet.value = false;
	router.push({ name: link.route, query: link.query });
}

const accountActions = userMenu;

function runAccountAction(action: () => void) {
	accountSheet.value = false;
	action();
}
</script>

<template>
	<MobileShell v-if="isMobile">
		<div class="sticky top-0 z-30 bg-surface-base shadow-sm">
			<div class="flex items-center gap-2 border-b border-outline-gray-2 py-2 pl-4 pr-2">
				<PartySwitcher v-if="portal.isMultiParty" class="min-w-0 flex-1" />
				<div v-else class="flex min-w-0 flex-1 items-center gap-2">
					<Avatar
						:image="portal.activeParty?.image || undefined"
						:label="headerTitle"
						size="md"
						shape="square"
					/>
					<span class="min-w-0">
						<span class="block truncate text-base font-semibold text-ink-gray-9">
							{{ headerTitle }}
						</span>
						<span
							v-if="headerSubtitle"
							class="block truncate text-p-xs text-ink-gray-5"
						>
							{{ headerSubtitle }}
						</span>
					</span>
				</div>
				<Button
					v-if="canSearch"
					variant="ghost"
					size="md"
					icon="lucide-search"
					aria-label="Search"
					@click="searchOpen = true"
				/>
				<span v-if="notifications.enabled.value" class="relative inline-flex">
					<Button
						variant="ghost"
						size="md"
						icon="lucide-bell"
						:aria-label="bellLabel"
						:aria-expanded="notificationsOpen"
						@click="notifications.toggle()"
					/>
					<Badge
						v-if="notificationCount"
						class="pointer-events-none absolute -right-2 top-0 rounded-full shadow-[0_0_0_2px_var(--surface-base)]"
						variant="solid"
						theme="red"
						size="sm"
						:label="badgeCount(notificationCount)"
						aria-hidden="true"
					/>
				</span>
			</div>
			<BranchFilter class="border-b border-outline-gray-2 px-4 py-2" />
		</div>

		<AccountDisabled v-if="showDisabled" />
		<div v-else class="relative overflow-x-clip">
			<NoticeBanner
				v-if="holdNotice"
				class="mx-4 mt-3"
				:icon="holdNotice.icon"
				:title="holdNotice.title"
				:description="holdNotice.description"
			/>
			<RouterView v-slot="{ Component, route: pageRoute }">
				<Transition :name="transitionName" @before-leave="holdLeavingPage">
					<div :key="pageRoute.fullPath" class="page-layer">
						<component :is="Component" />
					</div>
				</Transition>
			</RouterView>
		</div>

		<template #nav>
			<MobileNav>
				<MobileNavItem
					v-if="portal.hasParties"
					label="Overview"
					icon="lucide-layout-dashboard"
					:route="{ name: 'PortalOverview' }"
				/>
				<MobileNavItem
					v-for="link in tabs"
					:key="link.route"
					:label="link.tab!"
					:icon="link.look.icon"
					:route="{ name: link.route, query: link.query }"
				/>
				<MobileNavItem
					v-if="isSupplier || isCustomer"
					label="More"
					icon="lucide-layout-list"
					:active="moreActive"
					@click="moreSheet = true"
				/>
				<MobileNavItem
					v-if="!isSupplier && !isCustomer"
					label="Applications"
					icon="lucide-folder-clock"
					:route="{ name: 'ApplicationList' }"
				/>
				<MobileNavItem
					v-if="!isSupplier && !isCustomer && canApply"
					label="Apply"
					icon="lucide-file-pen-line"
					:route="{ name: 'ApplicationForm', query: NEW_APPLICATION }"
				/>
				<MobileNavItem label="You" :active="accountSheet" @click="accountSheet = true">
					<span class="relative inline-flex">
						<Avatar
							:image="portal.user?.image || undefined"
							:label="portal.user?.full_name || '?'"
							size="sm"
						/>
						<span
							v-if="credit.overRows.value.length"
							class="absolute -right-0.5 -top-0.5 size-2.5 rounded-full bg-surface-red-6 shadow-[0_0_0_2px_var(--surface-base)]"
							aria-label="Over your credit limit"
						/>
					</span>
				</MobileNavItem>
			</MobileNav>
		</template>
	</MobileShell>

	<DesktopShell v-else>
		<template #rail>
			<SidebarRail class="gap-2 !bg-surface-gray-4">
				<SidebarRailItem
					v-for="party in portal.parties"
					:key="partyKey(party)"
					:label="party.title"
					:description="
						party.disabled ? `${party.party_type} · Disabled` : party.party_type
					"
					:active="partyKey(party) === activeKey"
					@click="switchParty(party)"
				>
					<Avatar
						:class="{ 'opacity-50 grayscale': party.disabled }"
						:image="party.image || undefined"
						:label="party.title"
						size="lg"
						shape="square"
					/>
				</SidebarRailItem>

				<div class="mt-auto flex flex-col items-center gap-2 pb-1">
					<SidebarRailItem
						:id="BELL_ID"
						:label="bellLabel"
						variant="ghost"
						:active="notificationsOpen"
						:aria-expanded="notificationsOpen"
						aria-controls="portal-notifications"
						@click="notifications.toggle()"
					>
						<span class="relative inline-flex">
							<i class="lucide-bell size-4" aria-hidden="true" />
							<Badge
								v-if="notificationCount"
								class="pointer-events-none absolute -right-3.5 -top-2.5 rounded-full shadow-[0_0_0_2px_var(--surface-sidebar)]"
								variant="solid"
								theme="red"
								size="sm"
								:label="badgeCount(notificationCount)"
								aria-hidden="true"
							/>
						</span>
					</SidebarRailItem>
					<SidebarRailItem
						v-if="portal.canApply"
						label="Onboard"
						description="Apply as a supplier or customer"
						icon="lucide-plus"
						variant="ghost"
						:route="{ name: 'ApplicationForm', query: NEW_APPLICATION }"
					/>
					<SidebarRailItem
						label="Settings"
						description="Profile and preferences"
						icon="lucide-settings"
						variant="ghost"
						@click="openSettings()"
					/>
				</div>
			</SidebarRail>
		</template>

		<template #sidebar>
			<div class="relative flex h-full shrink-0">
				<Sidebar>
					<SidebarHeader
						:title="headerTitle"
						:subtitle="headerSubtitle || undefined"
						:show-logo="!portal.isMultiParty"
						:menu-items="headerMenu"
					>
						<template v-if="!portal.isMultiParty" #prefix>
							<Avatar
								:image="portal.activeParty?.image || undefined"
								:label="headerTitle"
								size="md"
								shape="square"
							/>
						</template>
					</SidebarHeader>

					<PartySwitcher class="px-2 pb-1" />
					<BranchFilter class="px-2 pb-1" />

					<div v-if="canSearch" class="px-2 pb-1">
						<button
							type="button"
							class="flex h-8 w-full items-center gap-2 rounded-6 border border-outline-gray-2 bg-surface-base px-2 text-left text-base text-ink-gray-5 transition-colors hover:border-outline-gray-3 hover:text-ink-gray-7 focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4"
							aria-label="Search the portal"
							@click="searchOpen = true"
						>
							<i class="lucide-search size-4 shrink-0" aria-hidden="true" />
							<span class="flex-1 truncate">Search</span>
							<kbd
								class="shrink-0 rounded-4 border border-outline-gray-2 bg-surface-gray-1 px-1 py-px font-sans text-[11px] leading-4 text-ink-gray-5"
								aria-label="Command or Control plus K"
							>
								⌘/Ctrl K
							</kbd>
						</button>
					</div>

					<div class="flex-1 overflow-y-auto px-2 py-1">
						<SidebarItem
							v-if="portal.hasParties && !activeDisabled"
							label="Overview"
							icon="lucide-layout-dashboard"
							:route="{ name: 'PortalOverview' }"
						/>

						<SidebarSection
							v-for="section in navSections"
							:key="section.label"
							:label="section.label"
							:collapsible="section.collapsible"
						>
							<SidebarItem
								v-for="link in section.links"
								:key="link.route"
								:label="link.label"
								:route="{ name: link.route, query: link.query }"
							>
								<template #prefix>
									<i
										:class="[
											link.look.icon,
											ACCENTS[link.look.accent].icon,
											'size-4',
										]"
										aria-hidden="true"
									/>
								</template>
							</SidebarItem>
						</SidebarSection>
					</div>

					<CreditLimitCard class="mx-2 mb-2" />

					<div class="border-t p-2">
						<Dropdown :options="userMenu" placement="top-start" class="w-full">
							<button
								class="flex w-full items-center gap-2 rounded-4 p-1 text-left hover:bg-surface-gray-2"
							>
								<Avatar
									:image="portal.user?.image || undefined"
									:label="portal.user?.full_name || '?'"
									size="md"
								/>
								<span class="min-w-0 flex-1">
									<span
										class="block truncate text-base font-medium text-ink-gray-8"
									>
										{{ portal.user?.full_name }}
									</span>
									<span class="block truncate text-xs text-ink-gray-5">
										{{ portal.user?.email }}
									</span>
								</span>
								<i
									class="lucide-chevrons-up-down size-4 shrink-0 text-ink-gray-5"
								/>
							</button>
						</Dropdown>
					</div>
				</Sidebar>
				<NotificationsPanel v-if="notifications.enabled.value" :trigger-id="BELL_ID" />
			</div>
		</template>

		<AccountDisabled v-if="showDisabled" />
		<template v-else>
			<NoticeBanner
				v-if="holdNotice"
				class="mx-5 mt-4"
				:icon="holdNotice.icon"
				:title="holdNotice.title"
				:description="holdNotice.description"
			/>
			<RouterView :key="route.fullPath" />
		</template>
	</DesktopShell>

	<BottomSheet v-if="isMobile" v-model:open="accountSheet" title="Account">
		<div class="px-4 pb-6">
			<div class="flex items-center gap-3">
				<Avatar
					:image="portal.user?.image || undefined"
					:label="portal.user?.full_name || '?'"
					size="lg"
				/>
				<div class="min-w-0">
					<p class="truncate text-base font-medium text-ink-gray-8">
						{{ portal.user?.full_name }}
					</p>
					<p class="truncate text-sm text-ink-gray-5">{{ portal.user?.email }}</p>
				</div>
			</div>

			<CreditLimitCard class="mt-4" />

			<section v-if="apps.length" class="mt-4" aria-label="Apps">
				<p class="px-1 pb-1 text-xs uppercase tracking-wide text-ink-gray-5">Apps</p>
				<div class="grid grid-cols-3 gap-2">
					<a
						v-for="app in apps"
						:key="app.name + app.route"
						:href="app.route"
						class="flex flex-col items-center gap-1.5 rounded-8 border border-outline-gray-2 p-3 text-center active:bg-surface-gray-2"
					>
						<img
							v-if="app.logo"
							:src="app.logo"
							alt=""
							class="size-8 rounded-6 object-contain"
						/>
						<i
							v-else
							class="lucide-app-window size-8 text-ink-gray-6"
							aria-hidden="true"
						/>
						<span class="w-full truncate text-p-sm text-ink-gray-8">{{
							app.title
						}}</span>
					</a>
				</div>
			</section>

			<div class="mt-4 flex flex-col gap-2">
				<Button
					v-for="action in accountActions"
					:key="action.label"
					:label="action.label"
					:icon-left="action.icon"
					size="md"
					@click="runAccountAction(action.onClick)"
				/>
			</div>
		</div>
	</BottomSheet>

	<BottomSheet v-if="isMobile" v-model:open="moreSheet" title="All transactions">
		<div class="space-y-4 px-4 pb-6">
			<section v-for="section in navSections" :key="section.label">
				<p class="px-1 pb-1 text-xs uppercase tracking-wide text-ink-gray-5">
					{{ section.label }}
				</p>
				<div class="flex flex-col">
					<button
						v-for="link in section.links"
						:key="link.route"
						type="button"
						class="flex items-center gap-3 rounded-4 px-2 py-2.5 text-left text-base"
						:class="
							route.name === link.route
								? 'bg-surface-gray-2 font-medium text-ink-gray-9'
								: 'text-ink-gray-8 active:bg-surface-gray-2'
						"
						@click="goTo(link)"
					>
						<span
							class="grid size-7 shrink-0 place-items-center rounded-5"
							:class="ACCENTS[link.look.accent].tile"
						>
							<i :class="[link.look.icon, 'size-4']" aria-hidden="true" />
						</span>
						<span class="flex-1">{{ link.label }}</span>
						<i class="lucide-chevron-right size-4 text-ink-gray-4" />
					</button>
				</div>
			</section>
		</div>
	</BottomSheet>

	<SideSheet
		v-if="isMobile && notifications.enabled.value"
		v-model:open="notificationsOpen"
		title="Notifications"
	>
		<NotificationList class="-mx-4" @navigate="notificationsOpen = false" />
	</SideSheet>

	<PortalSettings v-model:open="settingsOpen" />
	<PortalSearch v-if="canSearch" v-model:open="searchOpen" :pages="searchPages" />
	<LiveBidDock />
</template>
