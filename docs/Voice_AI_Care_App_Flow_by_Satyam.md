# Voice AI Care — App/Website Flow (Satyam's handwritten design, 28 Nov 2026)

Source: handwritten photo shared by Satyam on 28 Nov 2026 (workspace/user/files/c03633f3-d1fc-4bc3-a5e4-0a46dc2aabbb_0_5fam.jpg). Transcribed and cleaned below. This is Satyam's own design for the hospital/clinic side of the product — discuss-first, no build go-ahead yet.

## 1. Website / App open
- App/website open hota hai.
- **Login ke 2 option honge (FINAL, Satyam ne 28 Nov night confirm kiya: "Haan, 2nd wala design me final karo"):**
  1. **Doctor Login:** Hospital Unique ID + Password se login. Ye wala login sirf doctor/owner ke paas rahega.
  2. **Staff Login:** Staff apne mobile number + OTP se login karega. Staff ko doctor wala ID/password kabhi nahi chahiye hoga aur kabhi milega bhi nahi.
- **Forgot password (Doctor Login ke liye):** Mobile OTP / Gmail OTP se verify karke naya password set karna.

## 2. Create account (Hospital / Clinic registration)
Form: "Please fill hospital/clinic details"
1. Hospital / Clinic Name (eg: xyz)
2. Address (Add)
3. Unique Hospital ID
4. Mobile — OTP se verify
5. Gmail — OTP se verify (dono OTP se verify)
6. Password — min 10 characters: 3 capital, 3 small, 2 digit, 2 special. "Your choice" option noted.

Login successful ke baad dashboard khulta hai, upar Hospital/Clinic Name, Address, Mobile dikhta hai.

## 2A. Unique Hospital ID rule (Satyam, 28 Nov night)
- Hospital khud apni Unique Hospital ID choose karega.
- ID ke sabhi letters small (lowercase) honge.

## 2B. Staff Login — kaise kaam karega (FINAL, 28 Nov night)
Design review ki Galti 2 ka sudhaar, Satyam ne pasand karke final kiya ("Oo wow badhiya", phir "Haan, 2nd wala design me final karo").
1. Doctor apne main login (Hospital ID + password) se andar jayega.
2. Doctor "Staff Add karo" button dabayega: staff ka naam, mobile number, aur role (Doctor / Nurse) dalega. Ye sirf pehle din ek baar ka kaam hai (1 minute).
3. Staff apne phone pe app kholega, "Staff Login" choose karega, apna mobile number dalega, OTP aayega, login ho jayega. Password yaad rakhna nahi hai.
4. Staff ko sirf apna kaam dikhega: Nurse patient add kar sakegi, dawai time dal sakegi, aaj ki list aur summary dekh sakegi — lekin hospital password badalna, staff add karna, report delete karna wala button usko dikhega hi nahi. Doctor ko sab kuch dikhega.
5. Staff naukri chhode toh doctor ek click me uska login band kar dega. Main hospital password badalne ki zaroorat nahi padegi.
6. Dashboard pe dikhega kisne kya kiya (eg: "Sunita ne dawai time dala, Dr. Sharma ne follow-up date dali").

## 3. Patient search
- Patient ID unique hoga.
- Search box me Patient ID dalo toh us patient ki details aa jayegi.

## 3A. Patient ID rule (Satyam, 28 Nov night) — FINAL: bina dash
Format: first 3 capital letters of Name + Age (2 digit) + first capital letter of Gender. Beech me koi dash nahi hoga (Satyam ne 28 Nov night confirm kiya: "Haan, bina dash final karo").
- Example: Ramesh, 45, Male → RAM45M
- Example: Sunita, 32, Female → SUN32F
- Agar same ID repeat ho jaye toh last me -1, -2, -3 ... jod ke aage badhega (eg: RAM45M-1, RAM45M-2). Dash sirf is repeat wale suffix me aayega.
- Edge-case rule (FINAL, Satyam ne 28 Nov night confirm kiya: "Haan, ye rule final karo"): naam 3 letter se chhota ho toh jitna hai utna hi capital (Om → OM); age 10 se kam ho toh aage 0 lag ke 2 digit (5 → 05); age 99 se zyada ho toh jitna hai utna hi (102 → 102); Gender Male = M, Female = F, Other = O. Example: Om, 5, Male → OM05M.

