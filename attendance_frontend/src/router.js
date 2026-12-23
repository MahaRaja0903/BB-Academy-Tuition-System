import { createRouter, createWebHistory } from 'vue-router'

import AttendanceAppLayout from '@/components/AttendanceAppLayout.vue'
import AttendanceManager from '@/pages/AttendanceManager.vue'
import AttendanceDashboard from '@/pages/AttendanceDashboard.vue'
import PerformanceManager from '@/pages/PerformanceManager.vue'
import StudentProfile from '@/pages/StudentProfile.vue'
import LatePermission from '@/pages/LatePermission.vue'
import AttendanceReports from '@/pages/AttendanceReports.vue'
import StudentMistakes from '@/pages/StudentMistakes.vue'
import PendingCalls from '@/pages/PendingCalls.vue'
import AttendanceCalls from '@/pages/AttendanceCalls.vue'
import NotAttendedCalls from '@/pages/NotAttendedCalls.vue'
import ComplaintCalls from '@/pages/ComplaintCalls.vue'
import FeeCalls from '@/pages/FeeCalls.vue'
import Homework from '@/pages/Homework.vue'
import KitIssue from '@/pages/KitIssue.vue'
import Login from '@/pages/Login.vue'
import { sessionUser } from '@/data/session'
import { userResource } from '@/data/user'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: Login,
    meta: { title: 'Login - BB Student Manager', guestOnly: true },
  },
  {
    path: '/',
    component: AttendanceAppLayout,
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        name: 'AttendanceManager',
        component: AttendanceManager,
        meta: { title: 'Attendance Manager' },
      },
      {
        path: 'homework',
        name: 'Homework',
        component: Homework,
        meta: { title: 'Homework' },
      },
      {
        path: 'kit-issue',
        name: 'KitIssue',
        component: KitIssue,
        meta: { title: 'Kit Issue' },
      },
      {
        path: 'dashboard',
        name: 'AttendanceDashboard',
        component: AttendanceDashboard,
        meta: { title: 'Attendance Dashboard' },
      },
      {
        path: 'performance',
        name: 'PerformanceManager',
        component: PerformanceManager,
        meta: { title: 'Performance Manager' },
      },
      {
        path: 'student-profile',
        name: 'StudentProfile',
        component: StudentProfile,
        meta: { title: 'Student Profile' },
      },
      {
        path: 'late-permission',
        name: 'LatePermission',
        component: LatePermission,
        meta: { title: 'Late Permission' },
      },
      {
        path: 'mistakes',
        name: 'StudentMistakes',
        component: StudentMistakes,
        meta: { title: 'Student Mistakes' },
      },
      {
        path: 'pending-calls',
        name: 'PendingCalls',
        component: PendingCalls,
        meta: { title: 'Pending Call Works' },
      },
      {
        path: 'attendance-calls',
        name: 'AttendanceCalls',
        component: AttendanceCalls,
        meta: { title: 'Attendance Call Works' },
      },
      {
        path: 'not-attended-calls',
        name: 'NotAttendedCalls',
        component: NotAttendedCalls,
        meta: { title: 'Call Not Attended' },
      },
      {
        path: 'complaint-calls',
        name: 'ComplaintCalls',
        component: ComplaintCalls,
        meta: { title: 'Complaint Calls' },
      },
      {
        path: 'fee-calls',
        name: 'FeeCalls',
        component: FeeCalls,
        meta: { title: 'Pending Fee Calls' },
      },
      {
        path: 'reports',
        name: 'AttendanceReports',
        component: AttendanceReports,
        meta: { title: 'Reports' },
      },
    ],
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/',
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.DEV ? '/' : '/attendance_manager'),
  routes,
})

const fetchUserWithTimeout = async () => {
  if (!userResource.promise) return sessionUser()
  try {
    const timeout = new Promise((resolve) => setTimeout(() => resolve(null), 1000))
    const user = await Promise.race([userResource.promise, timeout])
    return user || sessionUser()
  } catch (e) {
    return sessionUser()
  }
}

router.beforeEach(async (to, from, next) => {
  document.title = to.meta.title ? `${to.meta.title} - BB Student Manager` : 'BB Student Manager'
  try {
    const user = await fetchUserWithTimeout()

    if (to.meta.requiresAuth && !user) {
      next({ name: 'Login' })
    } else if (to.meta.guestOnly && user) {
      next({ name: 'AttendanceManager' })
    } else {
      next()
    }
  } catch (error) {
    console.error('Router guard error:', error)
    if (to.meta.requiresAuth) {
      next({ name: 'Login' })
    } else {
      next()
    }
  }
})

export default router
