# Voice AI Care — Demo (Laptop Version)

Patient care messages for small hospitals and clinics. Staff add a patient, and the system sends medicine reminders, follow-up messages, report-ready messages and extra-test messages. The nurse only sees a red alert when something is wrong — a helper, not a burden.

> **Demo only:** Messages are simulated on your laptop. Nothing is really sent on SMS/WhatsApp yet.

## Demo login

| Who | Login | Password / OTP |
|---|---|---|
| Doctor | Hospital ID `sevaaspatal` | `Seva@1234` |
| Staff (Nurse Sunita) | Mobile `9812345678` | OTP `1234` |

The login screen also has a one-tap fill button for the demo login. Four sample patients are ready on first run.

## Run on your laptop (Windows)

1. Download the ZIP from GitHub (green **Code** button → **Download ZIP**), or clone the repo.
2. Extract the ZIP to a folder (for example `Downloads\voice-ai-care`).
3. Double-click **setup.bat** once. It only checks that Python is installed — no installs happen.
4. Double-click **run.bat**. Keep that black window open.
5. Your browser opens **http://127.0.0.1:8765** automatically. If it does not, open that address yourself.
6. Login with the demo Doctor ID above and test everything.

**To stop:** close the run.bat window, or press `Ctrl+C` in it.

## Requirements

- Windows 10/11 laptop
- **Python 3.10 or newer only** — get it from https://www.python.org/downloads/ and tick **"Add Python to PATH"** while installing.
- No pip installs. No internet needed at runtime.

## Your data

All data is saved in one file next to `app.py`: **`voicecare.db`** (created automatically on first run). Delete that file to start fresh with the sample patients again.

## What to test

1. Doctor login → Today's List.
2. Patients → **Add New Patient** → **Use Sample Slip** (form auto-fills, all fields editable) → Save. Patient ID is automatic (example: Ramesh, 45, Male → `RAM45M`).
3. On any patient, press a message button (Medicine Reminder, Follow-up, etc.). Only one automatic message goes per patient; more need a button.
4. In the patient reply box, type **"Bukhar hai"** and press Simulate — a red alert appears on Today's List. A normal reply saves quietly, no alert.
5. Logout → Staff login with Sunita's mobile + OTP `1234`. Nurse view has no Staff tab.
6. As Doctor: Staff tab → turn a staff login OFF, then try that staff login — it is blocked with a clear message.
7. **Stop All Messages** on a patient stops everything for them. **Who Did What** shows every action.

## Tech (for developers)

Single `app.py`, pure Python standard library (`http.server` + `sqlite3` + `json`). Embedded single-page frontend, JSON APIs, local SQLite file. Server: `http://127.0.0.1:8765`.

## License

MIT
