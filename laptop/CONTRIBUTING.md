# Contributing

Thanks for helping improve Voice AI Care — patient-care messages and
voice calls for small hospitals and clinics.

## Project shape

- The whole app is one file, `laptop/app.py`, using only the Python
  standard library (`http.server` + `sqlite3` + `json` + `urllib`).
  No pip installs, so a clinic laptop only needs Python 3.10+.
- Run it locally: open the `laptop` folder, run `setup.bat` once
  (Windows), then `run.bat`, and open http://127.0.0.1:8765.
  On any OS you can also run `python app.py` directly.
- First run starts completely clean: no demo hospital, no sample
  patients. Create your own hospital account to test.

## Ground rules

- **Never commit real data.** `voicecare.db`, `uploads/`, `backups/`
  and backup ZIPs contain patient data and provider keys — they are
  git-ignored; keep it that way. Use made-up test patients only, and
  never put real patient details, passwords, OTPs or provider keys in
  code, commits, issues or screenshots.
- **Stay honest about messaging.** Real SMS/WhatsApp/calls need a paid
  provider (Twilio/Exotel). Without provider keys, messages and calls
  must stay clearly marked **Simulated** / Browser Test — never fake a
  sent status.
- **Keep it dependency-free.** Standard library only, unless there is a
  very strong reason discussed first.
- **Do not break old data.** Existing `voicecare.db` files must keep
  working; add new tables/columns with safe, additive migrations.
- **Small, focused changes.** One improvement per commit/PR, with a
  clear message saying what changed and why.

## Before you submit

- `python -m py_compile laptop/app.py` passes.
- Helper tests pass: `python -m unittest discover -s laptop/tests -v`
- You clicked through the affected screens (doctor and staff login)
  with a throwaway test hospital.
