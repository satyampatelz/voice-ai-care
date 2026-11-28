# Voice AI Care — One-Page Plan (Draft, 28 Nov 2026)

**Status:** Draft for Satyam's review. Idea #1 of the billion-scale round; final pick still his to make.

## What it is
A voice-first AI agent that does the *non-diagnostic* work that overwhelms Indian primary care — in the patient's own language and dialect (Hindi/Bhojpuri/Magahi/Maithili), over ordinary phone calls and WhatsApp:
- Medicine reminders ("subah wali goli khayi?")
- Follow-up appointment confirmation + no-show reduction
- Post-discharge check-ins ("tabiyat kaisi hai, bukhar toh nahi?")
- Lab-report-ready alerts, family-member reminders
- ASHA/CHO copilot: day's visit list, voice-note visit reports, danger-sign flags
- Doctor dashboard: who took medicine, who came for follow-up, who is at risk

**What it is NOT:** no diagnosis, no prescription, no treatment advice. Anything serious ("bukhar", "dard", "saans") → instant alert + summary to a human nurse/doctor. This keeps legal/regulatory risk low.

## Why it can be big
- US proof: Hippocratic AI sells the same non-diagnostic voice-agent model at **$9 per agent-hour**, raised $126M Series C at **$3.5B valuation** (Nov 2025). The category is validated; the Bharat dialect + frontline-worker wedge is open.
- India rails already exist: ~98 crore ABHA IDs, eSanjeevani at 50 crore consults. The missing layer is last-mile voice coordination.
- Voice is now cheap: Bhashini (free government Indic speech APIs) makes a 3-minute follow-up call viable at Indian prices.
- Moat: every call builds dialect health-conversation data (with consent) that big companies don't have, plus district-level trust.

## First wedge (start small)
**One district in Bihar, one use case:** hypertension/diabetes follow-up + medicine adherence for patients already diagnosed at a PHC/CHC or private clinic — Bhojpuri/Hindi voice calls + WhatsApp, ASHA/clinic dashboard. Success metric: follow-up completion and medicine adherence vs. before.

## First demo — what to build
1. Patient list in (name, phone, medicine schedule, next visit date) — simple sheet upload.
2. Agent calls at the right time, speaks Bhojpuri/Hindi, asks 3–4 fixed questions.
3. Answers → short summary to nurse/doctor dashboard ("dawai kha li" / "bukhar hai, dekhna padega").
4. Red-flag words → immediate human alert. Full transcript saved for audit.

## First 3 steps
1. **Shadow & record (4–6 weeks):** partner with 5–10 ASHAs/CHOs or one clinic via a local contact; record (with consent) real follow-up conversations; build a dialect test set (200+ utterances: symptoms, medicine names, numbers, red-flag phrases). Deliverable: which voice tech (Bhashini vs Sarvam vs Whisper-finetune) actually understands Bhojpuri.
2. **Build the MVP** above; test on 20–50 real patients with one clinic, free 30-day pilot.
3. **One paid pilot:** sell a 3-month pilot to one private hospital chain / diagnostic network / insurer TPA for discharge follow-up + no-show reduction (clear ROI, no government tender). Price per completed workflow.

## Money math (honest)
- US price: $9/agent-hour ≈ ₹750/hr. India price must be far lower: **₹30–80 per completed follow-up** is the realistic band.
- Costs (telephony + speech + LLM) must stay ruthlessly low; WhatsApp voice notes help, calls to feature phones cost more.
- First revenue is slow: 1–2 clinics must be convinced in person first. Pull comes after results are visible.

## Safety rules (from day 1)
- Protocol-bound conversations only; no diagnosis, no prescription — ever.
- Red-flag escalation to a human, full audit transcripts, patient consent (DPDP Act).
- A clinician advisor involved from the start — without clinical credibility, hospital pilots won't happen. This is the #1 gating risk, test it before writing more code.

## Team needed
Founder (agents/data) + 1 backend/telephony engineer + 1 Indic-voice/ML engineer + part-time clinician + field-ops person in Bihar. No hardware, no lab, no special license.

## Decision needed from Satyam
1. Final pick: is #1 Voice AI Care the one to pursue?
2. First contact: any clinic / ASHA / health-worker connection in Bihar to start step 1?

*Sources: billion-scale research report (workspace/research_notes/billion-scale-startup-ideas-india-20261128-0229/report.md), polished feature list agreed 28 Nov. Unverified hypotheses: Bhojpuri ASR accuracy (test in step 1), clinic willingness-to-pay (test in step 3).*
