# Changelog

Notable changes to Voice AI Care. Newest first.

## Dark premium dashboard upgrade (23 December 2026)

- Reel-inspired elements added to the existing dark premium dashboard
  (user approved the dark mockup; white theme was rejected). Login page
  untouched, every page/menu/button stays in its place, existing
  animations stay.
- Stat cards now show an icon and a real % change vs the previous
  period (patients this month, messages/replies/follow-ups vs
  yesterday; brand-new data shows "New", never a fake %). Active alerts
  show "Needs attention" / "All clear".
- New **Patient Visits** smooth line chart (last 7 days, real "Aaya"
  visit records) and **Follow-up Status** donut (visited / missed /
  pending this month, real data). Zero data shows 0 and an empty chart.
- "Welcome back" line in the hero; bell with alert badge and hospital
  avatar added beside the existing search/theme buttons. Card hover
  lift and number count-up kept (light on mobile). Light theme redraws
  charts in light colours. Mobile stat cards fixed to 2 columns
  (inline 5-column style was overriding the mobile layout).
- Dashboard payload extended with `trends`, `visits_chart`,
  `followup_status` (tenant-scoped, doctor-only as before).
  Service-worker cache bumped to v5.

## Sab rakho, default WhatsApp + Free Link Call (15 December 2026)

- User decision "sab rakho, default WhatsApp": all talk routes stay
  (WhatsApp, Free Link Call, SMS, Normal Call). One simple Settings
  control, **Default way to talk to patient** (WhatsApp default); patient
  page shows the default first, other options remain visible. Existing
  message-channel behaviour (WhatsApp main) is unchanged.
- Free Link Call: doctor-only per-patient talk link `/talk/<token>`
  (random token, only SHA-256 hash stored, 7-day expiry, regenerating
  revokes the old link, explicit revoke, archived patient links die).
  Public page shows hospital name + patient first name only, big Start
  button, fixed questions per call type (Follow-up default; Medicine /
  Report / Extra Test / Condition selectable) in patient language,
  Hindi browser voice, SpeechRecognition (hi-IN) answers with typed
  fallback and MediaRecorder mic capture. Answers save as a
  **Free Link Call** call record; serious words create a red alert +
  doctor notification with the existing 30-minute guard; activity log
  written. Bad/expired/revoked token shows a clear page with no data
  leak; talk endpoints are rate-limited. Patient page: Copy Talk Link +
  Send Talk Link on WhatsApp (existing WhatsApp path, Simulated honestly
  without keys; MSG91 template route returns a clear error with the
  link to copy). This is a browser mic voice call page, **not** a
  WhatsApp-internal call.
- Optional Whisper (STT) + Piper (TTS) server hooks:
  `/api/talk/transcribe` and `/api/talk/speak` (token auth, size caps)
  run only when a Whisper/Piper command + model are configured in
  Settings or env (`VAC_WHISPER_CMD` etc.); only known Whisper/Piper
  executables run, never a shell. Not installed = clear 501 and the talk
  page falls back to browser voice/recognition. No models or pip deps
  are bundled; README has Oracle install steps.
- Scheduler: when the default talk channel is Free Link Call, follow-up
  reminders (day-before 19:00 + same-day 08:00, unchanged) include a
  fresh talk link on free-form channels when Public URL is set; MSG91
  template route keeps template variables (link cannot go there).
- Tests: unit 71/71 (token hash/expiry, question selection, channel
  default, voice-hook honesty); integration 38/38 on a temp copy
  (generate/open/submit serious+normal, bad/expired/revoked token,
  cross-tenant blocked, staff 403, default save/read, scheduler link,
  homepage/dashboard); JS node --check pass; load homepage 300/300.

## Correction — SMS aur Call wapas, WhatsApp main (15 December 2026)

- User correction "Hatana nhi hai": SMS and voice call are back on screen
  (Settings SMS Provider + Real Phone Calls sections, Calls nav page,
  patient Call Patient / Real Call buttons). WhatsApp stays the main /
  default channel; Settings message-channel choice (WhatsApp/SMS) drives
  scheduler, manual messages and doctor alerts again.
