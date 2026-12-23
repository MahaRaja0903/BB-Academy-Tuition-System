<template>
  <div class="pcw-manager fcw-manager">
    <!-- Filters -->
    <div class="pcw-panel">
      <div class="pcw-panel-filters">
        <div class="pcw-field">
          <label><i class="fa fa-graduation-cap"></i> Standard</label>
          <select class="form-control" v-model="standard">
            <option value="">All Standards</option>
            <option v-for="s in standards" :key="s.name" :value="s.name">{{ s.name }}</option>
          </select>
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-users"></i> Batch</label>
          <select class="form-control" v-model="batch">
            <option value="">All Batches</option>
            <option v-for="b in batches" :key="b.name" :value="b.name">{{ b.name }}</option>
          </select>
        </div>
        <div v-if="view === 'history'" class="pcw-field">
          <label><i class="fa fa-calendar"></i> Month</label>
          <input type="month" class="form-control" v-model="month" />
        </div>
      </div>

      <div class="pcw-panel-view">
        <button type="button" class="pcw-seg" :class="{ 'is-active': view === 'pending' }" @click="view = 'pending'">
          <i class="fa fa-inr"></i> Pending Fees
        </button>
        <button type="button" class="pcw-seg" :class="{ 'is-active': view === 'history' }" @click="view = 'history'">
          <i class="fa fa-history"></i> Call History
        </button>
      </div>
    </div>

    <template v-if="view === 'pending'">

    <!-- Active students, or the ones who left with fees still owed. -->
    <div class="fcw-group-tabs">
      <button
        v-for="g in groupTabs"
        :key="g.key"
        type="button"
        class="fcw-group-tab"
        :class="{ 'is-active': group === g.key }"
        :title="g.title"
        @click="group = g.key"
      >
        <i class="fa" :class="g.icon"></i> {{ g.label }} <b>{{ g.count }}</b>
        <span class="fcw-kind-amount">₹{{ money(g.amount) }}</span>
      </button>
    </div>

    <!-- All / Monthly Fee / Starting Fees / Yearly. A tap narrows the list. -->
    <div class="pcw-kpi-grid fcw-kpi-grid">
      <button
        v-for="k in kpis"
        :key="k.key"
        type="button"
        class="pcw-kpi"
        :class="[k.cls, { 'is-active': feeType === k.key }]"
        :title="k.title"
        @click="feeType = k.key"
      >
        <span class="pcw-kpi-label"><i class="fa" :class="k.icon"></i> {{ k.label }}</span>
        <span class="pcw-kpi-value">{{ k.value }}</span>
        <span class="fcw-kpi-sub">{{ k.sub }}</span>
      </button>
    </div>

    <!-- Monthly Fee: all months, nothing paid, or part paid (balance). -->
    <div v-if="feeType === MONTHLY" class="fcw-kind-tabs">
      <button
        v-for="k in kindTabs"
        :key="k.key"
        type="button"
        class="fcw-kind-tab"
        :class="[k.cls, { 'is-active': kind === k.key }]"
        :title="k.title"
        @click="kind = k.key"
      >
        {{ k.label }} <b>{{ k.count }}</b>
        <span class="fcw-kind-amount">₹{{ money(k.amount) }}</span>
      </button>
    </div>

    </template>

    <!-- Call History: answered vs not picked up this month. -->
    <div v-else class="pcw-kpi-grid fcw-history-kpis">
      <button
        v-for="k in historyKpis"
        :key="k.key"
        type="button"
        class="pcw-kpi"
        :class="[k.cls, { 'is-active': historyFilter === k.key }]"
        @click="historyFilter = k.key"
      >
        <span class="pcw-kpi-label"><i class="fa" :class="k.icon"></i> {{ k.label }}</span>
        <span class="pcw-kpi-value">{{ k.value }}</span>
      </button>
    </div>

    <div class="pcw-toolbar">
      <div class="pcw-search-wrap">
        <i class="fa fa-search"></i>
        <input
          type="text"
          class="pcw-search-input"
          placeholder="Search student name or ID"
          v-model="search"
        />
      </div>
      <button type="button" class="pcw-refresh-btn" :disabled="loading" @click="load">
        <i class="fa" :class="loading ? 'fa-spinner fa-spin' : 'fa-refresh'"></i>
        <span>Refresh</span>
      </button>
    </div>

    <template v-if="loading">
      <div v-for="i in 3" :key="`sk${i}`" class="pcw-card">
        <div class="pcw-skeleton-bar" style="width: 45%"></div>
        <div class="pcw-skeleton-bar" style="width: 75%"></div>
      </div>
    </template>

    <template v-else-if="view === 'pending'">
      <div v-if="!visible.length" class="pcw-empty-state">
        <div class="pcw-empty-icon"><i class="fa" :class="emptyState.icon"></i></div>
        <h4>{{ emptyState.title }}</h4>
        <p>{{ emptyState.text }}</p>
      </div>

      <article v-for="s in visible" :key="s.student" class="pcw-card fcw-card">
        <header class="pcw-card-head">
          <img v-if="s.image" class="pcw-avatar" :src="s.image" :alt="s.student_name" loading="lazy" />
          <div v-else class="pcw-avatar pcw-avatar-fallback">{{ initials(s.student_name) }}</div>

          <div class="pcw-ident">
            <div class="pcw-name-row">
              <router-link
                class="pcw-name"
                :to="{ name: 'StudentProfile', query: { student: s.student } }"
                title="Open this student's profile"
              >
                {{ s.student_name }}
              </router-link>
              <span class="fcw-total">₹{{ money(s.total) }}</span>
            </div>
            <div class="pcw-meta">
              <span class="pcw-meta-id">{{ s.student }}</span>
              <template v-if="s.standard"><span class="pcw-meta-dot">·</span>{{ s.standard }}</template>
              <template v-if="s.batch"><span class="pcw-meta-dot">·</span>{{ s.batch }}</template>
              <span class="pcw-meta-dot">·</span>
              {{ s.fees_due_date ? `Due on ${ordinal(s.fees_due_date)}` : 'No due day set' }}
            </div>
            <div class="pcw-badges">
              <span v-if="s.discontinued" class="fcw-left-tag">
                <i class="fa fa-sign-out"></i> Discontinued {{ formatDate(s.discontinued_date) }}
              </span>
              <span class="pcw-complaint-tag">
                <i class="fa fa-clock-o"></i> Overdue {{ dayText(s.max_days_overdue) }}
              </span>
              <router-link
                v-if="s.open_complaints"
                class="pcw-complaint-tag"
                :to="{ name: 'ComplaintCalls' }"
                title="The parents' complaint — follow it up on Complaint Calls"
              >
                <i class="fa fa-bullhorn"></i> Complaint open
              </router-link>
              <span v-if="s.not_attended" class="pcw-not-attended-badge" title="Fee calls this month nobody picked up">
                <i class="fa fa-phone-square"></i> Not picked up {{ s.not_attended }}× this month
              </span>
              <span v-if="s.last_call" class="pcw-last-call">
                Last call {{ formatDateTime(s.last_call.called_on) }}
                <template v-if="s.last_call.call_status === 'Not Attended'"> · not picked up</template>
                <template v-else-if="s.last_call.called_by"> · {{ s.last_call.called_by }}</template>
              </span>
              <span v-else class="fcw-no-call"><i class="fa fa-bell-o"></i> Not called yet</span>
            </div>

            <div v-if="s.phones.length" class="pcw-phones">
              <a
                v-for="p in s.phones"
                :key="p.label"
                class="pcw-phone"
                :href="`tel:${p.number}`"
                :title="`Call ${p.label}`"
              >
                <i class="fa fa-phone"></i>
                <span>{{ p.label }}{{ parentName(s, p.label) ? ` (${parentName(s, p.label)})` : '' }}</span>
                <b>{{ p.number }}</b>
              </a>
            </div>
          </div>
        </header>

        <table class="fcw-months">
          <thead>
            <tr>
              <th>For</th>
              <th>Due</th>
              <th class="fcw-num">Fee</th>
              <th class="fcw-num">Paid</th>
              <th class="fcw-num">Balance</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in s.lines" :key="m.month">
              <td>
                {{ m.month }}
                <span v-if="feeType === ALL && m.fee_type !== MONTHLY" class="fcw-type">{{ m.fee_type }}</span>
                <span
                  v-if="m.left_month_attended"
                  class="fcw-type fcw-type-left"
                  title="Left this month after attending — the full month's fee is owed"
                >
                  Left · attended {{ dayText(m.left_month_attended) }}
                </span>
                <span class="fcw-kind" :class="m.kind === 'Balance' ? 'is-balance' : 'is-unpaid'">
                  {{ m.kind }}
                </span>
              </td>
              <td>{{ formatDate(m.due_date) }}</td>
              <td class="fcw-num">₹{{ money(m.billable) }}</td>
              <td class="fcw-num">₹{{ money(m.paid) }}</td>
              <td class="fcw-num"><b>₹{{ money(m.owed) }}</b></td>
            </tr>
          </tbody>
        </table>

        <div v-if="s.last_call && s.last_call.call_status === 'Attended' && s.last_call.call_notes" class="pcw-done-notes">
          <b>{{ s.last_call.called_by }}</b> → {{ s.last_call.spoken_to }}: “{{ s.last_call.call_notes }}”
          <span v-if="s.last_call.expected_pay_date" class="fcw-pay-date">
            <i class="fa fa-calendar"></i> Will pay {{ formatDate(s.last_call.expected_pay_date) }}
          </span>
        </div>

        <div v-if="expanded.has(s.student)" class="fcw-call-trail">
          <div v-for="c in s.calls" :key="c.name" class="fcw-call-row" :class="{ 'is-missed': c.call_status === 'Not Attended' }">
            <span class="fcw-call-when">{{ formatDateTime(c.called_on) }}</span>
            <span v-if="c.call_status === 'Not Attended'">
              <span class="pcw-status-tag is-not-attended">Not picked up</span>
              <b>{{ c.called_by }}</b> called<template v-if="c.spoken_to"> {{ c.spoken_to }}</template>
              <template v-if="c.call_notes"> — {{ c.call_notes }}</template>
            </span>
            <span v-else>
              <b>{{ c.called_by }}</b> spoke to <b>{{ c.spoken_to }}</b>
              <template v-if="c.spoken_to_name"> ({{ c.spoken_to_name }})</template>:
              “{{ c.call_notes }}”
              <span v-if="c.expected_pay_date" class="fcw-pay-date">
                <i class="fa fa-calendar"></i> Will pay {{ formatDate(c.expected_pay_date) }}
              </span>
            </span>
          </div>
          <p v-if="s.call_count > s.calls.length" class="pcw-detail-empty">
            Showing the latest {{ s.calls.length }} of {{ s.call_count }} calls — see Call History for older ones.
          </p>
        </div>

        <div class="pcw-actions">
          <button
            v-if="s.call_count"
            type="button"
            class="pcw-link-btn fcw-trail-btn"
            @click="toggleTrail(s.student)"
          >
            <i class="fa" :class="expanded.has(s.student) ? 'fa-chevron-up' : 'fa-chevron-down'"></i>
            {{ expanded.has(s.student) ? 'Hide' : 'View' }} calls ({{ s.call_count }})
          </button>
          <button type="button" class="pcw-btn pcw-btn-primary" @click="openCall(s)">
            <i class="fa fa-phone"></i> Log Call
          </button>
          <button type="button" class="pcw-btn pcw-btn-warn" @click="openNotAttended(s)">
            <i class="fa fa-phone-square"></i> Not Picked Up
          </button>
          <button type="button" class="pcw-btn pcw-btn-complaint" @click="openComplaint(s)">
            <i class="fa fa-bullhorn"></i> Complaint
          </button>
        </div>
      </article>
    </template>

    <!-- ================= Call History ================= -->
    <template v-else>
      <div v-if="!visibleCalls.length" class="pcw-empty-state">
        <div class="pcw-empty-icon"><i class="fa fa-history"></i></div>
        <h4>No fee calls logged</h4>
        <p>No fee call was logged in this month with these filters.</p>
      </div>

      <article v-for="c in visibleCalls" :key="c.name" class="pcw-card pcw-card-history">
        <header class="pcw-history-head">
          <div>
            <router-link class="pcw-name" :to="{ name: 'StudentProfile', query: { student: c.student } }">
              {{ c.student_name }}
            </router-link>
            <div class="pcw-meta">
              <span class="pcw-meta-id">{{ c.student }}</span>
              <template v-if="c.standard"><span class="pcw-meta-dot">·</span>{{ c.standard }}</template>
              <template v-if="c.batch"><span class="pcw-meta-dot">·</span>{{ c.batch }}</template>
              <template v-if="c.student_status === 'Discontinued'">
                <span class="pcw-meta-dot">·</span><span class="fcw-left-tag">Discontinued</span>
              </template>
            </div>
          </div>
          <span class="pcw-history-when">{{ formatDateTime(c.called_on) }}</span>
        </header>
        <div class="pcw-done-row">
          <template v-if="c.call_status === 'Not Attended'">
            <i class="fa fa-phone-square"></i>
            <span>
              <span class="pcw-status-tag is-not-attended">Not picked up</span>
              <b>{{ c.called_by }}</b> called
              <template v-if="c.spoken_to"> <b>{{ c.spoken_to }}</b></template>, nobody picked up
            </span>
          </template>
          <template v-else>
            <i class="fa fa-phone"></i>
            <span>
              <b>{{ c.called_by }}</b> spoke to <b>{{ c.spoken_to }}</b>
              <template v-if="c.spoken_to_name"> ({{ c.spoken_to_name }})</template>
              <span v-if="c.expected_pay_date" class="fcw-pay-date">
                <i class="fa fa-calendar"></i> Will pay {{ formatDate(c.expected_pay_date) }}
              </span>
            </span>
          </template>
        </div>
        <div v-if="c.call_notes" class="pcw-done-notes">“{{ c.call_notes }}”</div>
      </article>
    </template>

    <CallOutcomeModal
      :open="outcome.open"
      mode="not_attended"
      :record="outcome.record"
      call-for="Fees"
      :staff-list="staffList"
      @close="outcome.open = false"
      @saved="onSaved"
    />

    <ComplaintModal
      :open="complaint.open"
      :record="complaint.record"
      complaint-for="Fees"
      :staff-list="staffList"
      @close="complaint.open = false"
      @saved="onComplaintSaved"
    />

    <!-- Log an answered fee call -->
    <div v-if="callModal.open" class="pcw-modal-backdrop" @click.self="callModal.open = false">
      <div class="pcw-modal">
        <h3><i class="fa fa-phone"></i> Fee Call — {{ callModal.record?.student_name }}</h3>
        <p class="pcw-modal-hint">
          Owes <b>₹{{ money(callModal.record?.total_owed) }}</b>
          <template v-if="callModal.record?.months?.length">
            ({{ callModal.record.months.map((m) => m.month).join(', ') }})</template>.
          The student stays on the list until the fees are paid.
        </p>

        <label class="pcw-modal-label">Whom did you speak to? <span class="pcw-req">*</span></label>
        <select class="form-control" v-model="callModal.spoken_to">
          <option value="">Select</option>
          <option v-for="o in SPOKEN_TO" :key="o" :value="o">{{ o }}</option>
        </select>

        <label class="pcw-modal-label">
          When will you pay? (Expected Pay Date) <span class="pcw-req">*</span>
        </label>
        <input type="date" class="form-control" :min="serverToday" v-model="callModal.expected_pay_date" />

        <label class="pcw-modal-label">When was the call made?</label>
        <input type="datetime-local" class="form-control" v-model="callModal.called_on" />

        <label class="pcw-modal-label">Who called from the tuition? <span class="pcw-req">*</span></label>
        <select class="form-control" v-model="callModal.called_by">
          <option value="">Select staff</option>
          <option v-for="st in staffList" :key="st.name" :value="st.name">{{ st.name }}</option>
        </select>

        <label class="pcw-modal-label">What was spoken? <span class="pcw-req">*</span></label>
        <textarea
          class="form-control"
          rows="3"
          v-model="callModal.call_notes"
          placeholder="e.g. Father said he will pay the balance on the 20th"
        ></textarea>

        <p v-if="callModal.error" class="pcw-modal-error">{{ callModal.error }}</p>
        <div class="pcw-modal-actions">
          <button class="pcw-btn-lg" @click="callModal.open = false">Cancel</button>
          <button
            class="pcw-btn-lg pcw-btn-primary-lg"
            :disabled="!canSaveCall || callModal.saving"
            @click="saveCall"
          >
            {{ callModal.saving ? 'Saving…' : 'Save Call' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { createResource } from 'frappe-ui'
import { serverToday, loadServerToday } from '@/data/serverDate'
import CallOutcomeModal from '@/components/CallOutcomeModal.vue'
import ComplaintModal from '@/components/ComplaintModal.vue'

const SPOKEN_TO = ['Father', 'Mother', 'Guardian', 'Student', 'Other']

// 'pending' | 'history'
const view = ref('pending')
const month = ref((serverToday.value || '').slice(0, 7))
const staffList = ref([])
const calls = ref([])
// 'all' | 'Attended' | 'Not Attended'
const historyFilter = ref('all')
const expanded = ref(new Set())

const standards = ref([])
const batches = ref([])

const standard = ref('')
const batch = ref('')
const search = ref('')

const ALL = 'All'
const MONTHLY = 'Monthly Fee'
const STARTING = 'Starting Fees'
const YEARLY = 'Yearly'
const NOT_PAID = 'Not Paid'
const BALANCE = 'Balance'

// ALL | MONTHLY | STARTING | YEARLY
const feeType = ref(ALL)
// Inside Monthly Fee: ALL | NOT_PAID | BALANCE
const kind = ref(ALL)
watch(feeType, () => (kind.value = ALL))

const students = ref([])
const loading = ref(false)

const listResource = createResource({
  url: 'bb_tution_management.bb_academy.fee_calls.get_pending_fee_calls',
})
const historyResource = createResource({
  url: 'bb_tution_management.bb_academy.fee_calls.get_fee_call_history',
})
const logResource = createResource({ url: 'bb_tution_management.bb_academy.fee_calls.log_fee_call' })
const staffResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const standardsResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const batchesResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })

