# Security

Voice AI Care holds patient and hospital data, so please treat its data
files as private medical records.

## What is already in place

- Doctor and staff passwords are stored with PBKDF2 hashing, never in
  plain text. Older saved passwords are upgraded automatically after a
  successful login.
- The forgot-password OTP is 6 digits, expires in 10 minutes, allows only
  limited attempts, is stored hashed, and is **never shown on screen**.
  It is sent by SMS to the hospital mobile only when a real SMS provider
  (Twilio) is connected; without a provider, no OTP can reach the user.
- Staff permissions are enforced on the server, not just hidden in the
  UI: staff can search patients, view/update patient details and upload
  test results. Messages, calls, alerts, settings, staff management,
  activity and backup controls are doctor-only.
- There are no demo logins and no sample patients. Every hospital creates
  its own account.
- Daily backups (database + uploaded report files) are created
  automatically and the latest 14 are kept.

## Keeping your installation safe

- Never commit or share `voicecare.db`, `uploads/`, `backups/` or any
  backup ZIP. They contain patient data and saved provider keys.
- Never share provider keys (Twilio/Exotel), passwords or OTPs in chat,
  screenshots, issues or pull requests.
- Serve the app over HTTPS when it is reachable beyond your own laptop,
  and keep the server/laptop account itself protected.
- Real SMS/WhatsApp/calls need a paid provider. Without provider keys
  the app honestly marks messages **Simulated** — do not present
  simulated messages to patients or clinics as if they were sent.

## Reporting a problem

If you find a security issue, do not post patient data or keys publicly.
Describe the problem (steps to reproduce, without real patient details)
to the project owner through a private channel so it can be fixed before
details are shared.
