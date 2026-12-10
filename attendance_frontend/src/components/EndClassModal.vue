<template>
  <div v-if="open" class="ecm-backdrop" @click.self="close">
    <div class="ecm-modal" role="dialog" aria-modal="true" aria-labelledby="ecm-title">
      <header class="ecm-head">
        <span class="ecm-head-icon"><i class="fa fa-flag-checkered"></i></span>
        <div>
          <h3 id="ecm-title">End Class</h3>
          <p class="ecm-hint">
            Classes end <b>automatically</b> at their timetable end time. If a class runs late, tap
            <b>Extend</b> so it stays open, then end it here when it is over. Ending a class tells parents
            that tuition is over and opens <b>Reached Home</b>.
          </p>
        </div>
        <button type="button" class="ecm-x" aria-label="Close" @click="close"><i class="fa fa-times"></i></button>
      </header>

      <!-- filters -->
      <div class="ecm-filters">
        <div class="ecm-seg" role="group" aria-label="Gender">
          <button
            v-for="g in GENDER_FILTERS"
            :key="g.value"
            type="button"
            :class="{ 'is-on': gender === g.value }"
            @click="gender = g.value"
          >
            {{ g.label }}
          </button>
        </div>
        <select v-model="standardFilter" class="form-control form-control-sm ecm-select" aria-label="Standard">
          <option value="">All Standards</option>
          <option v-for="s in standardsInList" :key="s" :value="s">{{ s }}</option>
        </select>
        <select v-model="batchFilter" class="form-control form-control-sm ecm-select" aria-label="Batch">
          <option value="">All Batches</option>
          <option v-for="b in batchesInList" :key="b" :value="b">Batch {{ b }}</option>
        </select>
        <label class="ecm-toggle">
          <input type="checkbox" v-model="showAll" />
          Show all today's classes
        </label>
      </div>

      <div class="ecm-body">
        <div v-if="loading && !classes.length" class="ecm-empty"><i class="fa fa-spinner fa-spin"></i> Loading classes…</div>
        <div v-else-if="!groups.length" class="ecm-empty">
          <i class="fa fa-coffee"></i>
          <span v-if="showAll">No classes today for this filter.</span>
          <span v-else>No class is going on right now. Turn on <b>Show all today's classes</b> to end another one.</span>
        </div>

        <section v-for="grp in groups" :key="grp.slot" class="ecm-slot">
          <label class="ecm-slot-head">
            <input
              type="checkbox"
              :checked="grp.openRows.length > 0 && grp.openRows.every((r) => selected.has(r.key))"
              :indeterminate.prop="grp.openRows.some((r) => selected.has(r.key)) && !grp.openRows.every((r) => selected.has(r.key))"
              :disabled="!grp.openRows.length"
              @change="toggleSlot(grp, $event.target.checked)"
            />
            <span class="ecm-slot-time"><i class="fa fa-clock-o"></i> {{ grp.label }}</span>
            <span class="ecm-slot-count">{{ grp.rows.length }} {{ grp.rows.length === 1 ? 'class' : 'classes' }}</span>
          </label>

          <div
            v-for="c in grp.rows"
            :key="c.key"
            class="ecm-row"
            :class="{ 'is-ended': c.status === 'Ended', 'is-picked': selected.has(c.key) }"
            @click="c.status !== 'Ended' && toggle(c.key)"
          >
            <input
              type="checkbox"
              :checked="selected.has(c.key)"
              :disabled="c.status === 'Ended'"
              @click.stop
              @change="toggle(c.key)"
            />
            <span class="ecm-gender" :class="c.gender === 'Girls' ? 'is-girls' : 'is-boys'">
              <i class="fa" :class="c.gender === 'Girls' ? 'fa-female' : 'fa-male'"></i>
            </span>
            <span class="ecm-row-main">
              <span class="ecm-row-title">{{ c.standard }} · Batch {{ c.batch }} · {{ c.gender || 'All' }}</span>
              <span class="ecm-row-sub">
                <template v-if="c.timing_start">{{ fmtTime(c.timing_start) }} – {{ fmtTime(c.timing_end) }} · </template>
                {{ c.attended }} of {{ c.students }} present
              </span>
            </span>
            <span v-if="c.status === 'Ended'" class="ecm-status is-ended">
              <i class="fa fa-check"></i> {{ c.auto_ended ? 'Auto-ended' : 'Ended' }} {{ fmtInstant(c.ended_at) }}
              <button type="button" class="ecm-link" :disabled="saving" @click.stop="reopen(c)">Reopen</button>
            </span>
            <template v-else>
              <span v-if="c.extended" class="ecm-status is-extended">
                <i class="fa fa-hourglass-half"></i> Extended
                <button type="button" class="ecm-link" :disabled="saving" @click.stop="unextend(c)">Undo</button>
              </span>
              <template v-else>
                <span v-if="c.status === 'Started'" class="ecm-status is-running">Started</span>
                <span v-else-if="c.ongoing" class="ecm-status is-running">Going on</span>
                <span v-else class="ecm-status">Not started</span>
                <button
                  type="button"
                  class="ecm-link ecm-extend"
                  :disabled="saving"
                  :title="c.timing_end ? `Keep open past ${fmtTime(c.timing_end)}` : 'Keep open'"
                  @click.stop="extend(c)"
                >
                  <i class="fa fa-hourglass-half"></i> Extend
                </button>
              </template>
            </template>
          </div>
        </section>
      </div>

      <p v-if="error" class="ecm-error"><i class="fa fa-exclamation-circle"></i> {{ error }}</p>
      <p v-if="done" class="ecm-done"><i class="fa fa-check-circle"></i> {{ done }}</p>

      <footer class="ecm-actions">
        <button type="button" class="ecm-btn ecm-btn-ghost" :disabled="!openKeysInView.length" @click="selectAllInView">
          {{ allInViewPicked ? 'Clear' : 'Select all' }}
        </button>
        <span class="ecm-spacer"></span>
        <button type="button" class="ecm-btn" @click="close">Cancel</button>
        <button
          type="button"
          class="ecm-btn ecm-btn-danger"
          :class="{ 'is-confirm': confirming }"
          :disabled="!selected.size || saving"
          @click="endSelected"
        >
          <i class="fa" :class="saving ? 'fa-spinner fa-spin' : 'fa-flag-checkered'"></i>
          <template v-if="saving">Ending…</template>
          <template v-else-if="confirming">Confirm: end {{ selected.size }} {{ selected.size === 1 ? 'class' : 'classes' }}</template>
          <template v-else>End {{ selected.size || '' }} {{ selected.size === 1 ? 'Class' : 'Classes' }}</template>
        </button>
      </footer>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { createResource } from 'frappe-ui'

