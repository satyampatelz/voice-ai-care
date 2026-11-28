# Voice AI Care — Design Review (28 Nov 2026 night)

Review of Satyam's App Flow design (Voice_AI_Care_App_Flow_by_Satyam.md). Asked by Satyam: "isko aur better bana skte hai ya kuchh change Krna chahiye, badhiya se sochho kuchh galat hai kya". Honest review below — what is right, what is wrong/risky, what to change. No change is final until Satyam approves it.

## Jo sahi hai (rakho)
- Hospital khud apni ID choose kare, chhota aur yaad rakhne wala system hai.
- Patient ID naam+age+gender se banta hai — nurse ko yaad rahega, slip pe likhna easy hai.
- Dawai ka naam na rakhna privacy ke liye accha hai, form bhi halka rehta hai.
- Call doctor ke set kiye kaam pe jana — control doctor ke paas hai, AI apne man se nahi bolegi.
- Summary dashboard + WhatsApp dono pe — ek jagah band ho toh doosri pe pata chalega.
- Patient ko SMS + WhatsApp dono pe message — jiske paas smartphone nahi, usko bhi milega.

## 3 badi galti / risk (pehle ye sudhaaro)

### 1. Patient ID se privacy leak + age badalne pe ID badalna
- RAM45M guess karna easy hai: naam Ramesh, age 45, Male pata ho toh koi bhi ID bana ke patient ki details dekh sakta hai. ID hi password jaisa kaam kar raha hai, ye galat hai.
- Age har saal badhti hai: aaj 45 wala RAM45M, agle saal 46 ho jayega toh ID RAM46M ho jayegi kya? ID badlegi toh purani report/history alag ho jayegi.
- Do alag hospital me same RAM45M ho sakta hai — search me confusion hoga.
**Sudhaar:** ID ek baar bane, kabhi na badle (age usi time ki use ho, baad me age update ho par ID same rahe). Search sirf ID se nahi, hospital login ke andar hi ho (bina login koi search na kar sake). Patient ID hospital ke andar hi unique maana jaye, doosre hospital ka same ID chalega kyunki login alag hai.

### 2. Ek hospital = ek hi login, aur password bahut zyada sakht
- Real clinic me doctor, nurse, compounder alag-alag log hote hain. Ek hi ID/password sab share karenge toh kaun ne kya kiya, pata nahi chalega. Password leak hua toh poora hospital data gaya.
- Password rule (3 capital + 3 small + 2 digit + 2 special) bahut sakht hai — staff bhool jayega, kagaz pe likh ke rakh dega, baar-baar OTP reset hoga.
**Sudhaar:** Hospital account ke andar staff login bhi ho — kam se kam Doctor aur Nurse do role. Password thoda easy rakho (min 8, 1 capital, 1 small, 1 number, 1 special) ya OTP login ka option bhi do.

### 3. Call kab trigger hogi aur call na uthe toh kya — ye clear nahi hai
- Report ready / Extra jaanch / Condition check call kab jayegi? Doctor button dabayega, ya report upload hote hi auto call jayegi? Ye tay nahi hai.
- Call na uthe, phone band ho, ya patient follow-up pe na aaye — toh kya hoga? Dobara call kab jayegi?
- Har call me AI kya poochegi? Fixed sawaal tay nahi hain. Bina fixed script ke AI galti se diagnosis jaisi baat bol sakti hai — ye sabse bada legal risk hai.
**Sudhaar:** Har call type ke liye ek button/trigger tay karo (eg: Report upload → "Call karo" button). Call na uthe toh 30 min baad ek baar dobara, phir message. Har call ke liye 3-4 fixed sawaal pehle se likho, AI usi se bahar nahi jayegi.

## 5 improvement jo abhi add karne chahiye (FINAL — Satyam ne 28 Nov night confirm kiya: "Haan, 5 improvement design me final karo"; final design file ke section 9 me add ho gaye hain)

1. **Language field:** Patient form me "Bhasha: Hindi / Bhojpuri / Magahi" add karo. Bina iske AI kis bhasha me bolegi, pata nahi chalega. Yahi is product ki sabse badi taakat hai.
2. **Consent (ijazat):** Patient add karte time ek tick box: "Patient ne AI call ke liye haan bola hai". Bina ijazat call/record karna DPDP Act me risk hai.
3. **Call band karne ka option:** Treatment khatm ho, patient theek ho jaye, ya dawai band ho — toh us patient ki call band karne ka "Call OFF" button chahiye. Warna purane patient ko bhi roz call jati rahegi, paisa bhi lagega, patient pareshan bhi hoga.
4. **Dawai kab tak:** Dawai Time ke saath "kab tak" (end date) bhi ho, ya doctor dawai time edit kar sake. Dawai badli toh purane time pe call jana galat hoga.
5. **Aaj ki list (Today page):** Dashboard pe sirf hospital ka naam nahi, "Aaj kisko call jayegi, kisne dawai li, kisne nahi li, kiska alert hai" — ye list nurse ke liye sabse kaam ki hai.

