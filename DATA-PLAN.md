# Data Plan

## Context provenance
- `Bhai call wala abhi bass aise hi rhega usko use nhi krenge massage wala rakhenge` (prior user statement; shaped the demo to be message-only — calls stay in the design doc but are NOT built/used)
- `Sab bana do last tak phir ham test karenge` (prior user statement; build everything end-to-end so the user can test)
- `Bhai abb isko kaise Krna hai aage app and website dono chahiye` (prior user statement; one responsive build that works as website on computer and app-like on phone)
- Full final design in `workspace/goals/billion-scale-startup-selection/files/Voice_AI_Care_App_Flow_by_Satyam.md` sections 1–11 (user's own finalized design: Doctor/Staff login, Patient ID rule, Auto Mode photo-add, message-only mode, alerts-only-on-trouble, Aaj ki list) — read in full during Plan; all rules implemented verbatim.
- Detailed builder handoff (this task): demo credentials Hospital ID `sevaaspatal` / password `Seva@1234` shown on the login screen; seed 3–4 sample patients (Ramesh Kumar 45 Male sugar, Sunita Devi 32 Female BP) for immediate testing; simulated SMS/WhatsApp sending with a visible message log; patient-reply simulator where a reply like "bukhar hai" triggers a red alert.

## Tested sources
No external data sources. All data is user-entered or the explicitly requested demo seed (one demo hospital + sample patients + staff), created once by an idempotent `ensureSeed` server action on first load. No web fetches, no external APIs, no images from the web.

Imagery not needed: this is a clinic operations tool (forms, lists, message log); the only image surface is the user-uploaded prescription photo, which is stored as a blob and shown back to the same user. No stock or generated imagery serves the workflow.

## Long-term data behavior
- **Refresh policy**: No scheduled refresh; data changes only through user actions in the UI. React Query refetches on mutation.
- **Growth**: One row per hospital, staff member, patient, message, alert, and activity entry; grows only as the user tests/adds.
- **Ordering**: Aaj ki list by scheduled time; message log and activity newest first; patients by name.
- **Time semantics**: Dates/times stored as local date (`YYYY-MM-DD`) and time (`HH:MM`) strings exactly as entered; "today" computed in the viewer's local timezone on the client and passed to the server, so dawai/follow-up due lists match the clinic's day.

## Rejected approaches
- **Real SMS/WhatsApp integration**: Rejected — user explicitly wants a demo with simulated sending and a visible log; no provider account exists.
- **Real OCR for slip photo**: Rejected for the demo — simulated auto-fill with fully editable fields, per the handoff ("simulate OCR auto-fill in the demo").
- **Voice form filling**: Rejected by the user in the final design (section 10).
- **Call features**: Not built — user decision, section 11 of the design (design only, not used now).
