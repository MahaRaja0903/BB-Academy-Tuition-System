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
      </div>
    </div>

    <!-- All / Not Paid / Balance. A tap narrows the list. -->
    <div class="pcw-kpi-grid fcw-kpi-grid">
      <button
        v-for="k in kpis"
        :key="k.key"
        type="button"
        class="pcw-kpi"
        :class="[k.cls, { 'is-active': view === k.key }]"
        :title="k.title"
        @click="view = k.key"
      >
        <span class="pcw-kpi-label"><i class="fa" :class="k.icon"></i> {{ k.label }}</span>
        <span class="pcw-kpi-value">{{ k.value }}</span>
        <span class="fcw-kpi-sub">{{ k.sub }}</span>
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

    <template v-else>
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
              <span class="fcw-total">₹{{ money(s.total_owed) }}</span>
            </div>
            <div class="pcw-meta">
              <span class="pcw-meta-id">{{ s.student }}</span>
              <template v-if="s.standard"><span class="pcw-meta-dot">·</span>{{ s.standard }}</template>
              <template v-if="s.batch"><span class="pcw-meta-dot">·</span>{{ s.batch }}</template>
              <span class="pcw-meta-dot">·</span>
              {{ s.fees_due_date ? `Due on ${ordinal(s.fees_due_date)}` : 'No due day set' }}
            </div>
            <div class="pcw-badges">
              <span class="pcw-complaint-tag">
                <i class="fa fa-clock-o"></i> Overdue {{ dayText(s.max_days_overdue) }}
              </span>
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
              <th>Month</th>
              <th>Due</th>
              <th class="fcw-num">Fee</th>
              <th class="fcw-num">Paid</th>
              <th class="fcw-num">To pay</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in s.months" :key="m.month">
              <td>
                {{ m.month }}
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
      </article>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { createResource } from 'frappe-ui'

const standards = ref([])
const batches = ref([])

const standard = ref('')
const batch = ref('')
const search = ref('')
// 'all' | 'notpaid' | 'balance'
const view = ref('all')

const students = ref([])
const loading = ref(false)

const listResource = createResource({
  url: 'bb_tution_management.bb_academy.fee_calls.get_pending_fee_calls',
})
const standardsResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const batchesResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })

function matchesSearch(s) {
  const q = search.value.trim().toLowerCase()
  if (!q) return true
  return (s.student_name || '').toLowerCase().includes(q) || (s.student || '').toLowerCase().includes(q)
}

const searched = computed(() => students.value.filter(matchesSearch))
const notPaid = computed(() => searched.value.filter((s) => s.has_not_paid))
const balance = computed(() => searched.value.filter((s) => s.has_balance))

const visible = computed(
  () => ({ all: searched.value, notpaid: notPaid.value, balance: balance.value })[view.value]
)

const sum = (list, key) => list.reduce((t, s) => t + (s[key] || 0), 0)

const kpis = computed(() => [
  {
    key: 'all',
    label: 'Pending Fee Calls',
    icon: 'fa-phone',
    sub: `₹${money(sum(searched.value, 'total_owed'))} overdue`,
    value: searched.value.length,
    cls: searched.value.length ? 'fcw-kpi-all' : '',
    title: 'Every student with fees still owed after the due date',
  },
  {
    key: 'notpaid',
    label: 'Not Paid',
    icon: 'fa-times-circle',
    sub: `₹${money(sum(notPaid.value, 'not_paid_amount'))} · nothing paid`,
    value: notPaid.value.length,
    cls: 'fcw-kpi-unpaid',
    title: 'Students with a month past its due date and nothing paid',
  },
  {
    key: 'balance',
    label: 'Balance Fees',
    icon: 'fa-adjust',
    sub: `₹${money(sum(balance.value, 'balance_amount'))} · part paid`,
    value: balance.value.length,
    cls: 'fcw-kpi-balance',
    title: 'Students who paid part of a month and still owe the rest',
  },
])

const emptyState = computed(() => {
  if (search.value.trim() && students.value.length) {
    return { icon: 'fa-search', title: 'No match', text: 'No student matches that search.' }
  }
  if (view.value === 'balance') {
    return { icon: 'fa-thumbs-o-up', title: 'No balance fees', text: 'No part-paid month is overdue.' }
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
  try {
    const res = await listResource.submit({
      standard: standard.value || null,
      batch: batch.value || null,
    })
    students.value = res?.students || []
  } catch (e) {
    students.value = []
    console.error('Failed to load pending fees', e)
  } finally {
    loading.value = false
  }
}

watch([standard, batch], load)

onMounted(async () => {
  const [s, b] = await Promise.all([
    standardsResource.submit({ doctype: 'Standard' }),
    batchesResource.submit({ doctype: 'Batch' }),
  ])
  standards.value = s || []
  batches.value = b || []
  await load()
})
</script>

<style src="../pending-calls.css"></style>
<style>
.fcw-kpi-grid { --pcw-kpi-cols: 3; }
.fcw-kpi-sub { font-size: 11px; color: var(--text-muted); }
.fcw-kpi-all { border-left-color: var(--red-500); }
.fcw-kpi-unpaid { border-left-color: var(--orange-500, #f97316); }
.fcw-kpi-balance { border-left-color: var(--yellow-500, #eab308); }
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
  .fcw-kpi-grid { --pcw-kpi-cols: 1; }
  .fcw-months th:nth-child(2),
  .fcw-months td:nth-child(2) { display: none; }
}
</style>
