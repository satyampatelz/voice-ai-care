#!/usr/bin/env python3
"""
Voice AI Care — Laptop Demo (standalone, no installs needed)
Pure Python standard library only: http.server + sqlite3 + json.
Run:  python app.py   ->  http://127.0.0.1:8765
Demo only: messages are simulated, nothing is really sent.
"""
import json, os, re, sqlite3, secrets, webbrowser, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs
from datetime import datetime, date, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "voicecare.db")
PORT = 8765
HOST = "127.0.0.1"

def now_iso():
    return datetime.now().isoformat(timespec="seconds")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = db(); c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS hospitals(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id TEXT UNIQUE, name TEXT,
      address TEXT, mobile TEXT, email TEXT, password TEXT);
    CREATE TABLE IF NOT EXISTS staff(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, name TEXT,
      mobile TEXT, role TEXT, login_on INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS patients(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_id TEXT,
      name TEXT, age INTEGER, gender TEXT, mobile TEXT, disease TEXT,
      medicine_times TEXT, medicine_end TEXT, language TEXT,
      followup_days INTEGER, followup_at TEXT, weight TEXT, height TEXT,
      address TEXT, consent INTEGER DEFAULT 0, report_name TEXT,
      messages_off INTEGER DEFAULT 0, created_by TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS messages(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_pk INTEGER,
      patient_id TEXT, type TEXT, body TEXT, status TEXT, automatic INTEGER DEFAULT 0,
      scheduled_at TEXT, created_by TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS alerts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_pk INTEGER,
      patient_id TEXT, text TEXT, created_at TEXT, seen INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS summaries(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_pk INTEGER,
      patient_id TEXT, text TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS activity(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, who TEXT,
      what TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS sessions(
      token TEXT PRIMARY KEY, hospital_pk INTEGER, who TEXT, role TEXT, created_at TEXT);
    """)
    conn.commit()
    # seed demo data on first run
    row = c.execute("SELECT id FROM hospitals WHERE hospital_id='sevaaspatal'").fetchone()
    if not row:
        c.execute("INSERT INTO hospitals(hospital_id,name,address,mobile,email,password) VALUES(?,?,?,?,?,?)",
                  ("sevaaspatal","Seva Aspatal","Main Road, Aurangabad, Bihar","9812345670","seva@example.com","Seva@1234"))
        hid = c.lastrowid
        c.execute("INSERT INTO staff(hospital_pk,name,mobile,role,login_on) VALUES(?,?,?,?,1)", (hid,"Sunita","9812345678","Nurse"))
        samples = [
            ("Ramesh Kumar",45,"M","9876501234","Diabetes",["08:00","21:00"],"Hindi",7),
            ("Sunita Devi",32,"F","9876501235","BP",["09:00"],"Bhojpuri",10),
            ("Kamla Devi",55,"F","9876501236","Diabetes",["08:00","13:00","21:00"],"Magahi",5),
            ("Om Prakash",5,"M","9876501237","Fever",["08:00","20:00"],"Hindi",3),
        ]
        for name,age,gender,mobile,disease,times,lang,days in samples:
            pid = make_patient_id(conn, hid, name, age, gender)
            fu = (datetime.now()+timedelta(days=days)).strftime("%Y-%m-%dT10:00")
            c.execute("""INSERT INTO patients(hospital_pk,patient_id,name,age,gender,mobile,disease,medicine_times,
              medicine_end,language,followup_days,followup_at,consent,created_by,created_at)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,'System',?)""",
              (hid,pid,name,age,gender,mobile,disease,json.dumps(times),
               (date.today()+timedelta(days=30)).isoformat(),lang,days,fu,now_iso()))
            ppk = c.lastrowid
            c.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at)
              VALUES(?,?,?,?,?,'Scheduled',1,?,'System',?)""",
              (hid,ppk,pid,"Medicine Reminder",f"Namaste {name.split()[0]} ji, Seva Aspatal se reminder: aaj ki dawai time par le lein.",now_iso(),now_iso()))
        conn.commit()
    conn.close()

def make_patient_id(conn, hospital_pk, name, age, gender):
    letters = re.sub(r"[^A-Za-z]","",name or "")[:3].upper() or "PAT"
    try: age = int(age)
    except Exception: age = 0
    age_str = f"{age:02d}" if age < 100 else str(age)
    g = (gender or "O").upper()[:1]
    if g not in "MFO": g = "O"
    base = f"{letters}{age_str}{g}"
    pid, n = base, 1
    while conn.execute("SELECT 1 FROM patients WHERE hospital_pk=? AND patient_id=?", (hospital_pk,pid)).fetchone():
        pid = f"{base}-{n}"; n += 1
    return pid

def log_activity(conn, hospital_pk, who, what):
    conn.execute("INSERT INTO activity(hospital_pk,who,what,created_at) VALUES(?,?,?,?)",
                 (hospital_pk,who,what,now_iso()))

def password_ok(pw):
    if len(pw or "") < 10: return "Password must be at least 10 characters."
    if len(re.findall(r"[A-Z]",pw)) < 3: return "Password needs at least 3 capital letters."
    if len(re.findall(r"[a-z]",pw)) < 3: return "Password needs at least 3 small letters."
    if len(re.findall(r"[0-9]",pw)) < 2: return "Password needs at least 2 digits."
    if len(re.findall(r"[^A-Za-z0-9]",pw)) < 2: return "Password needs at least 2 special characters (like @ # $)."
    return None

SERIOUS_WORDS = ["bukhar","fever","dard","pain","saans","breath","bleeding","khoon",
                 "ulti","vomit","chakkar","dizzy","behosh","unconscious","seene","chest","tez","severe"]

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def send_json(self, obj, code=200, cookie=None):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        if cookie: self.send_header("Set-Cookie", cookie)
        self.end_headers(); self.wfile.write(data)
    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0: return {}
        try: return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception: return {}
    def session(self, conn):
        raw = self.headers.get("Cookie") or ""
        ck = SimpleCookie(); ck.load(raw)
        if "vc_token" not in ck: return None
        row = conn.execute("SELECT * FROM sessions WHERE token=?", (ck["vc_token"].value,)).fetchone()
        return dict(row) if row else None
    def new_session(self, conn, hospital_pk, who, role):
        token = secrets.token_hex(16)
        conn.execute("INSERT INTO sessions(token,hospital_pk,who,role,created_at) VALUES(?,?,?,?,?)",
                     (token,hospital_pk,who,role,now_iso())); conn.commit()
        return f"vc_token={token}; Path=/; HttpOnly; SameSite=Lax"

    def do_GET(self):
        parsed = urlparse(self.path); path = parsed.path
        if path in ("/","/index.html"):
            data = HTML.encode()
            self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data); return
        conn = db()
        try:
            sess = self.session(conn)
            if path == "/api/me":
                if not sess: return self.send_json({"error":"Not logged in"},401)
                h = conn.execute("SELECT * FROM hospitals WHERE id=?", (sess["hospital_pk"],)).fetchone()
                return self.send_json({"who":sess["who"],"role":sess["role"],
                    "hospital":{"name":h["name"],"address":h["address"],"mobile":h["mobile"],"hospital_id":h["hospital_id"]}})
            if not sess: return self.send_json({"error":"Not logged in"},401)
            hid = sess["hospital_pk"]
            if path == "/api/dashboard":
                today = date.today().isoformat()
                msgs_today = conn.execute("SELECT COUNT(*) c FROM messages WHERE hospital_pk=? AND substr(scheduled_at,1,10)=?", (hid,today)).fetchone()["c"]
                fu_today = conn.execute("SELECT COUNT(*) c FROM patients WHERE hospital_pk=? AND substr(followup_at,1,10)=?", (hid,today)).fetchone()["c"]
                alerts = [dict(r) for r in conn.execute("SELECT * FROM alerts WHERE hospital_pk=? ORDER BY id DESC LIMIT 20",(hid,))]
                todays = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE hospital_pk=? AND substr(scheduled_at,1,10)=? ORDER BY id DESC LIMIT 30",(hid,today))]
                taken = conn.execute("SELECT COUNT(*) c FROM summaries WHERE hospital_pk=? AND substr(created_at,1,10)=?", (hid,today)).fetchone()["c"]
                return self.send_json({"messages_today":msgs_today,"followups_today":fu_today,
                    "alerts":alerts,"todays_messages":todays,"replies_today":taken,
                    "patients_total":conn.execute("SELECT COUNT(*) c FROM patients WHERE hospital_pk=?", (hid,)).fetchone()["c"]})
            if path == "/api/patients":
                q = (parse_qs(parsed.query).get("search",[""])[0] or "").strip()
                rows = conn.execute("SELECT * FROM patients WHERE hospital_pk=? ORDER BY id DESC",(hid,)).fetchall()
                out=[]
                for r in rows:
                    d=dict(r)
                    if q and q.lower() not in (d["patient_id"]+" "+d["name"]+" "+(d["mobile"] or "")).lower(): continue
                    try: d["medicine_times"]=json.loads(d["medicine_times"] or "[]")
                    except Exception: d["medicine_times"]=[]
                    out.append(d)
                return self.send_json({"patients":out})
            if path == "/api/messages":
                rows=[dict(r) for r in conn.execute("SELECT * FROM messages WHERE hospital_pk=? ORDER BY id DESC LIMIT 100",(hid,))]
                return self.send_json({"messages":rows})
            if path == "/api/alerts":
                return self.send_json({"alerts":[dict(r) for r in conn.execute("SELECT * FROM alerts WHERE hospital_pk=? ORDER BY id DESC LIMIT 50",(hid,))]})
            if path == "/api/staff":
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                return self.send_json({"staff":[dict(r) for r in conn.execute("SELECT * FROM staff WHERE hospital_pk=? ORDER BY id",(hid,))]})
            if path == "/api/activity":
                return self.send_json({"activity":[dict(r) for r in conn.execute("SELECT * FROM activity WHERE hospital_pk=? ORDER BY id DESC LIMIT 100",(hid,))]})
            if path == "/api/summaries":
                return self.send_json({"summaries":[dict(r) for r in conn.execute("SELECT * FROM summaries WHERE hospital_pk=? ORDER BY id DESC LIMIT 50",(hid,))]})
            return self.send_json({"error":"Not found"},404)
        finally: conn.close()

    def do_POST(self):
        path = urlparse(self.path).path; body = self.read_json(); conn = db()
        try:
            if path == "/api/login/doctor":
                h = conn.execute("SELECT * FROM hospitals WHERE hospital_id=? AND password=?",
                    ((body.get("hospital_id") or "").strip().lower(), body.get("password") or "")).fetchone()
                if not h: return self.send_json({"error":"Wrong Hospital ID or password."},401)
                cookie = self.new_session(conn, h["id"], "Doctor ("+h["name"]+")", "Doctor")
                log_activity(conn,h["id"],"Doctor","Doctor logged in"); conn.commit()
                return self.send_json({"ok":True,"role":"Doctor"},cookie=cookie)
            if path == "/api/login/staff":
                mobile=(body.get("mobile") or "").strip(); otp=(body.get("otp") or "").strip()
                s = conn.execute("SELECT * FROM staff WHERE mobile=?", (mobile,)).fetchone()
                if not s: return self.send_json({"error":"This mobile number is not added as staff. Ask the doctor to add you."},401)
                if not s["login_on"]: return self.send_json({"error":"Your login is OFF. Please contact the doctor."},403)
                if otp != "1234": return self.send_json({"error":"Wrong OTP. Demo OTP is 1234."},401)
                cookie = self.new_session(conn, s["hospital_pk"], s["name"], s["role"])
                log_activity(conn,s["hospital_pk"],s["name"],f"Staff logged in ({s['role']})"); conn.commit()
                return self.send_json({"ok":True,"role":s["role"]},cookie=cookie)
            if path == "/api/register":
                name=(body.get("name") or "").strip(); hid_str=(body.get("hospital_id") or "").strip().lower()
                if not name or not hid_str: return self.send_json({"error":"Hospital Name and Unique Hospital ID are required."},400)
                if not re.fullmatch(r"[a-z0-9_]+", hid_str): return self.send_json({"error":"Hospital ID must be small letters, numbers or underscore only."},400)
                err = password_ok(body.get("password") or "")
                if err: return self.send_json({"error":err},400)
                if conn.execute("SELECT 1 FROM hospitals WHERE hospital_id=?", (hid_str,)).fetchone():
                    return self.send_json({"error":"This Hospital ID is already taken. Choose another."},400)
                conn.execute("INSERT INTO hospitals(hospital_id,name,address,mobile,email,password) VALUES(?,?,?,?,?,?)",
                    (hid_str,name,body.get("address") or "",body.get("mobile") or "",body.get("email") or "",body.get("password")))
                conn.commit(); return self.send_json({"ok":True})
            if path == "/api/forgot/request":
                ident=(body.get("identifier") or "").strip().lower()
                h = conn.execute("SELECT * FROM hospitals WHERE lower(mobile)=? OR lower(email)=? OR hospital_id=?", (ident,ident,ident)).fetchone()
                if not h: return self.send_json({"error":"No hospital found with that mobile/email/ID."},404)
                return self.send_json({"ok":True,"demo_otp":"1234","message":"Demo OTP sent: 1234"})
            if path == "/api/forgot/reset":
                ident=(body.get("identifier") or "").strip().lower()
                if (body.get("otp") or "").strip() != "1234": return self.send_json({"error":"Wrong OTP. Demo OTP is 1234."},401)
                err = password_ok(body.get("new_password") or "")
                if err: return self.send_json({"error":err},400)
                h = conn.execute("SELECT * FROM hospitals WHERE lower(mobile)=? OR lower(email)=? OR hospital_id=?", (ident,ident,ident)).fetchone()
                if not h: return self.send_json({"error":"No hospital found."},404)
                conn.execute("UPDATE hospitals SET password=? WHERE id=?", (body.get("new_password"),h["id"])); conn.commit()
                return self.send_json({"ok":True})
            sess = self.session(conn)
            if path == "/api/logout":
                raw=self.headers.get("Cookie") or ""; ck=SimpleCookie(); ck.load(raw)
                if "vc_token" in ck: conn.execute("DELETE FROM sessions WHERE token=?", (ck["vc_token"].value,)); conn.commit()
                return self.send_json({"ok":True},cookie="vc_token=; Path=/; Max-Age=0")
            if not sess: return self.send_json({"error":"Not logged in"},401)
            hid = sess["hospital_pk"]; who = sess["who"]
            if path == "/api/patients":
                name=(body.get("name") or "").strip()
                if not name: return self.send_json({"error":"Patient name is required."},400)
                if not body.get("consent"): return self.send_json({"error":"Please tick: Patient agreed to receive AI messages."},400)
                age=body.get("age") or 0; gender=(body.get("gender") or "O").upper()[:1]
                pid = make_patient_id(conn,hid,name,age,gender)
                days = int(body.get("followup_days") or 7)
                fu = body.get("followup_at") or (datetime.now()+timedelta(days=days)).strftime("%Y-%m-%dT10:00")
                times = [t for t in (body.get("medicine_times") or []) if t][:3]
                conn.execute("""INSERT INTO patients(hospital_pk,patient_id,name,age,gender,mobile,disease,medicine_times,medicine_end,
                  language,followup_days,followup_at,weight,height,address,consent,report_name,created_by,created_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)""",
                  (hid,pid,name,int(age),gender,body.get("mobile") or "",body.get("disease") or "",json.dumps(times),
                   body.get("medicine_end") or "",body.get("language") or "Hindi",days,fu,body.get("weight") or "",
                   body.get("height") or "",body.get("address") or "",body.get("report_name") or "",who,now_iso()))
                ppk = conn.execute("SELECT last_insert_rowid() r").fetchone()["r"]
                # one automatic medicine reminder
                conn.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at)
                  VALUES(?,?,?,?,?,'Scheduled',1,?,'System',?)""",
                  (hid,ppk,pid,"Medicine Reminder",f"Namaste {name.split()[0]} ji, {body.get('disease','')} ki dawai time par le lein. - Seva Aspatal",now_iso(),now_iso()))
                log_activity(conn,hid,who,f"Added patient {name} ({pid})"); conn.commit()
                return self.send_json({"ok":True,"patient_id":pid,"id":ppk})
            m = re.match(r"/api/patients/(\d+)/(stop|report)$", path)
            if m:
                ppk=int(m.group(1)); p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                if m.group(2)=="stop":
                    conn.execute("UPDATE patients SET messages_off=1 WHERE id=?", (ppk,))
                    conn.execute("UPDATE messages SET status='Stopped' WHERE patient_pk=? AND status='Scheduled'", (ppk,))
                    log_activity(conn,hid,who,f"Stopped all messages for {p['patient_id']}")
                else:
                    rname=body.get("report_name") or "report.pdf"
                    conn.execute("UPDATE patients SET report_name=? WHERE id=?", (rname,ppk))
                    conn.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at)
                      VALUES(?,?,?,?,?,'Scheduled',1,?,'System',?)""",
                      (hid,ppk,p["patient_id"],"Report Ready",f"Namaste {p['name'].split()[0]} ji, aapki report taiyaar hai. Kripya hospital aakar le lein.",now_iso(),now_iso()))
                    log_activity(conn,hid,who,f"Report added for {p['patient_id']} ({rname})")
                conn.commit(); return self.send_json({"ok":True})
            if path == "/api/messages/send":
                ppk=int(body.get("patient_pk") or 0)
                p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                if p["messages_off"]: return self.send_json({"error":"Messages are OFF for this patient (Stop All Messages)."},400)
                mtype=body.get("type") or "Custom"
                defaults={"Medicine Reminder":f"Namaste {p['name'].split()[0]} ji, dawai time par le lein.",
                  "Follow-up":f"Namaste {p['name'].split()[0]} ji, doctor ne aapko milne bulaya hai. Kripya hospital aayein.",
                  "Report Ready":f"Namaste {p['name'].split()[0]} ji, aapki report taiyaar hai.",
                  "Extra Test":f"Namaste {p['name'].split()[0]} ji, ek extra jaanch karwani hai. Kripya hospital aayein.",
                  "Condition Check":f"Namaste {p['name'].split()[0]} ji, ab aapki tabiyat kaisi hai? Reply karke batayein."}
                text=body.get("body") or defaults.get(mtype,"")
                conn.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at)
                  VALUES(?,?,?,?,?,'Sent',0,?,?,?)""",(hid,ppk,p["patient_id"],mtype,text,now_iso(),who,now_iso()))
                log_activity(conn,hid,who,f"Sent {mtype} message to {p['patient_id']} (demo)"); conn.commit()
                return self.send_json({"ok":True})
            m = re.match(r"/api/messages/(\d+)/stop$", path)
            if m:
                conn.execute("UPDATE messages SET status='Stopped' WHERE id=? AND hospital_pk=? AND status='Scheduled'", (int(m.group(1)),hid))
                log_activity(conn,hid,who,f"Stopped scheduled message #{m.group(1)}"); conn.commit()
                return self.send_json({"ok":True})
            if path == "/api/reply/simulate":
                ppk=int(body.get("patient_pk") or 0); text=(body.get("text") or "").strip()
                p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p or not text: return self.send_json({"error":"Patient and reply text required"},400)
                serious = any(w in text.lower() for w in SERIOUS_WORDS)
                summary = f"{p['name']} ({p['patient_id']}) replied: \"{text}\"" + (" — SERIOUS, doctor ko batayein." if serious else " — sab theek lag raha hai.")
                conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",(hid,ppk,p["patient_id"],summary,now_iso()))
                if serious:
                    conn.execute("INSERT INTO alerts(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                        (hid,ppk,p["patient_id"],f"ALERT: {p['name']} — \"{text}\"",now_iso()))
                log_activity(conn,hid,who,f"Patient reply simulated for {p['patient_id']}"+(" (ALERT)" if serious else "")); conn.commit()
                return self.send_json({"ok":True,"alert":serious})
            if path == "/api/staff":
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                conn.execute("INSERT INTO staff(hospital_pk,name,mobile,role,login_on) VALUES(?,?,?,?,1)",
                    (hid,body.get("name") or "",body.get("mobile") or "",body.get("role") or "Nurse"))
                log_activity(conn,hid,who,f"Added staff {body.get('name')} ({body.get('role')})"); conn.commit()
                return self.send_json({"ok":True})
            m = re.match(r"/api/staff/(\d+)/toggle$", path)
            if m:
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                s=conn.execute("SELECT * FROM staff WHERE id=? AND hospital_pk=?",(int(m.group(1)),hid)).fetchone()
                if not s: return self.send_json({"error":"Staff not found"},404)
                newv = 0 if s["login_on"] else 1
                conn.execute("UPDATE staff SET login_on=? WHERE id=?", (newv,s["id"]))
                log_activity(conn,hid,who,f"Staff {s['name']} login {'ON' if newv else 'OFF'}"); conn.commit()
                return self.send_json({"ok":True,"login_on":newv})
            return self.send_json({"error":"Not found"},404)
        finally: conn.close()

    def do_PUT(self):
        path=urlparse(self.path).path; body=self.read_json(); conn=db()
        try:
            sess=self.session(conn)
            if not sess: return self.send_json({"error":"Not logged in"},401)
            m=re.match(r"/api/patients/(\d+)$",path)
            if not m: return self.send_json({"error":"Not found"},404)
            ppk=int(m.group(1))
            times=[t for t in (body.get("medicine_times") or []) if t][:3]
            conn.execute("""UPDATE patients SET name=?,age=?,gender=?,mobile=?,disease=?,medicine_times=?,medicine_end=?,
              language=?,followup_days=?,followup_at=?,weight=?,height=?,address=?,report_name=? WHERE id=? AND hospital_pk=?""",
              (body.get("name"),int(body.get("age") or 0),(body.get("gender") or "O").upper()[:1],body.get("mobile") or "",
               body.get("disease") or "",json.dumps(times),body.get("medicine_end") or "",body.get("language") or "Hindi",
               int(body.get("followup_days") or 7),body.get("followup_at") or "",body.get("weight") or "",body.get("height") or "",
               body.get("address") or "",body.get("report_name") or "",ppk,sess["hospital_pk"]))
            log_activity(conn,sess["hospital_pk"],sess["who"],f"Edited patient #{ppk}"); conn.commit()
            return self.send_json({"ok":True})
        finally: conn.close()

HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Voice AI Care — Demo</title>
<style>
*{box-sizing:border-box} body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;background:linear-gradient(135deg,#fdfbfb,#ebedee);color:#1f2430}
.topbar{background:linear-gradient(90deg,#0ea5a4,#2563eb,#7c3aed);color:#fff;padding:14px 16px;position:sticky;top:0;z-index:10}
.topbar h1{margin:0;font-size:22px} .topbar small{opacity:.9}
.wrap{max-width:980px;margin:0 auto;padding:14px}
.card{background:#fff;border-radius:16px;padding:16px;margin:12px 0;box-shadow:0 6px 24px rgba(31,36,48,.08)}
.btn{display:inline-block;border:0;border-radius:12px;padding:12px 18px;font-size:16px;font-weight:600;cursor:pointer;background:linear-gradient(90deg,#0ea5a4,#2563eb);color:#fff;margin:4px 4px 4px 0}
.btn.alt{background:#eef2ff;color:#2563eb} .btn.red{background:linear-gradient(90deg,#ef4444,#f97316)} .btn.green{background:linear-gradient(90deg,#22c55e,#0ea5a4)}
.btn.small{padding:8px 12px;font-size:14px}
input,select,textarea{width:100%;padding:12px;border:1px solid #d7dce6;border-radius:10px;font-size:16px;margin:6px 0 12px}
label{font-weight:600;font-size:14px} .tabs{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}
.tab{padding:10px 16px;border-radius:999px;background:#eef2ff;cursor:pointer;font-weight:600}
.tab.on{background:linear-gradient(90deg,#0ea5a4,#2563eb);color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.stat{border-radius:14px;padding:14px;color:#fff} .stat b{font-size:26px;display:block}
.s1{background:linear-gradient(135deg,#0ea5a4,#22c55e)} .s2{background:linear-gradient(135deg,#2563eb,#7c3aed)}
.s3{background:linear-gradient(135deg,#f59e0b,#f97316)} .s4{background:linear-gradient(135deg,#ef4444,#ec4899)}
.alertbox{background:#fef2f2;border:2px solid #ef4444;border-radius:12px;padding:12px;margin:8px 0}
.err{background:#fef2f2;color:#b91c1c;border-radius:10px;padding:10px;margin:8px 0;display:none}
.ok{background:#ecfdf5;color:#047857;border-radius:10px;padding:10px;margin:8px 0;display:none}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;background:#eef2ff;font-size:12px;font-weight:700}
.demo-note{background:#fffbeb;border:1px dashed #f59e0b;border-radius:10px;padding:10px;font-size:14px}
.patient{border:1px solid #e5e9f2;border-radius:12px;padding:12px;margin:8px 0}
.hidden{display:none} img.preview{max-width:100%;border-radius:12px;margin:8px 0}
nav.mainnav{display:flex;gap:8px;flex-wrap:wrap}
@media(max-width:640px){.btn{width:100%}}
</style></head><body>
<div class="topbar"><h1>Voice AI Care</h1><small>Patient care messages for your hospital — Demo</small>
<div id="hospitalLine" style="margin-top:6px;font-size:14px"></div></div>
<div class="wrap">
<div class="demo-note"><b>Demo — not really sent.</b> Messages are simulated on this laptop only. Nothing goes to real SMS/WhatsApp.</div>

<!-- LOGIN -->
<div id="authView">
 <div class="card">
  <div class="tabs"><div class="tab on" id="tabDoctor" onclick="showAuth('doctor')">Doctor Login</div>
  <div class="tab" id="tabStaff" onclick="showAuth('staff')">Staff Login</div>
  <div class="tab" id="tabRegister" onclick="showAuth('register')">Create Account</div>
  <div class="tab" id="tabForgot" onclick="showAuth('forgot')">Forgot Password</div></div>
  <div class="err" id="authErr"></div><div class="ok" id="authOk"></div>

  <div id="authDoctor">
    <div class="demo-note">Demo Doctor: Hospital ID <b>sevaaspatal</b> · Password <b>Seva@1234</b>
    <button class="btn small green" onclick="fillDoctor()">One-tap fill demo login</button></div>
    <label>Hospital ID (small letters)</label><input id="d_hid" placeholder="sevaaspatal">
    <label>Password</label><input id="d_pw" type="password">
    <button class="btn" onclick="doctorLogin()">Login as Doctor</button>
  </div>
  <div id="authStaff" class="hidden">
    <div class="demo-note">Demo Nurse: Sunita · Mobile <b>9812345678</b> · OTP <b>1234</b>
    <button class="btn small green" onclick="fillStaff()">One-tap fill demo staff</button></div>
    <label>Mobile Number</label><input id="s_mobile" placeholder="9812345678">
    <label>OTP (demo OTP is 1234)</label><input id="s_otp" placeholder="1234">
    <button class="btn" onclick="staffLogin()">Login as Staff</button>
  </div>
  <div id="authRegister" class="hidden">
    <label>Hospital / Clinic Name</label><input id="r_name">
    <label>Address</label><input id="r_address">
    <label>Unique Hospital ID (small letters)</label><input id="r_hid" placeholder="myclinic">
    <label>Mobile</label><input id="r_mobile">
    <label>Email</label><input id="r_email">
    <label>Password (min 10: 3 Capital, 3 small, 2 digits, 2 special)</label><input id="r_pw" type="password">
    <button class="btn" onclick="register()">Create Account</button>
  </div>
  <div id="authForgot" class="hidden">
    <label>Mobile / Email / Hospital ID</label><input id="f_id">
    <button class="btn alt" onclick="forgotReq()">Send Demo OTP</button>
    <label>OTP (demo OTP is 1234)</label><input id="f_otp">
    <label>New Password (min 10: 3 Capital, 3 small, 2 digits, 2 special)</label><input id="f_pw" type="password">
    <button class="btn" onclick="forgotReset()">Set New Password</button>
  </div>
 </div>
</div>

<!-- APP -->
<div id="appView" class="hidden">
 <div class="card"><nav class="mainnav">
  <button class="btn small" onclick="showPage('dash')">Today's List</button>
  <button class="btn small alt" onclick="showPage('patients')">Patients</button>
  <button class="btn small alt" onclick="showPage('messages')">Message Log</button>
  <button class="btn small alt" id="staffBtn" onclick="showPage('staff')">Staff</button>
  <button class="btn small alt" onclick="showPage('activity')">Who Did What</button>
  <button class="btn small red" onclick="logout()">Logout</button></nav>
  <div style="margin-top:8px">Logged in as: <b id="whoLine"></b></div></div>

 <div id="page-dash">
   <div class="grid"><div class="stat s1"><b id="stMsg">0</b>Messages today</div>
   <div class="stat s2"><b id="stFu">0</b>Follow-ups today</div>
   <div class="stat s3"><b id="stRep">0</b>Patient replies today</div>
   <div class="stat s4"><b id="stAlert">0</b>Red alerts</div></div>
   <div class="card"><h3>Red Alerts (only on trouble)</h3><div id="alertList">No alerts.</div></div>
   <div class="card"><h3>Today's Messages</h3><div id="todayMsgs">—</div></div>
   <div class="card"><h3>Saved Summaries</h3><div id="summaryList">—</div></div>
 </div>

 <div id="page-patients" class="hidden">
   <div class="card"><h3>Search Patient (ID / Name / Mobile)</h3>
   <input id="searchBox" placeholder="RAM45M or Ramesh" oninput="loadPatients()">
   <button class="btn green" onclick="toggleAdd()">+ Add New Patient</button>
   <div id="addForm" class="hidden">
     <h4>Add Patient</h4>
     <label>Slip / Prescription Photo (demo — preview only)</label>
     <input type="file" accept="image/*" onchange="previewSlip(event)"><img id="slipImg" class="preview hidden">
     <button class="btn small alt" onclick="sampleSlip()">Use Sample Slip (auto-fill demo)</button>
     <label>Name *</label><input id="p_name"><label>Age *</label><input id="p_age" type="number">
     <label>Gender</label><select id="p_gender"><option value="M">Male (M)</option><option value="F">Female (F)</option><option value="O">Other (O)</option></select>
     <label>Mobile</label><input id="p_mobile"><label>Disease (Bimari)</label><input id="p_disease">
     <label>Medicine Times (time only, up to 3)</label><div id="timesBox"></div>
     <button class="btn small alt" onclick="addTime()">+ Add medicine time</button>
     <label>Medicine End Date (kab tak)</label><input id="p_medend" type="date">
     <label>Language</label><select id="p_lang"><option>Hindi</option><option>Bhojpuri</option><option>Magahi</option></select>
     <label>Follow-up — days after (date + 10:00 AM auto)</label><input id="p_days" type="number" value="7" onchange="autoFu()">
     <label>Follow-up Date & Time (editable)</label><input id="p_fu" type="datetime-local">
     <label>Weight (optional)</label><input id="p_weight"><label>Height (optional)</label><input id="p_height">
     <label>Address (optional)</label><input id="p_address">
     <label>Report File Name (demo, name only)</label><input id="p_report" placeholder="blood-test.pdf">
     <label><input type="checkbox" id="p_consent" style="width:auto"> Patient agreed to receive AI messages</label><br>
     <div class="err" id="pErr"></div><button class="btn" onclick="savePatient()">Save Patient</button>
   </div></div>
   <div class="card"><h3>Patients</h3><div id="patientList">—</div></div>
 </div>

 <div id="page-messages" class="hidden"><div class="card"><h3>Message Log</h3><div id="msgLog">—</div></div></div>
 <div id="page-staff" class="hidden"><div class="card"><h3>Staff (Doctor only)</h3>
   <label>Name</label><input id="st_name"><label>Mobile</label><input id="st_mobile">
   <label>Role</label><select id="st_role"><option>Nurse</option><option>Doctor</option></select>
   <button class="btn" onclick="addStaff()">Add Staff</button><div id="staffList" style="margin-top:12px">—</div></div></div>
 <div id="page-activity" class="hidden"><div class="card"><h3>Who Did What</h3><div id="actList">—</div></div></div>
</div>
</div>
<script>
let ME=null, PATIENTS=[];
function $(id){return document.getElementById(id)}
function err(id,msg){let e=$(id);e.textContent=msg;e.style.display=msg?'block':'none'}
async function api(path,method='GET',body){
  let opt={method,headers:{'Content-Type':'application/json'}};
  if(body) opt.body=JSON.stringify(body);
  let r=await fetch(path,opt); let d={}; try{d=await r.json()}catch(e){}
  if(!r.ok) throw new Error(d.error||'Something went wrong'); return d;
}
function showAuth(which){
  ['doctor','staff','register','forgot'].forEach(x=>{$('auth'+x[0].toUpperCase()+x.slice(1)).classList.toggle('hidden',x!==which);
    $('tab'+x[0].toUpperCase()+x.slice(1)).classList.toggle('on',x===which);});
  err('authErr','');
}
function fillDoctor(){$('d_hid').value='sevaaspatal';$('d_pw').value='Seva@1234'}
function fillStaff(){$('s_mobile').value='9812345678';$('s_otp').value='1234'}
async function doctorLogin(){try{await api('/api/login/doctor','POST',{hospital_id:$('d_hid').value,password:$('d_pw').value});enterApp()}catch(e){err('authErr',e.message)}}
async function staffLogin(){try{await api('/api/login/staff','POST',{mobile:$('s_mobile').value,otp:$('s_otp').value});enterApp()}catch(e){err('authErr',e.message)}}
async function register(){try{await api('/api/register','POST',{name:$('r_name').value,address:$('r_address').value,hospital_id:$('r_hid').value,mobile:$('r_mobile').value,email:$('r_email').value,password:$('r_pw').value});let o=$('authOk');o.textContent='Account created. Now login as Doctor.';o.style.display='block';showAuth('doctor')}catch(e){err('authErr',e.message)}}
async function forgotReq(){try{let d=await api('/api/forgot/request','POST',{identifier:$('f_id').value});let o=$('authOk');o.textContent=d.message;o.style.display='block'}catch(e){err('authErr',e.message)}}
async function forgotReset(){try{await api('/api/forgot/reset','POST',{identifier:$('f_id').value,otp:$('f_otp').value,new_password:$('f_pw').value});let o=$('authOk');o.textContent='Password changed. Login now.';o.style.display='block';showAuth('doctor')}catch(e){err('authErr',e.message)}}
async function logout(){await api('/api/logout','POST',{});location.reload()}
async function enterApp(){
  ME=await api('/api/me');
  $('authView').classList.add('hidden');$('appView').classList.remove('hidden');
  $('whoLine').textContent=ME.who+' ('+ME.role+')';
  $('hospitalLine').textContent=ME.hospital.name+' · '+ME.hospital.address+' · '+ME.hospital.mobile;
  if(ME.role!=='Doctor') $('staffBtn').style.display='none';
  addTime();autoFu();loadDash();loadPatients();
}
function showPage(p){['dash','patients','messages','staff','activity'].forEach(x=>$('page-'+x).classList.toggle('hidden',x!==p));
  if(p==='dash')loadDash(); if(p==='patients')loadPatients(); if(p==='messages')loadMsgs(); if(p==='staff')loadStaff(); if(p==='activity')loadAct();}
async function loadDash(){let d=await api('/api/dashboard');$('stMsg').textContent=d.messages_today;$('stFu').textContent=d.followups_today;$('stRep').textContent=d.replies_today;$('stAlert').textContent=d.alerts.length;
  $('alertList').innerHTML=d.alerts.length?d.alerts.map(a=>'<div class="alertbox"><b>'+a.patient_id+'</b> — '+a.text+'<br><small>'+a.created_at+'</small></div>').join(''):'No alerts. All good.';
  $('todayMsgs').innerHTML=d.todays_messages.length?d.todays_messages.map(m=>'<div><span class="badge">'+m.status+'</span> <b>'+m.patient_id+'</b> '+m.type+': '+m.body+'</div>').join(''):'No messages today.';
  let s=await api('/api/summaries');$('summaryList').innerHTML=s.summaries.length?s.summaries.map(x=>'<div>'+x.text+' <small>'+x.created_at+'</small></div>').join(''):'No summaries yet.';}
function toggleAdd(){$('addForm').classList.toggle('hidden')}
function addTime(v){let box=$('timesBox');if(box.children.length>=3)return;let i=document.createElement('input');i.type='time';i.className='mtime';if(v)i.value=v;box.appendChild(i)}
function autoFu(){let days=parseInt($('p_days').value||7);let d=new Date();d.setDate(d.getDate()+days);d.setHours(10,0,0,0);$('p_fu').value=d.toISOString().slice(0,16)}
function previewSlip(e){let f=e.target.files[0];if(!f)return;let img=$('slipImg');img.src=URL.createObjectURL(f);img.classList.remove('hidden')}
function sampleSlip(){$('p_name').value='Kamla Devi';$('p_age').value=55;$('p_gender').value='F';$('p_mobile').value='9876501236';$('p_disease').value='Diabetes';$('timesBox').innerHTML='';['08:00','13:00','21:00'].forEach(addTime);$('p_lang').value='Magahi';$('p_days').value=5;autoFu();$('p_consent').checked=true;alert('Sample slip filled (demo OCR). Check and edit any field, then Save.')}
async function savePatient(){err('pErr','');try{
  let times=[...document.querySelectorAll('.mtime')].map(x=>x.value).filter(Boolean);
  let d=await api('/api/patients','POST',{name:$('p_name').value,age:parseInt($('p_age').value||0),gender:$('p_gender').value,mobile:$('p_mobile').value,disease:$('p_disease').value,medicine_times:times,medicine_end:$('p_medend').value,language:$('p_lang').value,followup_days:parseInt($('p_days').value||7),followup_at:$('p_fu').value,weight:$('p_weight').value,height:$('p_height').value,address:$('p_address').value,report_name:$('p_report').value,consent:$('p_consent').checked});
  alert('Patient saved. Patient ID: '+d.patient_id);loadPatients();loadDash();}catch(e){err('pErr',e.message)}}
async function loadPatients(){let q=encodeURIComponent($('searchBox').value||'');let d=await api('/api/patients?search='+q);PATIENTS=d.patients;
  $('patientList').innerHTML=PATIENTS.length?PATIENTS.map(p=>'<div class="patient"><b>'+p.patient_id+'</b> · '+p.name+', '+p.age+', '+p.gender+' · '+p.disease+'<br>Mobile: '+p.mobile+' · Language: '+p.language+' · Medicine: '+(p.medicine_times||[]).join(', ')+' · Follow-up: '+(p.followup_at||'').replace('T',' ')+(p.messages_off?' <span class="badge">Messages OFF</span>':'')+
  '<br><button class="btn small" onclick="sendMsg('+p.id+',\'Medicine Reminder\')">Medicine Reminder</button><button class="btn small alt" onclick="sendMsg('+p.id+',\'Follow-up\')">Follow-up</button><button class="btn small alt" onclick="sendMsg('+p.id+',\'Report Ready\')">Report Ready</button><button class="btn small alt" onclick="sendMsg('+p.id+',\'Extra Test\')">Extra Test</button><button class="btn small alt" onclick="sendMsg('+p.id+',\'Condition Check\')">Condition Check</button><button class="btn small alt" onclick="customMsg('+p.id+')">Custom</button><button class="btn small alt" onclick="addReport('+p.id+')">Add Report</button><button class="btn small red" onclick="stopAll('+p.id+')">Stop All Messages</button>'+
  '<br><input id="reply-'+p.id+'" placeholder="Patient reply simulator — try: Bukhar hai"><button class="btn small green" onclick="simulateReply('+p.id+')">Simulate Patient Reply</button></div>').join(''):'No patients found.';}
async function sendMsg(id,type){try{await api('/api/messages/send','POST',{patient_pk:id,type});alert(type+' message sent (demo — not really sent).');loadDash()}catch(e){alert(e.message)}}
async function customMsg(id){let t=prompt('Custom message text:');if(!t)return;try{await api('/api/messages/send','POST',{patient_pk:id,type:'Custom',body:t});alert('Custom message sent (demo).')}catch(e){alert(e.message)}}
async function addReport(id){let n=prompt('Report file name (demo):','blood-test.pdf');if(!n)return;await api('/api/patients/'+id+'/report','POST',{report_name:n});alert('Report added. Report Ready message scheduled (demo).')}
async function stopAll(id){if(!confirm('Stop all messages for this patient?'))return;await api('/api/patients/'+id+'/stop','POST',{});loadPatients()}
async function simulateReply(id){let t=$('reply-'+id).value;if(!t)return;let d=await api('/api/reply/simulate','POST',{patient_pk:id,text:t});alert(d.alert?'RED ALERT created! Check Today\'s List.':'Reply saved quietly (no alert).');loadDash()}
async function loadMsgs(){let d=await api('/api/messages');$('msgLog').innerHTML=d.messages.length?d.messages.map(m=>'<div><span class="badge">'+m.status+'</span> <b>'+m.patient_id+'</b> '+m.type+(m.automatic?' (auto)':'')+': '+m.body+' <small>'+m.created_at+'</small>'+(m.status==='Scheduled'?' <button class="btn small red" onclick="stopMsg('+m.id+')">Stop</button>':'')+'</div>').join(''):'No messages yet.'}
async function stopMsg(id){await api('/api/messages/'+id+'/stop','POST',{});loadMsgs()}
async function loadStaff(){let d=await api('/api/staff');$('staffList').innerHTML=d.staff.length?d.staff.map(s=>'<div class="patient"><b>'+s.name+'</b> · '+s.role+' · '+s.mobile+' · Login: '+(s.login_on?'ON':'OFF')+' <button class="btn small '+(s.login_on?'red':'green')+'" onclick="toggleStaff('+s.id+')">'+(s.login_on?'Turn OFF':'Turn ON')+'</button></div>').join(''):'No staff yet.'}
async function addStaff(){await api('/api/staff','POST',{name:$('st_name').value,mobile:$('st_mobile').value,role:$('st_role').value});loadStaff()}
async function toggleStaff(id){await api('/api/staff/'+id+'/toggle','POST',{});loadStaff()}
async function loadAct(){let d=await api('/api/activity');$('actList').innerHTML=d.activity.length?d.activity.map(a=>'<div><b>'+a.who+'</b> — '+a.what+' <small>'+a.created_at+'</small></div>').join(''):'No activity yet.'}
(async()=>{try{await api('/api/me');enterApp()}catch(e){}})();
</script></body></html>
"""

def main():
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
    print(f"Voice AI Care Demo running at {url}")
    print("Press Ctrl+C to stop.")
    def open_browser():
        try: webbrowser.open(url)
        except Exception: pass
    threading.Timer(0.8, open_browser).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")

if __name__ == "__main__":
    main()
