<template>
  <div class="pcw-manager hw-manager">
    <!-- Give / edit homework -->
    <section class="pcw-card hw-form" :class="{ 'is-editing': form.name }">
      <h3 class="hw-form-title">
        <i class="fa" :class="form.name ? 'fa-pencil' : 'fa-book'"></i>
        {{ form.name ? 'Edit Homework' : 'Give Homework' }}
        <button v-if="form.name" type="button" class="hw-link" @click="resetForm">Cancel edit</button>
      </h3>

      <div class="hw-step-label">Allocate to</div>
      <div class="hw-grid">
        <div class="pcw-field">
          <label><i class="fa fa-graduation-cap"></i> Standard <span class="hw-req">*</span></label>
          <select class="form-control" v-model="form.standard">
            <option value="">Select Standard</option>
            <option v-for="s in standards" :key="s.name" :value="s.name">{{ s.name }}</option>
          </select>
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-users"></i> Batch</label>
          <select class="form-control" v-model="form.batch">
            <option value="">All Batches</option>
            <option v-for="b in batches" :key="b.name" :value="b.name">{{ b.name }}</option>
          </select>
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-venus-mars"></i> Gender</label>
          <div class="hw-seg">
            <button
              v-for="g in GENDERS"
              :key="g"
              type="button"
              :class="{ 'is-active': form.gender === g }"
              @click="form.gender = g"
            >
              {{ g }}
            </button>
          </div>
        </div>
      </div>
      <div class="hw-reach" :class="{ 'is-zero': form.standard && reach === 0 }">
        <template v-if="!form.standard">Pick a standard to see how many students get this homework.</template>
        <template v-else-if="reach === null"><i class="fa fa-spinner fa-spin"></i> Counting students…</template>
        <template v-else>
          <i class="fa fa-user"></i>
          <b>{{ reach }}</b> active {{ reach === 1 ? 'student' : 'students' }} ·
          {{ form.standard }} · {{ form.batch ? `Batch ${form.batch}` : 'All batches' }} ·
          {{ form.gender === 'All' ? 'Boys & Girls' : form.gender }}
        </template>
      </div>

      <div class="hw-step-label">Homework</div>
      <div class="hw-grid">
        <div class="pcw-field">
          <label><i class="fa fa-calendar"></i> Homework Date <span class="hw-req">*</span></label>
          <input type="date" class="form-control" v-model="form.homework_date" />
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-calendar-check-o"></i> Due Date</label>
          <input type="date" class="form-control" v-model="form.due_date" :min="form.homework_date" />
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-flask"></i> Subject</label>
          <select class="form-control" v-model="form.subject">
            <option value="">—</option>
            <option v-for="s in subjects" :key="s.name" :value="s.name">{{ s.name }}</option>
          </select>
        </div>
      </div>
      <div class="pcw-field hw-full">
        <label><i class="fa fa-header"></i> Title <span class="hw-req">*</span></label>
        <input
          type="text"
          class="form-control"
          v-model="form.title"
          maxlength="140"
          placeholder="e.g. Exercise 4.2, sums 1 to 10"
        />
      </div>
      <div class="pcw-field hw-full">
        <label><i class="fa fa-align-left"></i> Homework Details</label>
        <textarea
          class="form-control"
          rows="3"
          v-model="form.description"
          placeholder="What exactly the students should do. Parents see this in the app."
        ></textarea>
      </div>

      <p v-if="formError" class="hw-error"><i class="fa fa-exclamation-circle"></i> {{ formError }}</p>
      <p v-if="savedMsg" class="hw-saved"><i class="fa fa-check-circle"></i> {{ savedMsg }}</p>

      <div class="hw-actions">
        <button type="button" class="hw-btn hw-btn-primary" :disabled="saving" @click="save">
          <i class="fa" :class="saving ? 'fa-spinner fa-spin' : 'fa-paper-plane'"></i>
          {{ form.name ? 'Update Homework' : 'Give Homework' }}
        </button>
      </div>
    </section>

    <!-- Homework given -->
    <div class="pcw-panel">
      <div class="pcw-panel-filters">
        <div class="pcw-field">
          <label><i class="fa fa-calendar"></i> From</label>
          <input type="date" class="form-control" v-model="filters.from_date" />
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-calendar"></i> To</label>
          <input type="date" class="form-control" v-model="filters.to_date" />
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-graduation-cap"></i> Standard</label>
          <select class="form-control" v-model="filters.standard">
            <option value="">All Standards</option>
            <option v-for="s in standards" :key="s.name" :value="s.name">{{ s.name }}</option>
          </select>
        </div>
        <div class="pcw-field">
          <label><i class="fa fa-users"></i> Batch</label>
          <select class="form-control" v-model="filters.batch">
            <option value="">All Batches</option>
            <option v-for="b in batches" :key="b.name" :value="b.name">{{ b.name }}</option>
          </select>
        </div>
      </div>
    </div>

    <div class="pcw-toolbar">
      <div class="hw-list-title">Homework given · {{ list.length }}</div>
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
      <div v-if="!list.length" class="pcw-empty-state">
        <div class="pcw-empty-icon"><i class="fa fa-book"></i></div>
        <h4>No homework</h4>
        <p>No homework was given in these dates.</p>
      </div>

      <article v-for="h in list" :key="h.name" class="pcw-card hw-card">
        <div class="hw-card-head">
          <span v-if="h.subject" class="hw-subject">{{ h.subject }}</span>
          <span class="hw-card-title">{{ h.title }}</span>
          <span class="hw-card-tools">
            <button type="button" class="hw-icon-btn" title="Edit" @click="edit(h)">
              <i class="fa fa-pencil"></i>
            </button>
            <button type="button" class="hw-icon-btn is-danger" title="Delete" @click="remove(h)">
              <i class="fa fa-trash"></i>
            </button>
          </span>
        </div>
        <p v-if="h.description" class="hw-desc">{{ h.description }}</p>
        <div class="pcw-meta hw-meta">
          <span><i class="fa fa-calendar"></i> {{ formatDate(h.homework_date) }}</span>
          <span v-if="h.due_date"><i class="fa fa-flag-checkered"></i> Due {{ formatDate(h.due_date) }}</span>
          <span class="hw-chip">{{ h.standard }}</span>
          <span class="hw-chip">{{ h.batch ? `Batch ${h.batch}` : 'All batches' }}</span>
          <span class="hw-chip">{{ h.gender === 'All' ? 'Boys & Girls' : h.gender }}</span>
          <span><i class="fa fa-user"></i> {{ h.student_count || 0 }} students</span>
          <span v-if="h.assigned_by_name" class="hw-by">by {{ h.assigned_by_name }}</span>
        </div>
      </article>
    </template>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, watch } from 'vue'
