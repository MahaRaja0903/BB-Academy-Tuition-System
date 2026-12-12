# Build prompt: BB Academy app (Flutter, iOS + Android)

Copy everything below the line into your AI coding tool (Claude Code, Cursor, etc.) or hand it to the app developer. It is self-contained: the backend already exists and every endpoint, field and rule below matches the live API.

---

## 1. Role and goal

You are a senior Flutter engineer. Build **"BB Academy"**, a production-ready, cross-platform mobile app for **Android and iPhone from one Flutter codebase**, to be published on the **Google Play Store and the Apple App Store**.

Parents of students at BB Academy (a tuition centre in Chennai, India) use it to:

1. Sign in with their **mobile number and a password** the academy office gives them, and change that password any time.
2. See **all their children under one login**. Brothers and sisters at the academy share the parent's number, so the app shows a child switcher.
3. Tap **"Reached Home"** every evening after tuition ends, so the academy knows the child got home safely.
4. Set their **home location** on a map, which the Reached Home tap is checked against.
5. See each child's **profile, attendance, performance, tests, behaviour, discipline and fees**, including pending fees, and **download fee receipts as PDF**.

The backend is a Frappe (Python) server. Do **not** build or change any backend. Build only the Flutter app against the API in section 6.

Quality bar: the app must feel like a polished, shipped product. It must be fast on budget Android phones (2 to 3 GB RAM, Android 8+), look native on iPhone, and be clear for parents who may not be tech-savvy.

---

## 2. Tech stack (use exactly these unless a package is broken)

- **Flutter** stable (3.24 or newer), **Dart 3**, null-safe, `flutter_lints` + strict analysis
- State: `flutter_riverpod` (+ `riverpod_annotation` / `riverpod_generator`)
- Networking: `dio`, with an interceptor for the auth header, timeouts and error mapping
- Models: `freezed` + `json_serializable` (all fields nullable-safe, see 6.1)
- Routing: `go_router`, with a redirect guard for auth, force-update and must-change-password
- Secure storage: `flutter_secure_storage` (token; iOS Keychain / Android EncryptedSharedPreferences)
- Local cache: `hive_ce` or `shared_preferences` for the last response per screen (offline view)
- Notifications: `flutter_local_notifications` + `timezone` (Reached Home reminder, scheduled locally)
- Push (phase 2, wire up but optional): `firebase_core`, `firebase_messaging`
- Location and map: `geolocator`, `google_maps_flutter` (Android and iOS keys)
- Files: `path_provider`, `open_filex`, `share_plus` (receipt PDF)
- Images: `cached_network_image` (must send the auth header, see 6.3)
- Charts: `fl_chart`; calendar: `table_calendar`
- Device info: `device_info_plus`, `package_info_plus`
- Connectivity: `connectivity_plus`
- Localization: `flutter_localizations` + `intl` with ARB files: **English (default) and Tamil**
- Version compare: `pub_semver`
- Tests: `flutter_test`, `mocktail`, golden tests for key widgets, one `integration_test` happy path

Platform minimums: **Android minSdk 23, target the latest SDK Play requires. iOS 13.0+.**

---

## 3. Project structure (feature-first)

```
lib/
  main.dart
  app/                 app.dart (MaterialApp.router), router.dart, theme/ (colors, typography, spacing)
  core/
    api/               api_client.dart (Dio), api_exception.dart, endpoints.dart, interceptors.dart
    storage/           secure_store.dart, cache_store.dart
    notifications/     local_notifications.dart
    location/          location_service.dart
    utils/             formatters (₹, dates, times), style_color.dart (maps "style" keys)
    widgets/           StatCard, StatusChip, MonthPicker, ChildSwitcher, EmptyState, ErrorState,
                       ShimmerLoader, SectionHeader, UpdatedAtBanner
  features/
    splash/ auth/ home/ reached_home/ home_location/ profile/ attendance/
    performance/ tests/ behaviour/ discipline/ fees/ settings/
      each: data/ (repository + models), application/ (providers), presentation/ (screens, widgets)
l10n/ app_en.arb, app_ta.arb
```

Config via `--dart-define`: `API_BASE_URL` (for example `https://bbacademy.dreamtechsolution.com`). Provide `dev` and `prod` flavors on both Android (productFlavors) and iOS (schemes/xcconfig), with app id `com.bbacademy.parent` (dev: `com.bbacademy.parent.dev`).

---

## 4. Design system

