# Voice AI Care

Patient care coordination for small hospitals and clinics in Bharat. Staff add a patient, and the system schedules medicine reminders, follow-up messages, report-ready messages and extra-test messages. The nurse only sees an alert when something is wrong — a helper, not a burden.

**Live links:**
- https://voiceaicare.duckdns.org
- https://130-210-38-251.sslip.io

> **Status — which version is current:** The current version is the **laptop version** in [`laptop/`](laptop/), running on the live links above. It has the messages above, a Hindi voice-call test that runs in the browser (final picked female voice, fixed questions only), staff logins created by the doctor, test-result uploads, and **real SMS via Twilio** when you add your keys in Settings — without keys, messages are honestly marked **Simulated**, never faked. Real phone calls to patients' mobiles and real WhatsApp sending are not connected yet.

## Getting started

There is no demo account. Each clinic creates its own hospital account from the live link. Messages/calls stay Simulated until the clinic adds its own SMS/WhatsApp/calling provider keys in Settings.

The laptop version starts completely clean — you create your own hospital account, staff and patients (see [`laptop/README.md`](laptop/README.md)).

## ▶ Run on your laptop (Windows)

A standalone laptop version is in the [`laptop/`](laptop/) folder — pure Python, no pip installs, runs fully on your own laptop.

1. Click the green **Code** button above → **Download ZIP**.
2. Extract the ZIP to a folder (for example `Downloads\voice-ai-care`).
3. Open the **`laptop`** folder inside it.
4. Double-click **setup.bat** once (it only checks Python is installed — you need Python 3.10+ from https://www.python.org/downloads/, tick **"Add Python to PATH"**).
5. Double-click **run.bat** and keep that window open.
6. Your browser opens **http://127.0.0.1:8765** — create your own hospital account and test.
7. To stop: close the run.bat window (or press `Ctrl+C` in it).

Your data is saved in `laptop\voicecare.db` (created on first run). Delete it to start fresh. Full laptop guide: [`laptop/README.md`](laptop/README.md).

## What works

The laptop version does all of this and more — see [`laptop/README.md`](laptop/README.md) for its full list.

- Two logins: Doctor (Hospital ID + password) and Staff (mobile + OTP). Staff never needs the doctor's password.
- Create Account with mobile/email OTP checks and a strong-password rule, plus Forgot Password by OTP.
- Patient add by slip/prescription photo with an auto-filled, editable form.
- Automatic Patient ID: first 3 letters of name + age + gender letter (e.g. Ramesh, 45, Male → `RAM45M`); repeats get `-1`, `-2`.
- Medicine **time only** (no medicine name), up to 3 times a day, with an end date.
- Follow-up by "days after" — date + 10:00 AM set automatically.
- Report upload auto-schedules a report-ready message (one-tap stop).
- Only one automatic message; more need a button press.
- Patient-reply simulator: a reply like "Bukhar hai" (fever) raises a red alert; summaries save quietly.
- Per-patient **Stop All Messages** button, full message log, staff management (doctor-only, one-click login ON/OFF), and a "Who did what" activity log.
- Today's List: messages going today, medicine taken/missed, follow-ups, red alerts.

## Design

The full product design (login rules, Patient ID rules, call/message flow, Auto Mode, voice choice) is in [`docs/Voice_AI_Care_App_Flow_by_Satyam.md`](docs/Voice_AI_Care_App_Flow_by_Satyam.md).

## Tech

TypeScript full-stack web app (client + server + SQLite via Drizzle). Runs as a website on desktop and opens like an app on phone.

## License

MIT — see [LICENSE](LICENSE).