import { createResource } from 'frappe-ui'

const GENDERS = ['All', 'Boys', 'Girls']
const API = 'bb_tution_management.bb_academy.homework'

function isoDate(d) {
  const off = d.getTimezoneOffset()
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 10)
}
const todayStr = () => isoDate(new Date())
const daysAgo = (n) => isoDate(new Date(Date.now() - n * 86400000))

const standards = ref([])
const batches = ref([])
const subjects = ref([])

// After a save the allocation is kept: staff usually give several subjects to the same group.
const blankForm = (keep = {}) => ({
  name: null,
  standard: keep.standard || '',
  batch: keep.batch || '',
  gender: keep.gender || 'All',
  subject: '',
  homework_date: todayStr(),
  due_date: '',
  title: '',
  description: '',
})
const form = reactive(blankForm())

const reach = ref(null)
const saving = ref(false)
const formError = ref('')
const savedMsg = ref('')

const filters = reactive({ from_date: daysAgo(6), to_date: todayStr(), standard: '', batch: '' })
const list = ref([])
const loading = ref(false)

const optionsResource = () => createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const listResource = createResource({ url: `${API}.get_homework_list` })
const countResource = createResource({ url: `${API}.get_student_count` })
const saveResource = createResource({ url: `${API}.save_homework` })
const deleteResource = createResource({ url: `${API}.delete_homework` })

function errText(e, fallback) {
  return e?.messages?.[0] || e?.message || fallback
}

let countSeq = 0
async function refreshCount() {
  if (!form.standard) {
    reach.value = null
    return
  }
  const seq = ++countSeq
  reach.value = null
  try {
    const res = await countResource.submit({
      standard: form.standard,
      batch: form.batch || null,
      gender: form.gender,
    })
    if (seq === countSeq) reach.value = res?.count ?? 0
  } catch (e) {
    if (seq === countSeq) reach.value = 0
  }
}
watch(() => [form.standard, form.batch, form.gender], refreshCount)

function resetForm() {
  Object.assign(form, blankForm(form))
  formError.value = ''
}

async function save() {
  formError.value = ''
  savedMsg.value = ''
  if (!form.standard) return (formError.value = 'Pick a standard.')
  if (!form.title.trim()) return (formError.value = 'Enter a title for the homework.')
  if (!form.homework_date) return (formError.value = 'Pick the homework date.')
  if (form.due_date && form.due_date < form.homework_date)
    return (formError.value = 'Due date cannot be before the homework date.')

  saving.value = true
  try {
    const wasEdit = !!form.name
    const res = await saveResource.submit({ data: JSON.stringify({ ...form }) })
    savedMsg.value = `${wasEdit ? 'Updated' : 'Homework given to'} ${res?.student_count ?? 0} students.`
    resetForm()
    setTimeout(() => (savedMsg.value = ''), 4000)
    await load()
  } catch (e) {
    formError.value = errText(e, 'Failed to save the homework')
  } finally {
    saving.value = false
  }
}