function matchesSearch(s) {
  const q = search.value.trim().toLowerCase()
  if (!q) return true
  return (s.student_name || '').toLowerCase().includes(q) || (s.student || '').toLowerCase().includes(q)
}

// 'active' | 'discontinued'
const group = ref('active')
const inGroup = (s) => (group.value === 'discontinued' ? !!s.discontinued : !s.discontinued)

const searched = computed(() => students.value.filter((s) => inGroup(s) && matchesSearch(s)))

const groupTabs = computed(() =>
  [
    { key: 'active', label: 'Active Pending Fees', icon: 'fa-user', title: 'Students still studying', keep: (s) => !s.discontinued },
    {
      key: 'discontinued',
      label: 'Discontinue Pending Fees',
      icon: 'fa-sign-out',
      title: 'Students who left with fees owed — the month they left in is owed in full if they attended even one class',
      keep: (s) => !!s.discontinued,
    },
  ].map((g) => {
    const list = students.value.filter((s) => g.keep(s) && matchesSearch(s))
    return { ...g, count: list.length, amount: list.reduce((t, s) => t + (s.total_owed || 0), 0) }
  })
)

const sumOwed = (lines) => lines.reduce((t, m) => t + (m.owed || 0), 0)

// Each student cut down to the owed lines that pass `keep`; students left
// with no line drop out. The card total and overdue days follow the lines.
function narrow(list, keep) {
  const out = []
  for (const s of list) {
    const lines = (s.months || []).filter(keep)
    if (!lines.length) continue
    out.push({
      ...s,
      lines,
      total: sumOwed(lines),
      max_days_overdue: Math.max(...lines.map((m) => m.days_overdue || 0)),
    })
  }
  return out.sort((a, b) => b.max_days_overdue - a.max_days_overdue || (a.student_name || '').localeCompare(b.student_name || ''))
}