- **Brand:** black `#0B0B0B` and white, with one accent, **mint `#B8F5D0`** (text on mint: `#0B3D22`). Mint means "safe / reached home / good".
- Status colours. Every API response carries a `style` key; map it in one place (`style_color.dart`):
  `success` green `#16A34A` · `info` blue `#2563EB` · `warning` amber `#D97706` · `danger` red `#DC2626` · `muted` grey `#9CA3AF`. Use tinted chip backgrounds with dark text.
- **Material 3** with a custom `ColorScheme`, plus `Cupertino` touches on iOS: back-swipe, iOS-style dialogs via `.adaptive` constructors, `CupertinoActivityIndicator`.
- Typography: **Inter** for body and **Space Grotesk** for big numbers and headings (bundle the fonts). Body 16, big stat numbers 28 to 32. Support system text scaling up to 1.3× without overflow.
- 8-pt spacing grid, 16 px screen padding, 16 px card radius, 1 px hairline borders. No heavy shadows.
- Light and **dark mode**: follow the system.
- Touch targets ≥ 48 px. Semantic labels on all icons and charts (TalkBack / VoiceOver).
- Every list or screen has three designed states: **shimmer loading**, **empty** (friendly line + illustration icon), **error** (message + Retry).
- Pull-to-refresh on every data screen.
- Money: `₹3,000` (Indian grouping, `en_IN`). Dates: `24 Oct 2026`. Times: `7:30 PM`. The server's time zone is **Asia/Kolkata**. Treat server datetimes as IST, not UTC.

### Navigation

Bottom navigation with 4 tabs: **Home · Academics · Fees · Profile**.

- **Academics** opens a segmented header: Attendance · Performance · Tests · Behaviour · Discipline.
- **Settings** opens from the Profile tab (gear icon). **Home Location** opens from Profile and from the Home banner.
- The **child switcher** (horizontal chips with photo + first name + standard) sits at the top of Home, Academics, Fees and Profile. Switching child keeps the current tab and sub-tab, and the selected child persists across launches. With one child, show a single non-tappable header instead of chips.

---

## 5. Screens and behaviour

### 5.1 Splash

1. Call `auth.get_app_config`.
2. If the app version (`package_info_plus`) is lower than `min_version`, show a blocking **Update required** screen with a store button. If it is lower than `latest_version`, show a dismissible update banner once per version.
3. If `maintenance == 1`, show a maintenance screen with Retry.
4. If a token is stored, go to Home (or to Change Password if a saved `must_change_password` is true). Otherwise go to Login.

### 5.2 Login

- Fields: mobile (10 digits; +91 shown as a fixed prefix; numeric keypad; strip spaces and a leading 0/91) and password (with a show/hide toggle).
- "Sign in" calls `auth.login` with device info. On success, store the token securely and cache `children`. If `must_change_password` is true, route to Change Password (the user cannot skip it), else go to Home.
- Show `forgot_password` text from config under the button, with a tap-to-call link to `support_mobile` if one is set.
- Error texts come from the server (see 6.2). On 429, show the message and disable the button for 60 s.
- If `login_mode == "otp"` (future), hide the password field and show a "Send code" flow. For now, only build a stub that shows "Coming soon".

### 5.3 Home (selected child)

Calls `home.get_children` once, then `home.get_dashboard?student=` per child.

Top to bottom:

1. Greeting with `parent.name` ("Good evening, Lakshmi"), then the child switcher.
2. **Reached Home card.** It is the hero: a full-width mint card. Render it by `reached_home.state`:
   - `pending`: "Has {name} reached home?" + subtext "Tuition ended at {tuition_end_time or early_out_time}" + a large black **Reached Home ✓** button.
   - `overdue`: the same card with a red outline and the text "It's past the usual time". The button stays enabled.
   - `not_yet`: a grey card with `message` and a countdown to `available_from`; the button is disabled.
   - `confirmed`: a green check, `message` ("Reached home at 7:52 PM") and a `location_check` badge if present.
   - `not_applicable` / `missed`: a compact grey line with `message`.
   - The button calls `reached_home.confirm` (6.4). Make it idempotent in the UI too: disable it while the call runs, and on network failure retry automatically up to 3 times.
