# Voice AI Care

**Live links:**
- https://voiceaicare.duckdns.org
- https://130-210-38-251.sslip.io

> **Honest status:** there are no demo logins and no sample patients — each
> hospital creates its own account and adds its own data. **WhatsApp main
> channel hai (default); SMS aur voice call bhi rakhe hain — hataye nahi
> gaye hain.** Real message/call ke liye paid provider (MSG91 ya Twilio)
> chahiye; bina provider keys ke messages clearly **Simulated** dikhte
> hain, kuch asal me nahi jata.

**More docs:** [Security](SECURITY.md) ·
[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) ·
[Deployment & backup](docs/DEPLOYMENT_AND_BACKUP.md)

## Sab rakho, default WhatsApp + Free Link Call (15 December 2026)

- User faisla: **sab raste rakho, default WhatsApp.** Settings me ek simple
  control hai — **Default way to talk to patient**: WhatsApp (default),
  Free Link Call, SMS, ya Normal Call. Patient page par default rasta
  pehle dikhta hai, baki saare option bhi wahi rehte hain — kuch hataya
  nahi gaya.
- **Free Link Call:** patient page par **Copy Talk Link** ya **Send Talk
  Link on WhatsApp** dabayein (call type chunein: Follow-up default,
  Medicine / Report / Test / Condition). Patient link khol kar bada
  button dabata hai, browser me AI fixed sawal puchegi, patient bol kar
  ya likh kar jawab dega. Jawab call record (**Free Link Call**) me save
  hota hai; serious baat (bukhar/dard/saans) par red alert + doctor ko
  notification jata hai (30-minute spam guard ke saath). Link 7 din
  chalta hai, naya link banne par purana band ho jata hai, doctor link
  band bhi kar sakta hai. Database me token ka sirf hash rehta hai;
  galat/purana link koi data nahi dikhata. **Ye browser mic wali voice
  call hai, WhatsApp ke andar wali call nahi** — isiliye call ka paisa
  nahi lagta, lekin patient ke phone me internet aur mic permission
  chahiye (likh kar jawab hamesha chalega).
- Default rasta **Free Link Call** ho toh follow-up reminder (ek din
  pehle shaam 7, usi din subah 8 — time waisa hi) ke saath taaza talk
  link jud jata hai, jab Settings me **Public URL** bhara ho aur message
  free-form channel se jaye. MSG91 template route par link nahi ja
  sakta — wahan template variable hi jayenge.
- **Whisper + Piper (optional server voice):** talk page bina iske bhi
  chalti hai — browser bolega aur browser sunega. Server par install ho
  toh Settings ke **Server Voice** section me command/model daalein (ya
  env `VAC_WHISPER_CMD`, `VAC_WHISPER_MODEL`, `VAC_PIPER_CMD`,
  `VAC_PIPER_MODEL`), phir Whisper sunega aur Piper bolega. Install na
  ho toh server saaf error deta hai aur page browser par gir jati hai —
  nakli awaaz/text kabhi nahi. Model app ke saath bundle nahi hota.
  Oracle (Ubuntu ARM) par optional install:
  1. `sudo apt update && sudo apt install -y ffmpeg python3-venv`
  2. `python3 -m venv ~/voice-venv && ~/voice-venv/bin/pip install faster-whisper`
     — phir ek chhoti wrapper script `~/bin/whisper` banayein jo audio
     file lekar Hindi text print kare, ya OpenAI Whisper chahiye toh
     `~/voice-venv/bin/pip install openai-whisper` karke Settings me
     Whisper Command `~/voice-venv/bin/whisper` aur Model `small` daalein
     (pehli baar model download hoga, server par jagah rakhein).
  3. Piper: GitHub `rhasspy/piper` releases se ARM64 binary lein, Hindi
     voice model (`.onnx` + `.onnx.json`) download karke server par
     rakhein, Settings me Piper Command aur model ka poora path daalein.
  4. Settings save karke ek talk link khol kar test karein — page par
     likha aayega server awaaz chal rahi hai ya browser wali.

## Correction — SMS aur Call wapas (15 December 2026)

