# Voice AI Care — Laptop v2

Patient care messages **and voice calls** for small hospitals and clinics. Staff add a patient, and the system sends medicine reminders, follow-up messages, report-ready messages and extra-test messages — plus Hindi voice calls that ask fixed questions. The nurse only sees a red alert when something is wrong — a helper, not a burden.

## Design v2 (dark premium editorial restyle)

- **Dark premium look** — near-black background, violet-to-teal silk gradient hero/login panel, halftone dot texture, hairline borders, glassy dark cards. Original design inspired by premium editorial spacing principles (not copied from any site).
- **Whitespace first** — big spacious pages, generous padding, short text blocks, left-aligned content.
- **Editorial typography** — big light headlines, small uppercase eyebrow labels above every section, serif (Georgia) patient names, large light numerals (01–06) on dashboard stat cards.
- **Motion** — slow fade-rise page transitions, rotating taglines on the login hero, thin marquee band on the dashboard, subtle floating gradient blobs. No bouncing.
- **Login** — split screen: silk gradient panel with headline + rotating taglines on the left, clean underline-style form on the right. One-tap demo fill buttons stay clearly visible.
- Buttons are violet→teal gradient pills with an arrow; purple is used only for active/hover states, teal for health/success, red only for alerts. Touch targets stay big (44px+) for nurse use.

All features, logins, APIs and data are unchanged — this is a visual restyle only. Old `voicecare.db` keeps working.

## What's new in v2