const byType = computed(() => ({
  [ALL]: narrow(searched.value, () => true),
  [MONTHLY]: narrow(searched.value, (m) => m.fee_type === MONTHLY),
  [STARTING]: narrow(searched.value, (m) => m.fee_type === STARTING),
  [YEARLY]: narrow(searched.value, (m) => m.fee_type === YEARLY),
}))

const monthlyByKind = computed(() => ({
  [ALL]: byType.value[MONTHLY],
  [NOT_PAID]: narrow(searched.value, (m) => m.fee_type === MONTHLY && m.kind === NOT_PAID),
  [BALANCE]: narrow(searched.value, (m) => m.fee_type === MONTHLY && m.kind === BALANCE),
}))

const visible = computed(() =>
  feeType.value === MONTHLY ? monthlyByKind.value[kind.value] : byType.value[feeType.value]
)

const total = (list) => list.reduce((t, s) => t + s.total, 0)

const kpis = computed(() => [
  {
    key: ALL,
    label: 'All Pending Fees',
    icon: 'fa-phone',
    list: byType.value[ALL],
    cls: byType.value[ALL].length ? 'fcw-kpi-all' : '',
    title: 'Every student with fees still owed after the due date',
  },
  {
    key: MONTHLY,
    label: 'Monthly Fee',
    icon: 'fa-calendar',
    list: byType.value[MONTHLY],
    cls: 'fcw-kpi-monthly',
    title: 'Months of the monthly fee past their due date, not paid or part paid',
  },
  {
    key: STARTING,
    label: 'Starting Fees',
    icon: 'fa-flag',
    list: byType.value[STARTING],
    cls: 'fcw-kpi-starting',
    title: 'Starting payment still owed since admission',
  },
  {
    key: YEARLY,
    label: 'Yearly',
    icon: 'fa-calendar-check-o',
    list: byType.value[YEARLY],
    cls: 'fcw-kpi-yearly',
    title: 'Yearly-fees students with yearly amount still pending',
  },
].map((k) => ({ ...k, value: k.list.length, sub: `₹${money(total(k.list))} overdue` })))

