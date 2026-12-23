<template>
  <div class="pcw-manager kit-manager">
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

    <!-- Pending per item. A tap narrows the list to that item. -->
    <div class="pcw-kpi-grid kit-kpi-grid">
      <button
        type="button"
        class="pcw-kpi pcw-kpi-due"
        :class="{ 'is-active': !itemFilter }"
        @click="itemFilter = ''"
      >
        <span class="pcw-kpi-label"><i class="fa fa-users"></i> Students Pending</span>
        <span class="pcw-kpi-value">{{ rows.length }}</span>
        <span class="kit-kpi-sub">of {{ totalStudents }} active</span>
      </button>
      <button
        v-for="item in ITEMS"
        :key="item"
        type="button"
        class="pcw-kpi kit-kpi-item"
        :class="{ 'is-active': itemFilter === item, 'is-zero': !pendingCount(item) }"
        @click="itemFilter = itemFilter === item ? '' : item"
      >
        <span class="pcw-kpi-label">{{ ICONS[item] }} {{ item }}</span>
        <span class="pcw-kpi-value">{{ pendingCount(item) }}</span>
        <span class="kit-kpi-sub">not given</span>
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

    <div v-if="toast" class="kit-toast" :class="toast.cls">
      <i class="fa" :class="toast.icon"></i> {{ toast.text }}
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

      <TransitionGroup name="kit-card" tag="div">
        <article v-for="r in visible" :key="r.student" class="pcw-card kit-card">
          <header class="pcw-card-head kit-card-head">
            <img v-if="r.image" class="pcw-avatar" :src="r.image" :alt="r.student_name" loading="lazy" />
            <div v-else class="pcw-avatar pcw-avatar-fallback">{{ initials(r.student_name) }}</div>

            <div class="pcw-ident">
              <div class="pcw-name-row">
                <router-link
                  class="pcw-name"
                  :to="{ name: 'StudentProfile', query: { student: r.student } }"
                  title="Open this student's profile"
                >
                  {{ r.student_name }}
                </router-link>
              </div>
              <div class="pcw-meta">
                <span class="pcw-meta-id">{{ r.student }}</span>
                <template v-if="r.standard"><span class="pcw-meta-dot">·</span>{{ r.standard }}</template>
                <template v-if="r.batch"><span class="pcw-meta-dot">·</span>{{ r.batch }}</template>
              </div>
              <div class="kit-progress">
                <b>{{ givenCount(r) }}</b> / {{ ITEMS.length }} given
              </div>
            </div>
          </header>

          <div class="kit-items">
            <div
              v-for="it in r.items"
              :key="it.item"
              class="kit-item"
              :class="it.status === 'Given' ? 'is-given' : 'is-pending'"
            >
              <div class="kit-item-name">
                <span class="kit-icon">{{ ICONS[it.item] }}</span>
                <b>{{ it.item }}</b>
              </div>

              <template v-if="it.status === 'Given'">
                <div class="kit-item-state">
                  <i class="fa fa-check-circle"></i> Given
                  <span v-if="it.size" class="kit-size-tag">Size {{ it.size }}</span>
                </div>
                <div v-if="it.given_date" class="kit-item-date">{{ formatDate(it.given_date) }}</div>
              </template>

              <template v-else>
                <input
                  v-if="it.item === 'Uniform'"
                  v-model="sizeInput[r.student]"
                  type="text"
                  class="form-control kit-size-input"
                  :class="{ 'kit-missing': needsSize(r) && errorFor === r.student }"
                  placeholder="Size (e.g. 28, M)"
                />
                <button
                  type="button"
                  class="pcw-btn kit-give-btn"
                  :disabled="!!saving[r.student]"
                  @click="give(r, [it.item])"
                >
                  <i class="fa" :class="saving[r.student] ? 'fa-spinner fa-spin' : 'fa-check'"></i>
                  Mark Given
                </button>
              </template>
            </div>
          </div>

          <div v-if="pendingItems(r).length > 1" class="pcw-actions">
            <button
              type="button"
              class="pcw-btn pcw-btn-primary"
              :disabled="!!saving[r.student]"
              @click="give(r, pendingItems(r))"
            >
              <i class="fa" :class="saving[r.student] ? 'fa-spinner fa-spin' : 'fa-check-square-o'"></i>
              Mark all {{ pendingItems(r).length }} Given
            </button>
          </div>
        </article>
      </TransitionGroup>
    </template>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { createResource } from 'frappe-ui'

const ITEMS = ['Uniform', 'Game Card', 'Bag', 'File']
const ICONS = { Uniform: '👕', 'Game Card': '🪪', Bag: '🎒', File: '📁' }

const standards = ref([])
const batches = ref([])
const standard = ref('')
const batch = ref('')
const search = ref('')
const itemFilter = ref('')

const rows = ref([])
const totalStudents = ref(0)
const loading = ref(false)
const saving = reactive({})
const sizeInput = reactive({})
const errorFor = ref('')
const toast = ref(null)
let toastTimer = null

const listResource = createResource({ url: 'bb_tution_management.bb_academy.kit_issue.get_pending_kits' })
const markResource = createResource({ url: 'bb_tution_management.bb_academy.kit_issue.mark_kit' })
const standardsResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const batchesResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })

const pendingItems = (r) => r.items.filter((i) => i.status !== 'Given').map((i) => i.item)
const givenCount = (r) => r.items.filter((i) => i.status === 'Given').length
const pendingCount = (item) => rows.value.filter((r) => pendingItems(r).includes(item)).length
const needsSize = (r) => {
  const u = r.items.find((i) => i.item === 'Uniform')
  return u && u.status !== 'Given' && !u.size && !(sizeInput[r.student] || '').trim()
}