- **Premium structured design** — sidebar app (Dashboard, Patients, Messages, Calls, Alerts, Staff, Activity, Settings), big spacious pages, animated colorful 3D-style glass design.
- **Patients split view** — patient list on the left, details on the right side-by-side. Details show only when you click a patient (clean placeholder before that). The details panel is complete: header (avatar, name, Patient ID, age/gender, mobile, disease, language, follow-up, consent), quick stats (medicine times, messages sent, calls done, active alerts), action buttons (Call Patient, Send Message, Edit, Stop All Messages) and tabs — Overview / Medicine (today's reminders + replies) / Messages / Calls (with transcript) / Reports / Edit. On mobile the list stacks on top and details open below with a smooth scroll. Direct link works too: `/?patient=RAM45M`.
- **Organization pass** — consistent page headers everywhere, red-alert count badge on the sidebar Alerts item, clear empty states ("No patients yet — Add your first patient"), dashboard in logical order (hero → stats → today's list → alerts → chart → summaries).
- **Voice Calls finished (browser test)** — the AI speaks Hindi questions aloud, the patient answers by microphone or typing, transcript + summary are saved, serious words (bukhar, dard, saans…) create a red alert.
- **Real SMS ready** — add Twilio keys in Settings and messages really send via Twilio; without keys they are honestly marked **Simulated**.
- **Settings page** — SMS + calling provider keys, Test SMS, calling Test Connection.
- Old v1 data (`voicecare.db`) keeps working — new tables are added automatically.

## Demo login

| Who | Login | Password / OTP |
|---|---|---|
| Doctor | Hospital ID `sevaaspatal` | `Seva@1234` |
| Staff (Nurse Sunita) | Mobile `9812345678` | OTP `1234` |

The login screen also has a one-tap fill button for the demo login. Four sample patients are ready on first run.

## Run on your laptop (Windows)

1. Download the ZIP from GitHub (green **Code** button → **Download ZIP**), or clone the repo.
2. Extract the ZIP to a folder (for example `Downloads\voice-ai-care`).
3. Open the **`laptop`** folder inside it.
4. Double-click **setup.bat** once. It only checks that Python is installed — no installs happen.
5. Double-click **run.bat**. Keep that black window open.
6. Your browser opens **http://127.0.0.1:8765** automatically. If it does not, open that address yourself.
7. Login with the demo Doctor ID above and test everything.

**To stop:** close the run.bat window, or press `Ctrl+C` in it.

## Requirements

- Windows 10/11 laptop
- **Python 3.10 or newer only** — get it from https://www.python.org/downloads/ and tick **"Add Python to PATH"** while installing.
- No pip installs. No internet needed at runtime (except real SMS/calls when provider keys are added).
- **For voice calls:** use **Google Chrome** and allow microphone permission. Speech (AI voice) works in most browsers; listening (mic answers) needs Chrome. Typing answers always works.

## AI Voice Recordings — listen first

The **final AI voice picked by you** (female, Hindi, slow and clear) is saved in the `voice/` folder as ready recordings:

- `voice/ai_voice_sample.mp3` — Final Voice Sample (picked by you)
- `voice/call_medicine.mp3` — Medicine Reminder Call
- `voice/call_followup.mp3` — Follow-up Call
- `voice/call_report.mp3` — Report Ready Call
- `voice/call_test.mp3` — Extra Test Call
- `voice/call_condition.mp3` — Condition Check Call

**How to listen:** open the app → **Calls** page → **AI Voice — Listen** card → press play on any recording. This is exactly how the patient will hear the call (recordings use sample patient "Ramesh ji", Seva Aspatal; only fixed questions, no advice/diagnosis).

## Voice Call Test — how it works

1. Go to **Calls** (or open any patient → **Call Patient**).
2. Pick the patient and call type (Medicine Reminder, Follow-up, Report Ready, Extra Test, Condition Check).
3. Press **Call Patient** — ringing screen opens. Two modes:
   - **▶ Play Recording (Final Voice)** (default) — plays the real picked-voice recording for that call type.
   - **Live Voice Test** — the browser's own voice speaks the questions live, one by one.
4. Patient answers: press **Listen (Mic)** and speak, or type the answer and press **Send Answer**.
5. Press **End Call & Save** — transcript, duration and one-line summary are saved in the Call Log. Serious words → red alert on Dashboard/Alerts.

> **Honest note:** this is a **Laptop Voice Call Test** — the call runs in your browser on your laptop. Real phone calls to patients' mobiles need a calling provider account (Twilio/Exotel, paid). Add the provider keys in **Settings → Real Phone Calls**; the keys are saved ready for the real-calling step.

## Real SMS — how it works

1. Create a **Twilio** account (paid, per-SMS cost) and get: Account SID, Auth Token, and a Twilio From number.
2. In the app: **Settings → Real SMS**, fill the fields, **Save**.
3. Use **Send Test SMS** with your own mobile number to confirm.
4. After that, every message send really tries Twilio. The Message Log honestly shows **Sent (Real SMS)**, **Failed (Real SMS)** with the reason, or **Sent (Simulated)** when keys are not added. Nothing is ever faked.

## Your data

All data is saved in one file next to `app.py`: **`voicecare.db`** (created automatically on first run). Delete that file to start fresh with the sample patients again. Provider keys are saved in the same file — keep it private.

## What to test

1. Doctor login → Dashboard (stats, 7-day chart, Today's List).
2. Patients → click a patient in the left list → details open on the right → check tabs (Overview, Medicine, Messages, Calls, Reports, Edit) and the action buttons.
3. Add New Patient → **Use Sample Slip** (auto-fill, editable) → Save. Patient ID is automatic (Ramesh, 45, Male → `RAM45M`).
4. Messages → compose and send. Only one automatic message goes per patient; more need a button.
5. **Calls → Call Patient** → hear the Hindi AI voice → answer by mic (Chrome) or type **"Bukhar hai"** → End Call & Save → red alert appears.
6. Alerts → Mark Resolved. Staff → turn a staff login OFF, then try that staff login — blocked with a clear message.
7. Settings → Test SMS without keys (says Simulated honestly), Test Connection for calling.

## Tech (for developers)

Single `app.py`, pure Python standard library (`http.server` + `sqlite3` + `json` + `urllib` for Twilio). Embedded single-page frontend (inline CSS/JS, canvas chart, Web Speech API for voice), JSON APIs, local SQLite file. Server: `http://127.0.0.1:8765`.

## License

MIT
