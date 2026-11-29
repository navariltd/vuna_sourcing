import { mountVueIsland } from "@framework/ui/island";

import Page from "./rfq_tracker.vue";

export const mount = (el, context) => mountVueIsland(el, { ...context, component: Page });