- User ne saaf kaha **"Hatana nhi hai"** — isliye SMS aur voice call screen
  par wapas hain: Settings me **SMS Provider** aur **Real Phone Calls**
  section, nav me **Calls** page, patient par **Call Patient / Real Call**
  button. **WhatsApp main/default channel hai**; Settings se channel
  WhatsApp ya SMS chuna ja sakta hai. Scheduler, manual message aur doctor
  alert chune hue channel se jate hain.
- **SMS provider:** MSG91 (Auth Key, 6-akshar Sender ID, har type ka DLT
  Template ID — lagbhag ₹0.16–0.25/SMS, DLT registration alag lagbhag
  ₹5,900/saal) ya Twilio (lagbhag ₹7.8/SMS, mehnga). Custom message MSG91
  template se nahi jata, saaf error aata hai.
- **Forgot password OTP** WhatsApp par main hai; WhatsApp setup na ho aur
  SMS setup ho toh SMS se jayega.
- Neeche wala "WhatsApp-only" wala hissa usi din ke purane faisle ka record
  hai — WhatsApp provider/import/reminder ki jaankari waisi hi sahi hai,
  bas "sirf WhatsApp" wala hissa is correction se badal gaya hai.

## WhatsApp-only + import + reminder time (15 December 2026)

- **Sirf WhatsApp** — Settings me WhatsApp provider chunein: **MSG91** ya
  **Twilio**. MSG91: Auth Key, Integrated WhatsApp Number, Template Language
  (hi/en) aur har type ka Template Name (Medicine, Follow-up, Report Ready,
  Extra Test, Condition Check, Doctor Alert, OTP). Twilio: Account SID, Auth
  Token, WhatsApp From Number aur har type ka Content Template SID (optional —
  na ho toh aam message jayega, jo sirf patient ke aakhiri message ke
  24 ghante ke andar chalega). Template variable hamesha: body_1 = patient ka
  pehla naam (OTP me OTP code), body_2 = hospital ka naam, body_3 =
  bimari/report/alert jaankari.
- **Daam ka andaaz** — MSG91 WhatsApp lagbhag ₹500/mahina per number + Meta
  utility lagbhag ₹0.115/message; Twilio WhatsApp me Meta charge ke upar
  lagbhag $0.005/message. Settings me per-WhatsApp rate bharne par monthly
  report me kharche ka **estimate (andaaz)** dikhta hai — asal bill provider
  ka hoga. Rate na bhara ho toh saaf likha aata hai.
- **Setup steps** — 1) MSG91 ya Twilio account banao. 2) WhatsApp Business
  number jodo. 3) Har type ka template approve karwao, Template Name/SID
  Settings me daalo. 4) Settings me dikh raha webhook URL Twilio console ki
  Messaging webhook me daalo (HTTP POST) taaki patient ke jawab aur delivery
  status yahan aayein. MSG91 ki delivery report MSG91 panel me dikhegi;
  yahan status "Sent (Real WhatsApp)" tak rahega. 5) **Send Test WhatsApp**
  se apne number par test karo.
- **Custom message** — MSG91 template se nahi jata (saaf error aayega).
  Twilio par 24-ghante window ke andar aam message try hoga. Nakli Sent kabhi
  nahi dikhta; fail hue real WhatsApp par Messages log me **Retry** button hai.
- **Forgot password OTP WhatsApp par** jata hai (utility template ho toh usse,
  warna Twilio par aam message try hota hai). OTP screen par kabhi nahi dikhta.
- **Follow-up reminder sahi time par** — ek din pehle shaam 7 baje aur
  follow-up wale din subah 8 baje WhatsApp jayega. Follow-up aaj hi ho aur
  2 ghante se zyada baki ho toh ek reminder 2 ghante pehle. Beeta hua
  follow-up par koi reminder nahi.
- **Purane patient import** — Patients page par **Import Patients**: template
  CSV download karke bharein (Name, Age, Gender zaroori; Medicine Times
  `09:00;21:00` aise), file chunein, pehle **preview** dikhega (kitne sahi,
  kitne duplicate skip, kaun si row galat aur kyun — kuch save nahi hota),
  confirm karne par hi asal import hota hai. Consent row me Yes ho ya panel
  me tick karein, warna wo row import nahi hogi. Ek baar me max 1000 patient.

## Patient jawab + visit history update (15 December 2026)