const props = defineProps({
  open: Boolean,
  // The dashboard's standard filter, used as the starting filter.
  standard: { type: String, default: '' },
  // The dashboard's batch filter, likewise.
  batch: { type: String, default: '' },
})
const emit = defineEmits(['close', 'ended'])

const GENDER_FILTERS = [
  { value: '', label: 'All' },
  { value: 'Boys', label: 'Boys' },
  { value: 'Girls', label: 'Girls' },
]

const classes = ref([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const done = ref('')
const gender = ref('')
const standardFilter = ref('')
const batchFilter = ref('')
const showAll = ref(false)
const confirming = ref(false)
const selected = ref(new Set())

const listResource = createResource({ url: 'bb_tution_management.bb_academy.class_session.get_today_classes' })
const endResource = createResource({ url: 'bb_tution_management.bb_academy.class_session.end_selected_classes' })
const reopenResource = createResource({ url: 'bb_tution_management.bb_academy.class_session.reopen_selected_classes' })
const extendResource = createResource({ url: 'bb_tution_management.bb_academy.class_session.extend_selected_classes' })
const unextendResource = createResource({ url: 'bb_tution_management.bb_academy.class_session.unextend_selected_classes' })

const standardsInList = computed(() => [...new Set(classes.value.map((c) => c.standard))].sort())

// Batches of the chosen standard (all batches when no standard is chosen).
const batchesInList = computed(() =>
  [
    ...new Set(
      classes.value.filter((c) => !standardFilter.value || c.standard === standardFilter.value).map((c) => c.batch)
    ),
  ].sort()
)

// A batch the new standard does not have would hide every row: drop it.
watch(standardFilter, () => {
  // Only once the list is in: on open the filters are set before it loads.
  if (loading.value || !classes.value.length) return
  if (batchFilter.value && !batchesInList.value.includes(batchFilter.value)) batchFilter.value = ''
})

const visible = computed(() =>
  classes.value.filter(
    (c) =>
      (showAll.value || c.ongoing || c.status === 'Started') &&
      (!gender.value || c.gender === gender.value) &&
      (!standardFilter.value || c.standard === standardFilter.value) &&
      (!batchFilter.value || c.batch === batchFilter.value)
  )
)

// One block per timetable slot, so a whole slot (e.g. all 6:00 PM boys) is one tick.
const groups = computed(() => {
  const map = new Map()
  for (const c of visible.value) {
    const slot = c.timing_end ? `${c.timing_start}-${c.timing_end}` : 'none'
    if (!map.has(slot)) {
      map.set(slot, {
        slot,
        label: c.timing_end ? `Ends ${fmtTime(c.timing_end)}` : 'No timetable',
        rows: [],
      })
    }
    map.get(slot).rows.push(c)
  }
  return [...map.values()].map((g) => ({ ...g, openRows: g.rows.filter((r) => r.status !== 'Ended') }))
})

const openKeysInView = computed(() => visible.value.filter((c) => c.status !== 'Ended').map((c) => c.key))
const allInViewPicked = computed(
  () => openKeysInView.value.length > 0 && openKeysInView.value.every((k) => selected.value.has(k))
)

function fmtTime(hhmm) {
  if (!hhmm) return ''
  const [h, m] = hhmm.split(':').map(Number)
  const ap = h >= 12 ? 'PM' : 'AM'
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, '0')} ${ap}`
}

function fmtInstant(value) {
  if (!value) return ''
  const t = String(value).split(' ')[1] || ''
  return fmtTime(t.slice(0, 5))
}

function setSelected(next) {
  selected.value = next
  confirming.value = false
}

function toggle(key) {
  const next = new Set(selected.value)
  next.has(key) ? next.delete(key) : next.add(key)
  setSelected(next)
}

function toggleSlot(grp, on) {
  const next = new Set(selected.value)
  grp.openRows.forEach((r) => (on ? next.add(r.key) : next.delete(r.key)))
  setSelected(next)
}

function selectAllInView() {
  const next = new Set(selected.value)
  const on = !allInViewPicked.value
  openKeysInView.value.forEach((k) => (on ? next.add(k) : next.delete(k)))
  setSelected(next)
}

function apply(res) {
  classes.value = res?.classes || []
  // Drop picks that are no longer open (ended elsewhere meanwhile).
  const open = new Set(classes.value.filter((c) => c.status !== 'Ended').map((c) => c.key))
  setSelected(new Set([...selected.value].filter((k) => open.has(k))))
}

function errText(e) {
  return e?.messages?.[0] || e?.message || String(e || 'Something went wrong')
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    apply(await listResource.fetch())
  } catch (e) {
    error.value = errText(e)
  } finally {
    loading.value = false
  }
}

async function endSelected() {
  if (!selected.value.size) return
  // Two taps: ending a class notifies parents, so it should not happen by accident.
  if (!confirming.value) {
    confirming.value = true
    return
  }
  const picked = classes.value.filter((c) => selected.value.has(c.key))
  saving.value = true
  error.value = ''
  done.value = ''
  try {
    const res = await endResource.submit({
      classes: picked.map((c) => ({ standard: c.standard, batch: c.batch, gender: c.gender })),
    })
    apply(res)
    setSelected(new Set())
    done.value = `Ended ${picked.length} ${
      picked.length === 1 ? 'class' : 'classes'
    }. Parents now see "Tuition has ended" and can tap Reached Home.`
    emit('ended', picked)
  } catch (e) {
    error.value = errText(e)
  } finally {
    saving.value = false
    confirming.value = false
  }
}

async function reopen(c) {
  saving.value = true
  error.value = ''
  done.value = ''
  try {
    apply(await reopenResource.submit({ classes: [{ standard: c.standard, batch: c.batch, gender: c.gender }] }))
    done.value = `${c.standard} · Batch ${c.batch} · ${c.gender || 'All'} is going on again.`
  } catch (e) {
    error.value = errText(e)
  } finally {
    saving.value = false
  }
}

function classArg(c) {
  return { classes: [{ standard: c.standard, batch: c.batch, gender: c.gender }] }
}

function className(c) {
  return `${c.standard} · Batch ${c.batch} · ${c.gender || 'All'}`
}

async function extend(c) {
  saving.value = true
  error.value = ''
  done.value = ''
  try {
    apply(await extendResource.submit(classArg(c)))
    done.value = `${className(c)} is extended: it will not end automatically. End it here when the class is over.`
  } catch (e) {
    error.value = errText(e)
  } finally {
    saving.value = false
  }
}

async function unextend(c) {
  saving.value = true
  error.value = ''
  done.value = ''
  try {
    apply(await unextendResource.submit(classArg(c)))
    done.value = `${className(c)} will end automatically at its timetable time.`
  } catch (e) {
    error.value = errText(e)
  } finally {
    saving.value = false
  }
}

function close() {
  if (saving.value) return
  emit('close')
}

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) return
    standardFilter.value = props.standard || ''
    batchFilter.value = props.batch || ''
    gender.value = ''
    showAll.value = false
    error.value = ''
    done.value = ''
    setSelected(new Set())
    load()
  }
)
</script>

<style scoped>
.ecm-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: rgba(0, 0, 0, 0.45);
}

.ecm-modal {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 620px;
  max-height: 90vh;
  background: var(--card-bg, #fff);
  border-radius: var(--border-radius-lg, 12px);
  box-shadow: var(--shadow-lg, 0 10px 30px rgba(0, 0, 0, 0.2));
  overflow: hidden;
}

.ecm-head {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 18px 20px 12px;
  border-bottom: 1px solid var(--border-color);
}

.ecm-head h3 { margin: 0 0 2px; font-size: 17px; font-weight: 700; color: var(--heading-color); }

.ecm-head-icon {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: var(--bg-red, #fee2e2);
  color: var(--red-600, #dc2626);
  font-size: 16px;
}

.ecm-hint { margin: 0; font-size: 12.5px; line-height: 1.5; color: var(--text-muted); }

.ecm-x {
  margin-left: auto;
  padding: 4px 8px;
  border: 0;
  background: none;
  color: var(--text-muted);
  font-size: 16px;
  cursor: pointer;
}

.ecm-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 12px 20px;
  background: var(--subtle-fg, var(--gray-50, #f9fafb));
  border-bottom: 1px solid var(--border-color);
}

.ecm-seg {
  display: inline-flex;
  padding: 2px;
  border: 1px solid var(--border-color);
  border-radius: 8px;
  background: var(--card-bg, #fff);
}

.ecm-seg button {
  padding: 5px 12px;
  border: 0;
  border-radius: 6px;
  background: none;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-muted);
  cursor: pointer;
}

.ecm-seg button.is-on { background: var(--blue-600, #2563eb); color: #fff; }

.ecm-select { width: auto; min-width: 130px; }

.ecm-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 0 auto;
  font-size: 12.5px;
  color: var(--text-color);
  cursor: pointer;
}

.ecm-body { flex: 1; overflow-y: auto; padding: 8px 20px 12px; }

.ecm-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 32px 12px;
  font-size: 13px;
  text-align: center;
  color: var(--text-muted);
}

.ecm-empty .fa { font-size: 22px; }

.ecm-slot { margin-top: 10px; }

.ecm-slot-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 6px;
  padding: 4px 2px;
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: var(--text-muted);
  cursor: pointer;
}

.ecm-slot-time { color: var(--heading-color); }
.ecm-slot-count { margin-left: auto; font-weight: 600; text-transform: none; letter-spacing: 0; }

.ecm-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
  padding: 10px 12px;
  border: 1px solid var(--border-color);
  border-radius: 10px;
  background: var(--card-bg, #fff);
  cursor: pointer;
  transition: border-color 0.12s, background 0.12s;
}

.ecm-row:hover { border-color: var(--blue-300, #93c5fd); }
.ecm-row.is-picked { border-color: var(--blue-500, #3b82f6); background: var(--bg-blue, #eff6ff); }
.ecm-row.is-ended { cursor: default; opacity: 0.75; }
.ecm-row.is-ended:hover { border-color: var(--border-color); }

.ecm-row input[type='checkbox'],
.ecm-slot-head input[type='checkbox'] { width: 17px; height: 17px; flex: none; accent-color: var(--blue-600, #2563eb); }

.ecm-gender {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  font-size: 15px;
}

.ecm-gender.is-boys { background: var(--bg-blue, #dbeafe); color: var(--blue-600, #2563eb); }
.ecm-gender.is-girls { background: var(--bg-pink, #fce7f3); color: var(--pink-600, #db2777); }

.ecm-row-main { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.ecm-row-title { font-size: 13.5px; font-weight: 600; color: var(--heading-color); }
.ecm-row-sub { font-size: 12px; color: var(--text-muted); }

.ecm-status {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--gray-100, #f3f4f6);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-muted);
  white-space: nowrap;
}

.ecm-status.is-running { background: var(--bg-orange, #ffedd5); color: var(--text-on-orange, #c2410c); }
.ecm-status.is-ended { background: var(--bg-green, #dcfce7); color: var(--text-on-green, #15803d); }
.ecm-status.is-extended { background: var(--bg-purple, #ede9fe); color: var(--text-on-purple, #6d28d9); }
.ecm-extend { flex: none; white-space: nowrap; text-decoration: none; }
.ecm-extend:disabled { opacity: 0.5; cursor: default; }

.ecm-link {
  padding: 0;
  border: 0;
  background: none;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--blue-600, #2563eb);
  text-decoration: underline;
  cursor: pointer;
}

.ecm-error,
.ecm-done {
  margin: 0 20px 10px;
  padding: 9px 11px;
  font-size: 12.5px;
  border-radius: 8px;
}

.ecm-error { background: var(--bg-red, #fee2e2); color: var(--text-on-red, #b91c1c); }
.ecm-done { background: var(--bg-green, #dcfce7); color: var(--text-on-green, #15803d); }

.ecm-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px 16px;
  border-top: 1px solid var(--border-color);
}

.ecm-spacer { flex: 1; }

.ecm-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 16px;
  border: 1px solid var(--border-color);
  border-radius: 8px;
  background: var(--card-bg, #fff);
  font-size: 13px;
  font-weight: 600;
  color: var(--text-color);
  white-space: nowrap;
  cursor: pointer;
}

.ecm-btn:disabled { opacity: 0.55; cursor: not-allowed; }
.ecm-btn-ghost { border-color: transparent; color: var(--blue-600, #2563eb); }
.ecm-btn-danger { background: var(--red-600, #dc2626); border-color: var(--red-600, #dc2626); color: #fff; }
.ecm-btn-danger.is-confirm { background: var(--red-700, #b91c1c); box-shadow: 0 0 0 3px var(--bg-red, #fee2e2); }

@media (max-width: 576px) {
  .ecm-backdrop { align-items: flex-end; padding: 0; }
  .ecm-modal { max-width: none; max-height: 92vh; border-radius: 16px 16px 0 0; }
  .ecm-toggle { margin-left: 0; }
  .ecm-select { flex: 1; }
  .ecm-status { font-size: 11px; padding: 3px 7px; }
  .ecm-actions { flex-wrap: wrap; }
  .ecm-btn-danger { flex: 1 1 100%; justify-content: center; order: 3; }
}
</style>