const kindTabs = computed(() =>
  [
    { key: ALL, label: 'All Months', cls: '', title: 'Every overdue month' },
    { key: NOT_PAID, label: 'Not Paid', cls: 'is-unpaid', title: 'Months with nothing paid' },
    { key: BALANCE, label: 'Balance Fees', cls: 'is-balance', title: 'Months part paid, the rest still owed' },
  ].map((k) => {
    const list = monthlyByKind.value[k.key]
    return { ...k, count: list.length, amount: total(list) }
  })
)

const emptyState = computed(() => {
  if (search.value.trim() && students.value.length) {
    return { icon: 'fa-search', title: 'No match', text: 'No student matches that search.' }
  }
  if (group.value === 'discontinued' && feeType.value === ALL) {
    return { icon: 'fa-thumbs-o-up', title: 'No discontinue pending fees', text: 'Every student who left has paid what they owed.' }
  }
  if (feeType.value === MONTHLY && kind.value === BALANCE) {
    return { icon: 'fa-thumbs-o-up', title: 'No balance fees', text: 'No part-paid month is overdue.' }
  }
  if (feeType.value === STARTING) {
    return { icon: 'fa-thumbs-o-up', title: 'No starting fees pending', text: 'Every starting payment is paid.' }
  }
  if (feeType.value === YEARLY) {
    return { icon: 'fa-thumbs-o-up', title: 'No yearly fees pending', text: 'Every yearly-fees student has paid.' }
  }
  return { icon: 'fa-thumbs-o-up', title: 'No pending fees', text: 'Every student has paid up to their due date.' }
})