## Baad me add kar sakte hain (abhi zaroori nahi)
- Search naam/mobile se bhi ho, sirf ID se nahi (ID bhool jaye toh kaam aayega).
- Ghar wale ka number optional (patient ka phone ghar pe ho toh).
- Follow-up se ek din pehle reminder message, phir us din call.
- Bimari ki common list se choose karna (sugar/diabetes ek hi naam se rahe).
- Hospital ID me number bhi allowed ho (sirf letter me ID jaldi khatm ho jayengi), aur duplicate ID pe system bole "ye ID pehle se hai".

## Satyam ka faisla (28 Nov night)
- **Galti 1 (Patient ID) pe Satyam ne kaha: "patient id se dikkat nhi hai"** — matlab Patient ID wala design jaisa hai waisa hi rahega, usme koi change nahi karna hai.
- Galti 2 aur 3 kaise theek karein, ye Satyam ne poochha hai. Neeche unke simple sudhaar diye hain (proposed, Satyam ke confirm ke baad hi design me final honge).

### Galti 2 ka sudhaar — Staff login (FINAL — Satyam ne 28 Nov night confirm kiya: "Haan, 2nd wala design me final karo"; final design file ke section 1 aur 2B me add ho gaya hai)
- Hospital ka main account tumhara wala hi rahega (Unique ID + password, sirf doctor/owner ke liye).
- Uske andar "Staff Add karo" button hoga: naam, mobile number, role (Doctor / Nurse) choose karo.
- Staff apne mobile pe OTP se login karega — password yaad rakhne ka jhanjhat nahi.
- Doctor sab kuch kar sakega (patient add, follow-up set, report dekhna, staff add). Nurse patient add, dawai time, summary dekhna kar sakegi, lekin hospital ki setting/report delete nahi kar sakegi.
- Isse pata chalega kisne kya kiya, aur ek ka password leak ho toh poora hospital data nahi jayega.

### Galti 3 ka sudhaar — Call trigger + 1-call rule + fixed sawaal (FINAL — Satyam ne 28 Nov night confirm kiya: "Haan, 3rd wala design me final karo"; final design file ke section 7 me add ho gaya hai, retry wala hissa Satyam ke apne rule se hai: 1 hi auto call, dusri call button se, call na uthe toh message auto)
**Call kab jayegi (trigger):**
1. Roz dawai reminder — auto, dawai time pe khud jayegi.
2. Follow-up day call — auto, doctor ke set day+time pe khud jayegi.
3. Report ready call — report upload ke baad "Patient ko call karke batao" button dabane pe jayegi (auto nahi).
4. Extra jaanch call — doctor patient page pe jaanch ka naam likh ke "Call karo" button dabayega, tab jayegi.
5. Condition check call — doctor/nurse "Abhi condition check karo" button dabayega, tab jayegi.

**Call na uthe toh (Satyam ka faisla, 28 Nov night — auto-retry wala purana proposal badal gaya hai):**
- Sirf **1 hi auto call** jayegi (Satyam: "1 hi call jaye 2nd ke liye dabana pde"). 30 minute baad wali auto dobara call **nahi** hogi.
- Dusri baar call karni ho toh doctor/nurse ko **button dabana padega**.
- Call na uthe toh **SMS + WhatsApp message auto jayega** (Satyam: "Call na uthe toh message auto jaye"), aur dashboard pe "Call nahi utha" likh jayega.
- Follow-up pe patient na aaye wala agle-din wala auto call/message abhi confirm pending hai (1-call wale rule se ye bhi button wala hoga ya auto, ye Satyam se confirm karna baki hai).

**Fixed sawaal (AI isse bahar nahi jayegi):**
- Dawai reminder: "Subah wali goli khayi?" → Na ho toh "Bhool gaye ya tabiyat theek nahi?"
- Follow-up: "Aaj doctor se milne aana tha, aayenge?" + "Tabiyat kaisi hai, bukhar/dard/saans ki dikkat toh nahi?"
- Report ready: "Aapki report aa gayi hai, hospital aake doctor se miliye."
- Extra jaanch: "Doctor ne ek aur jaanch boli hai, kab karwayenge?"
- Condition check: "Tabiyat kaisi hai?" + bukhar/dard/saans wale sawaal.
- Serious shabd (bukhar, dard, saans) sune toh AI salah nahi degi, sirf bolegi "Doctor ko bata dete hain" aur nurse ko turant alert jayega.

## Paisa wala point (imaandaari se)
- Roz dawai reminder sabse mehenga hissa hai: 100 patient × 2 call roz = 200 call roz. SMS + WhatsApp dono pe message matlab double kharcha. Clinic ko ye kharcha samajh aana chahiye, warna woh band kar dega. Isiliye "Call OFF" aur sirf zaroori patient pe reminder wala control zaroori hai.
