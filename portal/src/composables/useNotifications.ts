import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { usePortalStore } from "@/stores/portal";
import { useRealtime } from "@/composables/useRealtime";
import { createNotificationsResource, NOTIFICATIONS_CHANGED } from "@/data/notifications";
import type { NotificationFeed } from "@/data/notifications";
import type { ApiResponse } from "@/types/api";

// A safety net only: new RFQs arrive over realtime, and page changes refresh the feed.
const POLL_MS = 10 * 60_000;

const feed = createNotificationsResource();
const open = ref(false);

const response = computed(() => feed.data as ApiResponse<NotificationFeed> | null);
const rows = computed(() => response.value?.data?.rows ?? []);
const count = computed(() => response.value?.data?.count ?? 0);
const loaded = computed(() => !!response.value);
interface ResourceError {
  message?: string;
  messages?: string[];
}

const error = computed(() => {
  const failure = feed.error as ResourceError | null;
  return failure ? failure.messages?.[0] || failure.message || "Notifications could not be loaded." : null;
});

function refresh() {
  return feed.fetch();
}

export function useNotifications() {
  const portal = usePortalStore();
  const enabled = computed(() => !!portal.user);

  function toggle() {
    open.value = !open.value;
  }

  return { open, rows, count, loaded, error, loading: computed(() => feed.loading), enabled, refresh, toggle };
}

export function useNotificationFeed() {
  const route = useRoute();
  const { enabled } = useNotifications();

  function refreshWhenEnabled() {
    if (enabled.value && document.visibilityState === "visible") refresh();
  }

  watch(enabled, (now) => (now ? refresh() : (open.value = false)), { immediate: true });
  watch(() => route.fullPath, refreshWhenEnabled);
  watch(open, (isOpen) => isOpen && refreshWhenEnabled());

  useRealtime(NOTIFICATIONS_CHANGED, refreshWhenEnabled, refreshWhenEnabled);

  let poll: ReturnType<typeof setInterval> | null = null;
  onMounted(() => {
    poll = setInterval(refreshWhenEnabled, POLL_MS);
    document.addEventListener("visibilitychange", refreshWhenEnabled);
  });
  onBeforeUnmount(() => {
    if (poll) clearInterval(poll);
    document.removeEventListener("visibilitychange", refreshWhenEnabled);
  });
}
