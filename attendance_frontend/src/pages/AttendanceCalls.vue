<template>
  <div class="pcw-manager acw-manager">
    <!-- Control panel -->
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
        <div class="pcw-field">
          <label><i class="fa fa-venus-mars"></i> Gender</label>
          <select class="form-control" v-model="gender">
            <option value="">All</option>
            <option value="Boys">Boys</option>
            <option value="Girls">Girls</option>
          </select>
        </div>
        <div v-if="view === 'history'" class="pcw-field">
          <label><i class="fa fa-calendar"></i> Month</label>
          <input type="month" class="form-control" v-model="month" />
        </div>
      </div>

      <div class="pcw-panel-view">
        <button
          type="button"
          class="pcw-seg"
          :class="{ 'is-active': view === 'pending' }"
          @click="view = 'pending'"
        >
          <i class="fa fa-phone"></i> Pending
        </button>
        <button
          type="button"
          class="pcw-seg"
          :class="{ 'is-active': view === 'history' }"
          @click="view = 'history'"
        >
          <i class="fa fa-check-circle"></i> Closed
        </button>
      </div>
    </div>

    <!-- Priority summary: how many students are owed a call at each priority.
         A tap narrows the list to exactly those students. -->
    <div v-if="view === 'pending'" class="pcw-kpi-grid">
      <button
        v-for="k in kpis"
        :key="k.key"
        type="button"
        class="pcw-kpi"
        :class="[k.cls, { 'is-active': priorityFilter === k.priority }]"
        :title="k.title"
        @click="togglePriority(k.priority)"
      >
        <span class="pcw-kpi-label">{{ k.label }}</span>
        <span class="pcw-kpi-value">{{ k.value }}</span>
      </button>
    </div>

    <!-- Absent-day bands: Absent days only (Late not counted). A tap narrows
         the list to the students in that band. -->
    <div v-if="view === 'pending'" class="acw-absent-grid">
      <button
        v-for="b in absentCards"
        :key="b.key"
        type="button"
        class="pcw-kpi acw-absent-card"
        :class="[b.cls, { 'is-active': absentFilter === b.key }]"
        :title="`Show only students with ${b.range} Absent days this month`"
        @click="toggleAbsent(b.key)"
      >
        <span class="pcw-kpi-label"><i class="fa fa-user-times"></i> {{ b.label }}</span>
        <span class="pcw-kpi-value">{{ b.value }}</span>
        <span class="acw-absent-sub">{{ b.range }} days</span>
      </button>
    </div>

    <p v-if="view === 'pending' && monthStart" class="pcw-rule">
      <i class="fa fa-info-circle"></i>
      Absent and Late days in <b>{{ monthLabel(monthStart) }}</b>:
      <template v-for="(p, i) in priorityRanges" :key="p.label">
        <b>{{ p.range }}</b> {{ p.label }}<template v-if="i < priorityRanges.length - 1"> · </template>
      </template>.
      Logging the call removes the student until they reach the next priority; the count starts
      again on the 1st of the month.
    </p>

    <!-- Toolbar -->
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
      <span v-if="view === 'pending' && absentFilter" class="pcw-filter-chip">
        <span>Showing <strong>{{ absentLabel(absentFilter) }}</strong></span>
        <button type="button" title="Clear filter" @click="absentFilter = null">
          <i class="fa fa-times"></i>
        </button>
      </span>
      <span v-if="view === 'pending' && priorityFilter" class="pcw-filter-chip">
        <span>Showing <strong>{{ priorityFilter }}</strong></span>
        <button type="button" title="Clear filter" @click="priorityFilter = null">
          <i class="fa fa-times"></i>
        </button>
      </span>
      <button type="button" class="pcw-refresh-btn" :disabled="loading" @click="load">
        <i class="fa" :class="loading ? 'fa-spinner fa-spin' : 'fa-refresh'"></i>
        <span>Refresh</span>
      </button>
    </div>

    <!-- Skeletons -->
    <template v-if="loading">
      <div v-for="i in 3" :key="`sk${i}`" class="pcw-card">
        <div class="pcw-skeleton-bar" style="width: 45%"></div>
        <div class="pcw-skeleton-bar" style="width: 75%"></div>
        <div class="pcw-skeleton-bar" style="width: 60%"></div>
      </div>
    </template>

    <!-- ================= Pending ================= -->
    <template v-else-if="view === 'pending'">
      <div v-if="!visibleRecords.length" class="pcw-empty-state">
        <div class="pcw-empty-icon"><i class="fa" :class="emptyState.icon"></i></div>
        <h4>{{ emptyState.title }}</h4>
        <p>{{ emptyState.text }}</p>
      </div>

      <article
        v-for="r in visibleRecords"
        :key="r.student"
        class="pcw-card"
        :class="`acw-level-${r.level}`"
      >
        <header class="pcw-card-head">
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
              <i
                v-if="r.gender"
                class="fa pcw-gender-icon"
                :class="r.gender === 'Girls' ? 'fa-female pcw-gender-female' : 'fa-male pcw-gender-male'"
                :title="r.gender"
              ></i>
            </div>

            <div class="pcw-meta">
              <span class="pcw-meta-id">{{ r.student }}</span>
              <template v-if="r.standard"><span class="pcw-meta-dot">·</span>{{ r.standard }}</template>
              <template v-if="r.batch"><span class="pcw-meta-dot">·</span>{{ r.batch }}</template>
            </div>

            <div class="pcw-badges">
              <span v-if="r.priority" class="acw-priority" :class="`acw-level-${r.level}`">
                <i class="fa fa-flag"></i> {{ r.priority }}
              </span>
              <span
                v-if="r.meeting_required"
                class="pcw-meeting-tag"
                :class="{ 'is-done': r.meeting_complete }"
                :title="`${MEETING_THRESHOLD} or more Absent / Late days: the parents must meet the staff`"
              >
                <i class="fa fa-handshake-o"></i>
                {{ r.meeting_complete ? 'Meeting done' : 'Parent meeting due' }}
              </span>
              <span
                v-if="r.long_absent_days"
                class="pcw-long-absent-tag"
                :title="`Absent ${r.long_absent_days} days in a row since ${prettyDate(r.long_absent_since, true)}: disable this student`"
              >
                <i class="fa fa-user-times"></i> Long Absent · {{ r.long_absent_days }} days — disable
              </span>
              <router-link
                v-if="r.open_complaints"
                class="pcw-complaint-tag"
                :to="{ name: 'ComplaintCalls' }"
                title="Open complaint — solve it on Complaint Calls before closing"
              >
                <i class="fa fa-bullhorn"></i> Complaint open
              </router-link>
              <span class="pcw-wait-badge" :title="`${r.priority || 'Waiting'} since ${prettyDate(r.due_since, true)}`">
                <i class="fa fa-clock-o"></i> {{ waitingText(r.days_pending) }}
              </span>
              <span v-if="r.not_attended" class="pcw-not-attended-badge" title="Calls this month nobody picked up">
                <i class="fa fa-phone-square"></i> Not attended {{ r.not_attended }}×
              </span>
              <span v-if="r.last_call" class="pcw-last-call">
                {{ r.last_call.call_status === 'Closed' ? 'Closed' : 'Last call' }}
                {{ formatDateTime(r.last_call.called_on) }}
                <template v-if="r.called_priority"> · {{ r.called_priority }}</template>
              </span>
            </div>

            <div v-if="r.missed.length" class="pcw-badges">
              <span
                v-for="m in r.missed"
                :key="m.from"
                class="pcw-missed-tag"
                :title="`The count reached ${m.from} (${m.label}) and went past it with no call home`"
              >
                <i class="fa fa-exclamation-triangle"></i> Missed call at {{ m.from }} ({{ m.label }})
              </span>
            </div>

            <div v-if="r.phones.length" class="pcw-phones">
              <a
                v-for="p in r.phones"
                :key="p.label"
                class="pcw-phone"
                :href="`tel:${p.number}`"
                :title="`Call ${p.label}`"
              >
                <i class="fa fa-phone"></i>
                <span>{{ p.label }}{{ parentName(r, p.label) ? ` (${parentName(r, p.label)})` : '' }}</span>
                <b>{{ p.number }}</b>
              </a>
            </div>
            <div v-else class="pcw-no-phone">
              <i class="fa fa-exclamation-circle"></i> No phone number on the student record.
            </div>
          </div>
        </header>

        <!-- This month's count -->
        <div class="pcw-tally">
          <span class="pcw-tally-chip is-due">This month <b>{{ r.count }}</b></span>
          <span class="pcw-tally-chip">Absent <b>{{ r.absent }}</b></span>
          <span class="pcw-tally-chip">Late <b>{{ r.late }}</b></span>
          <button type="button" class="pcw-link-btn" @click="toggleDetail(r)">
            <i class="fa" :class="expanded.has(r.student) ? 'fa-chevron-up' : 'fa-chevron-down'"></i>
            {{ expanded.has(r.student) ? 'Hide' : 'View' }} days
          </button>
        </div>

        <div v-if="expanded.has(r.student)" class="pcw-detail">
          <div v-if="detailLoading === r.student" class="pcw-detail-empty">Loading…</div>
          <table v-else-if="(details[r.student] || []).length" class="pcw-detail-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Status</th>
                <th>Remarks</th>
                <th>Informed</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="d in details[r.student]" :key="d.reference_name">
                <tr>
                  <td class="pcw-nowrap">{{ prettyDate(d.date) }}</td>
                  <td><span class="pcw-result-badge" :data-result="d.status">{{ d.status }}</span></td>
                  <td class="pcw-detail-what">{{ d.remarks || '' }}</td>
                  <td class="pcw-detail-what">{{ d.called ? 'Yes' : '—' }}</td>
                </tr>
                <!-- What the batch did that day: what this student missed. -->
                <tr v-if="d.missed" class="acw-missed-row">
                  <td colspan="4">
                    <div class="acw-missed">
                      <span class="acw-missed-head">
                        <i class="fa fa-calendar-check-o"></i>
                        {{ d.status === 'Late' ? 'Batch had' : 'Missed' }}
                        <template v-if="d.batch"> · {{ d.batch }}</template>
                      </span>
                      <template v-if="realSessions(d).length">
                        <span
                          v-for="m in realSessions(d)"
                          :key="m.name"
                          class="acw-missed-item"
                          :data-category="m.category"
                        >
                          <b class="acw-missed-cat">{{ m.category }}</b>
                          <template v-if="(m.blocks || []).length">
                            <span v-for="(blk, bi) in m.blocks" :key="bi" class="acw-missed-block">
                              <span v-if="blk.subject" class="acw-missed-field">
                                <em>Subject</em> {{ blk.subject }}
                              </span>
                              <span v-if="blk.lessons.length" class="acw-missed-field">
                                <em>Lesson</em> {{ blk.lessons.join(', ') }}
                              </span>
                              <span v-if="blk.portions.length" class="acw-missed-field">
                                <em>Portion</em> {{ blk.portions.join(', ') }}
                              </span>
                            </span>
                          </template>
                          <span v-else-if="m.topic">{{ m.topic }}</span>
                          <span v-if="m.category === 'Test' && m.total_marks" class="acw-missed-marks">
                            ({{ m.total_marks }} marks)
                          </span>
                        </span>
                      </template>
                      <span v-else class="acw-missed-none">
                        No Study, Test or Class was recorded for the batch that day.
                      </span>
                    </div>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
          <p v-else class="pcw-detail-empty">No Absent or Late days this month.</p>
        </div>

        <div class="pcw-actions">
          <template v-if="r.call_due !== false">
            <button type="button" class="pcw-btn pcw-btn-primary" @click="openCall(r)">
              <i class="fa fa-phone"></i> Log Call
            </button>
            <button type="button" class="pcw-btn pcw-btn-warn" @click="openOutcome('not_attended', r)">
              <i class="fa fa-phone-square"></i> Not Attended
            </button>
          </template>
          <button
            v-if="r.meeting_required"
            type="button"
            class="pcw-btn"
            :class="r.meeting_complete ? 'pcw-btn-done' : 'pcw-btn-primary'"
            @click="openMeeting(r)"
          >
            <i class="fa fa-handshake-o"></i>
            {{ r.meeting?.meeting_done ? 'Edit Meeting' : 'Parent Meeting' }}
          </button>
          <button
            v-if="r.call_due !== false"
            type="button"
            class="pcw-btn pcw-btn-close"
            :disabled="!!closeBlocker(r)"
            :title="closeBlocker(r) || 'Close without a call'"
            @click="openOutcome('close', r)"
          >
            <i class="fa fa-check"></i> Close
          </button>
        </div>

        <!-- A parent's complaint: the card stays until it is solved on Complaint Calls. -->
        <div class="pcw-complaint-row">
          <button type="button" class="pcw-btn pcw-btn-complaint" @click="openComplaint(r)">
            <i class="fa fa-bullhorn"></i> Complaint
          </button>
        </div>
      </article>
    </template>

    <!-- ================= History ================= -->
    <template v-else>
      <div v-if="!visibleCalls.length" class="pcw-empty-state">
        <div class="pcw-empty-icon"><i class="fa fa-history"></i></div>
        <h4>No calls logged</h4>
        <p>No attendance call was logged in this month with these filters.</p>
      </div>

      <article v-for="c in visibleCalls" :key="c.name" class="pcw-card pcw-card-history">
        <header class="pcw-history-head">
          <div>
            <router-link
              class="pcw-name"
              :to="{ name: 'StudentProfile', query: { student: c.student } }"
            >
              {{ c.student_name }}
            </router-link>
            <div class="pcw-meta">
              <span class="pcw-meta-id">{{ c.student }}</span>
              <template v-if="c.standard"><span class="pcw-meta-dot">·</span>{{ c.standard }}</template>
              <template v-if="c.batch"><span class="pcw-meta-dot">·</span>{{ c.batch }}</template>
            </div>
          </div>
          <span class="pcw-history-when">{{ formatDateTime(c.called_on) }}</span>
        </header>
        <div class="pcw-done-row">
          <template v-if="c.call_status === 'Not Attended'">
            <i class="fa fa-phone-square"></i>
            <span>
              <span class="pcw-status-tag is-not-attended">Not Attended</span>
              <b>{{ c.called_by }}</b> called
              <template v-if="c.spoken_to"> <b>{{ c.spoken_to }}</b></template>, nobody picked up
            </span>
          </template>
          <template v-else-if="c.call_status === 'Closed'">
            <i class="fa fa-check"></i>
            <span>
              <span class="pcw-status-tag is-closed">Closed</span>
              without a call<template v-if="c.closed_by"> by <b>{{ c.closed_by }}</b></template>
            </span>
          </template>
          <template v-else>
            <i class="fa fa-phone"></i>
            <span>
              <b>{{ c.called_by }}</b> spoke to <b>{{ c.spoken_to }}</b>
              <template v-if="c.spoken_to_name"> ({{ c.spoken_to_name }})</template>
            </span>
          </template>
        </div>
        <div v-if="c.call_status !== 'Not Attended'" class="pcw-tally pcw-tally-flat">
          <span v-if="c.priority" class="acw-priority" :class="`acw-level-${levelOf(c.priority)}`">
            <i class="fa fa-flag"></i> {{ c.priority }}
          </span>
          <span class="pcw-tally-chip">Month count <b>{{ c.count }}</b></span>
          <span v-if="c.absent" class="pcw-tally-chip">Absent <b>{{ c.absent }}</b></span>
          <span v-if="c.late" class="pcw-tally-chip">Late <b>{{ c.late }}</b></span>
        </div>
        <div v-if="c.call_notes" class="pcw-done-notes">“{{ c.call_notes }}”</div>
      </article>
    </template>

    <CallOutcomeModal
      :open="outcome.open"
      :mode="outcome.mode"
      :record="outcome.record"
      call-for="Attendance"
      close-module="attendance_calls"
      close-hint="Takes the student off the list without a call. Like a call, they come back only on reaching the next priority."
      :staff-list="staffList"
      @close="outcome.open = false"
      @saved="onOutcomeSaved"
    />

    <ComplaintModal
      :open="complaint.open"
      :record="complaint.record"
      complaint-for="Attendance"
      :staff-list="staffList"
      @close="complaint.open = false"
      @saved="onComplaintSaved"
    />

    <!-- Parent meeting modal -->
    <div v-if="meetModal.open" class="pcw-modal-backdrop" @click.self="meetModal.open = false">
      <div class="pcw-modal">
        <h3><i class="fa fa-handshake-o"></i> Parent Meeting — {{ meetModal.record?.student_name }}</h3>
        <p class="pcw-modal-hint">
          {{ meetModal.record?.count }} Absent / Late days this month. The parents must be informed,
          must meet the staff, and a photo of the meeting must be uploaded.
        </p>

        <label class="pcw-check">
          <input type="checkbox" v-model="meetModal.parents_informed" />
          <span>Parents have been informed</span>
        </label>
        <label class="pcw-check">
          <input type="checkbox" v-model="meetModal.meeting_done" />
          <span>Parents met the staff</span>
        </label>

        <template v-if="meetModal.meeting_done">
          <label class="pcw-modal-label">Which staff did they meet? <span class="pcw-req">*</span></label>
          <select class="form-control" v-model="meetModal.met_staff">
            <option value="">Select staff</option>
            <option v-for="s in staffList" :key="s.name" :value="s.name">{{ s.name }}</option>
          </select>

          <label class="pcw-modal-label">Meeting time</label>
          <input type="datetime-local" class="form-control" v-model="meetModal.meeting_on" />

          <label class="pcw-modal-label">What was discussed?</label>
          <textarea class="form-control" rows="3" v-model="meetModal.meeting_notes"></textarea>

          <label class="pcw-modal-label">Meeting photo <span class="pcw-req">*</span></label>
          <div class="pcw-photo-row">
            <img v-if="meetModal.photo" class="pcw-photo-preview" :src="meetModal.photo" alt="Meeting photo" />
            <label class="pcw-upload-btn">
              <i class="fa" :class="meetModal.uploading ? 'fa-spinner fa-spin' : 'fa-camera'"></i>
              <span>{{ meetModal.photo ? 'Replace photo' : 'Take / upload photo' }}</span>
              <input
                type="file"
                accept="image/*"
                capture="environment"
                :disabled="meetModal.uploading"
                @change="onPhotoPicked"
              />
            </label>
          </div>
        </template>

        <p v-if="meetModal.error" class="pcw-modal-error">{{ meetModal.error }}</p>
        <div class="pcw-modal-actions">
          <button class="pcw-btn-lg" @click="meetModal.open = false">Cancel</button>
          <button
            class="pcw-btn-lg pcw-btn-primary-lg"
            :disabled="!canSaveMeeting || meetModal.saving || meetModal.uploading"
            @click="saveMeeting"
          >
            {{ meetModal.saving ? 'Saving…' : 'Save Meeting' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Call modal -->
    <div v-if="callModal.open" class="pcw-modal-backdrop" @click.self="callModal.open = false">
      <div class="pcw-modal">
        <h3><i class="fa fa-phone"></i> Call Home — {{ callModal.record?.student_name }}</h3>
        <p class="pcw-modal-hint">
          <b>{{ callModal.record?.priority }}</b>: {{ callModal.record?.count }} Absent / Late days
          this month. After this call the student is listed again only on reaching the next priority.
        </p>

        <label class="pcw-modal-label">Whom did you speak to? <span class="pcw-req">*</span></label>
        <select class="form-control" v-model="callModal.spoken_to">
          <option value="">Select</option>
          <option v-for="o in SPOKEN_TO" :key="o" :value="o">{{ o }}</option>
        </select>

        <label class="pcw-modal-label">When was the call made?</label>
        <input type="datetime-local" class="form-control" v-model="callModal.called_on" />

        <label class="pcw-modal-label">
          Who spoke from the tuition? <span class="pcw-req">*</span>
        </label>
        <select class="form-control" v-model="callModal.called_by">
          <option value="">Select staff</option>
          <option v-for="s in staffList" :key="s.name" :value="s.name">{{ s.name }}</option>
        </select>

        <label class="pcw-modal-label">What was spoken? <span class="pcw-req">*</span></label>
        <textarea class="form-control" rows="3" v-model="callModal.call_notes"></textarea>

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

// Mirrors MEETING_THRESHOLD in bb_academy/attendance_calls.py.
const MEETING_THRESHOLD = 5

// Mirrors PRIORITIES in bb_academy/attendance_calls.py; replaced by the
// server's copy on load.
const DEFAULT_PRIORITIES = [
  { from: 3, label: 'Normal' },
  { from: 6, label: 'Important' },
  { from: 10, label: 'High Priority' },
]
// Absent days only — Late is not an absence. Each band runs up to the next.
const ABSENT_BANDS = [
  { key: 'a3', from: 3, to: 4, label: '3 Absent', cls: 'acw-absent-3' },
  { key: 'a5', from: 5, to: 9, label: '5 Absent', cls: 'acw-absent-5' },
  { key: 'a10', from: 10, to: Infinity, label: '10 Absent', cls: 'acw-absent-10' },
]
const SPOKEN_TO = ['Father', 'Mother', 'Guardian', 'Student', 'Other']

const standards = ref([])
const batches = ref([])
const staffList = ref([])

const view = ref('pending')
const standard = ref('')
const batch = ref('')
const gender = ref('')
const month = ref((serverToday.value || '').slice(0, 7))
const search = ref('')
const priorityFilter = ref(null)
// One of the Absent-day bands below, or null.
const absentFilter = ref(null)

const records = ref([])
const calls = ref([])
const priorities = ref(DEFAULT_PRIORITIES)
const monthStart = ref(null)
const loading = ref(false)
const expanded = ref(new Set())
const details = reactive({})
const detailLoading = ref(null)

const callModal = reactive({
  open: false,
  record: null,
  spoken_to: '',
  spoken_to_name: '',
  called_on: '',
  called_by: '',
  call_notes: '',
  saving: false,
  error: '',
})

// "3 – 5", "6 – 9", "10+"
const priorityRanges = computed(() =>
  priorities.value.map((p, i) => {
    const next = priorities.value[i + 1]
    return { label: p.label, range: next ? `${p.from} – ${next.from - 1}` : `${p.from}+` }
  })
)

function levelOf(label) {
  return priorities.value.findIndex((p) => p.label === label) + 1
}

function matchesSearch(row) {
  const q = search.value.trim().toLowerCase()
  if (!q) return true
  return (
    (row.student_name || '').toLowerCase().includes(q) ||
    (row.student || '').toLowerCase().includes(q)
  )
}

const searchedRecords = computed(() => records.value.filter(matchesSearch))

function inBand(r, key) {
  const band = ABSENT_BANDS.find((b) => b.key === key)
  const n = Number(r.absent) || 0
  return !!band && n >= band.from && n <= band.to
}

const visibleRecords = computed(() =>
  searchedRecords.value.filter(
    (r) =>
      (!priorityFilter.value || r.priority === priorityFilter.value) &&
      (!absentFilter.value || inBand(r, absentFilter.value))
  )
)

const absentCards = computed(() =>
  ABSENT_BANDS.map((b) => ({
    ...b,
    range: b.to === Infinity ? `${b.from}+` : `${b.from} – ${b.to}`,
    value: searchedRecords.value.filter((r) => inBand(r, b.key)).length,
  }))
)

function toggleAbsent(key) {
  absentFilter.value = absentFilter.value === key ? null : key
}

function absentLabel(key) {
  const card = absentCards.value.find((b) => b.key === key)
  return card ? `${card.label} (${card.range} days)` : key
}

// The day's real sessions; "no Test today" style rows are not something missed.
function realSessions(day) {
  return (day.missed || []).filter((m) => !m.no_session)
}

const visibleCalls = computed(() => calls.value.filter(matchesSearch))

const kpis = computed(() => {
  // Highest priority first, matching the list order.
  const levels = [...priorities.value].reverse()
  return [
    {
      key: 'total',
      priority: null,
      label: 'Students',
      cls: 'pcw-kpi-total',
      value: searchedRecords.value.length,
      title: 'Show every student waiting for a call',
    },
    ...levels.map((p) => {
      const value = searchedRecords.value.filter((r) => r.priority === p.label).length
      return {
        key: p.label,
        priority: p.label,
        label: p.label,
        cls: value ? `acw-kpi-level-${levelOf(p.label)}` : '',
        value,
        title: `Show only ${p.label} students`,
      }
    }),
  ]
})

function togglePriority(priority) {
  priorityFilter.value = !priority || priorityFilter.value === priority ? null : priority
}

const emptyState = computed(() => {
  if (absentFilter.value && searchedRecords.value.length) {
    return {
      icon: 'fa-info-circle',
      title: `No student at ${absentLabel(absentFilter.value)}`,
      text: 'No pending student is in that Absent band with these filters.',
    }
  }
  if (priorityFilter.value && searchedRecords.value.length) {
    return {
      icon: 'fa-info-circle',
      title: `No ${priorityFilter.value} calls pending`,
      text: 'No student at that priority is owed a call with these filters.',
    }
  }
  if (search.value.trim() && records.value.length) {
    return { icon: 'fa-search', title: 'No match', text: 'No pending student matches that search.' }
  }
  return {
    icon: 'fa-thumbs-o-up',
    title: 'No calls pending',
    text: `No student has reached ${priorities.value[0].from} Absent / Late days this month since their last call.`,
  }
})

const canSaveCall = computed(
  () => !!callModal.spoken_to && !!callModal.called_by && !!(callModal.call_notes || '').trim()
)

const standardsResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const batchesResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const staffResource = createResource({ url: 'bb_tution_management.bb_academy.lookups.get_options' })
const pendingResource = createResource({
  url: 'bb_tution_management.bb_academy.attendance_calls.get_pending_calls',
})
const historyResource = createResource({
  url: 'bb_tution_management.bb_academy.attendance_calls.get_call_history',
})
const detailResource = createResource({
  url: 'bb_tution_management.bb_academy.attendance_calls.get_student_days',
})
const logResource = createResource({ url: 'bb_tution_management.bb_academy.attendance_calls.log_call' })

function initials(name) {
  return (name || '')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')
}

function prettyDate(value, withYear = false) {
  if (!value) return ''
  const d = new Date(`${String(value).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleDateString(undefined, {
    day: '2-digit',
    month: 'short',
    ...(withYear ? { year: 'numeric' } : {}),
  })
}

function monthLabel(value) {
  const d = new Date(`${String(value).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
}

function formatDateTime(value) {
  if (!value) return '—'
  const d = new Date(String(value).replace(' ', 'T'))
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString(undefined, {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function waitingText(days) {
  if (days <= 0) return 'Due today'
  if (days === 1) return 'Pending 1 day'
  return `Pending ${days} days`
}

function parentName(r, label) {
  return { Father: r.father_name, Mother: r.mother_name, Guardian: r.guardian_name }[label] || ''
}

// `<input type="datetime-local">` speaks "YYYY-MM-DDTHH:MM"; Frappe stores
// "YYYY-MM-DD HH:MM:SS".
function fromInputDateTime(value) {
  if (!value) return null
  return String(value).replace('T', ' ') + ':00'
}

function nowForInput() {
  const d = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(
    d.getMinutes()
  )}`
}

function errorText(e) {
  return e?.messages?.[0] || e?.message || String(e || 'Something went wrong')
}

const filters = () => ({
  standard: standard.value || null,
  batch: batch.value || null,
  gender: gender.value || null,
})

async function load() {
  loading.value = true
  try {
    if (view.value === 'pending') {
      const res = await pendingResource.submit(filters())
      records.value = res?.records || []
      if (res?.priorities?.length) priorities.value = res.priorities
      monthStart.value = res?.month || null
      // Counts changed under the expanded rows; fetch them afresh when reopened.
      for (const key of Object.keys(details)) delete details[key]
      expanded.value = new Set()
    } else {
      const res = await historyResource.submit({ ...filters(), month: month.value || null })
      calls.value = res?.calls || []
    }
  } catch (e) {
    if (view.value === 'pending') records.value = []
    else calls.value = []
    console.error('Failed to load attendance calls', e)
  } finally {
    loading.value = false
  }
}

async function toggleDetail(record) {
  const next = new Set(expanded.value)
  if (next.has(record.student)) {
    next.delete(record.student)
    expanded.value = next
    return
  }
  next.add(record.student)
  expanded.value = next

  if (details[record.student]) return
  detailLoading.value = record.student
  try {
    const res = await detailResource.submit({ student: record.student })
    details[record.student] = res?.days || []
  } catch (e) {
    details[record.student] = []
    console.error('Failed to load attendance days', e)
  } finally {
    detailLoading.value = null
  }
}

function openCall(record) {
  Object.assign(callModal, {
    open: true,
    record,
    spoken_to: '',
    spoken_to_name: '',
    called_on: nowForInput(),
    called_by: '',
    call_notes: '',
    saving: false,
    error: '',
  })
}

// Not Attended / Close
const outcome = reactive({ open: false, mode: 'not_attended', record: null })

function openOutcome(mode, record) {
  Object.assign(outcome, { open: true, mode, record })
}

async function onOutcomeSaved() {
  outcome.open = false
  await load()
}

async function saveCall() {
  callModal.saving = true
  callModal.error = ''
  try {
    await logResource.submit({
      student: callModal.record.student,
      spoken_to: callModal.spoken_to,
      called_on: fromInputDateTime(callModal.called_on),
      called_by: callModal.called_by,
      call_notes: callModal.call_notes,
    })
    callModal.open = false
    await load()
  } catch (e) {
    callModal.error = errorText(e)
  } finally {
    callModal.saving = false
  }
}

// What still stops Close, or '' when it may go ahead.
function closeBlocker(r) {
  if (r.open_complaints) return 'Solve the complaint on Complaint Calls first'
  if (r.meeting_required && !r.meeting_complete) return 'Finish the parent meeting first'
  return ''
}

// Complaint
const complaint = reactive({ open: false, record: null })

function openComplaint(record) {
  Object.assign(complaint, { open: true, record })
}

async function onComplaintSaved() {
  complaint.open = false
  await load()
}

// Parent meeting
const meetModal = reactive({
  open: false,
  record: null,
  name: null,
  parents_informed: false,
  meeting_done: false,
  met_staff: '',
  meeting_on: '',
  meeting_notes: '',
  photo: '',
  uploading: false,
  saving: false,
  error: '',
})

const meetingResource = createResource({
  url: 'bb_tution_management.bb_academy.attendance_calls.record_meeting',
})
const attachResource = createResource({
  url: 'bb_tution_management.bb_academy.attendance_calls.attach_meeting_photo',
})

const canSaveMeeting = computed(() => {
  if (!meetModal.meeting_done) return true
  return !!meetModal.met_staff && !!meetModal.photo
})

function toInputDateTime(value) {
  if (!value) return ''
  return String(value).replace(' ', 'T').slice(0, 16)
}

function openMeeting(record) {
  const m = record.meeting || {}
  Object.assign(meetModal, {
    open: true,
    record,
    name: m.name || null,
    parents_informed: !!m.parents_informed,
    meeting_done: !!m.meeting_done,
    met_staff: m.met_staff || '',
    meeting_on: toInputDateTime(m.meeting_on) || nowForInput(),
    meeting_notes: m.meeting_notes || '',
    photo: m.meeting_photo || '',
    uploading: false,
    saving: false,
    error: '',
  })
}

function meetingPayload() {
  return {
    student: meetModal.record.student,
    parents_informed: meetModal.parents_informed ? 1 : 0,
    meeting_done: meetModal.meeting_done ? 1 : 0,
    met_staff: meetModal.met_staff || null,
    meeting_on: fromInputDateTime(meetModal.meeting_on),
    meeting_notes: meetModal.meeting_notes,
  }
}

async function onPhotoPicked(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return

  meetModal.uploading = true
  meetModal.error = ''
  try {
    // The meeting must exist before a file can be attached to it.
    const saved = await meetingResource.submit(meetingPayload())
    meetModal.name = saved?.name

    const form = new FormData()
    form.append('file', file, file.name)
    form.append('is_private', '1')
    form.append('doctype', 'Attendance Parent Meeting')
    form.append('docname', meetModal.name)
    form.append('fieldname', 'meeting_photo')

    const res = await fetch('/api/method/upload_file', {
      method: 'POST',
      headers: { Accept: 'application/json', 'X-Frappe-CSRF-Token': window.csrf_token },
      body: form,
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(data?.exception || data?._error_message || 'Upload failed')
    const fileUrl = data?.message?.file_url
    if (!fileUrl) throw new Error('Upload returned no file')

    const attached = await attachResource.submit({ name: meetModal.name, file_url: fileUrl })
    meetModal.photo = attached?.meeting_photo || fileUrl
  } catch (e) {
    meetModal.error = errorText(e)
  } finally {
    meetModal.uploading = false
  }
}

async function saveMeeting() {
  meetModal.saving = true
  meetModal.error = ''
  try {
    await meetingResource.submit(meetingPayload())
    meetModal.open = false
    await load()
  } catch (e) {
    meetModal.error = errorText(e)
  } finally {
    meetModal.saving = false
  }
}

async function loadLookups() {
  const [s, b, st] = await Promise.all([
    standardsResource.submit({ doctype: 'Standard' }),
    batchesResource.submit({ doctype: 'Batch' }),
    staffResource.submit({ doctype: 'Staff' }),
  ])
  standards.value = s || []
  batches.value = b || []
  staffList.value = st || []
}

watch([view, standard, batch, gender, month], () => {
  priorityFilter.value = null
  absentFilter.value = null
  load()
})

onMounted(async () => {
  await loadServerToday()
  if (!month.value) month.value = (serverToday.value || '').slice(0, 7)
  await loadLookups()
  await load()
})
</script>

<style src="../pending-calls.css"></style>

<style>
/* Attendance Call Works — the priority colours on top of the shared layout. */

.acw-manager { --pcw-kpi-cols: 4; }

/* Normal / Important / High Priority */
.pcw-card.acw-level-1 { border-left-color: var(--yellow-500, #eab308); }
.pcw-card.acw-level-2 { border-left-color: var(--orange-500); }
.pcw-card.acw-level-3 { border-left-color: var(--red-500); }

.acw-kpi-level-1 { border-left-color: var(--yellow-500, #eab308); }
.acw-kpi-level-2 { border-left-color: var(--orange-500); }
.acw-kpi-level-3 { border-left-color: var(--red-500); }

.acw-priority {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
}

.acw-priority.acw-level-1 {
  background: var(--bg-yellow, #fef9c3);
  color: var(--text-on-yellow, #a16207);
}

.acw-priority.acw-level-2 {
  background: var(--bg-orange, #ffedd5);
  color: var(--text-on-orange, #c2410c);
}

.acw-priority.acw-level-3 {
  background: var(--red-500, #ef4444);
  color: #fff;
}

.pcw-result-badge[data-result='Late'] {
  background: var(--bg-orange, #ffedd5);
  color: var(--text-on-orange, #c2410c);
}

/* 3 / 5 / 10 Absent */
.acw-absent-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-bottom: 10px;
}

.acw-absent-3 { border-left-color: var(--yellow-500, #eab308); }
.acw-absent-5 { border-left-color: var(--orange-500, #f97316); }
.acw-absent-10 { border-left-color: var(--red-500, #ef4444); }

.acw-absent-card .pcw-kpi-label i { margin-right: 3px; }

.acw-absent-sub {
  font-size: 10.5px;
  font-weight: 600;
  color: var(--text-muted);
}

/* What the batch did on the day the student missed */
.pcw-detail-table tr:has(+ .acw-missed-row) td { border-bottom: none; }

.acw-missed-row td {
  padding-top: 0 !important;
  border-top: none;
}

.acw-missed {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--subtle-fg, var(--gray-50));
}

.acw-missed-head {
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: var(--text-muted);
  margin-right: 2px;
}

.acw-missed-item {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 8px;
  padding: 3px 8px;
  font-size: 12px;
  color: var(--text-color);
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-left: 3px solid var(--gray-400);
  border-radius: 4px;
}

.acw-missed-item b { font-weight: 700; }

.acw-missed-block {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px 10px;
}

.acw-missed-block + .acw-missed-block {
  padding-left: 10px;
  border-left: 1px solid var(--border-color);
}

.acw-missed-field em {
  font-style: normal;
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: var(--text-muted);
  margin-right: 2px;
}
.acw-missed-item[data-category='Class'] { border-left-color: var(--blue-500, #3b82f6); }
.acw-missed-item[data-category='Study'] { border-left-color: var(--green-600, #16a34a); }
.acw-missed-item[data-category='Test'] { border-left-color: var(--purple-500, #8b5cf6); }
.acw-missed-item[data-category='H.W'] { border-left-color: var(--orange-500, #f97316); }

.acw-missed-marks { color: var(--text-muted); }

.acw-missed-none {
  font-size: 12px;
  font-style: italic;
  color: var(--text-muted);
}

@media (max-width: 767px) {
  .acw-manager .pcw-kpi-grid { grid-template-columns: repeat(2, 1fr); }
  .acw-absent-grid { gap: 8px; }
}
</style>