function initials(name) {
  return (name || '')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')
}

function parentName(s, label) {
  return { Father: s.father_name, Mother: s.mother_name, Guardian: s.guardian_name }[label] || ''
}

function money(n) {
  return Math.round(n || 0).toLocaleString('en-IN')
}

function ordinal(n) {
  const v = n % 100
  const suffix = v >= 11 && v <= 13 ? 'th' : { 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] || 'th'
  return `${n}${suffix}`
}

function dayText(days) {
  return days === 1 ? '1 day' : `${days} days`
}

function formatDate(value) {
  if (!value) return '—'
  const d = new Date(`${value}T00:00:00`)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' })
}

async function load() {
  loading.value = true
  const filters = { standard: standard.value || null, batch: batch.value || null }
  try {
    if (view.value === 'pending') {
      const res = await listResource.submit(filters)
      students.value = res?.students || []
    } else {
      const res = await historyResource.submit({ ...filters, month: month.value || null })
      calls.value = res?.calls || []
    }
  } catch (e) {
    if (view.value === 'pending') students.value = []
    else calls.value = []
    console.error('Failed to load fee calls', e)
  } finally {
    loading.value = false
  }
}

// ---- Call history
const searchedCalls = computed(() => calls.value.filter(matchesSearch))
const visibleCalls = computed(() =>
  historyFilter.value === 'all'
    ? searchedCalls.value
    : searchedCalls.value.filter((c) => c.call_status === historyFilter.value)
)
const historyKpis = computed(() => {
  const n = (st) => searchedCalls.value.filter((c) => c.call_status === st).length
  return [
    { key: 'all', label: 'Fee Calls', icon: 'fa-phone', cls: 'fcw-kpi-all', value: searchedCalls.value.length },
    { key: 'Attended', label: 'Spoken To', icon: 'fa-comments', cls: 'fcw-kpi-spoken', value: n('Attended') },
    { key: 'Not Attended', label: 'Not Picked Up', icon: 'fa-phone-square', cls: 'fcw-kpi-monthly', value: n('Not Attended') },
  ]
})

