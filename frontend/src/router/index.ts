import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import ScheduleConsole from '@/views/schedule/ScheduleConsole.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 巡检排期使用带「出航天气核验 + 船位预留」场景能力的专用工作台。
    { path: '/schedule', name: 'schedule-console', component: ScheduleConsole },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