- **Patient ke jawab ka asli rasta (webhook)** — patient WhatsApp par jawab
  de toh wo system me aata hai. Setup: Twilio console me apne number ki
  **Messaging webhook** me Settings page par dikh raha webhook URL daalein
  (jaise `https://voiceaicare.duckdns.org/webhook/twilio`), method **HTTP POST**
  rakhein. Har request ki Twilio signature check hoti hai — galat signature
  par kuch save nahi hota. Serious jawab par red alert + doctor ko
  notification; ek patient ke liye 30 minute me dusra alert aaye toh record
  hota hai lekin doctor ko dobara notification nahi jata
  ("Skipped (recent alert)").
- **STOP / START** — patient `STOP` ya `band karo` bheje toh uske messages band
  aur scheduled ruk jate hain; `START` bheje toh dobara shuru. Confirmation
  jawab patient ko wapas jata hai.
- **Real call me jawab sunna** — Real Call ab sirf bolti nahi: har sawaal ke
  baad patient ka jawab sunti hai (speech/DTMF). Serious jawab par
  "Doctor ko bata dete hain" bolke alert + doctor notification; jawab na mile
  toh ek baar sawaal dohrati hai. Call ka status (completed / no-answer /
  busy / failed) aur duration call log me dikhta hai. Iske liye bhi paid
  Twilio account + number chahiye; bina keys ke browser test hi chalega.
- **Visit history** — Aaya / Nahi aaya har baar ek alag visit record banta
  hai, purana kabhi mit-ta nahi. Mark karte time agla follow-up kitne din
  baad hai ye poochha jata hai; date set hote hi follow-up message apne aap
  schedule ho jata hai. Patient ke History tab me saari visits dikhti hain.
  Monthly report ab visits se ginti hai: aaya/nahi = is mahine ke visit
  record; due = is mahine hue visit + is mahine due pending follow-up, isliye
  Aaya mark karke date aage badhane par due ghata nahi. Excel/CSV me
  **Total Visits** aur **Last Visit** column bhi aata hai.

## Clinic fayda update (December 2026)

- **Doctor ko red-alert notification** — patient reply/call me serious baat aaye toh
  hospital mobile par usi channel (SMS/WhatsApp) se alert bheja jata hai. Keys na
  hon toh honestly **Simulated** likha aata hai; patient ko ye message nahi jata.
- **Serious words Hindi + negation** — Roman aur Devanagari dono samajhta hai
  (बुखार, दर्द, सांस...). "bukhar nahi hai" / "बुखार नहीं है" / "no fever" par alert
  nahi; "bukhar hai, dard nahi hai" par alert hai; "saans nahi aa raha" bhi alert hai.
- **Patient ki language me message** — Hindi / Bhojpuri / Magahi, teeno ke liye
  5 message templates (Medicine, Follow-up, Report Ready, Extra Test, Condition
  Check) aur browser live-call script bhi usi language me. Recording wali awaaz
  Hindi me hi hai.
- **Aaj ka kaam + monthly report** — dashboard par aaj ke follow-up, overdue
  follow-up aur recent reports; har row se patient khulta hai aur **Aaya / Nahi
  aaya** mark hota hai. "This Month" report clinic ka fayda dikhati hai:
  follow-up aaya/nahi aaya, reports, real vs simulated vs failed messages, calls, alerts.
- **Excel/CSV download** — Patients page aur dashboard se patient list Excel me
  khulne wali CSV me (Hindi naam sahi, formula-injection guard ke saath).
- **Backup download** — Settings se latest backup ZIP download karo aur server se
  alag jagah (laptop/Drive) rakho. In-app restore jaan-bujh kar nahi hai (live
  data par risky); manual restore steps neeche hain.
- **Messages Resume** — Stop ke baad patient detail se Resume dabao, auto
  reminders dobara schedule ho jate hain.
- **Patient archive + duplicate warning** — purane patient archive karo (data
  delete nahi hota, scheduled messages rukte hain, wapas la sakte ho). Same
  mobile + same naam/age-gender wala patient dobara add karo toh warning aati hai.
- **Hospital profile + logo** — Settings se naam/address/mobile/email badlo
  (Hospital ID nahi badalta) aur logo upload karo; dashboard/sidebar me dikhta hai.