## 4. Create New Patient
"Create New" ka option hoga. Fields:
1. Name, Age, Gender, Mobile no., Bimari (disease)
   - Optional: weight, height, address, aur apne se bhi kuch add kar sakte hain
2. Dawai ka Time — sirf time hoga, dawai ka naam nahi (Satyam ne 28 Nov night confirm kiya: "Sirf dawai ka time"). Ek patient ke 2-3 time add ho sakenge, jaise subah + raat (Satyam ne 28 Nov night confirm kiya: "Subah + raat, 2-3 time add ho sake"). AI har time pe roz reminder call karegi, jaise "subah wali goli khayi?". Field patient form me **Bimari ke just neeche** rahega (Satyam ne 28 Nov night confirm kiya: "Haan, Bimari ke neeche rakho").
3. Follow-up Date + Time — doctor day ke saath time bhi set karega (Satyam ne 28 Nov night confirm kiya: "Doctor time bhi set karega"). Usi day, usi time pe follow-up call jayegi.
4. Report — Doctor wala, sab type ka report (eg: blood test, etc.)

## 5. Call kab aur kyun jayegi — 5 type ke call + message (Satyam, 28 Nov night)
Satyam ka idea: zyada-tar call doctor ke set kiye hue kaam pe jayegi, aur roz wala dawai reminder bhi saath me rahega (Satyam ne 28 Nov night confirm kiya: "Roz dawai reminder bhi rakho").

1. **Roz dawai reminder call:** Har din dawai ke time pe call jayegi — "subah wali goli khayi?" type ki. Patient form me sirf dawai ka time hoga, dawai ka naam nahi hoga (final, 28 Nov night).
2. **Follow-up day call:** Doctor patient ke liye day + time daal dega ki kab aana hai, kitne din baad, kis time call jaye (final, 28 Nov night: doctor time bhi set karega). Jab woh day/time aayega toh Care AI call karegi — "Hum XXX hospital se YYY patient ke liye call kar rahe hain, abhi woh kaise hain..." — phir jo bhi conversation ho, woh record/summary hogi.
3. **Report ready call:** Report aa gaya ho toh call karke batayegi ki report aa gaya hai.
4. **Extra jaanch call:** Koi extra jaanch/test karwana ho toh uske liye call karegi.
5. **Condition check call:** Patient ki condition/haal pata karna ho toh call karegi.
6. **Message:** Patient ko message jayega ki "aapko aana chahiye, aapko doctor ne milne ko bola tha" — matlab follow-up ke liye bulawa. Ye message **SMS + WhatsApp dono pe** jayega (Satyam ne 28 Nov night confirm kiya: "SMS + WhatsApp dono pe"), taaki jiske paas WhatsApp nahi hai usko SMS pe mil jaye.

## 6. Call ke baad summary/alert kahan jayega (Satyam, 28 Nov night) — FINAL: Dashboard + WhatsApp dono pe
Har call ke baad ek-line summary banegi (jaise "Ramesh ji — dawai kha li" ya "bukhar hai, dekhna padega"). Ye summary nurse/doctor ko **dashboard pe bhi dikhegi aur WhatsApp pe bhi jayegi** (Satyam ne 28 Nov night confirm kiya: "Dashboard + WhatsApp dono pe"). Serious wala alert bhi isi tarah dono jagah jayega, taaki dashboard band ho toh bhi WhatsApp pe turant pata chal jaye.

## 7. Call kaise jayegi — trigger, 1-call rule, fixed sawaal (FINAL, 28 Nov night)
Design review ki Galti 3 ka sudhaar, Satyam ne confirm karke final kiya: "Haan, 3rd wala design me final karo".

**Call kab jayegi (trigger):**
1. Roz dawai reminder call — **auto**, dawai ke time pe khud jayegi.
2. Follow-up day call — **auto**, doctor ke set kiye day+time pe khud jayegi.
3. Report ready call — report upload ke baad **"Patient ko call karke batao" button** dabane pe jayegi (auto nahi).
4. Extra jaanch call — doctor jaanch ka naam likh ke **"Call karo" button** dabayega, tab jayegi.
5. Condition check call — doctor/nurse **"Abhi condition check karo" button** dabayega, tab jayegi.