3. **Class rank card**, right below Reached Home, from `rank` (this week's VLP points). Tapping it opens Rank & Toppers (5.10a).
   - With `rank`: "**#{rank}** of {out_of} this week · {points} points" in `{group.standard} · Batch {group.batch}`, and a motivation line: if `next_rank` → "{behind_next_rank} more points to reach rank {next_rank}"; if `rank == 1` → "Top of the class!" with the mint accent. Show the topper's name, photo and points small on the right (or "Your child" when `topper.is_my_child`).
   - If `showing_last_week` is true, label it "Last week" instead of "This week" (early in a week nothing is graded yet).
   - If `eligible_for_winner` is false, add a small neutral note: "Skipped a test or studied other portions, so can't be this week's winner".
   - With `rank == null`, show `not_ranked_reason` in a compact grey card. If `rank` itself is `null` (no standard or batch), hide the card.
4. If `home_location_set == false`: a banner "Set your home location so Reached Home can confirm {name} is home" that opens Home Location.
5. A 2×2 grid of stat cards, each tappable into its screen:
   - Attendance %: band label and colour from `band.key` (excellent/good = success, fair = warning, poor = danger).
   - Fees due now: ₹, red if `overdue_months > 0`, else "All paid" in green; shows `next_due` as a subtitle.
   - Latest test: subject + `marks` + result chip.
   - Behaviour: good % + remarks count.
6. Discipline strip: if `needs_attention`, show an amber row "{n} mistakes this month: see details".

### 5.4 Reached Home reminder (local notification, both platforms)

- After every successful dashboard or status load where `state` is `not_yet`, `pending` or `overdue` and `remind_at` is in the future, **schedule one local notification** at `remind_at` (IST, use the `timezone` package) per child per day: "Has {name} reached home? Tap to confirm." Use id = hash(student + date) so it is replaced, not duplicated. Cancel it when the state becomes `confirmed`.
- Tapping the notification deep-links to Home with that child selected.
- Ask for notification permission at a meaningful moment (after first login, with an explainer sheet), not on first launch. Android 13+ needs `POST_NOTIFICATIONS`; use exact alarms only if permitted, else inexact.
- A **Reached Home history** screen (from the card's "History" link) calls `reached_home.get_history` with a month picker. Show each day with time, minutes after class and the location badge, plus the average time to get home.

### 5.5 Home Location (map)

- Calls `home_location.get_home_location`. Show a Google Map centred on the saved pin, else on the device location, else on `tuition`. Draw a draggable pin and also a small academy marker at `tuition`.
- Add a "Use my current location" button (`geolocator`, high accuracy). Show its accuracy. If accuracy is worse than `rules.max_accuracy_m`, warn: "Location not accurate, drag the pin onto your house".
- Show the address on file (`home.address`, `area`) as text, to help the parent place the pin.
- If `siblings` is not empty, show checkboxes "Also use this home for {sibling}", ticked by default for siblings with `home_set == false`.
- "Save" calls `set_home_location` with `latitude`, `longitude`, `accuracy` (only if from GPS) and `also_for` (JSON array string of sibling IDs). Show server errors as is; for example, a pin near the academy is refused.
- The parent can change the pin any time.

### 5.6 Reached Home location capture

When the user taps Reached Home:

- If `reached_home.location_mode` is `"record"` or `"required"`, try to get the current position (timeout 8 s, accept lastKnown if it is under 2 min old).
- Ask for **"While using the app"** permission only. Never ask for background location.
- If permission is denied: in `record` mode, send without coordinates; in `required` mode, show an explainer with an "Open settings" button.
- Then call `confirm`.

### 5.7 Profile

Calls `profile.get_profile`. Layout:

- Header: photo (6.3), name, ID, standard · batch. If `temporary_batch`, show a "Temporary batch" chip.
- Sections:
  - **Class timings**: a table of `timings`.
  - **Details**: DOB + age, blood group, school, academic year, admission date, address, skills, achievements. Hide empty rows.
  - **Contacts on file**: masked numbers.
  - The `update_note` text.
- Rows linking to Home Location and Settings.

### 5.8 Attendance

`attendance.get_attendance?student=&month=YYYY-MM`.

- Month picker uses `months` (newest first). The current month is the default.
- A summary ring with `percentage` and `band.label`, plus counts: present, absent, late, early outs, working days. Show streaks with a flame icon: current and best.
- A `table_calendar` month view: each day is coloured by `style` and tapping a day shows a bottom sheet with status, remarks, early out time/reason.
- A trend bar chart of `trend` (`percentage` by `month`).

### 5.9 Performance

`performance.get_performance`. Show `overall_score` at the top.

- One card per entry in `cards` (Study, Class, Home Work): `score` % bar + result chips with counts. Hide cards with `entries == 0`.
- Below, a day-grouped feed from `days`: per entry show the category label, result chip (`style`), `covered` (lessons) and `remarks`.

### 5.10 Tests

`class_tests.get_tests`.

- Summary row: tests taken, pass rate, average %, full marks.
- A "By subject" horizontal bar list (`average_percentage`, failed count in red).
- A list of `tests`: date, subjects, `covered`, big marks `marks_obtained/total_marks`, percentage, result chip. Tests with `result == "Not taken"` appear muted.
- Tapping a test opens a detail view (`class_tests.get_test`).

### 5.10a Rank & Toppers

`toppers.get_rank`. Reached from the Class rank card on Home (just below Reached Home) and a tab inside Tests. The goal is friendly competition, so keep it encouraging.

Students are ranked on **VLP points** (the academy's calculation): Study (Excellent 10, Completed 5, Incomplete 0) + test marks obtained − 10 per Discipline mistake (− 1 when the parents were informed) − 100 per Critical mistake. The values are in `rules`.

- Toggle: **Weekly** (default) / **Monthly** (`period=week|month`). Weekly shows a week picker from `weeks` (`label` e.g. "1 Dec - 7 Dec", send its `week`); Monthly a month picker from `months`. When `showing_last_week` is true, select last week in the picker and say "Nothing graded yet this week, showing last week".
- Hero card: big rank "**#4** of 21" in `{standard} · Batch {batch}`, the child's `points`. Under it: "2nd among girls (of 10)" from `gender_rank`/`gender_out_of`.
- Points breakdown from `my_rank.breakdown`: Study `study_points` ({excellent} excellent, {completed} completed), Test `test_marks` ({tests} tests), Discipline `discipline_points` ({discipline} mistakes, {discipline_parents_informed} with parents informed), Critical `critical_points`. Show the deductions in red and the total underneath.
- Motivation line: if `next_rank` → "Only 12 more points to reach rank 3" (`behind_next_rank`); if `rank == 1` → a celebration ("Top of the class!", mint accent, small confetti once).
- If `eligible_for_winner` is false, show `not_eligible_reason` in a neutral card: students who skip a test or study other portions keep their points and rank but cannot be the winner, so the topper cards may show a student ranked below them.
- Toppers: a large "Star performer" card from `topper` (photo, name, points), then two smaller cards for `toppers_by_gender.boys` and `.girls`. Photo loads like other photos (6.3); with no photo use a boy/girl avatar by `gender`. Mark `is_my_child` toppers with a "Your child" badge.
- When `my_rank` is null show `not_ranked_reason` in a neutral card (never as an error), still with the toppers.
- Never show other students' marks beyond the topper cards.

### 5.11 Behaviour

`behaviour.get_behaviour`.

- Lead with the positive: a big **good days %** and `rating.label` (excellent/good = success, attention = warning). Then counts: good, discipline, critical.
- "Most common remarks" from `top_reasons`.
- A list of `incidents`: date, result chip, reasons as chips, remarks. If there are no incidents, the empty state reads "No behaviour remarks this month 🎉".

### 5.12 Discipline

`discipline.get_discipline`.

- **This month** card: the `mistakes` count on a progress track marked at `thresholds.call / meeting / review` (3/5/10), coloured by `style`. Show `message` if present.
- Show `follow_up` steps as a checklist: done with date, or pending.
- A list of past `months` with the same mini track and the test/study/behaviour breakdown.
- Sections for late permissions and discipline permissions. Hide each one if it is empty.
- Tone: supportive, not punitive.

### 5.12a Homework

`homework.get_homework`.

- **To do** section first: `upcoming` (homework due today or later), one card each: subject chip, title, `description`, and `due_label` ("Due today" is highlighted). Empty state: "No homework pending 🎉".
- Below it a month picker (`months`) and the `homework` list for that month, grouped by `date`, newest first.
- Homework is allocated by the academy to the child's standard, batch and gender; the app only shows what the API returns.

### 5.13 Fees

`fees.get_fees`.

- Summary card:
  - **Due now** in large figures. Red if over 0, with the "{n} month(s) overdue" chip; green "All paid ✓" if it is 0.
  - `next_due` line, total paid, `monthly_fee` and `due_day` ("Due on the 5th of every month").
  - If `scholarship == 1`, show a "Scholarship" chip.
  - If `yearly_plan` is set, show a yearly plan block (amount, pending, payments).
- Month list (`months`): label, status chip, amount, paid, outstanding, paid on.
  - Status → colour: Paid / Covered by starting payment / No fee = success; Partially paid / Due today = warning; Overdue = danger; Upcoming / Refunded = muted.
  - Group by "Due" and "Paid" and "Upcoming" with section headers.
- Receipts: `recent_receipts` + a "See all" screen with infinite scroll (`fees.get_receipts`, `start`/`limit`).
  - Each row shows receipt no., date, amount, payment method, months covered, and a **Download** button.
- **Download receipt:** GET the `download` URL (relative to base) with the auth header, `responseType: bytes`, and save it as `Receipt-{receipt_no}.pdf`:
  - Android: app documents dir, then `open_filex`.
  - iOS: app documents dir, then `open_filex` / the share sheet.
  - Offer **Share** (`share_plus`) and **Open**. Show progress, and handle a 403 as "Receipt not available".
- No online payment in this version. Show "Pay at the academy office" under Due now.

### 5.14 Settings

`account.get_account`.

- Linked children list.
- **Change password** form: current, new, confirm; client-side check of minimum 6 characters and that the new one matches the confirmation. Calls `auth.change_password`. Show success and the `other_devices_signed_out` count.
- **Signed-in devices** list (marks "This device"), and **Sign out of all devices** (confirm dialog) via `account.logout_all_devices`, after which the app goes to Login.
- Language toggle (English / தமிழ்), notification toggle, support call button, app version, privacy policy link.
- **Sign out** calls `auth.logout`, clears the token, cache and scheduled notifications, then goes to Login.
- On every app launch (signed in), call `account.update_device` with the current `app_version`, `device_name` and FCM `push_token` (if Firebase is set up).

---

## 6. API contract

Base: `{API_BASE_URL}/api/method/bb_tution_management.mobile_api.` + `module.function`
Example: `https://bbacademy.dreamtechsolution.com/api/method/bb_tution_management.mobile_api.home.get_dashboard?student=BB-2026-0299`

- **Auth header on every call except `auth.get_app_config` and `auth.login`: `X-Parent-Token: <token>`.** Do **not** use `Authorization`: the server rejects Bearer tokens.
- **GET** endpoints take query parameters. **POST** endpoints take a JSON body (`Content-Type: application/json`). Use the method listed; the server refuses the other one.
- Every success response is wrapped: `{"message": { ...payload... }}`. Unwrap `message` in the client.
- Dates are `"YYYY-MM-DD"`; datetimes are `"YYYY-MM-DD HH:MM:SS[.ffffff]"` in **IST**; times are `"HH:MM"`. Money is a number (rupees).
- `student` is the student ID, like `BB-2026-0299`. Every per-child call takes it.

### 6.1 Models: be defensive

All fields can be `null` or missing. Make every model field nullable with sensible UI fallbacks, and ignore unknown keys. Never crash on a missing field.

Shared object **Child** (`child_card`):
`{student, student_name, standard, batch, gender, status, relation, photo}`. `photo` is a relative URL or null.

### 6.2 Errors

| HTTP | Meaning | App action |
|---|---|---|
| 401 | Not signed in / token expired / account disabled | Clear token, go to Login, show the message |
| 403 | Student not linked to this number / receipt not available | Show message; refresh the children list |
| 404 | Not found (e.g., no photo) | Show a placeholder |
| 417 | Validation; the message is meant for the user | Show the message as is (snackbar or inline) |
| 429 | Too many attempts | Show the message, back off |
| 5xx / timeout | Server problem | Generic "Something went wrong. Pull to retry." and keep the cached data |

Error body example:

```json
{"exc_type": "ValidationError", "_server_messages": "[\"{\\\"message\\\": \\\"Wrong password...\\\", \\\"title\\\": \\\"Message\\\"}\"]"}
```

`_server_messages` is a JSON string of a list of JSON strings. Parse twice, take `message`, and strip HTML tags. Fall back to `exception` / `exc_type`, then to a generic text. Put this in one `ApiException.fromDioError`.

### 6.3 Images

`photo` (for example `/api/method/...profile.get_photo?student=BB-2026-0299`) is a protected endpoint. Load it with `CachedNetworkImage(imageUrl: base + photo, httpHeaders: {'X-Parent-Token': token})`, with a cache key per student. If it fails, fall back to an initials avatar.

### 6.4 Endpoints

**auth.py**

- `GET auth.get_app_config` (no token): returns `{api_version, min_version, latest_version, maintenance, support_mobile, academy_name, login_mode ("password"|"otp"), forgot_password, otp_length, resend_after}`
- `POST auth.login` with body `{mobile, password, device_id, device_name, platform ("android"|"ios"), app_version, push_token}`: returns `{token, token_header, expires_in_days, parent:{mobile, name, relation}, must_change_password (0|1), children:[Child]}`
- `POST auth.change_password` with body `{current_password, new_password}`: returns `{ok, other_devices_signed_out}`
- `POST auth.logout`: returns `{ok}`

`device_id`: a stable install id. Generate a UUID on first launch and keep it in secure storage.

**home.py**

- `GET home.get_children`: returns `{parent:{mobile, name}, children:[Child + reached_home (state string)]}`
- `GET home.get_dashboard?student=`: returns
  ```
  {student: Child, siblings: [Child], date, reached_home: ReachedHomeState,
   rank: {period:"week", week, showing_last_week, from_date, to_date, group:{standard, batch, students},
          rank, out_of, points, gender_rank, gender_out_of, next_rank, behind_next_rank,
          eligible_for_winner, not_ranked_reason,
          topper:{student_name, gender, points, is_my_child, photo} | null} | null,
   home_location_set: bool,
   today: {attendance, remarks},
   cards: {attendance: {percentage, band:{key,label}, present, working_days},
           latest_test: {test_id, date, subject, result, marks:"18/20"} | null,
           behaviour: {good_percentage, remarks},
           discipline: {mistakes_this_month, needs_attention},
           fees: {due_now, overdue_months, next_due:{label, due_date, amount} | null}}}
  ```

**reached_home.py**

- **ReachedHomeState**:
  `{date, state: "pending"|"overdue"|"not_yet"|"confirmed"|"not_applicable"|"missed", message, tuition_start_time, tuition_end_time, early_out_time, attendance_status, available_from, remind_at, overdue_at, confirmed_at, minutes_after_end, location_check ("At home"|"Away from home"|"No phone location"|"Home not set"|null), location_mode ("off"|"record"|"required"), can_confirm}`
- `GET reached_home.get_status?student=`: returns `{student, reached_home}`
- `POST reached_home.confirm` with body `{student, latitude?, longitude?}`: returns `{student, reached_home}`. It is idempotent. A 417 carries a user-facing reason, for example "away from home" in required mode.
- `GET reached_home.get_history?student=&month=YYYY-MM`: returns `{student, month, confirmed_days, average_minutes_to_home, days:[{date, confirmed_at, tuition_end_time, minutes_after_end, confirmed_by_relation, location_check, distance_from_home}]}`

**home_location.py**

- `GET home_location.get_home_location?student=`: returns `{student, home:{is_set, latitude, longitude, address, area, street}, tuition:{latitude, longitude}|null, distance_from_tuition_m, siblings:[Child + home_set], rules:{max_accuracy_m, min_distance_from_tuition_m}}`
- `POST home_location.set_home_location` with body `{student, latitude, longitude, accuracy?, also_for?: "[\"BB-2026-0300\"]"}`: returns `{updated:[ids], home}`

**profile.py**

- `GET profile.get_profile?student=`: returns
  ```
  {student, details:{admission_number, admission_date, date_of_birth, age, blood_group, academic_year,
   school, group, address, area, skills, achievements},
   class:{standard, batch, temporary_batch, timings:[{day, start, end}]},
   contacts:[{relation, name, mobile (masked), occupation}], update_note}
  ```
- `GET profile.get_photo?student=`: returns the image bytes

**attendance.py**

- `GET attendance.get_attendance?student=&month=`: returns
  ```
  {student, month, months:[...], summary:{working_days, attended, present, absent, late, early_outs,
   percentage, band:{key,label}, current_streak, best_streak},
   days:[{date, status ("Present"|"Absent"|"Late"|"Early Outs"|"Holiday"|"Discontinued"), style, remarks,
          early_out_time, early_out_reason}],
   trend:[{month:"2026-11", marked, attended, percentage}]}
  ```

**performance.py**

- `GET performance.get_performance?student=&month=`: returns
  ```
  {student, month, months, overall_score,
   cards:[{category, label, entries, concerns, score, results:[{result, count, is_concern, style}]}],
   days:[{date, entries:[{category, label, result, style, is_concern, covered, remarks}]}]}
  ```

**class_tests.py**

- `GET class_tests.get_tests?student=&month=`: returns
  ```
  {student, month, months, summary:{tests_taken, not_taken, full_marks, passed, failed, pass_rate,
   average_percentage}, by_subject:[{subject, tests, passed, failed, average_percentage}],
   tests:[{test_id, date, subjects:[...], covered, result ("Full Mark"|"Pass Mark"|"Fail"|"Not taken"),
           style, marks_obtained, total_marks, pass_marks, percentage, remarks}]}
  ```
- `GET class_tests.get_test?student=&test_id=`: returns `{student, test}`

**toppers.py**

- `GET toppers.get_rank?student=&period=week&week=2026-12-07` or `?period=month&month=2026-11` (`week` default; any date in the week). Ranked on VLP points within the same standard and batch: Study (Excellent 10, Completed 5) + test marks − 10 per discipline mistake (−1 if parents informed) − 100 per critical mistake. Returns
  ```
  {student, group:{standard, batch, students}, period, week, showing_last_week, month,
   weeks:[{week, label}], months, from_date, to_date,
   my_rank:{rank, out_of, points, breakdown:{study_points, excellent, completed, incomplete, test_marks, tests,
            discipline, discipline_parents_informed, discipline_points, critical, critical_points},
            percentage, tests, gender_rank, gender_out_of, behind_topper, next_rank, behind_next_rank,
            eligible_for_winner, not_eligible_reason} | null,
   not_ranked_reason, topper:{student, student_name, gender, points, percentage, tests, is_my_child, photo} | null,
   toppers_by_gender:{boys, girls}, rules}
  ```
  Deductions in `breakdown` are negative. `showing_last_week` = nothing graded yet this week. Students who skipped a test/study can rank but not win (`eligible_for_winner: false`).
- `GET toppers.get_topper_photo?...`: use the `photo` path as given; 403 once that student is no longer a topper.

**behaviour.py**

- `GET behaviour.get_behaviour?student=&month=`: returns
  ```
  {student, month, months, summary:{graded_days, good_days, discipline_days, critical_days,
   good_percentage, rating:{key ("excellent"|"good"|"attention"), label}|null},
   top_reasons:[{reason, count}], incidents:[{date, result, style, remarks, reasons:[...]}]}
  ```

**discipline.py**

- `GET discipline.get_discipline?student=`: returns
  ```
  {student, thresholds:{call, meeting, review},
   this_month: Month, months:[Month],
   late_permissions:[{date, time, late_reason}],
   discipline_permissions:[{from_date, to_date, remarks}]}
  Month = {month, label, mistakes, breakdown:{test, study, behaviour}, style, message, closed,
           follow_up:[{step, done, on}], last_mistake_on}
  ```
  `this_month` may hold only `{month, mistakes, style, message, follow_up}` when there are no mistakes.

**homework.py**

- `GET homework.get_homework?student=&month=`: returns
  ```
  {student, month, months, upcoming:[Homework], homework:[Homework]}
  Homework = {id, date, due_date, subject|null, title, description, due_label, is_due, is_today}
  ```
  `upcoming` = due today or later, soonest first. `homework` = given in `month`, newest first. `due_date` falls back to `date` when no due date was set.

**fees.py**

- `GET fees.get_fees?student=`: returns
  ```
  {student, academic_year,
   summary:{monthly_fee, due_day, total_paid, due_now, overdue_months, upcoming_total,
            next_due:{label, due_date, amount}|null, scholarship, yearly_plan:{amount, pending,
            payments:[{date, amount}]}|null},
   months:[{month, label, due_date, amount, paid, discount, outstanding, paid_on, is_due,
            status ("Paid"|"Covered by starting payment"|"Refunded"|"No fee"|"Upcoming"|
                    "Partially paid"|"Overdue"|"Due today")}],
   recent_receipts:[Receipt]}
  Receipt = {receipt_no, date, amount, discount, payment_method, months:[...], no_fee, download}
  ```
- `GET fees.get_receipts?student=&start=0&limit=20`: returns `{student, receipts:[Receipt]}`
- `GET fees.download_receipt?student=&receipt_no=`: returns the PDF bytes (`application/pdf`)

**account.py**

- `GET account.get_account`: returns `{mobile, children:[Child], devices:[{name, device_name, platform, app_version, last_active, this_device}], support_mobile}`
- `POST account.update_device` with body `{push_token?, app_version?, device_name?}`: returns `{ok}`
- `POST account.logout_all_devices`: returns `{signed_out}`

---

## 7. Data, caching and offline

- Cache the last successful response per (endpoint, student, month). On open, show the cache instantly, then refresh.
- Show an "Updated 7:42 PM" chip when the data came from the cache. When offline, show a slim banner "You're offline: showing saved data".
- Never cache the token outside secure storage. On sign out, wipe the cache, the token and scheduled notifications.
- Refresh Home when the app returns to the foreground (`AppLifecycleState.resumed`), so the Reached Home card is current in the evening.

---

## 8. Platform setup (Android and iOS)

**Android**

- `AndroidManifest.xml` permissions: `INTERNET`, `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION`, `POST_NOTIFICATIONS`, `SCHEDULE_EXACT_ALARM` (optional; fall back to inexact), `RECEIVE_BOOT_COMPLETED` (to restore scheduled reminders).
- Google Maps API key in the manifest meta-data, from a gradle property (not committed).
- `FileProvider` for `open_filex`; adaptive launcher icon; splash via `flutter_native_splash`.
- Release signing with an upload keystore (not committed); App Bundle (`.aab`); R8 minify with keep rules for Firebase and Maps.

**iOS**

- `Info.plist`:
  - `NSLocationWhenInUseUsageDescription` = "Used to set your home on the map and to confirm your child reached home."
  - Notification usage handled at runtime; no background location key.
  - `LSApplicationQueriesSchemes` for `tel`.
- Google Maps key in `AppDelegate.swift`.
- Podfile `platform :ios, '13.0'`.
- App icon set; launch screen; `UIFileSharingEnabled` not needed (use the share sheet).
- Signing with an Apple Developer team. Build with `flutter build ipa`. Upload through Xcode / Transporter.
- No third-party login is used, so Sign in with Apple is not required. Accounts are created by the academy, not in the app.

**Both**

- App name: **BB Academy**. Bundle / application id: `com.bbacademy.parent`.
- Version from `pubspec.yaml` (`1.0.0+1`). The app sends this version in `login` and `update_device`.

---

## 9. Security and privacy

- The token is only ever in secure storage and in the `X-Parent-Token` header. Never log it. Strip it from Dio logs in release builds.
- HTTPS only (no cleartext in release). Consider certificate pinning later; not required for v1.
- Request location **only when used** (Home Location screen and the Reached Home tap), with an explainer sheet before the system prompt.
- No analytics or ads SDKs in v1. If crash reporting is added (Firebase Crashlytics), disable it in debug builds and disclose it in privacy labels.
- Store listing privacy:
  - **Play Data safety**: phone number, name, precise location, app activity; used for app functionality; not shared; encrypted in transit.
  - **Apple Privacy Nutrition Label**: contact info, location, identifiers; linked to user; not used for tracking.
- Target audience is **parents (18+)**, not children.

---

## 10. Localization

- All app strings in ARB files (English + Tamil). Data from the server (names, remarks, lesson names) is shown as received.
- Use the `intl` number and date formats (`en_IN`, `ta_IN`).
- The language switch in Settings is persisted and applies immediately.

---

## 11. Testing and acceptance criteria

Write unit tests for:

- the error parser (6.2), including the double-encoded `_server_messages`
- every model's `fromJson` with full, minimal and missing-field payloads
- the version comparison
- `style` → colour mapping
- the Reached Home card state rendering (one widget test per state)

Add golden tests for the Home dashboard (1 child and 2 children) in light and dark mode, plus one integration test: login → Home → tap Reached Home → Fees → download receipt (using a mocked Dio).

The app is done when:

1. It runs on an Android 8 phone and on an iPhone (iOS 13+) from the same codebase with no platform-specific crashes.
2. A parent with two children sees both as chips, and every screen switches child correctly.
3. A wrong password shows the server's message. A disabled account or an office password reset sends the app back to Login on the next call (401).
4. Change Password works; it is forced when `must_change_password` is 1.
5. Reached Home: the card shows the correct state for each `state` value. The reminder notification fires at `remind_at` on both platforms. Confirm works offline-retry and shows the location badge.
6. Home Location: GPS + drag pin + save works. An error near the academy is shown. The sibling checkbox applies the same pin.
7. Attendance calendar, Performance, Tests, Behaviour and Discipline render real data, with month pickers and empty states.
8. Fees shows due now / overdue / upcoming correctly, and receipt PDFs download, open and share on both platforms.
9. Dark mode, Tamil and 1.3× text scale have no overflow on a 360 px-wide screen.
10. A cold start to Home with cached data takes under 2 s on a mid-range Android phone. Scrolling holds 60 fps.
11. Release builds are produced: a signed `.aab` for Play and an `.ipa` for the App Store, with store screenshots (6.7" iPhone, 5.5" iPhone, Android phone) of Home, Reached Home, Attendance, Tests and Fees.

---

## 12. How to work

1. Scaffold the project, theme, router, Dio client with the error parser, and secure storage. Commit.
2. Build Splash → Login → Home with the child switcher against the real API (use `API_BASE_URL`). Commit.
3. Reached Home card + confirm + local reminder + history. Then Home Location. Commit.
4. Academics screens, then Fees with receipt download, then Profile and Settings. Commit after each.
5. Localization, dark mode pass, accessibility pass, tests, then release configuration for both stores.

At each step, run `flutter analyze` and `flutter test`, and run the app on an Android emulator **and** an iOS simulator. If an API response differs from section 6, handle it defensively and note the difference in `API_NOTES.md`. Never change the backend.

Ask for these before release (do not invent them): the production base URL, Google Maps API keys (Android + iOS), the Firebase config files (if push is wanted), the Apple Developer team, the Play Console account, the app icon artwork, the privacy policy URL, and a test parent login for store review.