- **Light theme, global search, print, skeleton** — sun/moon toggle (default dark
  pehle jaisa), top-bar patient search (Ctrl+K ya `/`), Print Today's List /
  Print Summary, dashboard numbers par shimmer loading.
- **WhatsApp code-ready** — upar wale update me dekhein. SMS aur voice call
  bhi UI me hain (upar correction dekhein); WhatsApp main/default hai.

## Security and reliability update

- **Many users at once** — connection queue, SQLite WAL mode, homepage gzip (128 KB → ~33 KB) and a short dashboard cache; local load test passes 500/500 homepage, 300/300 dashboard and 200/200 patient adds at the same time.
- **Staff login OFF means OFF now** — turning a staff login OFF, or resetting a staff password, immediately ends that staff member's live sessions too.
- **No more crash on wrong typing** — age, mobile, medicine time, follow-up days and similar fields are checked on the server with a clear message (for example "Age must be a number between 0 and 150") instead of a server error or nonsense data.
- **Login protection cannot be spoofed** — forwarded-IP headers are trusted only from the local HTTPS proxy, so rate limits cannot be bypassed by faking an IP header.
- **Stuck messages recover** — a message interrupted mid-send is picked up again by the scheduler instead of staying stuck forever.
- **Private data stays private** — API responses are marked no-store and every response carries browser security headers.

- **Safer passwords** — doctor and staff passwords are stored with PBKDF2 hashing. Older saved passwords are upgraded automatically after a successful login.
- **Safer OTP** — forgot-password OTP is 6 digits, expires in 10 minutes, allows limited attempts, and is sent on WhatsApp (main) or SMS to the hospital mobile when a provider is connected. OTP is never shown on screen.
- **Staff permission lock** — staff can search patients, view/update patient details and upload test results. Messages, calls, alerts, settings, staff management, activity and backup controls are doctor-only on the server too.
- **Automatic scheduled messages** — medicine reminders, follow-up messages and report-ready messages are processed in the background at their scheduled India time, on the chosen channel (WhatsApp default, SMS also available). Without provider keys they are honestly marked Simulated.
- **Real report upload** — JPG, PNG, WebP and PDF report files up to 8 MB can be uploaded and opened later from Test Results.
- **Daily backup** — database and uploaded report files are backed up automatically every day; the latest 14 daily backups are kept. Doctor can also create a backup from Settings.

## What's new in v5