**Call na uthe toh (Satyam ka rule):**
- Sirf **1 hi auto call** jayegi (Satyam: "1 hi call jaye 2nd ke liye dabana pde"). 30 minute baad wali auto dobara call nahi hogi.
- Dusri baar call karni ho toh doctor/nurse ko **button dabana padega**.
- Call na uthe toh **SMS + WhatsApp message auto jayega** (Satyam: "Call na uthe toh message auto jaye"), aur dashboard pe "Call nahi utha" likh jayega.

**Fixed sawaal (AI isse bahar nahi jayegi):**
- Dawai reminder: "Subah wali goli khayi?" → Na ho toh "Bhool gaye ya tabiyat theek nahi?"
- Follow-up: "Aaj doctor se milne aana tha, aayenge?" + "Tabiyat kaisi hai, bukhar/dard/saans ki dikkat toh nahi?"
- Report ready: "Aapki report aa gayi hai, hospital aake doctor se miliye."
- Extra jaanch: "Doctor ne ek aur jaanch boli hai, kab karwayenge?"
- Condition check: "Tabiyat kaisi hai?" + bukhar/dard/saans wale sawaal.
- Serious shabd (bukhar, dard, saans) sune toh AI salah nahi degi, sirf bolegi "Doctor ko bata dete hain" aur nurse/doctor ko turant alert jayega (dashboard + WhatsApp dono pe, section 6 ke hisaab se).

## 8. Voice (awaaz) — FINAL: Female voice, chauthi wali (28 Nov night)
Satyam ne pehle kaha "Female hi chahiye", phir 4 female sample sunke chauthi wali pasand ki ("Chauthi wali female voice final karo").
- **Voice type:** Female (mahila), nurse jaisi naram aur dostana awaaz.
- **Sample file:** workspace/your_files/voice-ai-care-sample-female4.mp3 (voice ID: avocado_v2:vd2_quirky_basket, Indian female, speed 88, language hi).
- **Bolne ka style:** Dheere-dheere, saaf-saaf, pyar se; patient ko naam se izzat se bulayegi (eg: "Namaste Ramesh chacha, hum Seva Hospital se bol rahe hain. Subah wali goli kha li na?"). Robotic IVR wali awaaz ("1 dabayein") nahi hogi.
- **Bhasha:** Abhi sample Hindi me hai; asli product me patient ki bhasha (Bhojpuri/Hindi/Magahi) ke hisaab se bolegi, Bhojpuri wala rang aur badhaya jayega.

## 9. 5 chhote improvement — FINAL (28 Nov night, Satyam ne confirm kiya: "Haan, 5 improvement design me final karo")
1. **Bhasha wala field:** Patient form me "Bhasha — Hindi / Bhojpuri / Magahi" field rahega. AI usi bhasha me bolegi jo patient samajhta hai (eg: Ramesh chacha Bhojpuri wale hain toh unko Bhojpuri me call jayegi).
2. **Ijazat (consent) wala tick box:** Patient add karte time tick box — "Patient ne AI call ke liye haan bola hai". Bina ijazat call karna kanoon me risk hai, isse hospital safe rahega.
3. **Call OFF button:** Patient theek ho jaye ya treatment khatm ho jaye toh ek button se uski call band ho jayegi. Warna theek hue patient ko bhi roz call jati rahegi, paisa bhi lagega, patient pareshan bhi hoga.
4. **Dawai kab tak:** Dawai Time ke saath "kab tak chalegi" wali date bhi hogi, aur doctor dawai time badal (edit) bhi sakega. Dawai badli toh purane time pe call nahi jayegi.
5. **Aaj ki list (dashboard pe):** Dashboard khulte hi nurse ko dikhega — aaj kisko call jayegi, kisne dawai li, kisne nahi li, kiska alert hai. Ye nurse ke liye sabse kaam ki screen hogi.