function edit(h) {
  Object.assign(form, {
    name: h.name,
    standard: h.standard || '',
    batch: h.batch || '',
    gender: h.gender || 'All',
    subject: h.subject || '',
    homework_date: h.homework_date || todayStr(),
    due_date: h.due_date || '',
    title: h.title || '',
    description: h.description || '',
  })
  formError.value = ''
  savedMsg.value = ''
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function remove(h) {
  if (!window.confirm(`Delete the homework "${h.title}"? Parents will no longer see it in the app.`)) return
  try {
    await deleteResource.submit({ name: h.name })
    if (form.name === h.name) resetForm()
    await load()
  } catch (e) {
    window.alert(errText(e, 'Failed to delete the homework'))
  }
}

async function load() {
  loading.value = true
  try {
    const res = await listResource.submit({
      from_date: filters.from_date || null,
      to_date: filters.to_date || null,
      standard: filters.standard || null,
      batch: filters.batch || null,
    })
    list.value = res?.homework || []
  } catch (e) {
    list.value = []
    console.error('Failed to load homework', e)
  } finally {
    loading.value = false
  }
}
watch(() => [filters.from_date, filters.to_date, filters.standard, filters.batch], load)

function formatDate(value) {
  if (!value) return '—'
  const d = new Date(`${value}T00:00:00`)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' })
}

onMounted(async () => {
  const [s, b, sub] = await Promise.all([
    optionsResource().submit({ doctype: 'Standard' }),
    optionsResource().submit({ doctype: 'Batch' }),
    optionsResource().submit({ doctype: 'Subject' }).catch(() => []),
  ])
  standards.value = s || []
  batches.value = b || []
  subjects.value = sub || []
  await load()
})
</script>

<style src="../pending-calls.css"></style>
<style>
.hw-form { border-left: 4px solid var(--blue-500, #3b82f6); }
.hw-form.is-editing { border-left-color: var(--orange-500, #f97316); }
.hw-form-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 700;
  color: var(--heading-color, var(--text-color));
}
.hw-link {
  margin-left: auto;
  background: none;
  border: none;
  color: var(--blue-600, #2563eb);
  font-size: 13px;
  cursor: pointer;
}
.hw-step-label {
  margin: 14px 0 8px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--text-muted);
}
.hw-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
.hw-full { margin-top: 12px; }
.hw-req { color: var(--red-500, #ef4444); }
.hw-seg {
  display: flex;
  border: 1px solid var(--border-color);
  border-radius: 8px;
  overflow: hidden;
}
.hw-seg button {
  flex: 1;
  padding: 7px 0;
  border: none;
  background: var(--card-bg, #fff);
  font-size: 13px;
  cursor: pointer;
  color: var(--text-color);
}
.hw-seg button + button { border-left: 1px solid var(--border-color); }
.hw-seg button.is-active { background: var(--blue-500, #3b82f6); color: #fff; font-weight: 600; }
.hw-reach {
  margin-top: 10px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--blue-50, #eff6ff);
  color: var(--blue-700, #1d4ed8);
  font-size: 13px;
}
.hw-reach.is-zero { background: var(--yellow-50, #fefce8); color: var(--yellow-700, #a16207); }
.hw-error { margin: 12px 0 0; color: var(--red-600, #dc2626); font-size: 13px; }
.hw-saved { margin: 12px 0 0; color: var(--green-600, #16a34a); font-size: 13px; }
.hw-actions { display: flex; justify-content: flex-end; margin-top: 14px; }
.hw-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 18px;
  border-radius: 8px;
  border: none;
  font-weight: 600;
  font-size: 14px;
  cursor: pointer;
}
.hw-btn-primary { background: var(--blue-600, #2563eb); color: #fff; }
.hw-btn:disabled { opacity: 0.6; cursor: default; }
.hw-list-title { font-weight: 700; font-size: 14px; color: var(--text-color); }
.hw-card { border-left: 4px solid var(--green-400, #4ade80); }
.hw-card-head { display: flex; align-items: center; gap: 8px; }
.hw-card-title { font-weight: 700; font-size: 15px; color: var(--text-color); }
.hw-subject {
  padding: 2px 8px;
  border-radius: 10px;
  background: var(--purple-50, #faf5ff);
  color: var(--purple-700, #7e22ce);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}
.hw-card-tools { margin-left: auto; display: flex; gap: 4px; }
.hw-icon-btn {
  width: 30px;
  height: 30px;
  border-radius: 6px;
  border: 1px solid var(--border-color);
  background: var(--card-bg, #fff);
  color: var(--text-muted);
  cursor: pointer;
}
.hw-icon-btn.is-danger:hover { color: var(--red-600, #dc2626); border-color: var(--red-300, #fca5a5); }
.hw-desc { margin: 8px 0 0; font-size: 13px; white-space: pre-wrap; color: var(--text-color); }
.hw-meta { display: flex; flex-wrap: wrap; gap: 6px 12px; margin-top: 10px; align-items: center; }
.hw-chip {
  padding: 1px 8px;
  border-radius: 10px;
  background: var(--gray-100, #f3f4f6);
  font-size: 11.5px;
  font-weight: 600;
}
.hw-by { color: var(--text-muted); }
@media (max-width: 640px) {
  .hw-grid { grid-template-columns: 1fr; }
}
</style>