- SMS sending restored through the chosen SMS provider: MSG91 Flow API
  (Auth Key, 6-character DLT Sender ID, per-type Template ID; custom
  messages fail with a clear error) or Twilio SMS. Test SMS button back;
  retry goes on the channel the failed message used.
- Forgot-password OTP: WhatsApp first, SMS fallback when WhatsApp is not
  set up but SMS is. Wording updated to WhatsApp/SMS.
- Provider Checklist now covers all three: WhatsApp recommended (cheapest),
  MSG91 SMS ~Rs 0.16-0.25 (DLT ~Rs 5,900/year) vs Twilio India SMS ~Rs 7.8,
  real call needs separate Twilio calling keys + paid number. Monthly cost
  estimate again includes SMS + WhatsApp + call minutes when rates are filled.
- Import, reminder timing, visit history and webhook unchanged.

## WhatsApp-only + patient import + reminder time (15 December 2026)

- User decision: for now only WhatsApp messages — SMS and voice call are
  removed from the UI (Settings sections, Calls nav, patient Call buttons);
  backend code stays dormant so it can return later. Send Message is now
  Send WhatsApp; forgot-password OTP goes on WhatsApp.
- WhatsApp provider choice in Settings: MSG91 (Auth Key, Integrated Number,
  Template Language hi/en, Template Name per type incl. Doctor Alert + OTP;
  Flow-style bulk template API, body_1/2/3 variable mapping, pure payload
  function) or Twilio (SID/token/From + optional Content Template SID per
  type; without it a plain message inside the 24-hour window). Custom
  messages on MSG91 fail with a clear error, never a fake Sent.
- Delivery status webhook for Twilio (signature-validated, hospital matched
  by the clinic number, other clinics' messages untouched), Retry button for
  failed real WhatsApp, provider checklist with price guidance (MSG91
  ~Rs 500/month/number + Meta utility ~Rs 0.115; Twilio Meta + $0.005), and a
  monthly cost estimate from the per-WhatsApp rate (labelled estimate; clear
  note when no rate is filled). MSG91 delivery reports stay in the MSG91
  panel; status here is Sent (Real WhatsApp).
- Follow-up reminders now go one day before at 7 PM and on the day at 8 AM
  (same-day follow-up with >2 hours left: one reminder 2 hours before; past
  follow-up: none), with duplicate-scheduled protection.
- Patient import (doctor-only): template CSV download, preview dry-run
  (ready / duplicate-skip / row errors with reasons, nothing saved), confirm
  to import; consent per row or panel tick, duplicate skip (same mobile +
  name or mobile+age+gender), Hindi names, +91 mobiles, semicolon medicine
  times, max 1000 rows / 2 MB, auto reminders scheduled, activity log entry.

## Patient jawab + visit history (15 December 2026)

- Inbound Twilio webhook (`POST /webhook/twilio`) for patient SMS/WhatsApp
  replies with signature validation (HMAC-SHA1), hospital matched by the
  To number, patient matched by mobile inside that hospital only.
  Serious replies create a red alert + doctor notification through the
  same common reply handler as the simulator; repeat alerts within
  30 minutes are recorded but the doctor notification is skipped.
  STOP/band karo stops messages, START resumes them, with a TwiML
  confirmation back to the patient. Settings shows the webhook URL.
- Real Twilio calls now listen: Gather (speech/DTMF, hi-IN) after every
  question, per-call answer token (hash stored), serious answer ends the
  call with an alert + doctor notification, empty answer repeats the
  question once, and the status callback saves CallStatus + duration.
  No-token TwiML still serves only the fixed script.
- Visit history: new `visits` table (old outcomes backfilled once,
  idempotent); every Aaya/Nahi aaya is a new visit record, optional
  next-follow-up days reschedule the follow-up message, archived
  patients cannot be marked, Nahi aaya + 0 stays in the overdue list.
  Monthly report counts visits; due = visits this month + pending due
  this month, so marking Aaya never drops the month's due count.
  Patient History tab lists visits; CSV adds Total Visits + Last Visit.
- Tests: 41 unit tests (signature, STOP/START, monthly definition);
  integration 50/50 and load 300/300 homepage + 200/200 dashboard in
  the build report.

## Clinic fayda update (15 December 2026)

- Doctor red-alert notification to the hospital mobile on the chosen
  channel (real SMS/WhatsApp with keys, honest Simulated without);
  status saved on the alert and in the activity log.
- Serious-word detection in Roman + Devanagari with negation handling
  ("bukhar nahi hai" no alert, "saans nahi aa raha" alert).
- Hindi/Bhojpuri/Magahi message templates for all five types and
  language-matched browser call scripts (recordings stay Hindi).
- Dashboard Today's Work list (follow-ups today, overdue, recent
  reports), Aaya/Nahi aaya outcome marking, and a This Month report
  (real/simulated/failed messages kept separate).