- **Light (day) theme** — sun/moon button in the top bar switches the whole app between the dark theme and a clean light theme for bright clinic rooms; the choice is remembered on the laptop.
- **Global patient search** — a search box in the top bar on every page: type a name, Patient ID or mobile (or press `/` or `Ctrl+K`), click the result and that patient's file opens directly.
- **Print buttons** — "Print Today's List" on the dashboard and "Print Summary" on every patient print a clean paper copy (hospital name, today's messages and alerts / patient details and summaries).
- **Hospital logo** — Settings → Hospital Logo: upload your clinic's photo/logo once (auto-shrunk to 256px, saved in your own database); it then shows next to the big hospital name on the dashboard and in the sidebar.
- **Skeleton loading** — dashboard numbers shimmer softly while data loads instead of flashing zeros.

## What's new in v4

- **Bigger, wider pages** — layout now uses up to 1760px with roomier padding and bigger dashboard numbers; nothing is cut off on the right side any more (overflow fixes across the app shell, patient split view and grids).
- **Flowing colour background** — a light WebGL background (violet → teal on near-black) flows slowly behind every page, Comn-Studio style. It renders at reduced resolution, pauses when the tab is hidden, respects "reduce motion", and falls back to the old colour blobs if WebGL is unavailable.
- **Clickable dashboard strip** — the moving text under the hospital name is now clickable (Medicine Reminders → Messages, Follow-up Care → Patients, Report/Red Alerts → Alerts, Voice Calls → Calls) and pauses when you hover it.
- **Create Account feedback** — after creating an account you now see a clear green "Account created successfully!" message right at the form, the form clears, your Hospital ID is filled into Doctor Login automatically and the password box is focused. Errors scroll into view too.

Patient care messages **and voice calls** for small hospitals and clinics. Staff add a patient, and the system sends medicine reminders, follow-up messages, report-ready messages and extra-test messages — plus Hindi voice calls that ask fixed questions. The nurse only sees a red alert when something is wrong — a helper, not a burden.

## Design v3 (big premium editorial upgrade)

- **Dark premium look** — near-black background, richer animated violet→teal→blue silk mesh gradient hero/login panel, halftone dot texture, hairline borders, glassy dark cards with a soft inner top highlight. Original design inspired by premium editorial spacing principles (not copied from any site).
- **Big pages, whitespace first** — wider layout (up to 1500px), large page padding, big hero statement blocks, roomy cards and wide gaps between sections. Nothing feels cramped.
- **Premium typography** — extra-large light headlines (login hero up to 72px), big light page titles and stat numerals, small uppercase eyebrow labels above every section, serif (Georgia) patient names and taglines, calm 1.65 line-height body text.
- **Premium colour** — deep violet silk with teal and a hint of blue, slowly flowing; gradient pill buttons with a soft violet glow; gradient-ring avatars; purple only for active/hover/glow, red only for alerts.
- **Motion** — slow fade-rise page transitions, rotating taglines on the login hero, thin marquee band on the dashboard, floating blurred colour blobs. No bouncing.
- **Premium motion upgrade** — the silk gradient slowly flows (animated violet→teal), panels and cards rise in one after another (staggered fade-rise entrances on login, dashboard and patient cards), cards lift with a violet glow on hover, gradient buttons get a light shine sweep on hover, and the sidebar nav slides gently on hover. Motion stays slow and tasteful, and respects the system "reduce motion" setting.
- **Animated name + flowing background behind text** — the "Voice AI Care" name at the top (login hero and sidebar) is written in flowing white→violet→teal gradient letters with a soft reveal, the logo badge gently floats with a breathing glow, and a soft drifting glow moves behind the hero headlines and the dashboard hospital name so the text sits on a living premium background.
- **Login** — split screen: silk gradient panel with headline + rotating taglines on the left, clean underline-style forms on the right. The login screen shows **Doctor Login and Staff Login side by side** (Doctor left, Staff right), with **Create Account** centered in the middle below them. All three panels are the same size. **Forgot Password** is a link under Doctor Login. On first run (no account yet) a "New hospital? Create account below" hint is shown under the doctor login. On phone screens the panels stack: Doctor, then Staff, then Create Account.
- Buttons are violet→teal gradient pills with an arrow; purple is used only for active/hover states, teal for health/success, red only for alerts. Touch targets stay big (44px+) for nurse use.

All features, logins, APIs and data are unchanged — this is a visual restyle only. Old `voicecare.db` keeps working.

## What's new in v2

- **Premium structured design** — sidebar app (Dashboard, Patients, Messages, Calls, Alerts, Staff, Activity, Settings), big spacious pages, animated colorful 3D-style glass design. Dashboard stat cards show icon + real % change vs previous period, with a Patient Visits line chart (last 7 days) and Follow-up Status donut (this month) from real visit data.
- **Patients split view** — patient list on the left, details on the right side-by-side. Details show only when you click a patient (clean placeholder before that). The details panel is complete: header (avatar, name, Patient ID, age/gender, mobile, disease, language, follow-up, consent), quick stats (medicine times, messages sent, calls done, active alerts), action buttons (Call Patient, Send Message, Edit, Stop All Messages) and tabs — Overview / Medicine (today's reminders + replies) / Messages / Calls (with transcript) / Test Results / Edit. On mobile the list stacks on top and details open below with a smooth scroll. Direct link works too: `/?patient=RAM45M`.
- **Test Results** — staff (or doctor) open a patient → **Test Results** tab → type Test Name (e.g. "Blood Sugar"), Result (e.g. "Fasting 118 mg/dL") and an optional report photo/PDF file → **Upload Test Result**. Every entry shows **"Uploaded by <Name> (<Role>) — date, time"**, so the doctor can see exactly which staff member uploaded what and when. Uploading also schedules the Report Ready message automatically (with one-tap Stop), and the Activity page records "<Name> uploaded test result <Test> for <PatientID>".
- **Staff ID + Password login** — the doctor creates each staff account (name, Staff ID, password, role, optional mobile). Staff login with Staff ID + password only (no OTP for staff). Doctor can turn a staff login ON/OFF and reset any staff password from the Staff page.
- **Organization pass** — consistent page headers everywhere, red-alert count badge on the sidebar Alerts item, clear empty states ("No patients yet — Add your first patient"), dashboard in logical order (hero → stats → today's list → alerts → chart → summaries).
- **Voice Calls finished (browser test)** — the AI speaks Hindi questions aloud, the patient answers by microphone or typing, transcript + summary are saved, serious words (bukhar, dard, saans…) create a red alert.
- **Real SMS ready** — add Twilio keys in Settings and messages really send via Twilio; without keys they are honestly marked **Simulated**.
- **Settings page** — SMS + calling provider keys, Test SMS, calling Test Connection.
- Old v1 data (`voicecare.db`) keeps working — new tables are added automatically.

## First run — create your own account (no demo data)

This app starts **completely clean**: no demo hospital, no sample patients. You create everything yourself.

1. Start the app (steps below) and open it in your browser.
2. The login screen shows **Doctor Login (left) and Staff Login (right)** side by side. First time, use the **Create Account** section centered in the middle below them (the "New hospital? Create account below" hint under Doctor Login scrolls to it). Fill: Hospital/Clinic Name, Address, your own Unique Hospital ID (small letters, e.g. `myclinic`), Mobile, Email, and a password. **Doctor password rule:** at least **2 capital letters, 2 small letters, 2 numbers and 2 special characters (like @ # $)** — the app tells you exactly what is missing if the password is weak. (This rule is for the doctor password only; staff passwords just need 4+ characters.)
3. Login as Doctor with your Hospital ID + password. The dashboard starts empty — use **Add New Patient** to add your first real patient.
4. Add staff from the **Staff** page: Staff Name, **Staff ID** (you choose it, small letters/numbers, e.g. `sunita01`), **Password** (you set it), Mobile (optional, contact only), and Role. Role dropdown has Doctor, Nurse, Receptionist, Pharmacist, Lab Technician, Compounder, Ward Boy, Manager — or choose **Other** and type any custom role (e.g. "X-Ray Technician"). **Staff login = Staff ID + password** (the ones you created — tell the staff member both). Staff passwords are stored hashed, never in plain text. From the Staff page you can turn any staff login ON/OFF and **Reset Password** for a staff member anytime. Doctor login is only Hospital ID + password (no OTP); the **Forgot Password?** link under Doctor Login resets the doctor password with a WhatsApp OTP when a WhatsApp provider is connected.
5. Forgot password: enter Gmail / mobile number (or Hospital ID) → Send OTP → enter the 6-digit OTP received on the hospital mobile → set a new password (same doctor password rule: 2 capital, 2 small, 2 numbers, 2 special characters). For safety, OTP is never shown on screen.

**Reset everything:** stop the app, delete `voicecare.db`, `uploads/` and `backups/`, start again — back to a clean first run.

## Run on your laptop (Windows)

1. Download the ZIP from GitHub (green **Code** button → **Download ZIP**), or clone the repo.
2. Extract the ZIP to a folder (for example `Downloads\voice-ai-care`).
3. Open the **`laptop`** folder inside it.
4. Double-click **setup.bat** once. It only checks that Python is installed — no installs happen.
5. Double-click **run.bat**. Keep that black window open.
6. Your browser opens **http://127.0.0.1:8765** automatically. If it does not, open that address yourself.
7. First time: the login screen shows Doctor Login and Staff Login side by side — use the **Create Account** section centered in the middle below them to create your hospital account (see above), then login and add your staff and patients.

**To stop:** close the run.bat window, or press `Ctrl+C` in it.

## Website + App (install on phone)

The same app works as a **website** on your laptop and can be **installed as an app** on your phone (PWA):

1. Keep the laptop app running (`run.bat`). The black window prints two addresses: `http://127.0.0.1:8765` (laptop) and `http://<laptop-IP>:8765` (phone).
2. Connect your phone to the **same Wi-Fi** as the laptop and open the phone address in Chrome.
3. Tap **Install App** in the app sidebar when it appears — or use Chrome menu → **Add to Home Screen**. The app then opens full-screen with its own icon, like a normal app.

Honest note: Chrome's automatic install prompt needs a secure address (HTTPS or localhost). On a plain Wi-Fi `http://` address the **Add to Home Screen** shortcut still works and opens the app full-screen; for a full one-tap install prompt later, the app can be put behind HTTPS.

## Requirements

- Windows 10/11 laptop
- **Python 3.10 or newer only** — get it from https://www.python.org/downloads/ and tick **"Add Python to PATH"** while installing.
- No pip installs. No internet needed at runtime (except real WhatsApp when provider keys are added).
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

## Real WhatsApp — setup

1. **MSG91 ya Twilio** account banao aur WhatsApp Business number jodo.
2. Har message type ka **template approve** karwao (Medicine, Follow-up,
   Report Ready, Extra Test, Condition Check, Doctor Alert, OTP). Template
   variable: body_1 = patient pehla naam (OTP me code), body_2 = hospital
   naam, body_3 = bimari/report jaankari.
3. App me **Settings → WhatsApp Provider** me provider chuno, keys + Template
   Name/SID bharo, **Save** karo. Provider Checklist wahi dikhegi ki kya
   bhar gaya, kya baki hai.
4. Twilio use kar rahe ho toh Settings me dikh raha **webhook URL** Twilio
   console ki Messaging webhook me daalo (HTTP POST) — patient ke jawab aur
   delivery status (Delivered/Failed) yahi se aayenge.
5. **Send Test WhatsApp** se apne number par test karo. Log me honestly
   **Sent/Delivered/Failed (Real WhatsApp)** ya **Sent (Simulated)** dikhega.

## Your data

Patient and hospital data is saved next to `app.py` in **`voicecare.db`**. Uploaded report files are saved in **`uploads/`**. Daily backup ZIP files are saved in **`backups/`** and include the database plus uploaded reports. Provider keys are saved in the database — keep the database, uploads and backups private.

**Backup download + manual restore:** Settings → **Download Latest Backup** se ZIP
download karke server se alag jagah (laptop/Drive) rakho. Restore karna ho toh:
1. App/service band karo (`systemctl stop voicecare` server par).
2. Purani `voicecare.db` aur `uploads/` ki ek copy alag rakho (galti ho toh wapas).
3. Backup ZIP kholo; usme ki `voicecare.db` ko app folder me rakho aur `uploads/`
   folder ko wahi copy karo.
4. File owner/permissions pehle jaise rakho, service start karo, login karke
   patients/messages check karo.
In-app restore button jaan-bujh kar nahi diya gaya — galat click se live data
ud sakta hai.

## What to test

1. First run → Doctor Login + Staff Login side by side (with "New hospital? Create account below" hint) → Create Account centered in the middle below them (try a weak password like `abc123` — it should be rejected naming what's missing; a password with 2 capital + 2 small + 2 numbers + 2 special characters works) → Doctor login → empty Dashboard with friendly empty states.
2. Patients → click a patient in the left list → details open on the right → check tabs (Overview, Medicine, Messages, Calls, Test Results, Edit) and the action buttons. As staff, upload a test result (Blood Sugar / Fasting 118) → login as doctor → the entry shows "Uploaded by <Staff Name> (Nurse) — date, time".
3. Add New Patient → fill the sections (slip photo preview is available; fill details manually for now) → Save. Patient ID is automatic (Ramesh, 45, Male → `RAM45M`).
4. Messages → compose and send. Only one automatic message goes per patient; more need a button.
5. **Calls → Call Patient** → hear the Hindi AI voice → answer by mic (Chrome) or type **"Bukhar hai"** → End Call & Save → red alert appears.
6. Alerts → Mark Resolved. Staff → add a staff member (Staff ID + password) → login as that staff with ID + password → turn their login OFF as doctor → their login is blocked with a clear message → Reset Password → login with the new password works.
7. Settings → Test SMS without keys (says Simulated honestly), Test Connection for calling.

## Tech (for developers)

Single `app.py`, pure Python standard library (`http.server` + `sqlite3` + `json` + `urllib` for Twilio). Embedded single-page frontend (inline CSS/JS, canvas chart, Web Speech API for voice), JSON APIs, local SQLite file. Server: `http://127.0.0.1:8765`.

## License

MIT
