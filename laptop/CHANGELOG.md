# Changelog

Notable changes to Voice AI Care. Newest first.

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