- Patients Excel/CSV export (UTF-8 BOM, formula-injection guard),
  backup ZIP download with manual-restore steps in the README,
  messages Resume, patient archive/unarchive and duplicate warning.
- Hospital profile edit (Hospital ID fixed) and logo upload.
- V5 UI back after login: light theme toggle (default dark unchanged),
  global patient search (Ctrl+K / `/`), print views, skeleton loading.
- WhatsApp channel + test button and Twilio Real Call (public TwiML
  fixed script, no patient data) — code-ready; paid provider account,
  DLT/template and WhatsApp sender approval are still the owner's step.
- Tests: 34 unit tests; integration and load checks recorded in the
  build report.

## Hardening update (15 December 2026)

- Many-users-at-once performance fix verified again locally
  (500/500 homepage, 300/300 dashboard, 200/200 patient adds).
- Staff login OFF and staff password reset now end live staff
  sessions immediately.
- Server-side validation for patient/staff/register/message/call
  input with friendly errors instead of 500s or invalid data.
- Forwarded-IP headers trusted only from the local proxy, so login
  rate limits cannot be spoofed; API responses are no-store with
  browser security headers.
- Scheduler recovers messages stuck in Sending; backup runs are
  locked so daily and manual backups cannot collide.
- Patient search no longer refetches the full list on every keypress
  for the doctor; staff search is debounced. Expired sessions return
  cleanly to the login screen. Service worker cache v3.

## Security and reliability update (December 2026)

- Doctor and staff passwords stored with PBKDF2 hashing; older saved
  passwords upgrade automatically after a successful login.
- Forgot-password OTP: 6 digits, 10-minute expiry, limited attempts,
  stored hashed, sent only by SMS when Twilio is connected, and never
  shown on screen.
- Staff permissions enforced on the server: messages, calls, alerts,
  settings, staff management, activity and backup controls are
  doctor-only.
- Scheduled medicine/follow-up/report messages are processed in the
  background at their scheduled India time; without SMS keys they are
  honestly marked Simulated.
- Real report upload: JPG, PNG, WebP and PDF files up to 8 MB, opened
  later from Test Results.
- Automatic daily backup of the database and uploaded reports; the
  latest 14 daily backups are kept, and the doctor can also create a
  backup from Settings.

## v5

- Light (day) theme with a sun/moon toggle, remembered on the device.
- Global patient search in the top bar (name, Patient ID or mobile;
  `/` or `Ctrl+K`).
- Print buttons: today's list on the dashboard, patient summary on
  every patient.
- Hospital logo upload in Settings, shown on the dashboard and sidebar.
- Skeleton loading for dashboard numbers.

## v4

- Bigger, wider pages (up to 1760px) with overflow fixes.
- Flowing colour background (WebGL, reduced resolution, pauses when the
  tab is hidden, respects "reduce motion", blob fallback).
- Clickable dashboard strip linking to Messages/Patients/Alerts/Calls.
- Clear Create Account success/error feedback at the form.

## v3 — design upgrade

- Dark premium editorial look: animated silk gradient, glassy cards,
  large typography, Doctor/Staff login side by side with Create Account
  centered below. Visual restyle only; old data keeps working.

## v2

- Sidebar app (Dashboard, Patients, Messages, Calls, Alerts, Staff,
  Activity, Settings) with a patients split view and patient tabs.
- Test Results with uploader name, role, date and time.
- Staff ID + password login created by the doctor, with ON/OFF switch
  and password reset.
- Browser voice-call test with transcript, summary and red alerts for
  serious words.
- Real SMS via Twilio when keys are added; otherwise honestly marked
  Simulated.