const visible = computed(() => {
  const q = search.value.trim().toLowerCase()
  return rows.value.filter((r) => {
    if (itemFilter.value && !pendingItems(r).includes(itemFilter.value)) return false
    if (!q) return true
    return (r.student_name || '').toLowerCase().includes(q) || (r.student || '').toLowerCase().includes(q)
  })
})

const emptyState = computed(() => {
  if (search.value.trim() && rows.value.length) {
    return { icon: 'fa-search', title: 'No match', text: 'No student matches that search.' }
  }
  if (itemFilter.value) {
    return { icon: 'fa-thumbs-o-up', title: `All ${itemFilter.value}s given`, text: 'Nobody here is waiting for this item.' }
  }
  return { icon: 'fa-thumbs-o-up', title: 'All kits given', text: 'Every active student here has the full kit.' }
})

function showToast(text, kind = 'ok') {
  toast.value = {
    text,
    cls: kind === 'ok' ? 'is-ok' : 'is-err',
    icon: kind === 'ok' ? 'fa-check-circle' : 'fa-exclamation-circle',
  }
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toast.value = null), 3500)
}

function errorText(e) {
  const text = e?.messages?.[0] || e?.message || 'Could not update the kit.'
  return String(text).replace(/<[^>]+>/g, '')
}

async function give(r, items) {
  if (saving[r.student]) return
  if (items.includes('Uniform') && needsSize(r)) {
    errorFor.value = r.student
    showToast(`Enter the Uniform size for ${r.student_name} first.`, 'err')
    return
  }
  errorFor.value = ''
  saving[r.student] = true
  try {
    const res = await markResource.submit({
      student: r.student,
      items: JSON.stringify(items),
      size: items.includes('Uniform') ? (sizeInput[r.student] || '').trim() : null,
    })
    r.items = res.items
    delete sizeInput[r.student]
    if (res.complete) {
      rows.value = rows.value.filter((x) => x.student !== r.student)
      showToast(`${r.student_name}: full kit given — removed from the list.`)
    } else {
      showToast(`${r.student_name}: ${items.join(', ')} marked given.`)
    }
  } catch (e) {
    showToast(errorText(e), 'err')
  } finally {
    delete saving[r.student]
  }
}

function initials(name) {
  return (name || '')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')
}

function formatDate(value) {
  if (!value) return ''
  const d = new Date(`${String(value).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' })
}

async function load() {
  loading.value = true
  try {
    const res = await listResource.submit({ standard: standard.value || null, batch: batch.value || null })
    rows.value = res?.rows || []
    totalStudents.value = res?.total_students || 0
  } catch (e) {
    rows.value = []
    console.error('Failed to load pending kits', e)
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
.kit-kpi-grid { --pcw-kpi-cols: 5; }
.kit-kpi-sub { font-size: 11px; color: var(--text-muted); }
.kit-kpi-item { border-left-color: var(--orange-400, #fb923c); }
.kit-kpi-item.is-zero { border-left-color: var(--green-500, #22c55e); opacity: 0.75; }

.kit-card-head { grid-template-columns: 56px minmax(0, 1fr); }
.kit-card .pcw-avatar { width: 56px; height: 56px; }
.kit-card .pcw-avatar-fallback { font-size: 18px; }
.kit-progress { font-size: 12.5px; color: var(--text-muted); }

.kit-items {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.kit-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--pcw-radius-sm, 6px);
  border: 1px solid var(--border-color);
}
.kit-item.is-given { background: var(--bg-green, #f0fdf4); border-color: var(--green-200, #bbf7d0); }
.kit-item.is-pending { background: var(--bg-orange, #fff7ed); border-color: var(--orange-300, #fdba74); }
.kit-item-name { font-size: 13.5px; display: flex; align-items: center; gap: 6px; }
.kit-icon { font-size: 18px; }
.kit-item-state { font-size: 12.5px; color: var(--green-700, #15803d); font-weight: 600; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.kit-item-date { font-size: 11.5px; color: var(--text-muted); }
.kit-size-tag {
  font-weight: 500;
  color: var(--text-color);
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-radius: 10px;
  padding: 0 7px;
}
.kit-size-input { height: 34px; font-size: 13px; }
.kit-size-input.kit-missing { border-color: var(--red-500, #ef4444); }
.kit-give-btn {
  background: var(--card-bg);
  border-color: var(--green-500, #22c55e);
  color: var(--green-700, #15803d);
  padding: 8px 10px;
}
.kit-give-btn:disabled, .kit-card .pcw-btn-primary:disabled { opacity: 0.6; cursor: wait; }

.kit-toast {
  position: sticky;
  top: 8px;
  z-index: 5;
  margin-bottom: 12px;
  padding: 10px 14px;
  border-radius: var(--pcw-radius-sm, 6px);
  font-size: 13px;
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}
.kit-toast.is-ok { background: var(--bg-green, #f0fdf4); color: var(--green-700, #15803d); border: 1px solid var(--green-300, #86efac); }
.kit-toast.is-err { background: var(--bg-red, #fef2f2); color: var(--red-600, #dc2626); border: 1px solid var(--red-300, #fca5a5); }

.kit-card-leave-active { transition: opacity 0.35s ease, transform 0.35s ease; }
.kit-card-leave-to { opacity: 0; transform: translateX(30px); }

@media (max-width: 900px) {
  .kit-kpi-grid { --pcw-kpi-cols: 3; }
  .kit-items { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 480px) {
  .kit-kpi-grid { --pcw-kpi-cols: 2; }
}
</style>