## 10. Auto Mode — helper, bojh nahi (FINAL, 28-29 Nov night, Satyam ka faisla)
Satyam ka saaf rule: "Ye helper hona chahiye, bojh nahi. Nurse, doctor ya koi bhi staff — kisi ka kaam badhna nahi chahiye, sabse zyada easy aur automatic hona chahiye." Isi hisaab se design me ye badlaav final hue (Satyam: "1st wala photo dale khud se bhar jaye, galat ho toh staff edit bhi kar de, voice se bharne wala sahi nahi hai. Baaki sab 2,3,4 theek hai"):
1. **Patient add photo se auto-fill hoga (voice se nahi):** Staff doctor ki slip/prescription ki photo dalega, form khud bhar jayega (naam, age, bimari, dawai time, follow-up). Kuch galat bhar jaye toh staff wahi pe edit karke theek kar dega. Bolke (voice se) form bharne wala option **nahi** rakhenge — Satyam ne use reject kiya ("voice se bharne wala sahi nahi hai"). Patient ID pehle se auto banta hai (section 3A).
2. **Button wali call bhi auto ho jayegi (section 7 ka trigger wala hissa isse badal gaya):** Report upload hote hi report-ready call khud jayegi (thodi der baad, taaki aadhi report pe call na jaye; nurse chahe toh ek tap me rok sakegi). Doctor slip pe jaanch tick kare toh extra jaanch wali call bhi khud jayegi. Haal-chaal (condition check) wali call schedule se khud jayegi (jaise har 3 din me ek baar). 1-call wala rule (section 7) waisa hi rahega — dusri call ke liye button dabana padega.
3. **Sirf dikkat pe alert, sab theek toh chup (section 6 ka summary wala hissa isse badal gaya):** Nurse ko roz saari summary nahi padhni padegi. Sab theek hai toh kuch nahi aayega; sirf jab bukhar/dard/dawai miss jaisi dikkat ho, tabhi laal alert aayega (dashboard + WhatsApp dono pe). Summary dashboard pe save rahegi, dekhna ho toh dekh sakte hain.
4. **Doctor sirf din bolega, baaki auto (section 4 ka follow-up wala hissa isse badal gaya):** Doctor ko date-time set nahi karna padega. Sirf "7 din baad bulana hai" — date aur subah 10 baje ka time system khud laga dega. Doctor chahe toh time badal sakega.

## 11. Abhi ke liye sirf Message, Call baad me (FINAL, 29 Nov, Satyam ka faisla)
Satyam: "Call wala abhi bas aise hi rahega, usko use nahi karenge, message wala rakhenge."
- **Call wala hissa (section 5, 7, 8) design me rahega, lekin abhi use nahi hoga.** Female voice bhi final hai (section 8), woh baad ke liye save rahegi.
- **Abhi sirf message wala hissa chalega:** Dawai reminder, follow-up bulawa, report ready, extra jaanch — ye sab **SMS + WhatsApp message** se jayega (section 5 point 6 wala channel final hai). Auto Mode (section 10) message pe bhi waisa hi lagega: photo se patient add, message auto, sirf dikkat pe alert, doctor sirf din bolega.
- **App + Website dono chahiye (Satyam, 29 Nov):** Ek hi cheez banegi jo computer pe website jaise aur phone pe app jaise khulegi (icon, full screen). Play Store wala asli app baad me banega, jab demo chal jayega.
- **Demo ka order (proposed, Satyam ka go-ahead pending):** Step 1 demo website/dashboard (login, photo se patient add, aaj ki list) → Step 2 message system jodna → Step 3 Satyam ke khud ke number pe test → Step 4 ek clinic me chhota test, phir asli app. Call system iske baad aayega, jab Satyam bolega.

## Open points to discuss next (not in the drawing yet)
- App flow ke saare chhote point ab final ho gaye hain (28 Nov night): design review ki Galti 2 (Staff Login, section 1 + 2B), Galti 3 (call trigger + 1-call rule + fixed sawaal, section 7 — trigger wala hissa ab section 10 ke Auto Mode se badal gaya hai), voice (section 8), 5 chhote improvement (section 9), Auto Mode (section 10), aur abhi-sirf-message wala faisla (section 11) — sab final. Galti 1 (Patient ID) Satyam ke faisle se jaisi hai waisi hi rahegi, usme koi change nahi. Aage ke bade sawaal: pehle demo ke liye kaun si bimari se shuru karein (diabetes/BP ya general?), Bihar me koi clinic/ASHA connection hai kya jahan se pehla test ho, aur demo banana kab shuru karna hai (Step 1 ka go-ahead) — teeno pe Satyam ka faisla pending hai.