// ---- Calls on a card
function toggleTrail(student) {
  const next = new Set(expanded.value)
  if (next.has(student)) next.delete(student)
  else next.add(student)
  expanded.value = next
}

function formatDateTime(value) {
  if (!value) return '—'
  const d = new Date(String(value).replace(' ', 'T'))
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString(undefined, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function nowForInput() {
  const d = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

const callModal = reactive({
  open: false,
  record: null,
  spoken_to: '',
  expected_pay_date: '',
  called_on: '',
  called_by: '',
  call_notes: '',
  saving: false,
  error: '',
})

const canSaveCall = computed(
  () =>
    !!callModal.spoken_to &&
    !!callModal.expected_pay_date &&
    !!callModal.called_by &&
    !!(callModal.call_notes || '').trim()
)

function openCall(record) {
  Object.assign(callModal, {
    open: true,
    record,
    spoken_to: '',
    expected_pay_date: '',
    called_on: nowForInput(),
    called_by: '',
    call_notes: '',
    saving: false,
    error: '',
  })
}

async function saveCall() {
  callModal.saving = true
  callModal.error = ''
  try {
    await logResource.submit({
      student: callModal.record.student,
      spoken_to: callModal.spoken_to,
      expected_pay_date: callModal.expected_pay_date,
      called_on: callModal.called_on ? String(callModal.called_on).replace('T', ' ') + ':00' : null,
      called_by: callModal.called_by,
      call_notes: callModal.call_notes,
    })
    callModal.open = false
    await load()
  } catch (e) {
    callModal.error = e?.messages?.[0] || e?.message || String(e || 'Something went wrong')
  } finally {
    callModal.saving = false
  }
}

const outcome = reactive({ open: false, record: null })
function openNotAttended(record) {
  Object.assign(outcome, { open: true, record })
}
async function onSaved() {
  outcome.open = false
  await load()
}

// A parent's complaint, taken on a fee call; followed up on Complaint Calls.
const complaint = reactive({ open: false, record: null })
function openComplaint(record) {
  Object.assign(complaint, { open: true, record })
}
async function onComplaintSaved() {
  complaint.open = false
  await load()
}

watch([view, standard, batch, month], () => {
  historyFilter.value = 'all'
  load()
})

onMounted(async () => {
  await loadServerToday()
  if (!month.value) month.value = (serverToday.value || '').slice(0, 7)
  const [s, b, st] = await Promise.all([
    standardsResource.submit({ doctype: 'Standard' }),
    batchesResource.submit({ doctype: 'Batch' }),
    staffResource.submit({ doctype: 'Staff' }),
  ])
  standards.value = s || []
  batches.value = b || []
  staffList.value = st || []
  await load()
})
</script>

<style src="../pending-calls.css"></style>
<style>
.fcw-kpi-grid { --pcw-kpi-cols: 4; }
.fcw-history-kpis { --pcw-kpi-cols: 3; }
.fcw-pay-date {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 8px;
  border-radius: 10px;
  background: var(--amber-50, #fffbeb);
  color: var(--amber-700, #b45309);
  font-size: 12px;
  font-weight: 600;
  font-style: normal;
  white-space: nowrap;
}
.fcw-kpi-spoken { border-left-color: var(--green-500, #22c55e); }
.fcw-no-call { font-size: 11.5px; color: var(--orange-600, #ea580c); font-weight: 600; }
.fcw-call-trail {
  margin-top: 10px;
  border-top: 1px dashed var(--border-color);
  padding-top: 8px;
  display: grid;
  gap: 6px;
  font-size: 12.5px;
}
.fcw-call-row { display: flex; gap: 10px; align-items: baseline; }
.fcw-call-row.is-missed { color: var(--text-muted); }
.fcw-call-when { flex: 0 0 auto; min-width: 118px; color: var(--text-muted); font-size: 11.5px; white-space: nowrap; }
.fcw-trail-btn { margin-right: auto; }
.fcw-kpi-sub { font-size: 11px; color: var(--text-muted); }
.fcw-kpi-all { border-left-color: var(--red-500); }
.fcw-kpi-monthly { border-left-color: var(--orange-500, #f97316); }
.fcw-kpi-starting { border-left-color: var(--blue-500, #3b82f6); }
.fcw-kpi-yearly { border-left-color: var(--purple-500, #a855f7); }
.fcw-group-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 12px; }
.fcw-group-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border: 1px solid var(--border-color);
  border-radius: 8px;
  background: var(--fg-color, #fff);
  color: var(--text-color);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.fcw-group-tab.is-active { background: var(--gray-900, #111827); border-color: var(--gray-900, #111827); color: #fff; }
.fcw-group-tab.is-active .fcw-kind-amount { color: rgba(255, 255, 255, 0.75); }
.fcw-left-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 11px;
  font-weight: 600;
  background: #ede9fe;
  color: #6d28d9;
}
.fcw-type.fcw-type-left { background: #ede9fe; color: #6d28d9; }
.fcw-kind-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 12px; }
.fcw-kind-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border: 1px solid var(--border-color);
  border-radius: 999px;
  background: var(--fg-color, #fff);
  color: var(--text-color);
  font-size: 12.5px;
  cursor: pointer;
}
.fcw-kind-tab.is-active { border-color: var(--text-color); box-shadow: inset 0 0 0 1px var(--text-color); }
.fcw-kind-tab.is-unpaid b { color: var(--red-600, #dc2626); }
.fcw-kind-tab.is-balance b { color: var(--yellow-700, #a16207); }
.fcw-kind-amount { color: var(--text-muted); font-size: 11.5px; }
.fcw-type {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 10px;
  font-size: 10.5px;
  font-weight: 600;
  background: var(--blue-50, #eff6ff);
  color: var(--blue-700, #1d4ed8);
}
.fcw-card { border-left: 4px solid var(--red-400, #f87171); }
.fcw-total {
  margin-left: auto;
  font-weight: 700;
  font-size: 15px;
  color: var(--red-600, #dc2626);
  white-space: nowrap;
}
.fcw-months {
  width: 100%;
  margin-top: 12px;
  border-collapse: collapse;
  font-size: 12.5px;
}
.fcw-months th {
  text-align: left;
  font-weight: 600;
  font-size: 11.5px;
  color: var(--text-muted);
  padding: 6px 8px;
  border-bottom: 1px solid var(--border-color);
}
.fcw-months td { padding: 6px 8px; border-bottom: 1px solid var(--border-color); color: var(--text-color); }
.fcw-months tr:last-child td { border-bottom: none; }
.fcw-num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.fcw-kind {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 10px;
  font-size: 10.5px;
  font-weight: 600;
}
.fcw-kind.is-unpaid { background: var(--red-50, #fef2f2); color: var(--red-600, #dc2626); }
.fcw-kind.is-balance { background: var(--yellow-50, #fefce8); color: var(--yellow-700, #a16207); }
@media (max-width: 640px) {
  .fcw-kpi-grid { --pcw-kpi-cols: 2; }
  .fcw-months th:nth-child(2),
  .fcw-months td:nth-child(2) { display: none; }
}
</style>
