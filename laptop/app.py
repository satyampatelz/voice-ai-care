#!/usr/bin/env python3
"""
Voice AI Care — Laptop v2 (standalone, no installs needed)
Pure Python standard library only: http.server + sqlite3 + json.
Run:  python app.py   ->  http://127.0.0.1:8765
v2: premium structured UI, browser voice-call test (SpeechSynthesis +
SpeechRecognition), real SMS via Twilio when keys are added in Settings.
Without provider keys, messages/calls are clearly marked Simulated/Test.
"""
import json, os, re, sqlite3, secrets, webbrowser, threading, base64, hashlib, hmac, time, zipfile, mimetypes, gzip, csv, io, subprocess, tempfile, shlex, shutil
from html import escape as html_escape
from xml.sax.saxutils import escape as xml_escape
import urllib.request, urllib.parse, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs
from datetime import datetime, date, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "voicecare.db")
UPLOAD_DIR = os.path.join(BASE, "uploads")
BACKUP_DIR = os.path.join(BASE, "backups")
PORT = 8765
HOST = "0.0.0.0"  # reachable from phone on same Wi-Fi too
SESSION_DAYS = 30
OTP_MINUTES = 10
MAX_REPORT_BYTES = 8 * 1024 * 1024
IST = timezone(timedelta(hours=5, minutes=30), "IST")

def now_dt():
    return datetime.now(IST).replace(tzinfo=None)

def today_ist():
    return now_dt().date()

def now_iso():
    return now_dt().isoformat(timespec="seconds")

class _Conn(sqlite3.Connection):
    """Connection whose commit() retries briefly on a locked database
    instead of failing the request. The transaction is still open when
    commit hits a lock, so retrying commit cannot duplicate writes."""
    def commit(self):
        for attempt in range(8):
            try:
                return super().commit()
            except sqlite3.OperationalError as e:
                if "locked" not in str(e).lower() or attempt == 7:
                    raise
                time.sleep(0.05 * (2 ** attempt))

def db():
    conn = sqlite3.connect(DB_PATH, timeout=30, factory=_Conn)
    conn.row_factory = sqlite3.Row
    # WAL (enabled once in init_db, stored in the DB file) lets readers run
    # while one writer writes. busy_timeout makes writers queue inside
    # SQLite instead of erroring; synchronous=NORMAL is the safe WAL
    # setting (still crash-safe, far fewer fsyncs than FULL).
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA cache_size = -8000")
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA mmap_size = 67108864")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = db(); c = conn.cursor()
    try:
        c.execute("PRAGMA journal_mode = WAL")
    except Exception:
        pass
    c.executescript("""
    CREATE TABLE IF NOT EXISTS hospitals(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id TEXT UNIQUE, name TEXT,
      address TEXT, mobile TEXT, email TEXT, password TEXT);
    CREATE TABLE IF NOT EXISTS staff(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, name TEXT,
      mobile TEXT, role TEXT, login_on INTEGER DEFAULT 1,
      staff_id TEXT, password TEXT);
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
    CREATE TABLE IF NOT EXISTS calls(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_pk INTEGER,
      patient_id TEXT, type TEXT, transcript TEXT, summary TEXT, outcome TEXT,
      duration_sec INTEGER DEFAULT 0, channel TEXT DEFAULT 'Browser Test',
      created_by TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS settings(
      hospital_pk INTEGER, key TEXT, value TEXT, PRIMARY KEY(hospital_pk, key));
    CREATE TABLE IF NOT EXISTS otps(
      id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, identifier TEXT,
      otp TEXT, used INTEGER DEFAULT 0, created_at TEXT);
    CREATE TABLE IF NOT EXISTS reports(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_pk INTEGER,
      patient_id TEXT, name TEXT, created_by TEXT, created_at TEXT,
      result TEXT, role TEXT, file_name TEXT, description TEXT, staff_id TEXT,
      file_path TEXT, file_type TEXT, file_size INTEGER);
    CREATE TABLE IF NOT EXISTS auth_attempts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_key TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS visits(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_pk INTEGER,
      patient_id TEXT, visit_date TEXT, outcome TEXT, next_followup_at TEXT,
      note TEXT, created_by TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS talk_links(
      id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_pk INTEGER, patient_pk INTEGER,
      patient_id TEXT, token_hash TEXT UNIQUE, call_type TEXT,
      expires_at TEXT, revoked INTEGER DEFAULT 0, used_count INTEGER DEFAULT 0,
      last_used_at TEXT, created_by TEXT, created_at TEXT);
    """)
    # v2 column upgrades on old DBs (safe if already present)
    for stmt in ("ALTER TABLE alerts ADD COLUMN resolved INTEGER DEFAULT 0",
                 "ALTER TABLE alerts ADD COLUMN source TEXT DEFAULT 'Message'",
                 "ALTER TABLE staff ADD COLUMN staff_id TEXT",
                 "ALTER TABLE staff ADD COLUMN password TEXT",
                 "ALTER TABLE reports ADD COLUMN result TEXT",
                 "ALTER TABLE reports ADD COLUMN role TEXT",
                 "ALTER TABLE reports ADD COLUMN file_name TEXT",
                 "ALTER TABLE sessions ADD COLUMN staff_id TEXT",
                 "ALTER TABLE activity ADD COLUMN actor_name TEXT",
                 "ALTER TABLE activity ADD COLUMN actor_id TEXT",
                 "ALTER TABLE activity ADD COLUMN actor_role TEXT",
                 "ALTER TABLE activity ADD COLUMN patient_pk INTEGER",
                 "ALTER TABLE activity ADD COLUMN patient_id TEXT",
                 "ALTER TABLE reports ADD COLUMN description TEXT",
                 "ALTER TABLE reports ADD COLUMN staff_id TEXT",
                 "ALTER TABLE reports ADD COLUMN file_path TEXT",
                 "ALTER TABLE reports ADD COLUMN file_type TEXT",
                 "ALTER TABLE reports ADD COLUMN file_size INTEGER",
                 "ALTER TABLE messages ADD COLUMN sent_at TEXT",
                 "ALTER TABLE messages ADD COLUMN attempts INTEGER DEFAULT 0",
                 "ALTER TABLE messages ADD COLUMN last_error TEXT",
                 "ALTER TABLE sessions ADD COLUMN expires_at TEXT",
                 "ALTER TABLE otps ADD COLUMN hospital_pk INTEGER",
                 "ALTER TABLE otps ADD COLUMN expires_at TEXT",
                 "ALTER TABLE otps ADD COLUMN attempts INTEGER DEFAULT 0",
                 "ALTER TABLE messages ADD COLUMN claimed_at TEXT",
                 "ALTER TABLE alerts ADD COLUMN notified_status TEXT",
                 "ALTER TABLE alerts ADD COLUMN notified_at TEXT",
                 "ALTER TABLE patients ADD COLUMN followup_outcome TEXT",
                 "ALTER TABLE patients ADD COLUMN followup_outcome_at TEXT",
                 "ALTER TABLE patients ADD COLUMN archived INTEGER DEFAULT 0",
                 "ALTER TABLE patients ADD COLUMN archived_at TEXT",
                 "ALTER TABLE calls ADD COLUMN twilio_sid TEXT",
                 "ALTER TABLE calls ADD COLUMN answer_token_hash TEXT",
                 "ALTER TABLE calls ADD COLUMN status TEXT",
                 "ALTER TABLE calls ADD COLUMN answer_retry INTEGER DEFAULT 0",
                 "ALTER TABLE messages ADD COLUMN provider_msg_id TEXT",
                 "ALTER TABLE messages ADD COLUMN delivery_status TEXT"):
        try: c.execute(stmt)
        except Exception: pass
    # Indexes for the hot paths (dashboard counts, patient search,
    # scheduler scan, per-patient history). IF NOT EXISTS = safe on
    # every start, including the live DB.
    for stmt in (
        "CREATE INDEX IF NOT EXISTS idx_patients_hosp ON patients(hospital_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_patients_pid ON patients(hospital_pk, patient_id)",
        "CREATE INDEX IF NOT EXISTS idx_patients_followup ON patients(hospital_pk, followup_at)",
        "CREATE INDEX IF NOT EXISTS idx_messages_hosp_sched ON messages(hospital_pk, scheduled_at)",
        "CREATE INDEX IF NOT EXISTS idx_messages_hosp_created ON messages(hospital_pk, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_messages_patient ON messages(patient_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_messages_due ON messages(status, scheduled_at)",
        "CREATE INDEX IF NOT EXISTS idx_alerts_hosp ON alerts(hospital_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_alerts_patient ON alerts(patient_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_calls_hosp_created ON calls(hospital_pk, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_calls_patient ON calls(patient_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_summaries_hosp_created ON summaries(hospital_pk, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_summaries_patient ON summaries(patient_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_activity_hosp ON activity(hospital_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_activity_patient ON activity(hospital_pk, patient_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_reports_patient ON reports(patient_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_staff_hosp ON staff(hospital_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_staff_login ON staff(lower(staff_id))",
        "CREATE INDEX IF NOT EXISTS idx_otps_lookup ON otps(kind, hospital_pk, used, id)",
        "CREATE INDEX IF NOT EXISTS idx_auth_attempts ON auth_attempts(attempt_key, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_visits_hosp_date ON visits(hospital_pk, visit_date)",
        "CREATE INDEX IF NOT EXISTS idx_visits_patient ON visits(patient_pk, id)",
        "CREATE INDEX IF NOT EXISTS idx_messages_provider_id ON messages(provider_msg_id)",
        "CREATE INDEX IF NOT EXISTS idx_talk_links_token ON talk_links(token_hash)",
        "CREATE INDEX IF NOT EXISTS idx_talk_links_patient ON talk_links(patient_pk, id)",
    ):
        try: c.execute(stmt)
        except Exception: pass
    # Purane followup_outcome se ek baar visit backfill. Idempotent:
    # jis patient ka visit record hai, use dobara nahi banata.
    try:
        c.execute("""INSERT INTO visits(hospital_pk,patient_pk,patient_id,visit_date,
                       outcome,next_followup_at,note,created_by,created_at)
                     SELECT hospital_pk,id,patient_id,
                            COALESCE(NULLIF(followup_outcome_at,''),created_at),
                            followup_outcome,NULL,
                            'Purana record (visit history se pehle)','System',
                            COALESCE(NULLIF(followup_outcome_at,''),created_at)
                     FROM patients
                     WHERE followup_outcome IS NOT NULL AND followup_outcome<>''
                       AND NOT EXISTS (SELECT 1 FROM visits WHERE visits.patient_pk=patients.id)""")
    except Exception:
        pass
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
    taken = {r[0] for r in conn.execute(
        "SELECT patient_id FROM patients WHERE hospital_pk=? AND (patient_id=? OR patient_id LIKE ?)",
        (hospital_pk, base, base + "-%"))}
    if base not in taken:
        return base
    n = 1
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"

def log_activity(conn, hospital_pk, who, what, sess=None, patient_pk=None, patient_id=""):
    actor_name, actor_id, actor_role = who, "", ""
    if sess:
        actor_role = sess.get("role") or ""
        actor_id = sess.get("staff_id") or ""
        actor_name = "Doctor" if actor_role == "Doctor" else (sess.get("who") or who)
    elif who and not str(who).startswith("Doctor"):
        try:
            st = conn.execute("SELECT staff_id, role FROM staff WHERE hospital_pk=? AND name=? ORDER BY id LIMIT 1", (hospital_pk, who)).fetchone()
            if st: actor_id, actor_role = st["staff_id"] or "", st["role"] or ""
        except Exception: pass
    elif who:
        actor_name, actor_role = "Doctor", "Doctor"
    conn.execute("INSERT INTO activity(hospital_pk,who,what,created_at,actor_name,actor_id,actor_role,patient_pk,patient_id) VALUES(?,?,?,?,?,?,?,?,?)",
                 (hospital_pk,who,what,now_iso(),actor_name,actor_id,actor_role,patient_pk,patient_id or ""))


def otp_hash(hospital_pk, otp):
    return hashlib.sha256(f"{hospital_pk}:{otp or ''}".encode("utf-8")).hexdigest()

def make_otp(conn, kind, identifier, hospital_pk):
    otp = f"{secrets.randbelow(1000000):06d}"
    expires = (now_dt() + timedelta(minutes=OTP_MINUTES)).isoformat(timespec="seconds")
    conn.execute("UPDATE otps SET used=1 WHERE kind=? AND hospital_pk=? AND used=0", (kind, hospital_pk))
    conn.execute("INSERT INTO otps(kind,identifier,otp,used,created_at,hospital_pk,expires_at,attempts) VALUES(?,?,?,0,?,?,?,0)",
                 (kind, identifier, otp_hash(hospital_pk, otp), now_iso(), hospital_pk, expires))
    conn.commit()
    return otp

def check_otp(conn, kind, hospital_pk, otp):
    row = conn.execute("SELECT * FROM otps WHERE kind=? AND hospital_pk=? AND used=0 ORDER BY id DESC LIMIT 1",
                       (kind, hospital_pk)).fetchone()
    if not row:
        return False
    if row["expires_at"] and row["expires_at"] < now_iso():
        conn.execute("UPDATE otps SET used=1 WHERE id=?", (row["id"],)); conn.commit()
        return False
    if (row["attempts"] or 0) >= 5:
        conn.execute("UPDATE otps SET used=1 WHERE id=?", (row["id"],)); conn.commit()
        return False
    if not secrets.compare_digest(otp_hash(hospital_pk, (otp or "").strip()), row["otp"] or ""):
        conn.execute("UPDATE otps SET attempts=COALESCE(attempts,0)+1 WHERE id=?", (row["id"],)); conn.commit()
        return False
    conn.execute("UPDATE otps SET used=1 WHERE id=?", (row["id"],)); conn.commit()
    return True

def rate_limited(conn, key, limit, minutes):
    since = (now_dt() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    row = conn.execute("SELECT COUNT(*) c FROM auth_attempts WHERE attempt_key=? AND created_at>=?", (key, since)).fetchone()
    return row["c"] >= limit

def record_attempt(conn, key):
    conn.execute("INSERT INTO auth_attempts(attempt_key,created_at) VALUES(?,?)", (key, now_iso()))
    conn.execute("DELETE FROM auth_attempts WHERE created_at<?", ((now_dt()-timedelta(days=2)).isoformat(timespec="seconds"),))
    conn.commit()

def clear_attempts(conn, key):
    conn.execute("DELETE FROM auth_attempts WHERE attempt_key=?", (key,)); conn.commit()

def hash_password(pw):
    salt = secrets.token_hex(16)
    iterations = 240000
    digest = hashlib.pbkdf2_hmac("sha256", (pw or "").encode("utf-8"), bytes.fromhex(salt), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"

def legacy_staff_hash(pw, salt):
    return hashlib.sha256(((salt or "") + ":" + (pw or "")).encode("utf-8")).hexdigest()

def verify_password(pw, stored, legacy_salt=None):
    stored = stored or ""
    if stored.startswith("pbkdf2_sha256$"):
        try:
            _, iterations, salt, digest = stored.split("$", 3)
            calc = hashlib.pbkdf2_hmac("sha256", (pw or "").encode("utf-8"), bytes.fromhex(salt), int(iterations)).hex()
            return secrets.compare_digest(calc, digest)
        except Exception:
            return False
    if legacy_salt is not None and re.fullmatch(r"[0-9a-f]{64}", stored):
        return secrets.compare_digest(legacy_staff_hash(pw, legacy_salt), stored)
    # Legacy doctor passwords were plain text; successful login migrates them.
    return secrets.compare_digest(pw or "", stored)

def password_needs_rehash(stored):
    return not (stored or "").startswith("pbkdf2_sha256$")

def password_ok(pw):
    """Doctor password rule: at least 2 capital letters, 2 small letters,
    2 numbers and 2 special characters. Returns an error naming what is
    missing, or None when the password is OK. (Staff passwords do NOT use
    this rule — doctor only.)"""
    pw = pw or ""
    counts = [
        (len(re.findall(r"[A-Z]", pw)), "capital letter"),
        (len(re.findall(r"[a-z]", pw)), "small letter"),
        (len(re.findall(r"[0-9]", pw)), "number"),
        (len(re.findall(r"[^A-Za-z0-9]", pw)), "special character"),
    ]
    missing = []
    for have, name in counts:
        if have < 2:
            need = 2 - have
            missing.append(f"{need} {'more ' if have else ''}{name}{'s' if need > 1 else ''}")
    if missing:
        joined = ", ".join(missing[:-1]) + (" and " if len(missing) > 1 else "") + missing[-1]
        return f"Password is not strong enough. Add {joined}."
    return None

SERIOUS_WORDS = ["bukhar","fever","dard","pain","saans","breath","bleeding","khoon",
                 "ulti","vomit","chakkar","dizzy","behosh","unconscious","seene","chest","tez","severe",
                 "बुखार","दर्द","सांस","साँस","खून","उल्टी","चक्कर","बेहोश","सीने"]

_SERIOUS_PHRASES = ["bukhar","fever","dard","saans","breath","bleeding","khoon","ulti","vomit",
    "chakkar","behosh","unconscious","seene","chest pain","saans phool","ghabrahat",
    "बुखार","दर्द","सांस","साँस","खून","उल्टी","चक्कर","बेहोश","सीने","सांस फूल","साँस फूल"]
_NEGATIONS = ["nahi","nahin","nhi","no","not","never","नहीं","नही"]
# Negation here still means trouble: "saans nahi aa raha" (cannot breathe),
# "bukhar kam nahi ho raha" (fever not coming down).
_SERIOUS_NEGATION_EXCEPTIONS = ["nahi aa","nahin aa","नहीं आ","नही आ","kam nahi","kam nahin",
    "कम नहीं","कम नही","ruk nahi","band nahi","रुक नहीं","बंद नहीं"]

def is_serious(text):
    """Clause-wise serious-word check, Roman + Devanagari, with negation.
    'bukhar nahi hai' -> False; 'bukhar hai, dard nahi hai' -> True;
    'saans nahi aa raha' -> True (that negation IS the trouble)."""
    t = (text or "").lower()
    clauses = re.split(r"[,.;!?।\n]|\blekin\b|\bbut\b|लेकिन", t)
    for clause in clauses:
        clause = clause.strip()
        if not clause:
            continue
        hit = any(w in clause for w in _SERIOUS_PHRASES) or \
            re.search(r"\bpain\b", clause) is not None
        if not hit:
            continue
        if any(x in clause for x in _SERIOUS_NEGATION_EXCEPTIONS):
            return True
        negated = any(re.search(r"\b" + re.escape(n) + r"\b", clause) if n.isascii()
                      else n in clause for n in _NEGATIONS)
        if not negated:
            return True
    return False

MESSAGE_TEMPLATES = {
 "Hindi": {
  "Medicine Reminder": "Namaste {first} ji, {disease}ki dawai time par le lein. - {hospital}",
  "Follow-up": "Namaste {first} ji, doctor ne aapko milne bulaya hai. Kripya hospital aayein. - {hospital}",
  "Report Ready": "Namaste {first} ji, aapki report taiyaar hai. Kripya hospital aakar le lein. - {hospital}",
  "Extra Test": "Namaste {first} ji, ek extra jaanch karwani hai. Kripya hospital aayein. - {hospital}",
  "Condition Check": "Namaste {first} ji, ab aapki tabiyat kaisi hai? Reply karke batayein. - {hospital}"},
 "Bhojpuri": {
  "Medicine Reminder": "Namaste {first} ji, {disease}ke dawai samay par le liha. - {hospital}",
  "Follow-up": "Namaste {first} ji, doctor sahab raua ke milne bulavle bani. Kripya hospital aa jaai. - {hospital}",
  "Report Ready": "Namaste {first} ji, raua ke report taiyaar ba. Kripya hospital aake le jaai. - {hospital}",
  "Extra Test": "Namaste {first} ji, ek aur jaanch karave ke ba. Kripya hospital aa jaai. - {hospital}",
  "Condition Check": "Namaste {first} ji, ab raua ke tabiyat kaisan ba? Reply karke bataai. - {hospital}"},
 "Magahi": {
  "Medicine Reminder": "Namaste {first} ji, {disease}ke dawai samay par le lihu. - {hospital}",
  "Follow-up": "Namaste {first} ji, doctor sahab aapke milne bulailan he. Kripya hospital aa jaahu. - {hospital}",
  "Report Ready": "Namaste {first} ji, aapke report taiyaar he. Kripya hospital aake le jaahu. - {hospital}",
  "Extra Test": "Namaste {first} ji, ek aur jaanch karaave ke he. Kripya hospital aa jaahu. - {hospital}",
  "Condition Check": "Namaste {first} ji, ab aapke tabiyat kaisan he? Reply karke bataahu. - {hospital}"},
}

def message_template(language, mtype, first, hospital, disease=""):
    lang = language if language in MESSAGE_TEMPLATES else "Hindi"
    tpl = MESSAGE_TEMPLATES[lang].get(mtype) or MESSAGE_TEMPLATES["Hindi"].get(mtype, "")
    disease_part = ((disease or "").strip() + " ") if (disease or "").strip() else ""
    return tpl.format(first=first or "Patient", hospital=hospital or "Your Hospital",
                      disease=disease_part)

CALL_SCRIPTS = {
 "Hindi": {
  "Medicine Reminder": ["Kya aapne aaj ki dawai time par le li?", "Dawai lene ke baad koi dikkat toh nahi hui?", "Kya aapko kuch aur batana hai?"],
  "Follow-up": ["Doctor ne aapko milne bulaya hai. Kya aap hospital aa sakte hain?", "Abhi aapki tabiyat kaisi hai?", "Koi dikkat ho toh batayein."],
  "Report Ready": ["Aapki report taiyaar hai. Kya aap hospital aakar le sakte hain?", "Report ke baare mein kuch poochna hai?"],
  "Extra Test": ["Doctor ne ek extra jaanch karwane ko kaha hai. Kya aap aa sakte hain?", "Jaanch se pehle kuch poochna hai?"],
  "Condition Check": ["Ab aapki tabiyat kaisi hai?", "Bukhar ya dard toh nahi hai?", "Dawai regular le rahe hain na?"]},
 "Bhojpuri": {
  "Medicine Reminder": ["Ka raua aaj ke dawai samay par le liha?", "Dawai lela ke baad koi dikkat ta na bhail?", "Raua ke kuch aur bataave ke ba?"],
  "Follow-up": ["Doctor sahab raua ke milne bulavle bani. Ka raua hospital aa sakab?", "Abhi raua ke tabiyat kaisan ba?", "Koi dikkat ho ta bataai."],
  "Report Ready": ["Raua ke report taiyaar ba. Ka raua hospital aake le sakab?", "Report ke baare me kuch poochhe ke ba?"],
  "Extra Test": ["Doctor sahab ek aur jaanch karave ke kahle bani. Ka raua aa sakab?", "Jaanch se pahile kuch poochhe ke ba?"],
  "Condition Check": ["Ab raua ke tabiyat kaisan ba?", "Bukhar ya dard ta na ba?", "Dawai regular le rahal bani na?"]},
 "Magahi": {
  "Medicine Reminder": ["Ka aap aaj ke dawai samay par le lihu?", "Dawai lela ke baad koi dikkat ta na hol?", "Aapke kuch aur bataave ke he?"],
  "Follow-up": ["Doctor sahab aapke milne bulailan he. Ka aap hospital aa sakhu?", "Abhi aapke tabiyat kaisan he?", "Koi dikkat ho ta bataahu."],
  "Report Ready": ["Aapke report taiyaar he. Ka aap hospital aake le sakhu?", "Report ke baare me kuch poochhe ke he?"],
  "Extra Test": ["Doctor sahab ek aur jaanch karaave ke kahlan he. Ka aap aa sakhu?", "Jaanch se pahile kuch poochhe ke he?"],
  "Condition Check": ["Ab aapke tabiyat kaisan he?", "Bukhar ya dard ta na he?", "Dawai regular le rahal hu na?"]},
}

def csv_safe(value):
    """Guard against spreadsheet formula injection in CSV export."""
    v = "" if value is None else str(value)
    if v.lstrip()[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v

def mobile_digits(value):
    d = re.sub(r"\D", "", str(value or ""))
    return d[-10:] if len(d) >= 10 else d

def first_name(name):
    parts = (name or "").strip().split()
    return parts[0] if parts else "Patient"

def valid_mobile(value):
    """Empty is allowed (mobile is optional in the forms); if given it
    must look like a real number: 10-15 digits, optional leading +."""
    v = re.sub(r"[\s-]", "", str(value or "").strip())
    return v == "" or re.fullmatch(r"\+?\d{10,15}", v) is not None

def valid_email(value):
    v = str(value or "").strip()
    return v == "" or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v) is not None

def _clean_int(value, default=None):
    if isinstance(value, bool):
        return None
    if value is None or value == "":
        return default
    try:
        if isinstance(value, float) and not value.is_integer():
            return None
        return int(str(value).strip())
    except Exception:
        return None

def validate_patient(body):
    """Validate patient add/edit input. Returns (clean, error).
    Friendly 400 errors instead of 500s or nonsense data (age -5,
    medicine time 99:99) reaching the database."""
    name = str(body.get("name") or "").strip()
    if not name:
        return None, "Patient name is required."
    if len(name) > 100:
        return None, "Patient name is too long (max 100 characters)."
    age = _clean_int(body.get("age"), 0)
    if age is None or not (0 <= age <= 150):
        return None, "Age must be a number between 0 and 150."
    gender_raw = str(body.get("gender") or "O").strip().upper()
    gender = {"M": "M", "MALE": "M", "F": "F", "FEMALE": "F",
              "O": "O", "OTHER": "O"}.get(gender_raw)
    if not gender:
        return None, "Gender must be M, F or O."
    mobile = str(body.get("mobile") or "").strip()
    if not valid_mobile(mobile):
        return None, "Mobile number looks wrong. Use 10 digits (or +91 and 10 digits)."
    times_raw = body.get("medicine_times") or []
    if not isinstance(times_raw, list):
        return None, "Medicine times must be a list of times."
    times = []
    for t in times_raw:
        t = str(t or "").strip()
        if not t:
            continue
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", t)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return None, f"Medicine time '{t}' is not a valid time."
        t = f"{int(m.group(1)):02d}:{m.group(2)}"
        if t not in times:
            times.append(t)
    if len(times) > 3:
        return None, "Maximum 3 medicine times a day."
    medicine_end = str(body.get("medicine_end") or "").strip()
    if medicine_end:
        try:
            date.fromisoformat(medicine_end[:10])
            medicine_end = medicine_end[:10]
        except Exception:
            return None, "Medicine end date is not a valid date."
    followup_days = _clean_int(body.get("followup_days"), 7)
    if followup_days is None or not (1 <= followup_days <= 365):
        return None, "Follow-up days must be between 1 and 365."
    followup_at = str(body.get("followup_at") or "").strip()
    if followup_at and parse_dt(followup_at) is None:
        return None, "Follow-up date/time is not valid."
    clean = {"name": name, "age": age, "gender": gender, "mobile": mobile,
             "medicine_times": sorted(times), "medicine_end": medicine_end,
             "followup_days": followup_days, "followup_at": followup_at}
    for field, limit, default in (("disease", 100, ""), ("language", 30, "Hindi"),
                                  ("weight", 20, ""), ("height", 20, ""),
                                  ("address", 300, ""), ("report_name", 200, "")):
        value = str(body.get(field) or "").strip()
        if len(value) > limit:
            return None, f"{field.replace('_', ' ').title()} is too long (max {limit} characters)."
        clean[field] = value or default
    return clean, None

def forwarded_client_ip(peer, forwarded_for):
    """Trust X-Forwarded-For only when the direct peer is loopback
    (Caddy on the same server). Direct clients could otherwise spoof
    the header and bypass login rate limits. Behind Caddy, the LAST
    entry is the address Caddy itself saw."""
    if peer in ("127.0.0.1", "::1") and forwarded_for:
        parts = [x.strip() for x in str(forwarded_for).split(",") if x.strip()]
        if parts:
            return parts[-1]
    return peer or "unknown"

def forwarded_proto_is_https(peer, forwarded_proto):
    return peer in ("127.0.0.1", "::1") and str(forwarded_proto or "").lower() == "https"

def find_hospital_for_forgot(conn, ident):
    """Exact Hospital ID wins. A mobile/email shared by more than one
    hospital is ambiguous — never reset the wrong hospital; the user
    can use their Hospital ID instead."""
    exact = conn.execute("SELECT * FROM hospitals WHERE hospital_id=?", (ident,)).fetchone()
    if exact:
        return exact
    matches = conn.execute(
        "SELECT * FROM hospitals WHERE lower(mobile)=? OR lower(email)=?",
        (ident, ident)).fetchall()
    return matches[0] if len(matches) == 1 else None

def get_settings(conn, hid):
    out = {}
    for r in conn.execute("SELECT key,value FROM settings WHERE hospital_pk=?", (hid,)):
        out[r["key"]] = r["value"]
    return out

def _twilio_post(settings, path, data):
    sid = (settings.get("sms_sid") or "").strip()
    token = (settings.get("sms_token") or "").strip()
    url = f"https://api.twilio.com/2010-04-01/Accounts/{urllib.parse.quote(sid)}/{path}"
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST")
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
    req.add_header("Authorization", "Basic " + auth)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return (True, json.loads(resp.read().decode("utf-8")))
    except urllib.error.HTTPError as e:
        try: detail = e.read().decode("utf-8")[:300]
        except Exception: detail = str(e)
        return (False, f"Twilio error {e.code}: {detail}")
    except Exception as e:
        return (False, f"Network error: {e}")

def _e164(to_number):
    to = (to_number or "").strip()
    if to and not to.startswith("+"):
        to = "+91" + re.sub(r"\D", "", to)[-10:]
    return to

def sms_provider_name(settings):
    """Chuna hua SMS provider: 'msg91' ya 'twilio' (default).
    India clinic ke liye MSG91 sasta hai (lagbhag Rs 0.25/SMS),
    Twilio India SMS lagbhag Rs 7.8/SMS padta hai."""
    v = str((settings or {}).get("sms_provider") or "").strip().lower()
    return "msg91" if "msg91" in v else "twilio"

MSG91_TEMPLATE_KEYS = {
    "Medicine Reminder": "msg91_template_medicine",
    "Follow-up": "msg91_template_followup",
    "Report Ready": "msg91_template_report",
    "Extra Test": "msg91_template_extra_test",
    "Condition Check": "msg91_template_condition",
    "OTP": "msg91_template_otp",
    "Alert": "msg91_template_alert",
}

def msg91_payload(settings, to_number, msg_type, var1="", var2="", var3=""):
    """MSG91 Flow API payload (pure function, test ke liye alag).
    Returns (payload, error). Variable mapping hamesha yahi hai:
    var1 = patient ka pehla naam (OTP me OTP code),
    var2 = hospital ka naam, var3 = bimari/report/alert jaankari.
    Custom message template se nahi ja sakta — saaf error."""
    if msg_type == "Custom":
        return None, ("Custom message MSG91 template se nahi ja sakta. "
                      "Custom ke liye Settings me Twilio SMS ya WhatsApp chunein.")
    key = MSG91_TEMPLATE_KEYS.get(msg_type)
    if not key:
        return None, f"MSG91 template is message type ke liye nahi hai: {msg_type}"
    template_id = str((settings or {}).get(key) or "").strip()
    if msg_type == "Alert" and not template_id:
        template_id = str((settings or {}).get(
            MSG91_TEMPLATE_KEYS["Condition Check"]) or "").strip()
    sender = str((settings or {}).get("msg91_sender_id") or "").strip()
    if not template_id:
        return None, f"MSG91 Template ID ({msg_type}) Settings me nahi bhara — message simulated"
    if not sender:
        return None, "MSG91 Sender ID Settings me nahi bhara — message simulated"
    digits = re.sub(r"\D", "", str(to_number or ""))
    mobiles = digits if digits.startswith("91") and len(digits) == 12 else "91" + digits[-10:]
    return {"template_id": template_id, "sender": sender, "mobiles": mobiles,
            "var1": str(var1 or "")[:200], "var2": str(var2 or "")[:200],
            "var3": str(var3 or "")[:200]}, None

def try_msg91_sms(settings, to_number, msg_type, var1="", var2="", var3=""):
    """MSG91 Flow API se asal SMS try karo. Returns (ok, detail, msg_id).
    Keys/template na hon toh detail me 'simulated' saaf likha aata hai."""
    authkey = str((settings or {}).get("msg91_auth_key") or "").strip()
    if not authkey:
        return (False, "MSG91 Auth Key Settings me nahi bhara — message simulated", "")
    payload, err = msg91_payload(settings, to_number, msg_type, var1, var2, var3)
    if err:
        return (False, err, "")
    req = urllib.request.Request(
        "https://control.msg91.com/api/v5/flow/",
        data=json.dumps(payload).encode("utf-8"), method="POST")
    req.add_header("authkey", authkey)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try: detail = e.read().decode("utf-8")[:300]
        except Exception: detail = str(e)
        return (False, f"MSG91 error {e.code}: {detail}", "")
    except Exception as e:
        return (False, f"MSG91 network error: {e}", "")
    msg_id = str(data.get("request_id") or data.get("message") or "")
    if str(data.get("type") or "").lower() == "error":
        return (False, f"MSG91 error: {data.get('message') or data}", "")
    return (True, f"MSG91 request id {msg_id} status {data.get('type') or 'sent'}", msg_id)

MSG91_WA_TEMPLATE_KEYS = {
    "Medicine Reminder": "msg91_wa_template_medicine",
    "Follow-up": "msg91_wa_template_followup",
    "Report Ready": "msg91_wa_template_report",
    "Extra Test": "msg91_wa_template_extra_test",
    "Condition Check": "msg91_wa_template_condition",
    "Alert": "msg91_wa_template_alert",
    "OTP": "msg91_wa_template_otp",
}
TWILIO_CONTENT_KEYS = {
    "Medicine Reminder": "twilio_content_medicine",
    "Follow-up": "twilio_content_followup",
    "Report Ready": "twilio_content_report",
    "Extra Test": "twilio_content_extra_test",
    "Condition Check": "twilio_content_condition",
    "Alert": "twilio_content_alert",
    "OTP": "twilio_content_otp",
}

def whatsapp_provider_name(settings):
    """WhatsApp provider: MSG91 ya Twilio. Purane Twilio keys bhare
    hon aur naya chunav na ho toh Twilio hi rahega, warna MSG91."""
    v = str((settings or {}).get("whatsapp_provider") or "").strip().lower()
    if v in ("msg91", "twilio"):
        return v
    if (settings or {}).get("sms_sid") and (settings or {}).get("whatsapp_from"):
        return "twilio"
    return "msg91"

def msg91_whatsapp_payload(settings, to_number, msg_type,
                           var1="", var2="", var3=""):
    """MSG91 WhatsApp template payload (pure function, test ke liye).
    body_1 = patient pehla naam (OTP me code), body_2 = hospital naam,
    body_3 = bimari/report/alert jaankari. Custom = saaf error."""
    if msg_type == "Custom":
        return None, ("Custom message MSG91 WhatsApp template se nahi ja sakta. "
                      "Template wala type chunein, ya Settings me Twilio "
                      "WhatsApp chunein (24-ghante window me aam message).")
    key = MSG91_WA_TEMPLATE_KEYS.get(msg_type)
    if not key:
        return None, f"MSG91 WhatsApp template is type ke liye nahi hai: {msg_type}"
    template = str((settings or {}).get(key) or "").strip()
    if msg_type == "Alert" and not template:
        template = str((settings or {}).get(
            MSG91_WA_TEMPLATE_KEYS["Condition Check"]) or "").strip()
    integrated = re.sub(r"\D", "", str((settings or {}).get(
        "msg91_whatsapp_number") or ""))
    if not template:
        return None, f"MSG91 WhatsApp Template Name ({msg_type}) Settings me nahi bhara — message simulated"
    if not integrated:
        return None, "MSG91 Integrated WhatsApp Number Settings me nahi bhara — message simulated"
    lang = str((settings or {}).get("msg91_template_language") or "hi").strip().lower()
    if lang not in ("hi", "en"):
        lang = "hi"
    digits = re.sub(r"\D", "", str(to_number or ""))
    mobiles = digits if digits.startswith("91") and len(digits) == 12 else "91" + digits[-10:]
    return {"integrated_number": integrated, "content_type": "template",
            "payload": {"messaging_product": "whatsapp", "type": "template",
                        "template": {"name": template,
                                     "language": {"code": lang,
                                                  "policy": "deterministic"},
                                     "to_and_components": [{
                                         "to": [mobiles],
                                         "components": {
                                             "body_1": {"type": "text", "value": str(var1 or "")[:200]},
                                             "body_2": {"type": "text", "value": str(var2 or "")[:200]},
                                             "body_3": {"type": "text", "value": str(var3 or "")[:200]},
                                         }}]}}}, None

def try_msg91_whatsapp(settings, to_number, msg_type, var1="", var2="", var3=""):
    authkey = str((settings or {}).get("msg91_auth_key") or "").strip()
    if not authkey:
        return (False, "MSG91 Auth Key Settings me nahi bhara — message simulated", "")
    payload, err = msg91_whatsapp_payload(settings, to_number, msg_type,
                                          var1, var2, var3)
    if err:
        return (False, err, "")
    req = urllib.request.Request(
        "https://control.msg91.com/api/v5/whatsapp/whatsapp-outbound-message/bulk/",
        data=json.dumps(payload).encode("utf-8"), method="POST")
    req.add_header("authkey", authkey)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try: detail = e.read().decode("utf-8")[:300]
        except Exception: detail = str(e)
        return (False, f"MSG91 WhatsApp error {e.code}: {detail}", "")
    except Exception as e:
        return (False, f"MSG91 WhatsApp network error: {e}", "")
    if str(data.get("type") or "").lower() == "error" or data.get("hasError"):
        return (False, f"MSG91 WhatsApp error: {data.get('message') or data}", "")
    msg_id = str(data.get("request_id") or data.get("message") or "")
    return (True, f"MSG91 WhatsApp request id {msg_id} "
                  "(delivery report MSG91 panel me dikhegi)", msg_id)

def try_twilio_sms(settings, to_number, body, status_callback=None):
    """Attempt a real SMS via Twilio. Returns (ok, detail, msg_id)."""
    sid = (settings.get("sms_sid") or "").strip()
    token = (settings.get("sms_token") or "").strip()
    frm = (settings.get("sms_from") or "").strip()
    if not (sid and token and frm):
        return (False, "Twilio keys not added — message simulated", "")
    data = {"To": _e164(to_number), "From": frm, "Body": body}
    if status_callback:
        data["StatusCallback"] = status_callback
    ok, payload = _twilio_post(settings, "Messages.json", data)
    if ok:
        return (True, f"Twilio SID {payload.get('sid','')} status {payload.get('status','')}",
                str(payload.get("sid") or ""))
    return (False, f"Twilio: {payload}", "")

def try_twilio_whatsapp(settings, to_number, body, status_callback=None,
                        msg_type="Custom", var1="", var2="", var3=""):
    """Twilio WhatsApp. Content Template SID bhara ho toh template se,
    warna aam message (sirf 24-ghante window ke andar chalega)."""
    sid = (settings.get("sms_sid") or "").strip()
    token = (settings.get("sms_token") or "").strip()
    frm = (settings.get("whatsapp_from") or "").strip()
    if not (sid and token and frm):
        return (False, "Twilio WhatsApp keys/from number not added — message simulated", "")
    if not frm.startswith("whatsapp:"):
        frm = "whatsapp:" + _e164(frm)
    data = {"To": "whatsapp:" + _e164(to_number), "From": frm}
    content_sid = str(settings.get(TWILIO_CONTENT_KEYS.get(msg_type, "")) or "").strip()
    if content_sid:
        data["ContentSid"] = content_sid
        data["ContentVariables"] = json.dumps(
            {"1": str(var1 or "")[:200], "2": str(var2 or "")[:200],
             "3": str(var3 or "")[:200]})
    else:
        data["Body"] = body
    if status_callback:
        data["StatusCallback"] = status_callback
    ok, payload = _twilio_post(settings, "Messages.json", data)
    if ok:
        return (True, f"Twilio WhatsApp SID {payload.get('sid','')} status {payload.get('status','')}",
                str(payload.get("sid") or ""))
    return (False, f"Twilio WhatsApp: {payload}", "")

def message_channel(settings):
    """Chuna hua channel: 'whatsapp' (default/main) ya 'sms'.
    User ka faisla: SMS aur Call hatana nahi hai, WhatsApp main rahega."""
    v = str((settings or {}).get("message_channel") or "").strip().lower()
    return "sms" if v == "sms" else "whatsapp"

# ---- Sab rakho, default WhatsApp (2026-12-15 user faisla) ----
# Saare raste rahenge: WhatsApp (default), Free Link Call, SMS, Normal
# Call. Clinic Settings me sirf ek simple default chunegi; patient
# page par default pehle dikhega, baki option bhi wahi rahenge.
TALK_CHANNELS = ("whatsapp", "link", "sms", "call")
TALK_CALL_TYPES = ("Medicine Reminder", "Follow-up", "Report Ready",
                   "Extra Test", "Condition Check")
TALK_LINK_DAYS = 7

def default_talk_channel(settings):
    """Patient se baat ka default rasta. Galat/khaali value par
    WhatsApp — yahi user ka chuna default hai."""
    v = str((settings or {}).get("default_talk_channel") or "").strip().lower()
    v = {"free link call": "link", "free_link": "link", "talk_link": "link",
         "normal call": "call", "phone": "call"}.get(v, v)
    return v if v in TALK_CHANNELS else "whatsapp"

def talk_call_type(value):
    """Talk link ka call type saaf karo. Default Follow-up."""
    v = str(value or "").strip().lower().replace("_", " ").replace("-", " ")
    v = re.sub(r"\s+", " ", v)
    return {"medicine": "Medicine Reminder",
            "medicine reminder": "Medicine Reminder",
            "followup": "Follow-up", "follow up": "Follow-up",
            "report": "Report Ready", "report ready": "Report Ready",
            "test": "Extra Test", "extra test": "Extra Test",
            "condition": "Condition Check",
            "condition check": "Condition Check"}.get(v, "Follow-up")

def talk_questions(language, call_type):
    """Fixed sawal — AI isse bahar nahi jayegi (purana safety rule)."""
    lang = language if language in CALL_SCRIPTS else "Hindi"
    ctype = talk_call_type(call_type)
    return list(CALL_SCRIPTS[lang].get(ctype)
                or CALL_SCRIPTS[lang]["Condition Check"])

def talk_token_hash(token):
    return hashlib.sha256(str(token or "").encode()).hexdigest()

def talk_link_expired(expires_at, now=None):
    exp = parse_dt(expires_at) if isinstance(expires_at, str) else expires_at
    if not exp:
        return True
    return exp <= (now or now_dt())

def create_talk_link(conn, patient, call_type="Follow-up", created_by="Doctor",
                     days=TALK_LINK_DAYS):
    """Naya free talk link banao. Asli token sirf ek baar return hota
    hai; DB me sirf hash rehta hai. Purana link revoke ho jata hai,
    taaki ek patient ka ek hi chalta link rahe. Caller commit kare."""
    days = max(1, min(30, _clean_int(days, TALK_LINK_DAYS) or TALK_LINK_DAYS))
    conn.execute("UPDATE talk_links SET revoked=1 WHERE patient_pk=? AND COALESCE(revoked,0)=0",
                 (patient["id"],))
    token = secrets.token_urlsafe(32)
    expires = (now_dt() + timedelta(days=days)).isoformat(timespec="seconds")
    ctype = talk_call_type(call_type)
    conn.execute("""INSERT INTO talk_links(hospital_pk,patient_pk,patient_id,
                      token_hash,call_type,expires_at,revoked,used_count,
                      created_by,created_at)
                    VALUES(?,?,?,?,?,?,0,0,?,?)""",
                 (patient["hospital_pk"], patient["id"], patient["patient_id"],
                  talk_token_hash(token), ctype, expires, created_by, now_iso()))
    return {"token": token, "call_type": ctype, "expires_at": expires}

def find_talk_link(conn, token):
    """Token se link + patient + hospital. Galat/expired/revoked/
    archived par (None, wajah) — bahar wale ko wajah ka farak nahi
    dikhaya jata, koi data leak nahi."""
    token = str(token or "").strip()
    if not token or len(token) > 200:
        return None, "invalid"
    row = conn.execute(
        """SELECT t.*, p.name AS patient_name, p.language AS patient_language,
                  p.mobile AS patient_mobile, p.disease AS patient_disease,
                  COALESCE(p.archived,0) AS patient_archived,
                  h.name AS hospital_name
           FROM talk_links t
           JOIN patients p ON p.id=t.patient_pk AND p.hospital_pk=t.hospital_pk
           JOIN hospitals h ON h.id=t.hospital_pk
           WHERE t.token_hash=?""", (talk_token_hash(token),)).fetchone()
    if not row:
        return None, "invalid"
    if row["revoked"]:
        return None, "revoked"
    if talk_link_expired(row["expires_at"]):
        return None, "expired"
    if row["patient_archived"]:
        return None, "archived"
    return row, None

# ---- Optional Whisper (STT) + Piper (TTS) server hooks ----
# Model/binary app ke saath bundle NAHI hota. Server par install ho
# aur Settings/env me command diya ho tabhi chalega; warna saaf 501
# aur talk page browser ki awaaz/sunne par gir jayega (fallback).
_VOICE_CMD_OK = {"whisper", "faster-whisper", "whisper-cli", "whisper.cpp",
                 "piper", "piper-tts"}

def _voice_cmd_parts(raw):
    """Command string ko surakshit hisso me todo. Sirf jaane-pehchane
    Whisper/Piper program chalenge, shell kabhi nahi."""
    raw = str(raw or "").strip()
    if not raw or len(raw) > 300:
        return None
    try:
        parts = shlex.split(raw)
    except Exception:
        return None
    if not parts:
        return None
    exe = os.path.basename(parts[0]).lower()
    if exe.endswith(".exe"):
        exe = exe[:-4]
    if exe not in _VOICE_CMD_OK:
        return None
    if shutil.which(parts[0]) is None and not os.path.isfile(parts[0]):
        return None
    return parts

def voice_tool_config(settings):
    s = settings or {}
    return {
        "whisper_cmd": os.environ.get("VAC_WHISPER_CMD") or s.get("whisper_command") or "",
        "whisper_model": os.environ.get("VAC_WHISPER_MODEL") or s.get("whisper_model") or "",
        "piper_cmd": os.environ.get("VAC_PIPER_CMD") or s.get("piper_command") or "",
        "piper_model": os.environ.get("VAC_PIPER_MODEL") or s.get("piper_model") or "",
    }

def whisper_available(settings):
    return _voice_cmd_parts(voice_tool_config(settings)["whisper_cmd"]) is not None

def piper_available(settings):
    cfg = voice_tool_config(settings)
    return (_voice_cmd_parts(cfg["piper_cmd"]) is not None
            and bool(str(cfg["piper_model"]).strip())
            and os.path.isfile(str(cfg["piper_model"]).strip()))

def transcribe_audio(settings, raw, suffix=".webm"):
    """Whisper se text. (text, error) — install na ho toh error saaf,
    nakli text kabhi nahi."""
    cfg = voice_tool_config(settings)
    parts = _voice_cmd_parts(cfg["whisper_cmd"])
    if not parts:
        return None, "Whisper server par install/configure nahi hai."
    if not raw or len(raw) > 5 * 1024 * 1024:
        return None, "Audio khaali ya bahut bada hai (max 5 MB)."
    suffix = suffix if re.fullmatch(r"\.[a-z0-9]{2,5}", suffix or "") else ".webm"
    tmpdir = tempfile.mkdtemp(prefix="vac-whisper-")
    try:
        apath = os.path.join(tmpdir, "answer" + suffix)
        with open(apath, "wb") as f:
            f.write(raw)
        cmd = [p.replace("{file}", apath).replace("{dir}", tmpdir) for p in parts]
        if not any("{file}" in p for p in parts):
            cmd.append(apath)
        exe = os.path.basename(parts[0]).lower()
        if exe.startswith("whisper") and "--output_format" not in cmd:
            cmd += ["--language", "hi", "--output_format", "txt",
                    "--output_dir", tmpdir, "--fp16", "False"]
            if str(cfg["whisper_model"]).strip():
                cmd += ["--model", str(cfg["whisper_model"]).strip()[:60]]
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
        txt_path = os.path.join(tmpdir, "answer.txt")
        if os.path.isfile(txt_path):
            with open(txt_path, encoding="utf-8", errors="replace") as f:
                text = f.read().strip()
        else:
            text = proc.stdout.decode("utf-8", "replace").strip()
        if proc.returncode != 0 or not text:
            return None, "Whisper jawab samajh nahi paya."
        return text[:2000], None
    except Exception:
        return None, "Whisper chal nahi paya."
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

def synthesize_speech(settings, text):
    """Piper se WAV awaaz. (bytes, error) — install na ho toh saaf
    error, nakli awaaz kabhi nahi."""
    cfg = voice_tool_config(settings)
    parts = _voice_cmd_parts(cfg["piper_cmd"])
    model = str(cfg["piper_model"] or "").strip()
    if not parts or not model or not os.path.isfile(model):
        return None, "Piper server par install/configure nahi hai."
    text = str(text or "").strip()[:500]
    if not text:
        return None, "Bolne ke liye text khaali hai."
    tmpdir = tempfile.mkdtemp(prefix="vac-piper-")
    try:
        opath = os.path.join(tmpdir, "speech.wav")
        cmd = [p.replace("{model}", model).replace("{out}", opath) for p in parts]
        if "--model" not in cmd and not any("{model}" in p for p in parts):
            cmd += ["--model", model]
        if "--output_file" not in cmd and not any("{out}" in p for p in parts):
            cmd += ["--output_file", opath]
        proc = subprocess.run(cmd, input=text.encode("utf-8"),
                              capture_output=True, timeout=60)
        if proc.returncode != 0 or not os.path.isfile(opath):
            return None, "Piper awaaz bana nahi paya."
        with open(opath, "rb") as f:
            data = f.read()
        if not data or len(data) > 5 * 1024 * 1024:
            return None, "Piper awaaz bana nahi paya."
        return data, None
    except Exception:
        return None, "Piper chal nahi paya."
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

def send_message(settings, to_number, body, msg_type="Custom",
                 var1="", var2="", var3="", status_callback=None,
                 force_channel=None):
    """Chune hue channel se bhejo — default WhatsApp (main), SMS bhi
    rakha hai. force_channel test/OTP/retry ke liye channel pakka karta hai.
    Returns dict: ok, detail, label, provider, provider_msg_id, simulated."""
    channel = str(force_channel or "").strip().lower()
    if channel not in ("sms", "whatsapp"):
        channel = message_channel(settings)
    if channel == "sms":
        if sms_provider_name(settings) == "msg91":
            ok, detail, msg_id = try_msg91_sms(
                settings, to_number, msg_type, var1, var2, var3)
            provider = "MSG91"
        else:
            ok, detail, msg_id = try_twilio_sms(
                settings, to_number, body, status_callback)
            provider = "Twilio"
        return {"ok": ok, "detail": detail, "label": "Real SMS",
                "provider": provider, "provider_msg_id": msg_id,
                "simulated": (not ok and "simulated" in detail.lower())}
    if whatsapp_provider_name(settings) == "msg91":
        ok, detail, msg_id = try_msg91_whatsapp(
            settings, to_number, msg_type, var1, var2, var3)
        provider = "MSG91"
    else:
        ok, detail, msg_id = try_twilio_whatsapp(
            settings, to_number, body, status_callback,
            msg_type=msg_type, var1=var1, var2=var2, var3=var3)
        provider = "Twilio"
    return {"ok": ok, "detail": detail, "label": "Real WhatsApp",
            "provider": provider, "provider_msg_id": msg_id,
            "simulated": (not ok and "simulated" in detail.lower())}

def status_callback_url(settings, request_base=""):
    base = str((settings or {}).get("call_public_url") or "").strip().rstrip("/")
    if not base:
        base = str(request_base or "").strip().rstrip("/")
    return base + "/webhook/twilio/message-status" if base else None

def send_via_channel(settings, to_number, body):
    """Purana 3-tuple wala rasta (tests/compat ke liye)."""
    r = send_message(settings, to_number, body)
    return r["ok"], r["detail"], r["label"]

def message_status(ok, detail, label):
    if ok:
        return f"Sent ({label})"
    if "simulated" in (detail or "").lower():
        return "Sent (Simulated)"
    return f"Failed ({label})"

def notify_doctor_alert(conn, hid, patient, alert_id, alert_text, sess=None):
    """Tell the DOCTOR (hospital mobile) about a red alert on the chosen
    channel. Never messages the patient. Records honest status on the
    alert row + activity log. Returns the notified_status string.
    Spam rok: same patient ka dusra serious alert 30 minute ke andar
    aaye toh alert record hota hai, lekin doctor ko dobara
    notification nahi jata (paisa + pareshaani dono bachte hain)."""
    recent = conn.execute(
        "SELECT notified_at FROM alerts WHERE hospital_pk=? AND patient_pk=? "
        "AND id<>? AND notified_at IS NOT NULL AND notified_at<>'' "
        "AND COALESCE(notified_status,'') NOT LIKE 'Skipped%' "
        "ORDER BY id DESC LIMIT 1", (hid, patient["id"], alert_id)).fetchone()
    if recent:
        prev = parse_dt(recent["notified_at"])
        if prev and (now_dt() - prev) < timedelta(minutes=30):
            status = "Skipped (recent alert)"
            conn.execute("UPDATE alerts SET notified_status=?, notified_at=? WHERE id=?",
                         (status, now_iso(), alert_id))
            log_activity(conn, hid, "System",
                         f"Doctor alert notification for {patient['patient_id']}: {status} "
                         "(30 minute ke andar pehla alert ja chuka hai)",
                         sess=sess, patient_pk=patient["id"],
                         patient_id=patient["patient_id"])
            conn.commit()
            return status
    h = conn.execute("SELECT * FROM hospitals WHERE id=?", (hid,)).fetchone()
    mobile = (h["mobile"] or "").strip() if h else ""
    if not mobile:
        status = "Not sent (hospital mobile not added)"
        detail = status
    else:
        settings = get_settings(conn, hid)
        body = (f"RED ALERT - {h['name']}: {patient['name']} ({patient['patient_id']}) - "
                f"{alert_text} Dashboard khol kar dekhein.")
        r = send_message(settings, mobile, body, msg_type="Alert",
                         var1=first_name(patient["name"]), var2=h["name"],
                         var3=f"{patient['patient_id']}: {alert_text}"[:200],
                         status_callback=status_callback_url(settings))
        detail, status = r["detail"], message_status(r["ok"], r["detail"], r["label"])
    conn.execute("UPDATE alerts SET notified_status=?, notified_at=? WHERE id=?",
                 (status, now_iso(), alert_id))
    log_activity(conn, hid, "System",
                 f"Doctor alert notification for {patient['patient_id']}: {status} ({detail})",
                 sess=sess, patient_pk=patient["id"], patient_id=patient["patient_id"])
    conn.commit()
    return status

def twilio_signature_valid(url, params, auth_token, signature):
    """Twilio webhook signature: HMAC-SHA1 of URL + sorted POST params
    (name+value jod kar), auth token key se, base64. Twilio ke
    documented tareeke se. Galat signature = request Twilio se nahi aayi."""
    if not url or not auth_token or not signature:
        return False
    data = url + "".join(str(k) + str(params[k]) for k in sorted(params))
    digest = hmac.new(str(auth_token).encode("utf-8"),
                      data.encode("utf-8"), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected, str(signature).strip())

_STOP_PHRASES = {"stop", "unsubscribe", "opt out", "opt-out", "band karo",
                 "band kar do", "message band karo", "messages band karo",
                 "sms band karo", "whatsapp band karo", "रोक", "रोक दो",
                 "बंद करो", "बंद कर दो", "मैसेज बंद करो"}
_START_PHRASES = {"start", "unstop", "shuru karo", "shuru kar do",
                  "message shuru karo", "messages shuru karo",
                  "शुरू करो", "चालू करो", "मैसेज शुरू करो"}

def reply_command(text):
    """Patient ka STOP/START command pehchano. Sirf chhota saaf command
    hi mana jata hai — 'dawai band kar di' jaisi baat STOP nahi hai."""
    t = re.sub(r"\s+", " ", str(text or "").strip().lower()).strip(" .!।")
    if t in _STOP_PHRASES:
        return "stop"
    if t in _START_PHRASES:
        return "start"
    return None

def handle_patient_reply(conn, hid, patient, text, channel, sess=None, who="System"):
    """Patient jawab ka ek common rasta — simulator aur asli Twilio
    webhook dono yahi use karte hain. channel: 'SMS Reply',
    'WhatsApp Reply' ya 'Simulated Reply' (honest label).
    Returns dict: serious, notified_status, action, ack."""
    text = str(text or "").strip()[:1000]
    ppk = patient["id"]
    cmd = reply_command(text)
    if cmd == "stop":
        conn.execute("UPDATE patients SET messages_off=1 WHERE id=?", (ppk,))
        conn.execute("UPDATE messages SET status='Stopped' WHERE patient_pk=? AND status='Scheduled'", (ppk,))
        conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                     (hid, ppk, patient["patient_id"],
                      f"{patient['name']} ({patient['patient_id']}) replied via {channel}: \"{text}\" — messages band kar diye (STOP).",
                      now_iso()))
        log_activity(conn, hid, who,
                     f"Patient {patient['patient_id']} ne STOP bheja ({channel}) — messages OFF",
                     sess=sess, patient_pk=ppk, patient_id=patient["patient_id"])
        conn.commit()
        return {"serious": False, "notified_status": None, "action": "stop",
                "ack": "Theek hai, aapko ab hospital ke message nahi aayenge. "
                       "Dobara shuru karne ke liye START bhejein."}
    if cmd == "start":
        conn.execute("UPDATE patients SET messages_off=0 WHERE id=?", (ppk,))
        conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                     (hid, ppk, patient["patient_id"],
                      f"{patient['name']} ({patient['patient_id']}) replied via {channel}: \"{text}\" — messages dobara shuru (START).",
                      now_iso()))
        schedule_patient_auto(conn, ppk)
        log_activity(conn, hid, who,
                     f"Patient {patient['patient_id']} ne START bheja ({channel}) — messages ON",
                     sess=sess, patient_pk=ppk, patient_id=patient["patient_id"])
        conn.commit()
        return {"serious": False, "notified_status": None, "action": "start",
                "ack": "Dhanyavaad, hospital ke message dobara shuru ho gaye hain."}
    serious = is_serious(text)
    summary = (f"{patient['name']} ({patient['patient_id']}) replied via {channel}: \"{text}\""
               + (" — SERIOUS, doctor ko batayein." if serious
                  else " — sab theek lag raha hai."))
    conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                 (hid, ppk, patient["patient_id"], summary, now_iso()))
    notified = None
    if serious:
        cur = conn.execute(
            "INSERT INTO alerts(hospital_pk,patient_pk,patient_id,text,created_at,source) VALUES(?,?,?,?,?,?)",
            (hid, ppk, patient["patient_id"],
             f"ALERT: {patient['name']} — \"{text}\"", now_iso(), channel))
        alert_id = cur.lastrowid
        conn.commit()
        notified = notify_doctor_alert(conn, hid, patient, alert_id, text, sess=sess)
    log_activity(conn, hid, who,
                 f"Patient reply ({channel}) for {patient['patient_id']}"
                 + (" (ALERT)" if serious else ""),
                 sess=sess, patient_pk=ppk, patient_id=patient["patient_id"])
    conn.commit()
    return {"serious": serious, "notified_status": notified, "action": None,
            "ack": ("Dhanyavaad, doctor ko bata diya hai."
                    if serious else "Dhanyavaad, aapka jawab mil gaya hai.")}


def pct_change(current, previous):
    """Pichle period se % badlav. Pichla 0 aur ab kuch hai toh None
    (UI 'New' dikhayega, jhootha % nahi). Dono 0 toh 0.0."""
    try:
        current = float(current or 0); previous = float(previous or 0)
    except (TypeError, ValueError):
        return 0.0
    if previous == 0:
        return None if current > 0 else 0.0
    return round((current - previous) / previous * 100.0, 1)

def dashboard_extras(conn, hid, today_d, monthly):
    """Dashboard ke naye hisse — sab asal DB data, sirf is hospital ka.
    trends: stat card ke neeche % badlav. visits_chart: pichle 7 din
    'Aaya' visit. followup_status: is mahine aaya/nahi/pending donut."""
    def count(sql, params):
        return conn.execute(sql, params).fetchone()["c"]
    today = today_d.isoformat()
    tomorrow = (today_d + timedelta(days=1)).isoformat()
    yesterday = (today_d - timedelta(days=1)).isoformat()
    month_start = today_d.replace(day=1).isoformat()
    patients_before = count(
        "SELECT COUNT(*) c FROM patients WHERE hospital_pk=? "
        "AND COALESCE(archived,0)=0 AND created_at<?", (hid, month_start))
    patients_new = count(
        "SELECT COUNT(*) c FROM patients WHERE hospital_pk=? "
        "AND COALESCE(archived,0)=0 AND created_at>=? AND created_at<?",
        (hid, month_start, tomorrow))
    def day_count(table, col, day, nxt):
        return count(f"SELECT COUNT(*) c FROM {table} WHERE hospital_pk=? "
                     f"AND {col}>=? AND {col}<?", (hid, day, nxt))
    trends = {
        "patients": {"pct": pct_change(patients_before + patients_new, patients_before),
                     "label": "this month"},
        "messages": {"pct": pct_change(day_count("messages", "scheduled_at", today, tomorrow),
                                       day_count("messages", "scheduled_at", yesterday, today)),
                     "label": "vs yesterday"},
        "replies": {"pct": pct_change(day_count("summaries", "created_at", today, tomorrow),
                                      day_count("summaries", "created_at", yesterday, today)),
                    "label": "vs yesterday"},
        "followups": {"pct": pct_change(
            count("SELECT COUNT(*) c FROM patients WHERE hospital_pk=? "
                  "AND COALESCE(archived,0)=0 AND followup_at>=? AND followup_at<?",
                  (hid, today, tomorrow)),
            count("SELECT COUNT(*) c FROM patients WHERE hospital_pk=? "
                  "AND COALESCE(archived,0)=0 AND followup_at>=? AND followup_at<?",
                  (hid, yesterday, today))), "label": "vs yesterday"},
    }
    week_ago = (today_d - timedelta(days=6)).isoformat()
    vcounts = {r["d"]: r["c"] for r in conn.execute(
        "SELECT substr(visit_date,1,10) d, COUNT(*) c FROM visits "
        "WHERE hospital_pk=? AND outcome='Aaya' AND visit_date>=? AND visit_date<? "
        "GROUP BY d", (hid, week_ago, tomorrow))}
    visits_chart = []
    for i in range(6, -1, -1):
        d = today_d - timedelta(days=i)
        visits_chart.append({"day": d.strftime("%a"), "date": d.isoformat()[5:],
                             "count": vcounts.get(d.isoformat(), 0)})
    visited = (monthly or {}).get("followup_aaya", 0)
    missed = (monthly or {}).get("followup_nahi_aaya", 0)
    due = (monthly or {}).get("followup_due", 0)
    followup_status = {"visited": visited, "missed": missed,
                       "pending": max(0, due - visited - missed), "total": due}
    return {"trends": trends, "visits_chart": visits_chart,
            "followup_status": followup_status}


def monthly_report(conn, hid):
    today_d = today_ist()
    start = today_d.replace(day=1).isoformat()
    nxt = (today_d.replace(day=28) + timedelta(days=4)).replace(day=1).isoformat()
    def count(sql, params):
        return conn.execute(sql, params).fetchone()["c"]
    msgs = {"real": 0, "simulated": 0, "failed": 0, "delivered": 0}
    sms_attempted = whatsapp_attempted = 0
    for r in conn.execute(
            "SELECT status, COUNT(*) c FROM messages WHERE hospital_pk=? "
            "AND created_at>=? AND created_at<? GROUP BY status", (hid, start, nxt)):
        st = r["status"] or ""
        if st.startswith("Delivered (Real"):
            msgs["real"] += r["c"]; msgs["delivered"] += r["c"]
        elif st.startswith("Sent (Real"):
            msgs["real"] += r["c"]
        elif st == "Sent (Simulated)":
            msgs["simulated"] += r["c"]
        elif st.startswith("Failed"):
            msgs["failed"] += r["c"]
        if "(Real SMS)" in st:
            sms_attempted += r["c"]
        elif "(Real WhatsApp)" in st:
            whatsapp_attempted += r["c"]
    call_minutes = 0.0
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(duration_sec),0) s FROM calls WHERE hospital_pk=? "
            "AND created_at>=? AND created_at<? AND channel LIKE 'Real Call%'",
            (hid, start, nxt)).fetchone()
        call_minutes = round((row["s"] or 0) / 60.0, 2)
    except Exception:
        call_minutes = 0.0
    try:
        _settings = get_settings(conn, hid)
    except Exception:
        _settings = {}
    estimate = cost_estimate(sms_attempted, whatsapp_attempted, call_minutes, {
        "sms": _settings.get("rate_sms"),
        "whatsapp": _settings.get("rate_whatsapp"),
        "call_minute": _settings.get("rate_call_minute")})
    return {
        "month": start[:7], "messages": msgs,
        # Follow-up paribhasha (doctor ko confuse na kare isliye saaf):
        # aaya/nahi = is mahine visits table me mark hue outcome.
        # due = is mahine hue visits + is mahine due pending follow-up
        # (followup_at is mahine me aur aakhiri visit ke baad ka).
        # Isse Aaya mark karke followup_at aage badhane par bhi is
        # mahine ka due ghata nahi — visit gin liya jata hai.
        "followup_aaya": count("SELECT COUNT(*) c FROM visits WHERE hospital_pk=? "
            "AND outcome='Aaya' AND visit_date>=? AND visit_date<?", (hid, start, nxt)),
        "followup_nahi_aaya": count("SELECT COUNT(*) c FROM visits WHERE hospital_pk=? "
            "AND outcome='Nahi aaya' AND visit_date>=? AND visit_date<?", (hid, start, nxt)),
        "followup_due": count("SELECT COUNT(*) c FROM visits WHERE hospital_pk=? "
            "AND visit_date>=? AND visit_date<?", (hid, start, nxt))
            + count("SELECT COUNT(*) c FROM patients p WHERE p.hospital_pk=? "
            "AND COALESCE(p.archived,0)=0 AND p.followup_at>=? AND p.followup_at<? "
            "AND p.followup_at > COALESCE((SELECT MAX(v.visit_date) FROM visits v "
            "WHERE v.patient_pk=p.id), '')", (hid, start, nxt)),
        "reports_uploaded": count("SELECT COUNT(*) c FROM reports WHERE hospital_pk=? "
            "AND created_at>=? AND created_at<?", (hid, start, nxt)),
        "alerts": count("SELECT COUNT(*) c FROM alerts WHERE hospital_pk=? "
            "AND created_at>=? AND created_at<?", (hid, start, nxt)),
        "calls": count("SELECT COUNT(*) c FROM calls WHERE hospital_pk=? "
            "AND created_at>=? AND created_at<?", (hid, start, nxt)),
        # Kharcha sirf andaaz (estimate) hai, asal bill nahi. Rate
        # Settings me na bhara ho toh estimate None + saaf note.
        "cost_estimate": estimate,
        "cost_note": (None if estimate is not None else
                      "Rate Settings me nahi bhara — kharcha andaaz nahi dikh raha."),
    }

def _rate_value(v):
    try:
        f = float(str(v).strip())
    except Exception:
        return None
    return f if 0 <= f <= 1000 else None

def cost_estimate(sms_count, whatsapp_count, call_minutes, rates):
    """Mahine ke kharche ka ANDAAZ (asal bill nahi). Jis cheez ka
    istemal hua uska rate na bhara ho toh None — aadha andaaz
    dikhana galat hoga."""
    rates = rates or {}
    total = 0.0
    for count_v, key in ((sms_count, "sms"), (whatsapp_count, "whatsapp"),
                         (call_minutes, "call_minute")):
        if count_v:
            rate = _rate_value(rates.get(key))
            if rate is None:
                return None
            total += count_v * rate
    if not (sms_count or whatsapp_count or call_minutes):
        if all(_rate_value(rates.get(k)) is None
               for k in ("sms", "whatsapp", "call_minute")):
            return None
    return {"amount": round(total, 2), "sms_count": sms_count,
            "whatsapp_count": whatsapp_count, "call_minutes": call_minutes,
            "label": "Estimate (andaaz) — asal bill provider ka hoga"}

def patient_dict(r):
    d = dict(r)
    try: d["medicine_times"] = json.loads(d.get("medicine_times") or "[]")
    except Exception: d["medicine_times"] = []
    return d

def parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", ""))
    except Exception:
        return None

def next_medicine_datetime(times, medicine_end, after=None):
    after = after or now_dt()
    clean = []
    for t in times or []:
        try:
            hh, mm = [int(x) for x in str(t).split(":")[:2]]
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                clean.append((hh, mm))
        except Exception:
            pass
    if not clean:
        return None
    end_dt = None
    if medicine_end:
        try:
            end_dt = datetime.fromisoformat(str(medicine_end)[:10]) + timedelta(days=1)
        except Exception:
            end_dt = None
    for day_offset in range(0, 370):
        day = (after + timedelta(days=day_offset)).date()
        for hh, mm in sorted(clean):
            cand = datetime(day.year, day.month, day.day, hh, mm)
            if cand > after and (end_dt is None or cand < end_dt):
                return cand
    return None

IMPORT_TEMPLATE_CSV = (
    "Name,Age,Gender,Mobile,Disease,Language,Medicine Times,Medicine End,Follow-up Days,Consent\n"
    "Ramesh Kumar,45,M,9876543210,Sugar,Hindi,09:00;21:00,2026-12-31,7,Yes\n"
    "Sunita Devi,32,F,+91 9812345678,Bukhar,Bhojpuri,08:00,,5,Yes\n")

def _import_header_key(h):
    h = str(h or "").replace("\ufeff", "").strip().lower()
    h = re.sub(r"[_\-]+", " ", h)
    return re.sub(r"\s+", " ", h).strip()

_IMPORT_ALIASES = {
    "name": "name", "patient name": "name",
    "age": "age", "gender": "gender", "sex": "gender",
    "mobile": "mobile", "phone": "mobile", "mobile number": "mobile",
    "phone number": "mobile", "disease": "disease", "bimari": "disease",
    "language": "language", "medicine times": "medicine_times",
    "medicine time": "medicine_times", "medicine end": "medicine_end",
    "medicine end date": "medicine_end",
    "follow up days": "followup_days", "followup days": "followup_days",
    "consent": "consent",
}

def _clean_import_mobile(v):
    v = re.sub(r"[\s\-()]", "", str(v or "").strip())
    digits = re.sub(r"\D", "", v)
    if len(digits) == 12 and digits.startswith("91"):
        return "+91" + digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return v

def parse_import_rows(csv_text, consent_confirmed=False):
    """Import CSV parse + validate (pure function, kuch save nahi).
    Returns dict: total, candidates [{row, clean}], errors [{row,error}].
    Har row validate_patient se guzarti hai; Name/Age/Gender zaroori."""
    text = str(csv_text or "").lstrip("\ufeff")
    result = {"total": 0, "candidates": [], "errors": []}
    if not text.strip():
        result["errors"].append({"row": 1, "error": "File khaali hai — template CSV bhar kar chunein."})
        return result
    try:
        reader = csv.DictReader(io.StringIO(text))
        field_map = {}
        for raw_h in (reader.fieldnames or []):
            key = _IMPORT_ALIASES.get(_import_header_key(raw_h))
            if key and key not in field_map:
                field_map[key] = raw_h
        if not all(k in field_map for k in ("name", "age", "gender")):
            result["errors"].append({"row": 1, "error":
                "Header me Name, Age, Gender column zaroor hon. Template CSV download karke usi me bharein."})
            return result
        rows = list(reader)
    except Exception:
        result["errors"].append({"row": 1, "error": "CSV file padh nahi payi — sahi CSV file chunein."})
        return result
    for i, raw in enumerate(rows):
        row_no = i + 2
        vals = {}
        for key, raw_h in field_map.items():
            vals[key] = str(raw.get(raw_h) or "").strip()
        if not any(vals.values()):
            continue
        result["total"] += 1
        if not vals.get("name"):
            result["errors"].append({"row": row_no, "error": "Name khaali hai."}); continue
        if not vals.get("age"):
            result["errors"].append({"row": row_no, "error": "Age khaali hai."}); continue
        if not vals.get("gender"):
            result["errors"].append({"row": row_no, "error": "Gender khaali hai (M/F)."}); continue
        consent_raw = vals.get("consent", "").strip().lower()
        consent = consent_raw in ("yes", "y", "true", "1", "haan", "ha", "हाँ")
        if not consent and not consent_confirmed:
            result["errors"].append({"row": row_no, "error":
                "Consent nahi hai — row me Consent Yes likhein ya panel me tick karein."})
            continue
        times = [t.strip() for t in re.split(r"[;,|]", vals.get("medicine_times", "")) if t.strip()]
        lang = vals.get("language", "").strip().title()
        if lang not in ("Hindi", "Bhojpuri", "Magahi"):
            lang = "Hindi"
        body = {"name": vals["name"], "age": vals["age"], "gender": vals["gender"],
                "mobile": _clean_import_mobile(vals.get("mobile", "")),
                "disease": vals.get("disease", ""), "language": lang,
                "medicine_times": times,
                "medicine_end": vals.get("medicine_end", ""),
                "followup_days": vals.get("followup_days") or 7}
        clean, err = validate_patient(body)
        if err:
            result["errors"].append({"row": row_no, "error": err}); continue
        result["candidates"].append({"row": row_no, "clean": clean})
    return result

def import_duplicate_reason(clean, existing):
    """existing: patient dicts (usi hospital, archived chhod kar) +
    is file ke pehle wale candidate. Same mobile + naam, ya
    mobile+age+gender = duplicate."""
    digits = mobile_digits(clean.get("mobile"))
    if not digits:
        return None
    for e in existing:
        if mobile_digits(e.get("mobile")) != digits:
            continue
        if (e.get("name") or "").strip().lower() == clean["name"].strip().lower() \
                or (e.get("age") == clean["age"] and e.get("gender") == clean["gender"]):
            return e
    return None

def followup_reminder_times(fu_dt, now=None):
    """Follow-up reminder ke sahi time: ek din pehle shaam 7 baje aur
    follow-up wale din subah 8 baje. Jo time beet gaya ya follow-up
    ke baad padta hai, wo nahi. Follow-up aaj hi hai aur 2 ghante se
    zyada baki hai toh ek reminder 2 ghante pehle. Beeta hua
    follow-up = koi reminder nahi."""
    fu = parse_dt(fu_dt) if isinstance(fu_dt, str) else fu_dt
    if not fu:
        return []
    now = now or now_dt()
    if fu <= now:
        return []
    if fu.date() == now.date():
        return [fu - timedelta(hours=2)] if fu - now > timedelta(hours=2) else []
    prev_evening = datetime(fu.year, fu.month, fu.day, 19, 0) - timedelta(days=1)
    same_morning = datetime(fu.year, fu.month, fu.day, 8, 0)
    return [t for t in (prev_evening, same_morning) if now < t < fu]

def schedule_auto_message(conn, patient, mtype, body, when):
    if not when:
        return None
    when_iso = when.isoformat(timespec="seconds") if isinstance(when, datetime) else str(when)
    # Dedupe: ek hi patient/type/time ka dusra Scheduled message nahi.
    dup = conn.execute(
        "SELECT id FROM messages WHERE patient_pk=? AND type=? "
        "AND status='Scheduled' AND scheduled_at=? LIMIT 1",
        (patient["id"], mtype, when_iso)).fetchone()
    if dup:
        return dup["id"]
    cur = conn.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at)
      VALUES(?,?,?,?,?,'Scheduled',1,?,'System',?)""",
      (patient["hospital_pk"], patient["id"], patient["patient_id"], mtype, body, when_iso, now_iso()))
    return cur.lastrowid

def schedule_patient_auto(conn, patient_pk, replace_future=False):
    p = conn.execute("SELECT * FROM patients WHERE id=?", (patient_pk,)).fetchone()
    if not p or p["messages_off"] or not p["consent"] or p["archived"]:
        return
    if replace_future:
        conn.execute("""UPDATE messages SET status='Stopped'
          WHERE patient_pk=? AND automatic=1 AND status='Scheduled'
          AND type IN ('Medicine Reminder','Follow-up') AND scheduled_at>?""", (patient_pk, now_iso()))
    h = conn.execute("SELECT name FROM hospitals WHERE id=?", (p["hospital_pk"],)).fetchone()
    hospital_name = h["name"] if h else "Your Hospital"
    first = first_name(p["name"])
    try:
        times = json.loads(p["medicine_times"] or "[]")
    except Exception:
        times = []
    nxt = next_medicine_datetime(times, p["medicine_end"], now_dt())
    if nxt:
        schedule_auto_message(conn, p, "Medicine Reminder",
            message_template(p["language"], "Medicine Reminder", first, hospital_name, p["disease"]), nxt)
    fu = parse_dt(p["followup_at"])
    for when in followup_reminder_times(fu, now_dt()):
        schedule_auto_message(conn, p, "Follow-up",
            message_template(p["language"], "Follow-up", first, hospital_name), when)

def process_due_messages():
    conn = db()
    try:
        # Recover messages stuck in 'Sending' (server stopped mid-send).
        # Without this they would never be sent or retried.
        stale_before = (now_dt() - timedelta(minutes=10)).isoformat(timespec="seconds")
        conn.execute("""UPDATE messages SET status='Failed (Real SMS)',
              last_error='Send interrupted too many times', claimed_at=NULL
            WHERE status='Sending' AND COALESCE(attempts,0)>=5
              AND (claimed_at IS NULL OR claimed_at<?)""", (stale_before,))
        conn.execute("""UPDATE messages SET status='Scheduled', claimed_at=NULL,
              last_error='Recovered after interrupted send'
            WHERE status='Sending' AND COALESCE(attempts,0)<5
              AND (claimed_at IS NULL OR claimed_at<?)""", (stale_before,))
        conn.commit()
        rows = conn.execute("""SELECT m.*, p.name AS patient_name, p.mobile AS patient_mobile,
              p.messages_off AS patient_messages_off, p.consent AS patient_consent,
              p.medicine_times AS patient_medicine_times, p.medicine_end AS patient_medicine_end,
              p.disease AS patient_disease, p.language AS patient_language,
              COALESCE(p.archived,0) AS patient_archived
            FROM messages m JOIN patients p ON p.id=m.patient_pk
            WHERE m.status='Scheduled' AND m.scheduled_at<=?
            ORDER BY m.scheduled_at, m.id LIMIT 50""", (now_iso(),)).fetchall()
        for row in rows:
            claimed = conn.execute("UPDATE messages SET status='Sending', claimed_at=?, attempts=COALESCE(attempts,0)+1 WHERE id=? AND status='Scheduled'", (now_iso(), row["id"]))
            conn.commit()
            if claimed.rowcount != 1:
                continue
            if row["patient_messages_off"] or not row["patient_consent"] or row["patient_archived"]:
                conn.execute("UPDATE messages SET status='Stopped', claimed_at=NULL, last_error=? WHERE id=?",
                             ("Patient messages are OFF, consent is not recorded, or patient is archived", row["id"]))
                conn.commit()
                continue
            settings = get_settings(conn, row["hospital_pk"])
            _h = conn.execute("SELECT name FROM hospitals WHERE id=?",
                              (row["hospital_pk"],)).fetchone()
            send_body = row["body"]
            # Default rasta Free Link Call ho toh follow-up reminder ke
            # saath taaza talk link jodo — sirf free-form channel par.
            # Template route (MSG91) me variable hi jayenge, link nahi
            # ja sakta (docs me saaf likha hai). Link DB me save nahi
            # hota, sirf bheje hue message me jata hai.
            if (row["type"] == "Follow-up"
                    and default_talk_channel(settings) == "link"):
                _chan = message_channel(settings)
                # Template route tabhi asal hai jab MSG91 key bhari ho;
                # bina key ke message Simulated hai, link dikh sakta hai.
                _msg91_real = bool((settings.get("msg91_auth_key") or "").strip())
                _template_route = _msg91_real and (
                    (_chan == "whatsapp" and whatsapp_provider_name(settings) == "msg91")
                    or (_chan == "sms" and sms_provider_name(settings) == "msg91"))
                _base = str(settings.get("call_public_url") or "").strip().rstrip("/")
                if not _template_route and _base.startswith(("http://", "https://")):
                    _p = conn.execute("SELECT * FROM patients WHERE id=?",
                                      (row["patient_pk"],)).fetchone()
                    if _p:
                        _link = create_talk_link(conn, _p, "Follow-up",
                                                 created_by="System")
                        conn.commit()
                        send_body = (send_body + "\nBaat karne ke liye ye link "
                                     "kholein: " + _base + "/talk/" + _link["token"])
            r = send_message(settings, row["patient_mobile"], send_body,
                             msg_type=row["type"],
                             var1=first_name(row["patient_name"]),
                             var2=_h["name"] if _h else "Your Hospital",
                             var3=row["patient_disease"] or row["type"],
                             status_callback=status_callback_url(settings))
            detail = r["detail"]
            status = message_status(r["ok"], detail, r["label"])
            conn.execute("UPDATE messages SET status=?, sent_at=?, claimed_at=NULL, "
                         "last_error=?, provider_msg_id=?, delivery_status=? WHERE id=?",
                         (status, now_iso(), detail, r["provider_msg_id"] or None,
                          "sent" if r["ok"] else None, row["id"]))
            if row["automatic"] and row["type"] == "Medicine Reminder" and not status.startswith("Failed"):
                p = conn.execute("SELECT * FROM patients WHERE id=?", (row["patient_pk"],)).fetchone()
                if p and not p["messages_off"] and p["consent"] and not p["archived"]:
                    try:
                        times = json.loads(p["medicine_times"] or "[]")
                    except Exception:
                        times = []
                    after = parse_dt(row["scheduled_at"]) or now_dt()
                    nxt = next_medicine_datetime(times, p["medicine_end"], max(after, now_dt()))
                    if nxt:
                        h = conn.execute("SELECT name FROM hospitals WHERE id=?", (p["hospital_pk"],)).fetchone()
                        schedule_auto_message(conn, p, "Medicine Reminder",
                            message_template(p["language"], "Medicine Reminder",
                                             first_name(p["name"]),
                                             h["name"] if h else "Your Hospital", p["disease"]), nxt)
            conn.commit()
    finally:
        conn.close()

def scheduler_loop():
    while True:
        try:
            process_due_messages()
        except Exception:
            pass
        time.sleep(30)

def backup_status():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    files = sorted([f for f in os.listdir(BACKUP_DIR) if f.startswith("voicecare-") and f.endswith(".zip")], reverse=True)
    if not files:
        return {"last_backup": None, "count": 0}
    path = os.path.join(BACKUP_DIR, files[0])
    return {"last_backup": files[0], "count": len(files),
            "modified_at": datetime.fromtimestamp(os.path.getmtime(path), IST).replace(tzinfo=None).isoformat(timespec="seconds"),
            "size_bytes": os.path.getsize(path)}

_BACKUP_LOCK = threading.Lock()

def make_backup(force=False):
    # One backup at a time: the daily loop and the Settings button use
    # the same temp files and must not collide.
    with _BACKUP_LOCK:
        return _make_backup_locked(force)

def _make_backup_locked(force=False):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    today = today_ist().isoformat()
    target = os.path.join(BACKUP_DIR, f"voicecare-{today}.zip")
    if os.path.isfile(target) and not force:
        return backup_status()
    tmp_db = os.path.join(BACKUP_DIR, f".voicecare-{today}.db.tmp")
    src = db()
    dst = sqlite3.connect(tmp_db)
    try:
        # sqlite3 backup API is WAL-safe: the copy is a consistent,
        # restorable DB even while writes are happening.
        src.backup(dst)
        try:
            src.execute("PRAGMA wal_checkpoint(PASSIVE)")
        except Exception:
            pass
    finally:
        dst.close(); src.close()
    tmp_zip = target + ".tmp"
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.write(tmp_db, "voicecare.db")
        for root, _, files in os.walk(UPLOAD_DIR):
            for name in files:
                full = os.path.join(root, name)
                z.write(full, os.path.relpath(full, BASE))
    os.replace(tmp_zip, target)
    try:
        os.remove(tmp_db)
    except Exception:
        pass
    backups = sorted([f for f in os.listdir(BACKUP_DIR) if f.startswith("voicecare-") and f.endswith(".zip")], reverse=True)
    for old in backups[14:]:
        try:
            os.remove(os.path.join(BACKUP_DIR, old))
        except Exception:
            pass
    return backup_status()

def backup_loop():
    while True:
        try:
            make_backup(False)
        except Exception:
            pass
        time.sleep(6 * 60 * 60)

_FILE_CACHE = {}
_DASHBOARD_CACHE = {}  # hospital_pk -> (monotonic_time, json_bytes)
_DASHBOARD_LOCK = threading.Lock()

def invalidate_dashboard(hid):
    with _DASHBOARD_LOCK:
        _DASHBOARD_CACHE.pop(hid, None)

def _cached_file(fpath):
    """Read a static file once; re-read only if it changes on disk."""
    try:
        mtime = os.path.getmtime(fpath)
    except OSError:
        return None
    hit = _FILE_CACHE.get(fpath)
    if hit and hit[0] == mtime:
        return hit[1]
    with open(fpath, "rb") as f:
        data = f.read()
    _FILE_CACHE[fpath] = (mtime, data)
    return data

# Free Link Call page — patient link kholta hai, browser me AI baat
# karti hai. Ye WhatsApp ke andar wali call NAHI hai; ye browser mic
# wali voice call hai, isliye call ka paisa nahi lagta. Sirf hospital
# ka naam + patient ka pehla naam dikhta hai, aur kuch nahi.
TALK_EXPIRED_HTML = """<!DOCTYPE html><html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Link band hai</title><style>
body{margin:0;font-family:system-ui,sans-serif;background:#0b1020;color:#eef2ff;
display:flex;min-height:100vh;align-items:center;justify-content:center;padding:20px}
.card{max-width:420px;background:#141b33;border:1px solid #2a3560;border-radius:20px;
padding:28px;text-align:center}h1{font-size:24px}p{color:#b9c4e8;line-height:1.6}
</style></head><body><div class="card"><h1>Ye link ab kaam nahi kar raha</h1>
<p>Link purana ho gaya hai ya band kar diya gaya hai.
Kripya hospital se naya link mangein, ya hospital ko call karein.</p>
</div></body></html>"""

TALK_HTML = """<!DOCTYPE html><html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hospital se baat karein</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;
background:radial-gradient(900px 500px at 20% -10%,#2b2160,transparent),#0b1020;
color:#eef2ff;min-height:100vh;padding:20px}
.wrap{max-width:560px;margin:0 auto}.card{background:rgba(20,27,51,.92);
border:1px solid #2a3560;border-radius:24px;padding:26px;margin-top:18px}
.eyebrow{letter-spacing:.18em;font-size:12px;color:#8fd8ff;text-transform:uppercase}
h1{font-size:30px;margin:8px 0}h2{font-size:24px;line-height:1.45}
.muted{color:#b9c4e8;line-height:1.6}button{border:0;border-radius:999px;
padding:16px 24px;font-size:18px;font-weight:700;cursor:pointer;margin:6px 6px 6px 0}
.start{background:#22c55e;color:#06240f;width:100%;font-size:22px;padding:20px}
.mic{background:#7c5cff;color:#fff}.send{background:#0ea5e9;color:#fff}
input{width:100%;padding:16px;border-radius:14px;border:1px solid #2a3560;
background:#0d1430;color:#fff;font-size:18px;margin:10px 0}
.log div{padding:10px 14px;border-radius:14px;margin:8px 0;line-height:1.5}
.ai{background:#1c2750}.me{background:#123b2a;text-align:right}
.hidden{display:none}.err{color:#fda4af;min-height:22px}
</style></head><body><div class="wrap">
<div class="card"><span class="eyebrow">Free Link Call</span>
<h1 id="hosp">Hospital</h1>
<p class="muted" id="hello">Namaste ji.</p>
<p class="muted">Neeche wala bada button dabayein. AI awaaz me kuch sawal
puchegi — aap bol kar ya likh kar jawab dein. Jawab hospital tak
pahunch jayega. Ye browser wali call hai, WhatsApp call nahi.</p>
<button class="start" id="startBtn" onclick="startTalk()">Baat Shuru Karein</button>
</div>
<div class="card hidden" id="talkCard">
<h2 id="question">—</h2>
<div class="log" id="log"></div>
<input id="answer" placeholder="Jawab yahan likhein, ya mic dabakar bolein">
<div><button class="mic" id="micBtn" onclick="listenAnswer()">Mic se Bolein</button>
<button class="send" onclick="sendAnswer()">Jawab Bhejein</button></div>
<p class="err" id="err"></p>
<p class="muted" id="voiceNote"></p>
</div>
<div class="card hidden" id="doneCard"><h2 id="doneText">Dhanyavaad.</h2>
<p class="muted">Kuch dikkat ho toh hospital ko call karein.</p></div>
</div>
<script>
const D=__TALK_DATA__;
let step=0,answers=[],startedAt=0,recorder=null,chunks=[];
document.getElementById('hosp').textContent=D.hospital;
document.getElementById('hello').textContent='Namaste '+D.first+' ji.';
document.getElementById('voiceNote').textContent=
 (D.piper?'Server awaaz (Piper) chalegi. ':'Browser ki awaaz chalegi. ')+
 (D.whisper?'Bolne par server (Whisper) sunega.':'Bolne par browser sunega, na sune toh likh kar bhejein.');
function esc(s){return String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function addLog(who,text){let d=document.createElement('div');d.className=who==='AI'?'ai':'me';
 d.textContent=(who==='AI'?'AI: ':'Aap: ')+text;document.getElementById('log').appendChild(d)}
async function speak(text){
 if(D.piper){try{let r=await fetch('/api/talk/speak',{method:'POST',
   headers:{'Content-Type':'application/json'},
   body:JSON.stringify({token:D.token,text:text})});
  if(r.ok){let b=await r.blob();let a=new Audio(URL.createObjectURL(b));
   await a.play();return}}catch(e){}}
 if(window.speechSynthesis){speechSynthesis.cancel();
  let u=new SpeechSynthesisUtterance(text);u.lang='hi-IN';u.rate=.92;
  let vs=speechSynthesis.getVoices();
  let v=vs.find(x=>/hi[-_]/i.test(x.lang)&&/female|zira|heera|kalpana/i.test(x.name))
       ||vs.find(x=>/hi[-_]/i.test(x.lang));
  if(v)u.voice=v;speechSynthesis.speak(u)}}
function ask(){
 if(step>=D.questions.length){finish();return}
 let q=D.questions[step];
 document.getElementById('question').textContent=q;
 addLog('AI',q);speak(q);
 document.getElementById('answer').value='';
 document.getElementById('answer').focus();}
function startTalk(){startedAt=Date.now();
 document.getElementById('startBtn').classList.add('hidden');
 document.getElementById('talkCard').classList.remove('hidden');
 speak('Namaste '+D.first+' ji, hum '+D.hospital+' se bol rahe hain.');
 setTimeout(ask,1200);}
function sendAnswer(){let v=document.getElementById('answer').value.trim();
 if(!v){document.getElementById('err').textContent='Jawab bolein ya likhein.';return}
 document.getElementById('err').textContent='';
 answers.push(v);addLog('Patient',v);step++;ask();}
async function listenAnswer(){
 let SR=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(SR&&!D.whisper){let r=new SR();r.lang='hi-IN';r.interimResults=false;
  r.onresult=e=>{document.getElementById('answer').value=e.results[0][0].transcript};
  r.onerror=()=>{document.getElementById('err').textContent='Sunai nahi diya. Likh kar bhejein.'};
  try{r.start()}catch(e){}return}
 // Recognition na ho toh mic record karke server (Whisper) ko bhejo.
 if(!navigator.mediaDevices||!window.MediaRecorder){
  document.getElementById('err').textContent='Is phone par mic nahi chal raha. Likh kar bhejein.';return}
 if(recorder&&recorder.state==='recording'){recorder.stop();return}
 try{let stream=await navigator.mediaDevices.getUserMedia({audio:true});
  chunks=[];recorder=new MediaRecorder(stream);
  recorder.ondataavailable=e=>chunks.push(e.data);
  recorder.onstop=async()=>{stream.getTracks().forEach(t=>t.stop());
   document.getElementById('micBtn').textContent='Mic se Bolein';
   let blob=new Blob(chunks,{type:recorder.mimeType||'audio/webm'});
   let data=await new Promise(res=>{let fr=new FileReader();
    fr.onload=()=>res(fr.result);fr.readAsDataURL(blob)});
   try{let r=await fetch('/api/talk/transcribe',{method:'POST',
     headers:{'Content-Type':'application/json'},
     body:JSON.stringify({token:D.token,audio_data:data,suffix:'.webm'})});
    let d=await r.json();
    if(r.ok&&d.text)document.getElementById('answer').value=d.text;
    else document.getElementById('err').textContent=
      (d.error||'Server sun nahi paya.')+' Likh kar bhejein.';
   }catch(e){document.getElementById('err').textContent='Server sun nahi paya. Likh kar bhejein.'}};
  recorder.start();
  document.getElementById('micBtn').textContent='Bolna Band Karein (phir dabayein)';
 }catch(e){document.getElementById('err').textContent='Mic ki permission dein, ya likh kar bhejein.'}}
async function finish(){
 document.getElementById('talkCard').classList.add('hidden');
 let done=document.getElementById('doneCard');done.classList.remove('hidden');
 try{let r=await fetch('/api/talk/submit',{method:'POST',
   headers:{'Content-Type':'application/json'},
   body:JSON.stringify({token:D.token,answers:answers,
     duration_sec:Math.round((Date.now()-startedAt)/1000)})});
  let d=await r.json();
  document.getElementById('doneText').textContent=
    d.message||d.error||'Dhanyavaad.';
  speak(document.getElementById('doneText').textContent);
 }catch(e){document.getElementById('doneText').textContent=
   'Jawab bhejne me dikkat aayi. Hospital ko call karein.'}}
document.getElementById('answer').addEventListener('keydown',e=>{
 if(e.key==='Enter')sendAnswer()});
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    # HTTP/1.1 keep-alive: every response path below sends an exact
    # Content-Length, so connections can be reused safely. timeout
    # stops slow/idle clients holding a thread forever.
    protocol_version = "HTTP/1.1"
    timeout = 30
    server_version = "VoiceAICare"
    sys_version = ""
    def log_message(self, fmt, *args): pass
    def _wants_gzip(self):
        return "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
    def _security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Permissions-Policy", "microphone=(self), camera=(self), geolocation=()")
    def send_bytes(self, data, content_type, code=200, cache_control=None,
                   etag=None, cookie=None, extra_headers=None, pre_gzipped=None):
        self._sent = True
        if etag and code == 200 and (self.headers.get("If-None-Match") or "").strip() == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            if cache_control: self.send_header("Cache-Control", cache_control)
            self._security_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body, encoding = data, None
        compressible = content_type.startswith(("text/", "application/json",
            "application/javascript", "application/manifest"))
        if compressible and len(data) > 1024 and self._wants_gzip():
            body = pre_gzipped if pre_gzipped is not None else gzip.compress(data, 6)
            encoding = "gzip"
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        if cache_control: self.send_header("Cache-Control", cache_control)
        if etag: self.send_header("ETag", etag)
        if encoding:
            self.send_header("Content-Encoding", encoding)
            self.send_header("Vary", "Accept-Encoding")
        if cookie: self.send_header("Set-Cookie", cookie)
        self._security_headers()
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
    def send_json(self, obj, code=200, cookie=None):
        # API data (patients, settings) must never be cached.
        self.send_bytes(json.dumps(obj).encode(),
                        "application/json; charset=utf-8", code,
                        cache_control="no-store", cookie=cookie)
    def read_json(self):
        self._json_error = None
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.close_connection = True
            self._json_error = (400, "Request could not be read. Please try again.")
            return {}
        if n <= 0:
            return {}
        if n > 12 * 1024 * 1024:
            # Body left unread -> cannot reuse this connection.
            self.close_connection = True
            self._json_error = (413, "File/request is too large (max 12 MB).")
            return {}
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            self._json_error = (400, "Request could not be read. Please try again.")
            return {}
        if not isinstance(body, dict):
            self._json_error = (400, "Request could not be read. Please try again.")
            return {}
        return body
    def _guard(self, fn):
        """Never drop a connection silently: locked DB -> clean 503,
        other errors -> clean 500 JSON (if nothing sent yet)."""
        self._sent = False
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except sqlite3.OperationalError as e:
            self.close_connection = True
            if not self._sent:
                try:
                    if "locked" in str(e).lower():
                        self.send_json({"error": "Server is busy right now. Please try again in a few seconds."}, 503)
                    else:
                        self.send_json({"error": "Database error. Please try again."}, 500)
                except Exception:
                    pass
        except Exception:
            self.close_connection = True
            if not self._sent:
                try:
                    self.send_json({"error": "Something went wrong. Please try again."}, 500)
                except Exception:
                    pass
    def client_ip(self):
        peer = self.client_address[0] if self.client_address else "unknown"
        return forwarded_client_ip(peer, self.headers.get("X-Forwarded-For"))
    def is_https(self):
        peer = self.client_address[0] if self.client_address else ""
        return forwarded_proto_is_https(peer, self.headers.get("X-Forwarded-Proto"))
    def session(self, conn):
        raw = self.headers.get("Cookie") or ""
        ck = SimpleCookie(); ck.load(raw)
        if "vc_token" not in ck: return None
        row = conn.execute("SELECT * FROM sessions WHERE token=?", (ck["vc_token"].value,)).fetchone()
        if not row: return None
        sess = dict(row)
        expires = sess.get("expires_at")
        if not expires and sess.get("created_at"):
            created = parse_dt(sess["created_at"])
            expires = (created + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds") if created else None
        if expires and expires < now_iso():
            conn.execute("DELETE FROM sessions WHERE token=?", (ck["vc_token"].value,)); conn.commit()
            return None
        return sess
    def new_session(self, conn, hospital_pk, who, role, staff_id=""):
        token = secrets.token_hex(32)
        expires = (now_dt() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        conn.execute("INSERT INTO sessions(token,hospital_pk,who,role,created_at,staff_id,expires_at) VALUES(?,?,?,?,?,?,?)",
                     (token,hospital_pk,who,role,now_iso(),staff_id or "",expires)); conn.commit()
        secure = "; Secure" if self.is_https() else ""
        return f"vc_token={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_DAYS*24*60*60}{secure}"
    def require_doctor(self, sess):
        if sess and sess.get("role") == "Doctor":
            return True
        self.send_json({"error":"Doctor only"},403)
        return False

    def do_GET(self): self._guard(self._get)
    def do_HEAD(self): self._guard(self._get)
    def read_form(self):
        """Twilio webhook body form-encoded hoti hai, JSON nahi."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if n <= 0 or n > 65536:
            self.close_connection = True
            return {}
        raw = self.rfile.read(n).decode("utf-8", "replace")
        return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
    def public_base_url(self, settings=None):
        """Public base URL webhook/signature ke liye. call_public_url
        setting ho toh wahi; warna request ka host. X-Forwarded-*
        sirf loopback peer (Caddy) par trust hota hai."""
        base = ((settings or {}).get("call_public_url") or "").strip().rstrip("/")
        if base:
            return base
        peer = self.client_address[0] if self.client_address else ""
        host = (self.headers.get("Host") or "").strip()
        if peer in ("127.0.0.1", "::1"):
            fwd_host = (self.headers.get("X-Forwarded-Host") or "").strip()
            if fwd_host:
                host = fwd_host.split(",")[0].strip()
        scheme = "https" if self.is_https() else "http"
        return f"{scheme}://{host}" if host else ""
    def send_twiml(self, inner, code=200):
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               f"<Response>{inner}</Response>")
        return self.send_bytes(xml.encode(), "text/xml; charset=utf-8",
                               code=code, cache_control="no-store")
    def _call_from_token(self, conn, q):
        """call id + token verify karo. Token ka sirf hash DB me hai."""
        try:
            call_id = int((q.get("call") or ["0"])[0])
        except Exception:
            return None
        token = (q.get("token") or [""])[0]
        if not call_id or not token:
            return None
        row = conn.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
        if not row or not row["answer_token_hash"]:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        if not hmac.compare_digest(digest, row["answer_token_hash"]):
            return None
        return row
    def _gather_twiml(self, call_id, token, step, question, prefix=""):
        action = xml_escape(
            f"/twiml/answer?call={call_id}&token={urllib.parse.quote(token)}&step={step}",
            {'"': "&quot;"})
        return self.send_twiml(
            prefix
            + f'<Gather input="speech dtmf" language="hi-IN" speechTimeout="auto" '
              f'timeout="6" action="{action}" method="POST">'
              f'<Say language="hi-IN" voice="Polly.Aditi">{xml_escape(question)}</Say>'
              f'</Gather>'
              f'<Redirect method="POST">{action}</Redirect>')
    def _talk_rate_ok(self, conn, token):
        key = f"talk:{self.client_ip()}:{talk_token_hash(token)[:12]}"
        if rate_limited(conn, key, 60, 10):
            return False
        record_attempt(conn, key)
        conn.commit()
        return True
    def _talk_page(self, token):
        conn = db()
        try:
            if not self._talk_rate_ok(conn, token):
                return self.send_bytes(TALK_EXPIRED_HTML.encode(),
                    "text/html; charset=utf-8", code=429, cache_control="no-store")
            row, _err = find_talk_link(conn, token)
            if not row:
                return self.send_bytes(TALK_EXPIRED_HTML.encode(),
                    "text/html; charset=utf-8", code=404, cache_control="no-store")
            settings = get_settings(conn, row["hospital_pk"])
            data = {
                "token": token,
                "hospital": row["hospital_name"] or "Hospital",
                "first": first_name(row["patient_name"]),
                "call_type": row["call_type"],
                "questions": talk_questions(row["patient_language"],
                                            row["call_type"]),
                "whisper": whisper_available(settings),
                "piper": piper_available(settings),
            }
            payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            page = TALK_HTML.replace("__TALK_DATA__", payload)
            return self.send_bytes(page.encode(),
                "text/html; charset=utf-8", cache_control="no-store")
        finally:
            conn.close()
    def _talk_public_post(self, path, body):
        """Bina login wale talk endpoints — pehchan sirf token se."""
        token = str(body.get("token") or "").strip()
        conn = db()
        try:
            if not self._talk_rate_ok(conn, token):
                return self.send_json({"error": "Bahut zyada koshish. Thodi der baad phir kholein."}, 429)
            row, _err = find_talk_link(conn, token)
            if not row:
                return self.send_json({"error": "Ye link ab kaam nahi kar raha. Hospital se naya link mangein."}, 404)
            hid = row["hospital_pk"]; ppk = row["patient_pk"]
            settings = get_settings(conn, hid)
            if path == "/api/talk/speak":
                data, err = synthesize_speech(settings, body.get("text") or "")
                if err:
                    return self.send_json({"error": err}, 501)
                return self.send_bytes(data, "audio/wav", cache_control="no-store")
            if path == "/api/talk/transcribe":
                encoded = str(body.get("audio_data") or "")
                if "," in encoded and encoded.startswith("data:"):
                    encoded = encoded.split(",", 1)[1]
                if not encoded or len(encoded) > 7 * 1024 * 1024:
                    return self.send_json({"error": "Audio khaali ya bahut bada hai (max 5 MB)."}, 400)
                try:
                    raw = base64.b64decode(encoded, validate=True)
                except Exception:
                    return self.send_json({"error": "Audio padha nahi gaya."}, 400)
                suffix = str(body.get("suffix") or ".webm").strip().lower()
                text, err = transcribe_audio(settings, raw, suffix)
                if err:
                    code = 501 if "install" in err else 400
                    return self.send_json({"error": err}, code)
                return self.send_json({"ok": True, "text": text})
            # /api/talk/submit
            answers_raw = body.get("answers") or []
            if not isinstance(answers_raw, list) or len(answers_raw) > 10:
                return self.send_json({"error": "Jawab sahi nahi aaya."}, 400)
            answers = [str(a or "").strip()[:1000] for a in answers_raw]
            answers = [a for a in answers if a]
            if not answers:
                return self.send_json({"error": "Kam se kam ek jawab dein."}, 400)
            questions = talk_questions(row["patient_language"], row["call_type"])
            transcript = []
            for i, ans in enumerate(answers):
                if i < len(questions):
                    transcript.append({"who": "AI", "text": questions[i]})
                transcript.append({"who": "Patient", "text": ans})
            patient_text = " ".join(answers)
            serious = is_serious(patient_text)
            ctype = row["call_type"]
            summary = (f"{ctype} free link call with {row['patient_name']} "
                       f"({row['patient_id']}): " + "; ".join(answers[:3])
                       + (" — SERIOUS, doctor ko batayein." if serious
                          else " — sab theek lag raha hai."))
            duration = max(0, min(7200, _clean_int(body.get("duration_sec"), 0) or 0))
            conn.execute("""INSERT INTO calls(hospital_pk,patient_pk,patient_id,type,
                              transcript,summary,outcome,duration_sec,channel,
                              created_by,created_at,status)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (hid, ppk, row["patient_id"], ctype,
                          json.dumps(transcript, ensure_ascii=False), summary,
                          "Alert" if serious else "Completed", duration,
                          "Free Link Call", "Patient (Talk Link)", now_iso(),
                          "Completed"))
            cid = conn.execute("SELECT last_insert_rowid() r").fetchone()["r"]
            conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                         (hid, ppk, row["patient_id"], summary, now_iso()))
            conn.execute("UPDATE talk_links SET used_count=COALESCE(used_count,0)+1, last_used_at=? WHERE id=?",
                         (now_iso(), row["id"]))
            notified = None
            if serious:
                cur = conn.execute(
                    "INSERT INTO alerts(hospital_pk,patient_pk,patient_id,text,created_at,source) VALUES(?,?,?,?,?,'Free Link Call')",
                    (hid, ppk, row["patient_id"],
                     f"CALL ALERT: {row['patient_name']} — \"{patient_text[:160]}\"",
                     now_iso()))
                alert_id = cur.lastrowid
                conn.commit()
                patient = conn.execute("SELECT * FROM patients WHERE id=?",
                                       (ppk,)).fetchone()
                if patient:
                    notified = notify_doctor_alert(conn, hid, patient, alert_id,
                                                   patient_text[:160])
            log_activity(conn, hid, "System",
                         f"Free link call ({ctype}) with {row['patient_id']}"
                         + (" (ALERT)" if serious else ""),
                         patient_pk=ppk, patient_id=row["patient_id"])
            conn.commit()
            invalidate_dashboard(hid)
            return self.send_json({"ok": True, "call_id": cid, "alert": serious,
                                   "notified_status": notified,
                                   "message": ("Dhanyavaad. Doctor ko bata diya hai."
                                               if serious else
                                               "Dhanyavaad, aapka jawab mil gaya hai.")})
        finally:
            conn.close()
    def _twiml(self):
        # Token ke saath: asal call, pehla sawaal Gather ke saath taaki
        # patient ka jawab suna ja sake. Bina token: purani fixed
        # script sirf sunana — koi patient data nahi, pehle jaisa.
        q = parse_qs(urlparse(self.path).query)
        if (q.get("call") or [""])[0]:
            conn = db()
            try:
                call = self._call_from_token(conn, q)
                if not call:
                    return self.send_twiml("", code=403)
                patient = conn.execute("SELECT * FROM patients WHERE id=?",
                                       (call["patient_pk"],)).fetchone()
                lang = (patient["language"] if patient else "Hindi") or "Hindi"
                if lang not in CALL_SCRIPTS:
                    lang = "Hindi"
                lines = (CALL_SCRIPTS[lang].get(call["type"])
                         or CALL_SCRIPTS[lang]["Condition Check"])
                conn.execute("UPDATE calls SET status='In Progress' WHERE id=?",
                             (call["id"],))
                conn.commit()
                greeting = ('<Say language="hi-IN" voice="Polly.Aditi">'
                            'Namaste, hum hospital se bol rahe hain.</Say>'
                            '<Pause length="1"/>')
                return self._gather_twiml(call["id"], (q.get("token") or [""])[0],
                                          0, lines[0], prefix=greeting)
            finally:
                conn.close()
        ctype = (q.get("type") or ["Condition Check"])[0]
        lang = (q.get("lang") or ["Hindi"])[0]
        if lang not in CALL_SCRIPTS:
            lang = "Hindi"
        lines = CALL_SCRIPTS[lang].get(ctype) or CALL_SCRIPTS[lang]["Condition Check"]
        says = "".join(
            f'<Say language="hi-IN" voice="Polly.Aditi">{xml_escape(line)}</Say>'
            '<Pause length="3"/>' for line in lines)
        return self.send_twiml(
            '<Say language="hi-IN" voice="Polly.Aditi">'
            'Namaste, hum hospital se bol rahe hain.</Say><Pause length="1"/>'
            + says
            + '<Say language="hi-IN" voice="Polly.Aditi">Dhanyavaad. '
              'Kuch dikkat ho toh hospital call karein.</Say>')
    def _twiml_answer(self):
        q = parse_qs(urlparse(self.path).query)
        form = self.read_form()
        conn = db()
        try:
            call = self._call_from_token(conn, q)
            if not call:
                return self.send_twiml("", code=403)
            token = (q.get("token") or [""])[0]
            try:
                step = int((q.get("step") or ["0"])[0])
            except Exception:
                step = 0
            patient = conn.execute("SELECT * FROM patients WHERE id=?",
                                   (call["patient_pk"],)).fetchone()
            lang = (patient["language"] if patient else "Hindi") or "Hindi"
            if lang not in CALL_SCRIPTS:
                lang = "Hindi"
            lines = (CALL_SCRIPTS[lang].get(call["type"])
                     or CALL_SCRIPTS[lang]["Condition Check"])
            step = max(0, min(step, len(lines) - 1))
            answer = str(form.get("SpeechResult") or form.get("Digits") or "").strip()[:1000]
            try:
                transcript = json.loads(call["transcript"] or "[]")
                if not isinstance(transcript, list):
                    transcript = []
            except Exception:
                transcript = []
            if not answer:
                retry = call["answer_retry"] or 0
                if retry < 1:
                    conn.execute("UPDATE calls SET answer_retry=1 WHERE id=?", (call["id"],))
                    conn.commit()
                    return self._gather_twiml(
                        call["id"], token, step, lines[step],
                        prefix='<Say language="hi-IN" voice="Polly.Aditi">'
                               'Maaf kijiye, jawab sunai nahi diya.</Say>')
                summary = (f"{call['type']} real call to "
                           f"{patient['name'] if patient else ''} ({call['patient_id']}): "
                           "patient ka jawab nahi mila.")
                conn.execute("UPDATE calls SET transcript=?, summary=?, outcome='No Answer', "
                             "status='No Answer' WHERE id=?",
                             (json.dumps(transcript, ensure_ascii=False), summary, call["id"]))
                conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                             (call["hospital_pk"], call["patient_pk"], call["patient_id"], summary, now_iso()))
                conn.commit()
                invalidate_dashboard(call["hospital_pk"])
                return self.send_twiml(
                    '<Say language="hi-IN" voice="Polly.Aditi">'
                    'Koi baat nahi. Dhanyavaad. Kuch dikkat ho toh hospital call karein.</Say>')
            transcript.append({"who": "AI", "text": lines[step]})
            transcript.append({"who": "Patient", "text": answer})
            answers = [x["text"] for x in transcript if x.get("who") == "Patient"]
            if is_serious(answer):
                summary = (f"{call['type']} real call to "
                           f"{patient['name'] if patient else ''} ({call['patient_id']}): "
                           + "; ".join(answers[:3])
                           + " — SERIOUS, doctor ko batayein.")
                conn.execute("UPDATE calls SET transcript=?, summary=?, outcome='Alert', "
                             "status='Completed', answer_retry=0 WHERE id=?",
                             (json.dumps(transcript, ensure_ascii=False), summary, call["id"]))
                conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                             (call["hospital_pk"], call["patient_pk"], call["patient_id"], summary, now_iso()))
                cur = conn.execute(
                    "INSERT INTO alerts(hospital_pk,patient_pk,patient_id,text,created_at,source) VALUES(?,?,?,?,?,'Call')",
                    (call["hospital_pk"], call["patient_pk"], call["patient_id"],
                     f"CALL ALERT: {patient['name'] if patient else ''} — \"{answer[:160]}\"", now_iso()))
                alert_id = cur.lastrowid
                conn.commit()
                if patient:
                    notify_doctor_alert(conn, call["hospital_pk"], patient, alert_id, answer[:160])
                log_activity(conn, call["hospital_pk"], "System",
                             f"Real call ({call['type']}) to {call['patient_id']} (ALERT)",
                             patient_pk=call["patient_pk"], patient_id=call["patient_id"])
                conn.commit()
                invalidate_dashboard(call["hospital_pk"])
                return self.send_twiml(
                    '<Say language="hi-IN" voice="Polly.Aditi">'
                    'Dhanyavaad. Doctor ko bata dete hain. '
                    'Aap aaram karein, hospital se sampark hoga.</Say>')
            conn.execute("UPDATE calls SET transcript=?, answer_retry=0, status='In Progress' WHERE id=?",
                         (json.dumps(transcript, ensure_ascii=False), call["id"]))
            conn.commit()
            if step + 1 < len(lines):
                return self._gather_twiml(call["id"], token, step + 1, lines[step + 1])
            summary = (f"{call['type']} real call to "
                       f"{patient['name'] if patient else ''} ({call['patient_id']}): "
                       + ("; ".join(answers[:3]) if answers else "No reply captured.")
                       + " — sab theek lag raha hai.")
            conn.execute("UPDATE calls SET summary=?, outcome='Completed', status='Completed' WHERE id=?",
                         (summary, call["id"]))
            conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",
                         (call["hospital_pk"], call["patient_pk"], call["patient_id"], summary, now_iso()))
            log_activity(conn, call["hospital_pk"], "System",
                         f"Real call ({call['type']}) to {call['patient_id']}",
                         patient_pk=call["patient_pk"], patient_id=call["patient_id"])
            conn.commit()
            invalidate_dashboard(call["hospital_pk"])
            return self.send_twiml(
                '<Say language="hi-IN" voice="Polly.Aditi">'
                'Dhanyavaad. Kuch dikkat ho toh hospital call karein.</Say>')
        finally:
            conn.close()
    def _webhook_twilio(self):
        """Inbound SMS/WhatsApp jawab. Signature galat = 403, kuch save
        nahi. Hospital To number se, patient From mobile se (sirf usi
        hospital ke andar). Unknown number par khaali jawab, koi leak nahi."""
        form = self.read_form()
        signature = self.headers.get("X-Twilio-Signature") or ""
        to_raw = str(form.get("To") or "")
        from_raw = str(form.get("From") or "")
        channel = "WhatsApp Reply" if from_raw.lower().startswith("whatsapp:") else "SMS Reply"
        to_digits = mobile_digits(to_raw)
        conn = db()
        try:
            matched = None
            for h in conn.execute("SELECT * FROM hospitals").fetchall():
                settings = get_settings(conn, h["id"])
                numbers = [settings.get("sms_from"), settings.get("whatsapp_from"),
                           settings.get("call_from")]
                if not to_digits or to_digits not in [mobile_digits(n) for n in numbers if n]:
                    continue
                tokens = [settings.get("sms_token"), settings.get("call_token")]
                urls = []
                base = self.public_base_url(settings)
                if base:
                    urls.append(base + "/webhook/twilio")
                req_base = self.public_base_url({})
                if req_base and (req_base + "/webhook/twilio") not in urls:
                    urls.append(req_base + "/webhook/twilio")
                for token in tokens:
                    if token and any(twilio_signature_valid(u, form, token, signature)
                                     for u in urls):
                        matched = h
                        break
                if matched:
                    break
            if not matched:
                return self.send_twiml("", code=403)
            hid = matched["id"]
            text = str(form.get("Body") or "").strip()[:1000]
            if not text:
                return self.send_twiml("")
            from_digits = mobile_digits(from_raw)
            candidates = [r for r in conn.execute(
                "SELECT * FROM patients WHERE hospital_pk=? AND COALESCE(archived,0)=0 "
                "ORDER BY id DESC", (hid,)).fetchall()
                if from_digits and mobile_digits(r["mobile"]) == from_digits]
            if not candidates:
                return self.send_twiml("")
            patient = candidates[0]
            if len(candidates) > 1:
                log_activity(conn, hid, "System",
                             f"Webhook jawab: ek mobile par {len(candidates)} patient hain, "
                             f"sabse haal ka {patient['patient_id']} liya gaya ({channel})",
                             patient_pk=patient["id"], patient_id=patient["patient_id"])
                conn.commit()
            result = handle_patient_reply(conn, hid, patient, text, channel)
            invalidate_dashboard(hid)
            ack = result.get("ack") or ""
            return self.send_twiml(
                f"<Message>{xml_escape(ack)}</Message>" if ack else "")
        finally:
            conn.close()
    def _call_status_webhook(self):
        q = parse_qs(urlparse(self.path).query)
        form = self.read_form()
        conn = db()
        try:
            call = self._call_from_token(conn, q)
            if not call:
                return self.send_twiml("", code=403)
            status = str(form.get("CallStatus") or "").strip()[:40]
            duration = _clean_int(form.get("CallDuration"), 0) or 0
            duration = max(0, min(7200, duration))
            sid = str(form.get("CallSid") or "").strip()[:80]
            outcome = call["outcome"]
            if status in ("no-answer", "busy", "failed", "canceled") and outcome == "Call Started":
                outcome = {"no-answer": "No Answer", "busy": "Busy",
                           "failed": "Failed", "canceled": "Canceled"}[status]
            conn.execute("UPDATE calls SET status=?, duration_sec=?, outcome=?, "
                         "twilio_sid=COALESCE(NULLIF(?,''), twilio_sid) WHERE id=?",
                         (status or call["status"], duration, outcome, sid, call["id"]))
            conn.commit()
            invalidate_dashboard(call["hospital_pk"])
            return self.send_twiml("")
        finally:
            conn.close()
    def _message_status_webhook(self):
        """Twilio delivery status: message pahuncha ya fail hua.
        Yahan From = clinic ka number hota hai, To = patient. Signature
        galat = 403, kuch save nahi. Message sirf usi hospital ke andar
        update hota hai jiska signature sahi aaya."""
        form = self.read_form()
        signature = self.headers.get("X-Twilio-Signature") or ""
        from_digits = mobile_digits(form.get("From") or "")
        conn = db()
        try:
            matched = None
            for h in conn.execute("SELECT * FROM hospitals").fetchall():
                settings = get_settings(conn, h["id"])
                numbers = [settings.get("sms_from"), settings.get("whatsapp_from"),
                           settings.get("call_from")]
                if not from_digits or from_digits not in [mobile_digits(n) for n in numbers if n]:
                    continue
                urls = []
                base = self.public_base_url(settings)
                if base:
                    urls.append(base + "/webhook/twilio/message-status")
                req_base = self.public_base_url({})
                if req_base and (req_base + "/webhook/twilio/message-status") not in urls:
                    urls.append(req_base + "/webhook/twilio/message-status")
                for token in (settings.get("sms_token"), settings.get("call_token")):
                    if token and any(twilio_signature_valid(u, form, token, signature)
                                     for u in urls):
                        matched = h
                        break
                if matched:
                    break
            if not matched:
                return self.send_twiml("", code=403)
            sid = str(form.get("MessageSid") or form.get("SmsSid") or "").strip()
            mstatus = str(form.get("MessageStatus") or form.get("SmsStatus") or "").strip().lower()
            if not sid or not mstatus:
                return self.send_twiml("")
            msg = conn.execute(
                "SELECT * FROM messages WHERE provider_msg_id=? AND hospital_pk=?",
                (sid, matched["id"])).fetchone()
            if not msg:
                return self.send_twiml("")
            label = "Real WhatsApp" if "WhatsApp" in (msg["status"] or "") else "Real SMS"
            if mstatus == "delivered":
                new_status = f"Delivered ({label})"
            elif mstatus in ("undelivered", "failed"):
                new_status = f"Failed ({label})"
            elif mstatus in ("sent", "queued", "sending", "accepted"):
                new_status = f"Sent ({label})"
            else:
                new_status = msg["status"]
            conn.execute("UPDATE messages SET status=?, delivery_status=? WHERE id=?",
                         (new_status, mstatus, msg["id"]))
            conn.commit()
            invalidate_dashboard(matched["id"])
            return self.send_twiml("")
        finally:
            conn.close()
    def _get(self):
        parsed = urlparse(self.path); path = parsed.path
        if path.startswith("/talk/"):
            return self._talk_page(urllib.parse.unquote(path[len("/talk/"):]))
        if path == "/twiml/call":
            return self._twiml()
        if path in ("/","/index.html"):
            # no-cache + ETag: browser revalidates, unchanged page = tiny
            # 304 reply instead of the full 128 KB; changed page = fresh.
            return self.send_bytes(HTML_BYTES, "text/html; charset=utf-8",
                cache_control="no-cache", etag=HTML_ETAG, pre_gzipped=HTML_GZIP)
        if path == "/manifest.json":
            return self.send_bytes(MANIFEST_BYTES, "application/manifest+json",
                cache_control="public, max-age=86400", etag=MANIFEST_ETAG)
        if path == "/sw.js":
            # Service worker must always revalidate so updates land fast.
            return self.send_bytes(SW_BYTES, "application/javascript",
                cache_control="no-cache", etag=SW_ETAG)
        if path in ("/icon-192.png","/icon-512.png"):
            fpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), path[1:])
            data = _cached_file(fpath)
            if data is None:
                return self.send_json({"error":"Not found"},404)
            etag = '"' + hashlib.sha256(data).hexdigest()[:16] + '"'
            return self.send_bytes(data, "image/png",
                cache_control="public, max-age=604800", etag=etag)
        if path.startswith("/voice/"):
            fname = os.path.basename(path)
            if not fname.endswith(".mp3") or fname != path[len("/voice/"):]:
                return self.send_json({"error":"Not found"},404)
            fpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice", fname)
            data = _cached_file(fpath)
            if data is None:
                return self.send_json({"error":"Not found"},404)
            etag = '"' + hashlib.sha256(data).hexdigest()[:16] + '"'
            return self.send_bytes(data, "audio/mpeg",
                cache_control="public, max-age=604800", etag=etag)
        conn = db()
        try:
            if path == "/api/status":
                has = conn.execute("SELECT COUNT(*) c FROM hospitals").fetchone()["c"] > 0
                return self.send_json({"has_hospital": has})
            sess = self.session(conn)
            if path == "/api/me":
                if not sess: return self.send_json({"error":"Not logged in"},401)
                h = conn.execute("SELECT * FROM hospitals WHERE id=?", (sess["hospital_pk"],)).fetchone()
                st = get_settings(conn, sess["hospital_pk"])
                logo_url = ""
                if st.get("hospital_logo_path"):
                    lp = os.path.join(BASE, st["hospital_logo_path"])
                    if os.path.isfile(lp):
                        logo_url = f"/api/hospital/logo?v={int(os.path.getmtime(lp))}"
                return self.send_json({"who":sess["who"],"role":sess["role"],"staff_id":sess.get("staff_id") or "",
                    "hospital":{"name":h["name"],"address":h["address"],"mobile":h["mobile"],
                                "hospital_id":h["hospital_id"],"logo_url":logo_url,
                                "email":h["email"] if sess["role"]=="Doctor" else ""}})
            if not sess: return self.send_json({"error":"Not logged in"},401)
            hid = sess["hospital_pk"]
            if path == "/api/dashboard":
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                # 2-second cache: a burst of dashboard opens (morning
                # login rush) computes once instead of 1000 times.
                # Data shown is at most 2 seconds old.
                with _DASHBOARD_LOCK:
                    hit = _DASHBOARD_CACHE.get(hid)
                if hit and time.monotonic() - hit[0] < 2:
                    return self.send_bytes(hit[1], "application/json; charset=utf-8", cache_control="no-store")
                # Range comparisons (>= today, < tomorrow) instead of
                # substr(col,1,10)=today so the indexes are actually used.
                today_d = today_ist()
                today = today_d.isoformat()
                tomorrow = (today_d + timedelta(days=1)).isoformat()
                week_ago = (today_d - timedelta(days=6)).isoformat()
                msgs_today = conn.execute("SELECT COUNT(*) c FROM messages WHERE hospital_pk=? AND scheduled_at>=? AND scheduled_at<?", (hid,today,tomorrow)).fetchone()["c"]
                fu_today = conn.execute("SELECT COUNT(*) c FROM patients WHERE hospital_pk=? AND COALESCE(archived,0)=0 AND followup_at>=? AND followup_at<?", (hid,today,tomorrow)).fetchone()["c"]
                calls_today = conn.execute("SELECT COUNT(*) c FROM calls WHERE hospital_pk=? AND created_at>=? AND created_at<?", (hid,today,tomorrow)).fetchone()["c"]
                alerts = [dict(r) for r in conn.execute("SELECT * FROM alerts WHERE hospital_pk=? ORDER BY id DESC LIMIT 20",(hid,))]
                active_alerts = conn.execute("SELECT COUNT(*) c FROM alerts WHERE hospital_pk=? AND COALESCE(resolved,0)=0", (hid,)).fetchone()["c"]
                todays = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE hospital_pk=? AND scheduled_at>=? AND scheduled_at<? ORDER BY id DESC LIMIT 30",(hid,today,tomorrow))]
                replies = conn.execute("SELECT COUNT(*) c FROM summaries WHERE hospital_pk=? AND created_at>=? AND created_at<?", (hid,today,tomorrow)).fetchone()["c"]
                # One grouped query for the 7-day chart (was 7 queries).
                counts = {r["d"]: r["c"] for r in conn.execute(
                    "SELECT substr(created_at,1,10) d, COUNT(*) c FROM messages "
                    "WHERE hospital_pk=? AND created_at>=? AND created_at<? GROUP BY d",
                    (hid, week_ago, tomorrow))}
                chart = []
                for i in range(6,-1,-1):
                    d = (today_d-timedelta(days=i)).isoformat()
                    chart.append({"day": d[5:], "count": counts.get(d, 0)})
                pcols = "id,patient_id,name,age,gender,mobile,disease,language,followup_at,followup_days,followup_outcome,messages_off"
                today_fu = [dict(r) for r in conn.execute(
                    f"SELECT {pcols} FROM patients WHERE hospital_pk=? AND COALESCE(archived,0)=0 "
                    "AND followup_at>=? AND followup_at<? ORDER BY followup_at LIMIT 50",
                    (hid, today, tomorrow))]
                overdue_fu = [dict(r) for r in conn.execute(
                    f"SELECT {pcols} FROM patients WHERE hospital_pk=? AND COALESCE(archived,0)=0 "
                    "AND followup_at<? AND followup_at<>'' "
                    "AND NOT EXISTS (SELECT 1 FROM visits v WHERE v.patient_pk=patients.id "
                    "AND v.outcome='Aaya' AND substr(v.visit_date,1,10)>=substr(patients.followup_at,1,10)) "
                    "ORDER BY followup_at LIMIT 50", (hid, today))]
                recent_reports = [dict(r) for r in conn.execute(
                    "SELECT r.id,r.patient_pk,r.patient_id,r.name,r.result,r.description,"
                    "r.created_by,r.created_at,p.name AS patient_name FROM reports r "
                    "LEFT JOIN patients p ON p.id=r.patient_pk WHERE r.hospital_pk=? "
                    "ORDER BY r.id DESC LIMIT 10", (hid,))]
                _monthly = monthly_report(conn, hid)
                _extras = dashboard_extras(conn, hid, today_d, _monthly)
                payload = json.dumps({"messages_today":msgs_today,"followups_today":fu_today,
                    "calls_today":calls_today,"alerts":alerts,"active_alerts":active_alerts,
                    "todays_messages":todays,"replies_today":replies,"chart":chart,
                    "today_followups":today_fu,"overdue_followups":overdue_fu,
                    "recent_reports":recent_reports,"monthly":_monthly,
                    "trends":_extras["trends"],"visits_chart":_extras["visits_chart"],
                    "followup_status":_extras["followup_status"],
                    "patients_total":conn.execute("SELECT COUNT(*) c FROM patients WHERE hospital_pk=? AND COALESCE(archived,0)=0", (hid,)).fetchone()["c"]}).encode()
                with _DASHBOARD_LOCK:
                    _DASHBOARD_CACHE[hid] = (time.monotonic(), payload)
                return self.send_bytes(payload, "application/json; charset=utf-8", cache_control="no-store")
            if path == "/api/patients":
                q = (parse_qs(parsed.query).get("search",[""])[0] or "").strip()
                want_archived = (parse_qs(parsed.query).get("archived",[""])[0] == "1"
                                 and sess["role"] == "Doctor")
                arch_cond = "COALESCE(archived,0)=1" if want_archived else "COALESCE(archived,0)=0"
                # Staff see patients ONLY through search — no full list without a query.
                if sess["role"]!="Doctor" and not q:
                    return self.send_json({"patients":[]})
                words = q.lower().split()
                if words:
                    # Filter in SQL (partial-name match on every word)
                    # instead of loading all patients into Python.
                    cond = " AND ".join(
                        "(lower(patient_id) LIKE ? OR lower(name) LIKE ? "
                        "OR lower(COALESCE(mobile,'')) LIKE ? "
                        "OR lower(COALESCE(disease,'')) LIKE ?)" for _ in words)
                    params = [hid]
                    for w in words:
                        like = "%" + w.replace("%", "").replace("_", "") + "%"
                        params += [like, like, like, like]
                    rows = conn.execute(
                        f"SELECT * FROM patients WHERE hospital_pk=? AND {arch_cond} AND {cond} ORDER BY id DESC LIMIT 200",
                        params).fetchall()
                else:
                    rows = conn.execute(f"SELECT * FROM patients WHERE hospital_pk=? AND {arch_cond} ORDER BY id DESC LIMIT 2000",(hid,)).fetchall()
                return self.send_json({"patients":[patient_dict(r) for r in rows]})
            if path == "/api/report/monthly":
                if not self.require_doctor(sess): return
                return self.send_json({"monthly": monthly_report(conn, hid)})
            if path == "/api/import/template.csv":
                if not self.require_doctor(sess): return
                return self.send_bytes(("\ufeff" + IMPORT_TEMPLATE_CSV).encode("utf-8"),
                    "text/csv; charset=utf-8", cache_control="private, no-store",
                    extra_headers=[("Content-Disposition",
                                    'attachment; filename="voice-ai-care-import-template.csv"')])
            if path == "/api/export/patients.csv":
                if not self.require_doctor(sess): return
                want_archived = parse_qs(parsed.query).get("archived",[""])[0] == "1"
                arch_cond = "COALESCE(archived,0)=1" if want_archived else "COALESCE(archived,0)=0"
                rows = conn.execute(
                    f"SELECT * FROM patients WHERE hospital_pk=? AND {arch_cond} ORDER BY id",
                    (hid,)).fetchall()
                out = io.StringIO()
                w = csv.writer(out)
                visit_stats = {r["patient_pk"]: (r["c"], r["last_visit"]) for r in conn.execute(
                    "SELECT patient_pk, COUNT(*) c, MAX(visit_date) last_visit FROM visits "
                    "WHERE hospital_pk=? GROUP BY patient_pk", (hid,))}
                w.writerow(["Patient ID","Name","Age","Gender","Mobile","Disease","Language",
                            "Medicine Times","Medicine End","Follow-up","Follow-up Outcome",
                            "Total Visits","Last Visit",
                            "Consent","Messages Off","Created"])
                for r in rows:
                    d = patient_dict(r)
                    w.writerow([csv_safe(v) for v in (
                        d["patient_id"], d["name"], d["age"], d["gender"], d["mobile"],
                        d["disease"], d["language"], ", ".join(d["medicine_times"]),
                        d["medicine_end"], d["followup_at"], d.get("followup_outcome") or "",
                        visit_stats.get(d["id"], (0, ""))[0],
                        visit_stats.get(d["id"], (0, ""))[1] or "",
                        "Yes" if d["consent"] else "No",
                        "Yes" if d["messages_off"] else "No", d["created_at"])])
                data = ("\ufeff" + out.getvalue()).encode("utf-8")
                fname = f"voice-ai-care-patients-{today_ist().isoformat()}.csv"
                log_activity(conn, hid, sess["who"],
                             f"Exported patients CSV ({len(rows)} patients)", sess=sess)
                conn.commit()
                return self.send_bytes(data, "text/csv; charset=utf-8",
                    cache_control="private, no-store",
                    extra_headers=[("Content-Disposition", f'attachment; filename="{fname}"')])
            if path == "/api/backup/download":
                if not self.require_doctor(sess): return
                status = make_backup(False)
                if not status.get("last_backup"):
                    status = make_backup(True)
                if not status.get("last_backup"):
                    return self.send_json({"error":"Backup could not be created."},500)
                fpath = os.path.join(BACKUP_DIR, status["last_backup"])
                with open(fpath, "rb") as f:
                    data = f.read()
                log_activity(conn, hid, sess["who"],
                             f"Downloaded backup {status['last_backup']}", sess=sess)
                conn.commit()
                return self.send_bytes(data, "application/zip",
                    cache_control="private, no-store",
                    extra_headers=[("Content-Disposition",
                                    f'attachment; filename="{status["last_backup"]}"')])
            if path == "/api/hospital/logo":
                st = get_settings(conn, hid)
                rel = st.get("hospital_logo_path") or ""
                if not rel:
                    return self.send_json({"error":"No logo"},404)
                rel_path = os.path.normpath(rel)
                if rel_path.startswith("..") or os.path.isabs(rel_path):
                    return self.send_json({"error":"No logo"},404)
                fpath = os.path.join(BASE, rel_path)
                if not os.path.isfile(fpath):
                    return self.send_json({"error":"No logo"},404)
                with open(fpath, "rb") as f:
                    data = f.read()
                return self.send_bytes(data,
                    st.get("hospital_logo_type") or "image/png",
                    cache_control="private, no-store")
            m = re.match(r"/api/reports/(\d+)/file$", path)
            if m:
                report = conn.execute("SELECT * FROM reports WHERE id=? AND hospital_pk=?", (int(m.group(1)), hid)).fetchone()
                if not report or not report["file_path"]:
                    return self.send_json({"error":"Report file not found"},404)
                rel_path = os.path.normpath(report["file_path"])
                if rel_path.startswith("..") or os.path.isabs(rel_path):
                    return self.send_json({"error":"Report file not found"},404)
                fpath = os.path.join(BASE, rel_path)
                if not os.path.isfile(fpath):
                    return self.send_json({"error":"Report file not found"},404)
                with open(fpath, "rb") as f:
                    data = f.read()
                safe_name = re.sub(r'[^A-Za-z0-9._-]', '_', report["file_name"] or os.path.basename(fpath))
                return self.send_bytes(data,
                    report["file_type"] or mimetypes.guess_type(fpath)[0] or "application/octet-stream",
                    cache_control="private, no-store",
                    extra_headers=[("Content-Disposition", f'inline; filename="{safe_name}"')])
            m = re.match(r"/api/patients/(\d+)$", path)
            if m:
                ppk=int(m.group(1))
                p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                is_doctor = sess["role"] == "Doctor"
                return self.send_json({"patient":patient_dict(p),
                    "default_talk_channel": default_talk_channel(get_settings(conn, hid)) if is_doctor else "whatsapp",
                    "messages":[dict(r) for r in conn.execute("SELECT * FROM messages WHERE patient_pk=? ORDER BY id DESC LIMIT 50",(ppk,))] if is_doctor else [],
                    "calls":[dict(r) for r in conn.execute("SELECT * FROM calls WHERE patient_pk=? ORDER BY id DESC LIMIT 50",(ppk,))] if is_doctor else [],
                    "summaries":[dict(r) for r in conn.execute("SELECT * FROM summaries WHERE patient_pk=? ORDER BY id DESC LIMIT 50",(ppk,))] if is_doctor else [],
                    "alerts":[dict(r) for r in conn.execute("SELECT * FROM alerts WHERE patient_pk=? ORDER BY id DESC LIMIT 50",(ppk,))] if is_doctor else [],
                    "reports":[dict(r) for r in conn.execute("SELECT * FROM reports WHERE patient_pk=? ORDER BY id DESC LIMIT 50",(ppk,))],
                    "visits":[dict(r) for r in conn.execute("SELECT * FROM visits WHERE patient_pk=? AND hospital_pk=? ORDER BY id DESC LIMIT 100",(ppk,hid))],
                    "history":[dict(r) for r in conn.execute("SELECT * FROM activity WHERE hospital_pk=? AND (patient_pk=? OR patient_id=?) ORDER BY id DESC LIMIT 50",(hid,ppk,p["patient_id"]))]})
            if path == "/api/messages":
                if not self.require_doctor(sess): return
                rows=[dict(r) for r in conn.execute("SELECT * FROM messages WHERE hospital_pk=? ORDER BY id DESC LIMIT 200",(hid,))]
                return self.send_json({"messages":rows})
            if path == "/api/calls":
                if not self.require_doctor(sess): return
                return self.send_json({"calls":[dict(r) for r in conn.execute("SELECT * FROM calls WHERE hospital_pk=? ORDER BY id DESC LIMIT 100",(hid,))]})
            if path == "/api/alerts":
                if not self.require_doctor(sess): return
                return self.send_json({"alerts":[dict(r) for r in conn.execute("SELECT * FROM alerts WHERE hospital_pk=? ORDER BY id DESC LIMIT 100",(hid,))]})
            if path == "/api/settings":
                if not self.require_doctor(sess): return
                s = get_settings(conn, hid)
                masked = {k: ("••••••••" if ("token" in k or "key" in k or k.endswith("_sid")) and v else v) for k,v in s.items()}
                _tpl_keys = list(MSG91_WA_TEMPLATE_KEYS.values())
                return self.send_json({"settings":masked, "has_sms_keys": bool(s.get("sms_sid") and s.get("sms_token") and s.get("sms_from")),
                                       "has_whatsapp_keys": bool(s.get("sms_sid") and s.get("sms_token") and s.get("whatsapp_from")),
                                       "has_call_keys": bool(s.get("call_sid") and s.get("call_token") and s.get("call_from")),
                                       "whatsapp_provider": whatsapp_provider_name(s),
                                       "message_channel": message_channel(s),
                                       "default_talk_channel": default_talk_channel(s),
                                       "whisper_available": whisper_available(s),
                                       "piper_available": piper_available(s),
                                       "sms_provider": sms_provider_name(s),
                                       "has_msg91_keys": bool(s.get("msg91_auth_key") and s.get("msg91_whatsapp_number")),
                                       "has_msg91_sms_keys": bool(s.get("msg91_auth_key") and s.get("msg91_sender_id")),
                                       "msg91_templates_filled": sum(1 for k in _tpl_keys if (s.get(k) or "").strip()),
                                       "msg91_templates_total": len(_tpl_keys),
                                       "msg91_sms_templates_filled": sum(1 for k in MSG91_TEMPLATE_KEYS.values() if (s.get(k) or "").strip()),
                                       "msg91_sms_templates_total": len(MSG91_TEMPLATE_KEYS),
                                       "webhook_url": self.public_base_url(s) + "/webhook/twilio",
                                       "backup": backup_status()})
            if path == "/api/staff":
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                rows=[]
                for r in conn.execute("SELECT * FROM staff WHERE hospital_pk=? ORDER BY id",(hid,)):
                    d=dict(r); d.pop("password",None); rows.append(d)
                return self.send_json({"staff":rows})
            if path == "/api/activity":
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                return self.send_json({"activity":[dict(r) for r in conn.execute("SELECT * FROM activity WHERE hospital_pk=? ORDER BY id DESC LIMIT 100",(hid,))]})
            if path == "/api/summaries":
                if not self.require_doctor(sess): return
                return self.send_json({"summaries":[dict(r) for r in conn.execute("SELECT * FROM summaries WHERE hospital_pk=? ORDER BY id DESC LIMIT 50",(hid,))]})
            return self.send_json({"error":"Not found"},404)
        finally: conn.close()

    def do_POST(self):
        _p = urlparse(self.path).path
        if _p == "/twiml/call":
            return self._guard(self._twiml)
        if _p == "/twiml/answer":
            return self._guard(self._twiml_answer)
        if _p == "/webhook/twilio":
            return self._guard(self._webhook_twilio)
        if _p == "/webhook/twilio/call-status":
            return self._guard(self._call_status_webhook)
        if _p == "/webhook/twilio/message-status":
            return self._guard(self._message_status_webhook)
        self._guard(self._post)
    def _post(self):
        path = urlparse(self.path).path; body = self.read_json()
        if self._json_error:
            return self.send_json({"error": self._json_error[1]}, self._json_error[0])
        if path in ("/api/talk/submit", "/api/talk/transcribe", "/api/talk/speak"):
            return self._talk_public_post(path, body)
        conn = db()
        try:
            if path == "/api/login/doctor":
                hospital_id = (body.get("hospital_id") or "").strip().lower()
                attempt_key = f"doctor-login:{self.client_ip()}:{hospital_id}"
                if rate_limited(conn, attempt_key, 10, 15):
                    return self.send_json({"error":"Too many wrong attempts. Wait 15 minutes and try again."},429)
                h = conn.execute("SELECT * FROM hospitals WHERE hospital_id=?", (hospital_id,)).fetchone()
                if not h or not verify_password(body.get("password") or "", h["password"]):
                    record_attempt(conn, attempt_key)
                    return self.send_json({"error":"Wrong Hospital ID or password."},401)
                clear_attempts(conn, attempt_key)
                if password_needs_rehash(h["password"]):
                    conn.execute("UPDATE hospitals SET password=? WHERE id=?", (hash_password(body.get("password") or ""), h["id"]))
                cookie = self.new_session(conn, h["id"], "Doctor ("+h["name"]+")", "Doctor")
                log_activity(conn,h["id"],"Doctor","Doctor logged in"); conn.commit()
                return self.send_json({"ok":True,"role":"Doctor"},cookie=cookie)
            if path == "/api/login/staff":
                sid=(body.get("staff_id") or "").strip().lower(); pw=body.get("password") or ""
                if not sid or not pw: return self.send_json({"error":"Enter your Staff ID and password (given by the doctor)."},400)
                attempt_key = f"staff-login:{self.client_ip()}:{sid}"
                if rate_limited(conn, attempt_key, 10, 15):
                    return self.send_json({"error":"Too many wrong attempts. Wait 15 minutes and try again."},429)
                cands = conn.execute("SELECT * FROM staff WHERE lower(staff_id)=?", (sid,)).fetchall()
                matches = [s for s in cands if s["password"] and verify_password(pw, s["password"], s["staff_id"])]
                if not matches:
                    record_attempt(conn, attempt_key)
                    return self.send_json({"error":"Wrong Staff ID or password."},401)
                if len(matches) > 1: return self.send_json({"error":"This Staff ID exists in more than one hospital. Ask the doctor for a different Staff ID."},401)
                s = matches[0]
                if not s["login_on"]: return self.send_json({"error":"Your login is OFF. Please contact the doctor."},403)
                clear_attempts(conn, attempt_key)
                if password_needs_rehash(s["password"]):
                    conn.execute("UPDATE staff SET password=? WHERE id=?", (hash_password(pw), s["id"]))
                cookie = self.new_session(conn, s["hospital_pk"], s["name"], s["role"], s["staff_id"])
                log_activity(conn,s["hospital_pk"],s["name"],f"Staff logged in ({s['role']})",sess={"who":s["name"],"role":s["role"],"staff_id":s["staff_id"]}); conn.commit()
                return self.send_json({"ok":True,"role":s["role"]},cookie=cookie)
            if path == "/api/register":
                if rate_limited(conn, f"register:{self.client_ip()}", 10, 60):
                    return self.send_json({"error":"Too many new accounts from here. Wait 1 hour and try again."},429)
                name=str(body.get("name") or "").strip(); hid_str=str(body.get("hospital_id") or "").strip().lower()
                if not name or not hid_str: return self.send_json({"error":"Hospital Name and Unique Hospital ID are required."},400)
                if len(name) > 120: return self.send_json({"error":"Hospital name is too long (max 120 characters)."},400)
                if not re.fullmatch(r"[a-z0-9_]{3,40}", hid_str): return self.send_json({"error":"Hospital ID must be 3-40 small letters, numbers or underscore only."},400)
                address=str(body.get("address") or "").strip()
                mobile=str(body.get("mobile") or "").strip()
                email=str(body.get("email") or "").strip()
                if len(address) > 300: return self.send_json({"error":"Address is too long (max 300 characters)."},400)
                if not valid_mobile(mobile): return self.send_json({"error":"Mobile number looks wrong. Use 10 digits (or +91 and 10 digits)."},400)
                if not valid_email(email): return self.send_json({"error":"Email looks wrong. Check it and try again."},400)
                err = password_ok(body.get("password") or "")
                if err: return self.send_json({"error":err},400)
                if conn.execute("SELECT 1 FROM hospitals WHERE hospital_id=?", (hid_str,)).fetchone():
                    return self.send_json({"error":"This Hospital ID is already taken. Choose another."},400)
                conn.execute("INSERT INTO hospitals(hospital_id,name,address,mobile,email,password) VALUES(?,?,?,?,?,?)",
                    (hid_str,name,address,mobile,email,hash_password(body.get("password") or "")))
                record_attempt(conn, f"register:{self.client_ip()}")
                conn.commit(); return self.send_json({"ok":True})
            if path == "/api/forgot/request":
                ident=(body.get("identifier") or "").strip().lower()
                attempt_key = f"forgot-request:{self.client_ip()}:{ident}"
                if rate_limited(conn, attempt_key, 3, 60):
                    return self.send_json({"error":"Too many OTP requests. Wait 1 hour and try again."},429)
                record_attempt(conn, attempt_key)
                h = find_hospital_for_forgot(conn, ident)
                if h and h["mobile"]:
                    settings = get_settings(conn, h["id"])
                    # OTP WhatsApp par main hai; WhatsApp setup na ho aur
                    # SMS setup ho toh SMS se jayega.
                    _wa_ready = (
                        (whatsapp_provider_name(settings) == "msg91"
                         and settings.get("msg91_auth_key")
                         and settings.get("msg91_whatsapp_number")
                         and settings.get("msg91_wa_template_otp"))
                        or (whatsapp_provider_name(settings) == "twilio"
                            and settings.get("sms_sid") and settings.get("sms_token")
                            and settings.get("whatsapp_from")))
                    _sms_ready = (
                        (sms_provider_name(settings) == "msg91"
                         and settings.get("msg91_auth_key")
                         and settings.get("msg91_sender_id")
                         and settings.get("msg91_template_otp"))
                        or (sms_provider_name(settings) == "twilio"
                            and settings.get("sms_sid") and settings.get("sms_token")
                            and settings.get("sms_from")))
                    if _wa_ready or _sms_ready:
                        otp = make_otp(conn, "forgot", ident, h["id"])
                        r = send_message(
                            settings, h["mobile"],
                            f"Voice AI Care OTP: {otp}. Hospital ID: {h['hospital_id']}. "
                            f"OTP is valid for {OTP_MINUTES} minutes.",
                            msg_type="OTP", var1=otp, var2=h["name"],
                            var3=h["hospital_id"],
                            force_channel="whatsapp" if _wa_ready else "sms",
                            status_callback=status_callback_url(
                                settings, self.public_base_url(settings)))
                        if not r["ok"]:
                            conn.execute("UPDATE otps SET used=1 WHERE kind='forgot' AND hospital_pk=? AND used=0", (h["id"],)); conn.commit()
                return self.send_json({"ok":True,"message":"If the account exists and WhatsApp/SMS is connected, an OTP has been sent on WhatsApp/SMS to the hospital mobile. It is valid for 10 minutes."})
            if path == "/api/forgot/reset":
                ident=(body.get("identifier") or "").strip().lower()
                err = password_ok(body.get("new_password") or "")
                if err: return self.send_json({"error":err},400)
                h = find_hospital_for_forgot(conn, ident)
                if not h or not check_otp(conn, "forgot", h["id"], body.get("otp") or ""):
                    return self.send_json({"error":"Wrong or expired OTP. Please request a new OTP and try again."},401)
                conn.execute("UPDATE hospitals SET password=? WHERE id=?", (hash_password(body.get("new_password") or ""),h["id"]))
                conn.execute("DELETE FROM sessions WHERE hospital_pk=? AND role='Doctor'", (h["id"],)); conn.commit()
                return self.send_json({"ok":True})
            sess = self.session(conn)
            if path == "/api/logout":
                raw=self.headers.get("Cookie") or ""; ck=SimpleCookie(); ck.load(raw)
                if "vc_token" in ck: conn.execute("DELETE FROM sessions WHERE token=?", (ck["vc_token"].value,)); conn.commit()
                return self.send_json({"ok":True},cookie="vc_token=; Path=/; Max-Age=0")
            if not sess: return self.send_json({"error":"Not logged in"},401)
            hid = sess["hospital_pk"]; who = sess["who"]
            if path == "/api/patients/import":
                if not self.require_doctor(sess): return
                csv_text = body.get("csv_text")
                if not isinstance(csv_text, str) or not csv_text.strip():
                    return self.send_json({"error":"CSV file chunein — file khaali lag rahi hai."},400)
                if len(csv_text.encode("utf-8")) > 2 * 1024 * 1024:
                    return self.send_json({"error":"File bahut badi hai (max 2 MB). Chhoti file me baant kar import karein."},400)
                dry_run = bool(body.get("dry_run"))
                parsed = parse_import_rows(csv_text, bool(body.get("consent_confirmed")))
                if parsed["total"] > 1000:
                    return self.send_json({"error":f"Ek baar me max 1000 patient import hote hain — "
                        f"is file me {parsed['total']} row hain. File baant kar import karein."},400)
                if not dry_run:
                    conn.execute("BEGIN IMMEDIATE")
                existing = [dict(r) for r in conn.execute(
                    "SELECT name,age,gender,mobile,patient_id FROM patients "
                    "WHERE hospital_pk=? AND COALESCE(archived,0)=0", (hid,))]
                ready, duplicates, added = [], [], []
                seen = list(existing)
                for cand in parsed["candidates"]:
                    clean = cand["clean"]
                    dup = import_duplicate_reason(clean, seen)
                    if dup:
                        duplicates.append({"row": cand["row"], "name": clean["name"],
                            "existing_patient_id": dup.get("patient_id") or "",
                            "reason": "Same mobile wala patient pehle se hai — skip hoga."})
                        continue
                    ready.append(cand)
                    seen.append({"name": clean["name"], "age": clean["age"],
                                 "gender": clean["gender"], "mobile": clean["mobile"],
                                 "patient_id": ""})
                if not dry_run:
                    for cand in ready:
                        clean = cand["clean"]
                        fu = (now_dt() + timedelta(days=clean["followup_days"])
                              ).strftime("%Y-%m-%dT10:00")
                        pid = make_patient_id(conn, hid, clean["name"],
                                              clean["age"], clean["gender"])
                        conn.execute("""INSERT INTO patients(hospital_pk,patient_id,name,age,gender,mobile,disease,medicine_times,medicine_end,
                          language,followup_days,followup_at,weight,height,address,consent,report_name,created_by,created_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)""",
                          (hid, pid, clean["name"], clean["age"], clean["gender"],
                           clean["mobile"], clean["disease"],
                           json.dumps(clean["medicine_times"]), clean["medicine_end"],
                           clean["language"], clean["followup_days"], fu,
                           "", "", "", "", who, now_iso()))
                        ppk = conn.execute("SELECT last_insert_rowid() r").fetchone()["r"]
                        schedule_patient_auto(conn, ppk)
                        added.append({"row": cand["row"], "patient_id": pid,
                                      "name": clean["name"]})
                    log_activity(conn, hid, who,
                                 f"Imported {len(added)} patients, skipped "
                                 f"{len(duplicates) + len(parsed['errors'])} "
                                 f"(duplicate {len(duplicates)}, galat row {len(parsed['errors'])})",
                                 sess=sess)
                    conn.commit()
                    invalidate_dashboard(hid)
                return self.send_json({"ok": True, "dry_run": dry_run,
                    "total": parsed["total"], "ready": len(ready),
                    "added": len(added), "added_patients": added,
                    "skipped_duplicates": len(duplicates),
                    "duplicates": duplicates, "errors": parsed["errors"]})
            if path == "/api/patients":
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                if not body.get("consent"): return self.send_json({"error":"Please tick: Patient agreed to receive AI messages (WhatsApp/SMS)."},400)
                clean, err = validate_patient(body)
                if err: return self.send_json({"error":err},400)
                name, age, gender = clean["name"], clean["age"], clean["gender"]
                days = clean["followup_days"]
                fu = clean["followup_at"] or (now_dt()+timedelta(days=days)).strftime("%Y-%m-%dT10:00")
                # Take the write lock up front: concurrent adds queue
                # inside SQLite (busy_timeout) instead of failing midway.
                conn.execute("BEGIN IMMEDIATE")
                if not body.get("force_duplicate") and mobile_digits(clean["mobile"]):
                    dup = None
                    for r in conn.execute(
                            "SELECT * FROM patients WHERE hospital_pk=? AND COALESCE(archived,0)=0",
                            (hid,)):
                        if mobile_digits(r["mobile"]) != mobile_digits(clean["mobile"]):
                            continue
                        if (r["name"] or "").strip().lower() == name.lower() or \
                           (r["age"] == age and r["gender"] == gender):
                            dup = r
                            break
                    if dup:
                        conn.rollback()
                        return self.send_json({
                            "error": (f"Same mobile wala patient pehle se hai: "
                                      f"{dup['name']} ({dup['patient_id']}). "
                                      f"Phir bhi add karna hai toh confirm karein."),
                            "duplicate_patient_id": dup["patient_id"],
                            "duplicate_id": dup["id"]}, 409)
                pid = make_patient_id(conn,hid,name,age,gender)
                conn.execute("""INSERT INTO patients(hospital_pk,patient_id,name,age,gender,mobile,disease,medicine_times,medicine_end,
                  language,followup_days,followup_at,weight,height,address,consent,report_name,created_by,created_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)""",
                  (hid,pid,name,age,gender,clean["mobile"],clean["disease"],json.dumps(clean["medicine_times"]),
                   clean["medicine_end"],clean["language"],days,fu,clean["weight"],
                   clean["height"],clean["address"],clean["report_name"],who,now_iso()))
                ppk = conn.execute("SELECT last_insert_rowid() r").fetchone()["r"]
                if clean["report_name"]:
                    conn.execute("INSERT INTO reports(hospital_pk,patient_pk,patient_id,name,created_by,created_at) VALUES(?,?,?,?,?,?)",
                                 (hid,ppk,pid,clean["report_name"],who,now_iso()))
                schedule_patient_auto(conn, ppk)
                log_activity(conn,hid,who,f"Added patient {name} ({pid})",sess=sess,patient_pk=ppk,patient_id=pid); conn.commit()
                return self.send_json({"ok":True,"patient_id":pid,"id":ppk})
            m = re.match(r"/api/patients/(\d+)/(stop|report|resume|archive|unarchive|followup-outcome)$", path)
            if m:
                ppk=int(m.group(1)); p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                if m.group(2)=="stop":
                    if not self.require_doctor(sess): return
                    conn.execute("UPDATE patients SET messages_off=1 WHERE id=?", (ppk,))
                    conn.execute("UPDATE messages SET status='Stopped' WHERE patient_pk=? AND status='Scheduled'", (ppk,))
                    log_activity(conn,hid,who,f"Stopped all messages for {p['patient_id']}",sess=sess,patient_pk=ppk,patient_id=p["patient_id"])
                    invalidate_dashboard(hid)
                elif m.group(2)=="resume":
                    if not self.require_doctor(sess): return
                    if p["archived"]:
                        return self.send_json({"error":"Patient archived hai. Pehle unarchive karein."},400)
                    conn.execute("UPDATE patients SET messages_off=0 WHERE id=?", (ppk,))
                    schedule_patient_auto(conn, ppk)
                    log_activity(conn,hid,who,f"Resumed messages for {p['patient_id']}",sess=sess,patient_pk=ppk,patient_id=p["patient_id"])
                    invalidate_dashboard(hid)
                elif m.group(2)=="archive":
                    if not self.require_doctor(sess): return
                    conn.execute("UPDATE patients SET archived=1, archived_at=? WHERE id=?", (now_iso(), ppk))
                    conn.execute("UPDATE messages SET status='Stopped' WHERE patient_pk=? AND status='Scheduled'", (ppk,))
                    conn.execute("UPDATE talk_links SET revoked=1 WHERE patient_pk=?", (ppk,))
                    log_activity(conn,hid,who,f"Archived patient {p['name']} ({p['patient_id']})",sess=sess,patient_pk=ppk,patient_id=p["patient_id"])
                    invalidate_dashboard(hid)
                elif m.group(2)=="unarchive":
                    if not self.require_doctor(sess): return
                    conn.execute("UPDATE patients SET archived=0, archived_at=NULL WHERE id=?", (ppk,))
                    if not p["messages_off"]:
                        schedule_patient_auto(conn, ppk)
                    log_activity(conn,hid,who,f"Unarchived patient {p['name']} ({p['patient_id']})",sess=sess,patient_pk=ppk,patient_id=p["patient_id"])
                    invalidate_dashboard(hid)
                elif m.group(2)=="followup-outcome":
                    if not self.require_doctor(sess): return
                    if p["archived"]:
                        return self.send_json({"error":"Patient archived hai. Pehle unarchive karein."},400)
                    raw = str(body.get("outcome") or "").strip().lower()
                    outcome = {"aaya":"Aaya","came":"Aaya","nahi aaya":"Nahi aaya",
                               "nahi_aaya":"Nahi aaya","not_came":"Nahi aaya"}.get(raw)
                    if outcome is None:
                        return self.send_json({"error":"Outcome 'Aaya' ya 'Nahi aaya' hona chahiye."},400)
                    next_days = _clean_int(body.get("next_followup_days"), 0)
                    if next_days is None or not (0 <= next_days <= 365):
                        return self.send_json({"error":"Agla follow-up din 0 se 365 ke beech hona chahiye."},400)
                    note = str(body.get("note") or "").strip()
                    if len(note) > 200:
                        return self.send_json({"error":"Note is too long (max 200 characters)."},400)
                    next_at = None
                    if next_days > 0:
                        next_at = (today_ist() + timedelta(days=next_days)).isoformat() + "T10:00"
                    # Har outcome ek naya visit record — purana kabhi
                    # overwrite nahi hota. Patient row par sirf latest
                    # badge ke liye outcome rehta hai.
                    conn.execute("""INSERT INTO visits(hospital_pk,patient_pk,patient_id,visit_date,
                                      outcome,next_followup_at,note,created_by,created_at)
                                    VALUES(?,?,?,?,?,?,?,?,?)""",
                                 (hid, ppk, p["patient_id"], now_iso(), outcome,
                                  next_at, note, who, now_iso()))
                    visit_id = conn.execute("SELECT last_insert_rowid() r").fetchone()["r"]
                    if next_at:
                        conn.execute("UPDATE patients SET followup_outcome=?, followup_outcome_at=?, "
                                     "followup_at=?, followup_days=? WHERE id=?",
                                     (outcome, now_iso(), next_at, next_days, ppk))
                        schedule_patient_auto(conn, ppk, replace_future=True)
                    else:
                        conn.execute("UPDATE patients SET followup_outcome=?, followup_outcome_at=? WHERE id=?",
                                     (outcome, now_iso(), ppk))
                    log_activity(conn,hid,who,
                                 f"Follow-up outcome for {p['patient_id']}: {outcome}"
                                 + (f", agla follow-up {next_at[:10]}" if next_at else ""),
                                 sess=sess,patient_pk=ppk,patient_id=p["patient_id"])
                    invalidate_dashboard(hid)
                    conn.commit()
                    return self.send_json({"ok":True,"visit_id":visit_id,
                                           "outcome":outcome,"next_followup_at":next_at})
                else:
                    test_name=str(body.get("test_name") or body.get("report_name") or "").strip()
                    if not test_name: return self.send_json({"error":"Test name is required (e.g. Blood Sugar)."},400)
                    if len(test_name) > 100: return self.send_json({"error":"Test name is too long (max 100 characters)."},400)
                    description=str(body.get("description") or "").strip()
                    if not description: return self.send_json({"error":"Description is required — write what this report is (e.g. Blood Sugar report, Chest X-Ray report)."},400)
                    if len(description) > 500: return self.send_json({"error":"Description is too long (max 500 characters)."},400)
                    result=str(body.get("result") or "").strip()
                    if len(result) > 500: return self.send_json({"error":"Result is too long (max 500 characters)."},400)
                    file_name=os.path.basename((body.get("file_name") or "").strip())
                    file_data=(body.get("file_data") or "").strip()
                    file_path=""; file_type=""; file_size=0
                    if file_data:
                        if not file_name:
                            return self.send_json({"error":"Report file name is missing."},400)
                        ext=os.path.splitext(file_name)[1].lower()
                        allowed={".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png",".webp":"image/webp",".pdf":"application/pdf"}
                        if ext not in allowed:
                            return self.send_json({"error":"Only JPG, PNG, WebP or PDF report files are allowed."},400)
                        encoded=file_data.split(",",1)[1] if file_data.startswith("data:") and "," in file_data else file_data
                        try:
                            raw=base64.b64decode(encoded, validate=True)
                        except Exception:
                            return self.send_json({"error":"Report file could not be read. Please choose it again."},400)
                        if not raw or len(raw)>MAX_REPORT_BYTES:
                            return self.send_json({"error":"Report file must be smaller than 8 MB."},400)
                        signatures={".jpg":raw.startswith(b"\xff\xd8\xff"),".jpeg":raw.startswith(b"\xff\xd8\xff"),
                                    ".png":raw.startswith(b"\x89PNG\r\n\x1a\n"),".webp":raw[:4]==b"RIFF" and raw[8:12]==b"WEBP",
                                    ".pdf":raw.startswith(b"%PDF")}
                        if not signatures[ext]:
                            return self.send_json({"error":"Report file type does not match the file. Please choose a real photo or PDF."},400)
                        folder=os.path.join(UPLOAD_DIR,str(hid),str(ppk)); os.makedirs(folder,exist_ok=True)
                        stored_name=f"{now_dt().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(8)}{ext}"
                        full_path=os.path.join(folder,stored_name)
                        with open(full_path,"wb") as f: f.write(raw)
                        file_path=os.path.relpath(full_path,BASE); file_type=allowed[ext]; file_size=len(raw)
                    uploader = "Doctor" if sess["role"]=="Doctor" else who
                    if file_name:
                        conn.execute("UPDATE patients SET report_name=? WHERE id=?", (file_name,ppk))
                    conn.execute("INSERT INTO reports(hospital_pk,patient_pk,patient_id,name,created_by,created_at,result,role,file_name,description,staff_id,file_path,file_type,file_size) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                 (hid,ppk,p["patient_id"],test_name,uploader,now_iso(),result,sess["role"],file_name,description,sess.get("staff_id") or "",file_path,file_type,file_size))
                    if not p["messages_off"] and p["consent"] and not p["archived"]:
                        _h = conn.execute("SELECT name FROM hospitals WHERE id=?", (hid,)).fetchone()
                        conn.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at)
                          VALUES(?,?,?,?,?,'Scheduled',1,?,'System',?)""",
                          (hid,ppk,p["patient_id"],"Report Ready",
                           message_template(p["language"], "Report Ready", first_name(p["name"]),
                                            _h["name"] if _h else "Your Hospital"),
                           now_iso(),now_iso()))
                    log_activity(conn,hid,who,f"Uploaded test result {test_name} for {p['patient_id']} — {description}",sess=sess,patient_pk=ppk,patient_id=p["patient_id"])
                conn.commit(); return self.send_json({"ok":True})
            m = re.match(r"/api/patients/(\d+)/talk-link(?:/(send|revoke))?$", path)
            if m:
                if not self.require_doctor(sess): return
                ppk = int(m.group(1)); action = m.group(2) or ""
                p = conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",
                                 (ppk, hid)).fetchone()
                if not p: return self.send_json({"error": "Patient not found"}, 404)
                if action == "revoke":
                    conn.execute("UPDATE talk_links SET revoked=1 WHERE patient_pk=? AND hospital_pk=?",
                                 (ppk, hid))
                    log_activity(conn, hid, who,
                                 f"Talk link band kiya {p['patient_id']} ke liye",
                                 sess=sess, patient_pk=ppk,
                                 patient_id=p["patient_id"])
                    conn.commit()
                    return self.send_json({"ok": True, "message": "Talk link band ho gaya."})
                if p["archived"]:
                    return self.send_json({"error": "Patient archived hai. Pehle unarchive karein."}, 400)
                settings = get_settings(conn, hid)
                link = create_talk_link(conn, p, body.get("type") or "Follow-up",
                                        created_by=who)
                url = self.public_base_url(settings) + "/talk/" + link["token"]
                if action != "send":
                    log_activity(conn, hid, who,
                                 f"Free talk link banaya {p['patient_id']} ke liye ({link['call_type']})",
                                 sess=sess, patient_pk=ppk,
                                 patient_id=p["patient_id"])
                    conn.commit()
                    return self.send_json({"ok": True, "url": url,
                                           "call_type": link["call_type"],
                                           "expires_at": link["expires_at"]})
                # WhatsApp par link bhejo — default rasta WhatsApp hi hai.
                if not mobile_digits(p["mobile"]):
                    conn.commit()
                    return self.send_json({"error": "Patient ka mobile number nahi hai. Link copy karke bhejein.",
                                           "url": url}, 400)
                _h = conn.execute("SELECT name FROM hospitals WHERE id=?",
                                  (hid,)).fetchone()
                _hname = _h["name"] if _h else "Your Hospital"
                text = (f"Namaste {first_name(p['name'])} ji, {_hname} se baat "
                        f"karne ke liye ye link kholein: {url} "
                        f"Link khol kar bada button dabayein, AI sawal puchegi.")
                if (whatsapp_provider_name(settings) == "msg91"
                        and (settings.get("msg91_auth_key") or "").strip()):
                    conn.commit()
                    return self.send_json({
                        "error": "MSG91 WhatsApp template se link wala custom "
                                 "message nahi jata. Link copy karke bhejein, "
                                 "ya Settings me Twilio WhatsApp chunein.",
                        "url": url}, 400)
                r = send_message(settings, p["mobile"], text, msg_type="Custom",
                                 force_channel="whatsapp",
                                 status_callback=status_callback_url(
                                     settings, self.public_base_url(settings)))
                status = message_status(r["ok"], r["detail"], r["label"])
                conn.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at,sent_at,attempts,last_error,provider_msg_id,delivery_status)
                  VALUES(?,?,?,?,?,?,0,?,?,?,?,?,?,?,?)""",
                  (hid, ppk, p["patient_id"], "Custom",
                   "Free talk link WhatsApp par bheja gaya (link suraksha ke "
                   "liye yahan save nahi hai).",
                   status, now_iso(), who, now_iso(), now_iso(), 1,
                   r["detail"], r["provider_msg_id"] or None,
                   "sent" if r["ok"] else None))
                log_activity(conn, hid, who,
                             f"Free talk link WhatsApp par bheja {p['patient_id']} ko [{status}]",
                             sess=sess, patient_pk=ppk,
                             patient_id=p["patient_id"])
                conn.commit(); invalidate_dashboard(hid)
                return self.send_json({"ok": True, "url": url, "status": status,
                                       "detail": r["detail"],
                                       "call_type": link["call_type"],
                                       "expires_at": link["expires_at"]})
            if path == "/api/messages/send":
                if not self.require_doctor(sess): return
                ppk=_clean_int(body.get("patient_pk"), 0) or 0
                p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                if p["archived"]: return self.send_json({"error":"Patient archived hai. Pehle unarchive karein."},400)
                if p["messages_off"]: return self.send_json({"error":"Messages are OFF for this patient (Stop All Messages)."},400)
                mtype=str(body.get("type") or "Custom").strip()
                if mtype not in ("Medicine Reminder","Follow-up","Report Ready","Extra Test","Condition Check","Custom"):
                    return self.send_json({"error":"Message type is not valid."},400)
                _h = conn.execute("SELECT name FROM hospitals WHERE id=?", (hid,)).fetchone()
                _hname = _h["name"] if _h else "Your Hospital"
                template_text = message_template(
                    p["language"], mtype, first_name(p["name"]), _hname, p["disease"]) \
                    if mtype != "Custom" else ""
                text=str(body.get("body") or "").strip() or template_text
                if not text: return self.send_json({"error":"Message text is required."},400)
                if len(text) > 1000: return self.send_json({"error":"Message is too long (max 1000 characters)."},400)
                settings = get_settings(conn, hid)
                _chan = message_channel(settings)
                if _chan == "whatsapp" and whatsapp_provider_name(settings) == "msg91":
                    if mtype == "Custom" or text != template_text:
                        return self.send_json({"error":"Custom message MSG91 WhatsApp template se nahi ja sakta. "
                            "Template wala type bina badle bhejein, Settings me Twilio WhatsApp chunein "
                            "(24-ghante window me aam message jayega), ya channel SMS kar dein."},400)
                    text = template_text
                if _chan == "sms" and sms_provider_name(settings) == "msg91":
                    if mtype == "Custom" or text != template_text:
                        return self.send_json({"error":"Custom message MSG91 SMS template se nahi ja sakta. "
                            "Template wala type bina badle bhejein, ya Settings me Twilio SMS chunein."},400)
                    text = template_text
                r = send_message(settings, p["mobile"], text, msg_type=mtype,
                                 var1=first_name(p["name"]), var2=_hname,
                                 var3=p["disease"] or mtype,
                                 status_callback=status_callback_url(
                                     settings, self.public_base_url(settings)))
                detail, status = r["detail"], message_status(r["ok"], r["detail"], r["label"])
                conn.execute("""INSERT INTO messages(hospital_pk,patient_pk,patient_id,type,body,status,automatic,scheduled_at,created_by,created_at,sent_at,attempts,last_error,provider_msg_id,delivery_status)
                  VALUES(?,?,?,?,?,?,0,?,?,?,?,?,?,?,?)""",
                  (hid,ppk,p["patient_id"],mtype,text,status,now_iso(),who,now_iso(),
                   now_iso(),1,detail,r["provider_msg_id"] or None,
                   "sent" if r["ok"] else None))
                log_activity(conn,hid,who,f"Sent {mtype} message to {p['patient_id']} [{status}] {detail}",sess=sess,patient_pk=ppk,patient_id=p["patient_id"]); conn.commit()
                invalidate_dashboard(hid)
                return self.send_json({"ok":True,"status":status,"detail":detail})
            m = re.match(r"/api/messages/(\d+)/stop$", path)
            if m:
                if not self.require_doctor(sess): return
                _msg=conn.execute("SELECT patient_pk, patient_id FROM messages WHERE id=? AND hospital_pk=?", (int(m.group(1)),hid)).fetchone()
                conn.execute("UPDATE messages SET status='Stopped' WHERE id=? AND hospital_pk=? AND status='Scheduled'", (int(m.group(1)),hid))
                log_activity(conn,hid,who,f"Stopped scheduled message #{m.group(1)}",sess=sess,patient_pk=(_msg["patient_pk"] if _msg else None),patient_id=(_msg["patient_id"] if _msg else "")); conn.commit()
                return self.send_json({"ok":True})
            m = re.match(r"/api/messages/(\d+)/retry$", path)
            if m:
                if not self.require_doctor(sess): return
                msg = conn.execute("SELECT * FROM messages WHERE id=? AND hospital_pk=?",
                                   (int(m.group(1)), hid)).fetchone()
                if not msg: return self.send_json({"error":"Message not found"},404)
                if msg["status"] == "Sent (Simulated)":
                    return self.send_json({"error":"Simulated message par retry nahi hota — "
                        "pehle Settings me provider keys bharein, phir naya message bhejein."},400)
                if not (msg["status"] or "").startswith("Failed (Real"):
                    return self.send_json({"error":"Retry sirf fail hue real message par hota hai."},400)
                p = conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",
                                 (msg["patient_pk"], hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                if p["archived"] or p["messages_off"] or not p["consent"]:
                    return self.send_json({"error":"Patient archived hai, messages OFF hain, "
                        "ya consent nahi hai — retry nahi bheja gaya."},400)
                settings = get_settings(conn, hid)
                _channel = "sms" if "(Real SMS)" in (msg["status"] or "") else "whatsapp"
                if _channel == "whatsapp" and whatsapp_provider_name(settings) == "msg91" \
                        and msg["type"] == "Custom":
                    return self.send_json({"error":"Custom message MSG91 WhatsApp template se nahi ja sakta. "
                        "Retry ke liye Settings me Twilio WhatsApp chunein."},400)
                if _channel == "sms" and sms_provider_name(settings) == "msg91" \
                        and msg["type"] == "Custom":
                    return self.send_json({"error":"Custom message MSG91 SMS template se nahi ja sakta. "
                        "Retry ke liye Settings me Twilio SMS chunein."},400)
                _h = conn.execute("SELECT name FROM hospitals WHERE id=?", (hid,)).fetchone()
                r = send_message(settings, p["mobile"], msg["body"],
                                 msg_type=msg["type"], force_channel=_channel,
                                 var1=first_name(p["name"]),
                                 var2=_h["name"] if _h else "Your Hospital",
                                 var3=p["disease"] or msg["type"],
                                 status_callback=status_callback_url(
                                     settings, self.public_base_url(settings)))
                if r["simulated"]:
                    return self.send_json({"error":"Provider keys abhi nahi bhare — "
                        "retry nahi bheja gaya. " + r["detail"]},400)
                status = message_status(r["ok"], r["detail"], r["label"])
                conn.execute("UPDATE messages SET status=?, sent_at=?, "
                             "attempts=COALESCE(attempts,0)+1, last_error=?, "
                             "provider_msg_id=?, delivery_status=? WHERE id=?",
                             (status, now_iso(), r["detail"],
                              r["provider_msg_id"] or None,
                              "sent" if r["ok"] else None, msg["id"]))
                log_activity(conn,hid,who,f"Retry message #{msg['id']} to {p['patient_id']} [{status}] {r['detail']}",
                             sess=sess,patient_pk=p["id"],patient_id=p["patient_id"])
                conn.commit(); invalidate_dashboard(hid)
                return self.send_json({"ok":True,"status":status,"detail":r["detail"]})
            if path == "/api/reply/simulate":
                if not self.require_doctor(sess): return
                ppk=_clean_int(body.get("patient_pk"), 0) or 0; text=str(body.get("text") or "").strip()[:1000]
                p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p or not text: return self.send_json({"error":"Patient and reply text required"},400)
                result = handle_patient_reply(conn, hid, p, text, "Simulated Reply",
                                              sess=sess, who=who)
                invalidate_dashboard(hid)
                return self.send_json({"ok":True,"alert":result["serious"],
                                       "notified_status":result["notified_status"],
                                       "action":result["action"]})
            if path == "/api/calls":
                if not self.require_doctor(sess): return
                ppk=_clean_int(body.get("patient_pk"), 0) or 0
                p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                ctype = str(body.get("type") or "Condition Check").strip()
                if ctype not in ("Medicine Reminder","Follow-up","Report Ready","Extra Test","Condition Check"):
                    return self.send_json({"error":"Call type is not valid."},400)
                transcript = body.get("transcript") or []
                if not isinstance(transcript, list) or len(transcript) > 100:
                    return self.send_json({"error":"Call transcript is too large."},400)
                transcript = [{"who": str(t.get("who") or "")[:20],
                               "text": str(t.get("text") or "")[:2000]}
                              for t in transcript if isinstance(t, dict)]
                patient_text = " ".join([str(t.get("text","")) for t in transcript if t.get("who")=="Patient"])
                serious = is_serious(patient_text)
                answers = [str(t.get("text","")).strip() for t in transcript if t.get("who")=="Patient" and str(t.get("text","")).strip()]
                summary = f"{ctype} call to {p['name']} ({p['patient_id']}): " + ("; ".join(answers[:3]) if answers else "No reply captured.") + (" — SERIOUS, doctor ko batayein." if serious else " — sab theek lag raha hai.")
                outcome = "Alert" if serious else "Completed"
                conn.execute("""INSERT INTO calls(hospital_pk,patient_pk,patient_id,type,transcript,summary,outcome,duration_sec,channel,created_by,created_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                  (hid,ppk,p["patient_id"],ctype,json.dumps(transcript,ensure_ascii=False),summary,outcome,
                   max(0, min(7200, _clean_int(body.get("duration_sec"), 0) or 0)),
                   str(body.get("channel") or "Browser Test")[:40], who, now_iso()))
                cid = conn.execute("SELECT last_insert_rowid() r").fetchone()["r"]
                conn.execute("INSERT INTO summaries(hospital_pk,patient_pk,patient_id,text,created_at) VALUES(?,?,?,?,?)",(hid,ppk,p["patient_id"],summary,now_iso()))
                notified = None
                if serious:
                    cur = conn.execute("INSERT INTO alerts(hospital_pk,patient_pk,patient_id,text,created_at,source) VALUES(?,?,?,?,?,'Call')",
                        (hid,ppk,p["patient_id"],f"CALL ALERT: {p['name']} — \"{patient_text[:160]}\"",now_iso()))
                    alert_id = cur.lastrowid
                    conn.commit()
                    notified = notify_doctor_alert(conn, hid, p, alert_id,
                                                   patient_text[:160], sess=sess)
                log_activity(conn,hid,who,f"Voice call ({ctype}) to {p['patient_id']}"+(" (ALERT)" if serious else ""),sess=sess,patient_pk=ppk,patient_id=p["patient_id"]); conn.commit()
                invalidate_dashboard(hid)
                return self.send_json({"ok":True,"call_id":cid,"alert":serious,"summary":summary,"notified_status":notified})
            m = re.match(r"/api/alerts/(\d+)/resolve$", path)
            if m:
                if not self.require_doctor(sess): return
                _al=conn.execute("SELECT patient_pk, patient_id FROM alerts WHERE id=? AND hospital_pk=?", (int(m.group(1)),hid)).fetchone()
                conn.execute("UPDATE alerts SET resolved=1, seen=1 WHERE id=? AND hospital_pk=?", (int(m.group(1)),hid))
                log_activity(conn,hid,who,f"Resolved alert #{m.group(1)}",sess=sess,patient_pk=(_al["patient_pk"] if _al else None),patient_id=(_al["patient_id"] if _al else "")); conn.commit()
                return self.send_json({"ok":True})
            if path == "/api/settings":
                if not self.require_doctor(sess): return
                allowed = ["sms_provider","sms_sid","sms_token","sms_from","call_provider","call_sid","call_token","call_from","message_channel","default_talk_channel","whatsapp_from","call_public_url",
                           "whisper_command","whisper_model","piper_command","piper_model",
                           "msg91_auth_key","msg91_sender_id","msg91_template_medicine","msg91_template_followup",
                           "msg91_template_report","msg91_template_extra_test","msg91_template_condition",
                           "msg91_template_otp","msg91_template_alert",
                           "rate_sms","rate_whatsapp","rate_call_minute",
                           "whatsapp_provider","msg91_whatsapp_number",
                           "msg91_template_language",
                           "msg91_wa_template_medicine","msg91_wa_template_followup",
                           "msg91_wa_template_report","msg91_wa_template_extra_test",
                           "msg91_wa_template_condition","msg91_wa_template_alert",
                           "msg91_wa_template_otp",
                           "twilio_content_medicine","twilio_content_followup",
                           "twilio_content_report","twilio_content_extra_test",
                           "twilio_content_condition","twilio_content_alert",
                           "twilio_content_otp"]
                if str(body.get("message_channel") or "").strip().lower() not in ("", "sms", "whatsapp"):
                    return self.send_json({"error":"Message channel SMS ya WhatsApp hona chahiye."},400)
                if str(body.get("default_talk_channel") or "").strip().lower() not in ("",) + TALK_CHANNELS:
                    return self.send_json({"error":"Default rasta WhatsApp, Free Link Call, SMS ya Normal Call hona chahiye."},400)
                for _vk in ("whisper_command", "piper_command"):
                    _vv = str(body.get(_vk) or "").strip()
                    if _vv:
                        try:
                            _exe = os.path.basename(shlex.split(_vv)[0]).lower()
                        except Exception:
                            _exe = ""
                        if _exe.endswith(".exe"):
                            _exe = _exe[:-4]
                        if _exe not in _VOICE_CMD_OK:
                            return self.send_json({"error":"Voice command sirf Whisper/Piper program ka hona chahiye."},400)
                if str(body.get("whatsapp_provider") or "").strip().lower() not in ("", "twilio", "msg91"):
                    return self.send_json({"error":"WhatsApp Provider MSG91 ya Twilio hona chahiye."},400)
                if str(body.get("msg91_template_language") or "").strip().lower() not in ("", "hi", "en"):
                    return self.send_json({"error":"Template Language hi ya en hona chahiye."},400)
                _sender = str(body.get("msg91_sender_id") or "").strip()
                if _sender and not re.fullmatch(r"[A-Za-z0-9]{6}", _sender):
                    return self.send_json({"error":"MSG91 Sender ID 6 akshar/number ka DLT header hota hai (jaise SEVAHS)."},400)
                for _rk in ("rate_sms", "rate_whatsapp", "rate_call_minute"):
                    _rv = str(body.get(_rk) or "").strip()
                    if _rv and _rate_value(_rv) is None:
                        return self.send_json({"error":"Rate sahi number me bharein (jaise 0.25)."},400)
                for k in allowed:
                    v = str(body.get(k) or "").strip()[:200]
                    if v and "••••" not in v:
                        conn.execute("INSERT INTO settings(hospital_pk,key,value) VALUES(?,?,?) ON CONFLICT(hospital_pk,key) DO UPDATE SET value=excluded.value",
                                     (hid,k,v))
                log_activity(conn,hid,who,"Updated provider settings",sess=sess); conn.commit()
                return self.send_json({"ok":True})
            if path == "/api/settings/test-call":
                if not self.require_doctor(sess): return
                s = get_settings(conn, hid)
                missing = [n for n,k in [("Provider","call_provider"),("Account SID / API Key","call_sid"),("Auth Token","call_token"),("From Number","call_from")] if not (s.get(k) or "").strip()]
                if missing:
                    return self.send_json({"ok":False,"message":"Calling keys incomplete. Missing: "+", ".join(missing)+". Add them above and Save. Browser voice-call test works without keys."})
                return self.send_json({"ok":True,"message":"Calling fields are filled. Calls page par 'Real Call' button se Twilio call shuru hoga — iske liye public HTTPS link (voiceaicare.duckdns.org) se khula hona chahiye taaki Twilio script le sake, aur paid Twilio number/account chahiye. Browser voice-call test bhi chalta rahega."})
            if path == "/api/settings/test-sms":
                if not self.require_doctor(sess): return
                s = get_settings(conn, hid)
                to = (body.get("to") or "").strip()
                if not to: return self.send_json({"ok":False,"message":"Enter a mobile number to send the test SMS to."})
                _h = conn.execute("SELECT name FROM hospitals WHERE id=?", (hid,)).fetchone()
                r = send_message(s, to, "Voice AI Care test SMS from your hospital app.",
                                 msg_type="Condition Check", var1="Test",
                                 var2=_h["name"] if _h else "Your Hospital",
                                 var3="Test SMS", force_channel="sms",
                                 status_callback=status_callback_url(
                                     s, self.public_base_url(s)))
                detail = r["detail"]
                log_activity(conn,hid,who,f"Test SMS ({r['provider']}) to {to}: {detail}",sess=sess); conn.commit()
                if r["ok"]: return self.send_json({"ok":True,"message":f"Real test SMS sent via {r['provider']}. "+detail})
                if r["simulated"]:
                    return self.send_json({"ok":False,"message":"Keys/template nahi bhare — message simulated. "+detail})
                return self.send_json({"ok":False,"message":"Real SMS failed. "+detail})
            if path == "/api/settings/test-whatsapp":
                if not self.require_doctor(sess): return
                s = get_settings(conn, hid)
                to = (body.get("to") or "").strip()
                if not to: return self.send_json({"ok":False,"message":"Enter a mobile number to send the test WhatsApp to."})
                _h = conn.execute("SELECT name FROM hospitals WHERE id=?", (hid,)).fetchone()
                r = send_message(s, to, "Voice AI Care test WhatsApp from your hospital app.",
                                 msg_type="Condition Check", var1="Test",
                                 var2=_h["name"] if _h else "Your Hospital",
                                 var3="Test WhatsApp", force_channel="whatsapp",
                                 status_callback=status_callback_url(
                                     s, self.public_base_url(s)))
                detail = r["detail"]
                log_activity(conn,hid,who,f"Test WhatsApp ({r['provider']}) to {to}: {detail}",sess=sess); conn.commit()
                if r["ok"]: return self.send_json({"ok":True,"message":f"Real test WhatsApp sent via {r['provider']}. "+detail})
                if r["simulated"]:
                    return self.send_json({"ok":False,"message":"WhatsApp keys/template nahi bhare — message simulated. "+detail})
                return self.send_json({"ok":False,"message":"Real WhatsApp failed. "+detail})
            if path == "/api/hospital/profile":
                if not self.require_doctor(sess): return
                name=str(body.get("name") or "").strip()
                address=str(body.get("address") or "").strip()
                mobile=str(body.get("mobile") or "").strip()
                email=str(body.get("email") or "").strip()
                if not name: return self.send_json({"error":"Hospital name is required."},400)
                if len(name) > 120: return self.send_json({"error":"Hospital name is too long (max 120 characters)."},400)
                if len(address) > 300: return self.send_json({"error":"Address is too long (max 300 characters)."},400)
                if not valid_mobile(mobile): return self.send_json({"error":"Mobile number looks wrong. Use 10 digits (or +91 and 10 digits)."},400)
                if not valid_email(email): return self.send_json({"error":"Email looks wrong. Check it and try again."},400)
                conn.execute("UPDATE hospitals SET name=?,address=?,mobile=?,email=? WHERE id=?",
                             (name,address,mobile,email,hid))
                log_activity(conn,hid,who,"Updated hospital profile",sess=sess); conn.commit()
                invalidate_dashboard(hid)
                return self.send_json({"ok":True,"hospital":{"name":name,"address":address,"mobile":mobile,"email":email}})
            if path == "/api/hospital/logo":
                if not self.require_doctor(sess): return
                file_name=os.path.basename(str(body.get("file_name") or "").strip())
                file_data=str(body.get("file_data") or "").strip()
                if not file_name or not file_data:
                    return self.send_json({"error":"Logo file choose karein (JPG, PNG ya WebP)."},400)
                ext=os.path.splitext(file_name)[1].lower()
                allowed={".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png",".webp":"image/webp"}
                if ext not in allowed:
                    return self.send_json({"error":"Only JPG, PNG or WebP logo files are allowed."},400)
                encoded=file_data.split(",",1)[1] if file_data.startswith("data:") and "," in file_data else file_data
                try:
                    raw=base64.b64decode(encoded, validate=True)
                except Exception:
                    return self.send_json({"error":"Logo file could not be read. Please choose it again."},400)
                if not raw or len(raw) > 2*1024*1024:
                    return self.send_json({"error":"Logo file must be smaller than 2 MB."},400)
                signatures={".jpg":raw.startswith(b"\xff\xd8\xff"),".jpeg":raw.startswith(b"\xff\xd8\xff"),
                            ".png":raw.startswith(b"\x89PNG\r\n\x1a\n"),
                            ".webp":raw[:4]==b"RIFF" and raw[8:12]==b"WEBP"}
                if not signatures[ext]:
                    return self.send_json({"error":"Logo file type does not match the file. Please choose a real photo."},400)
                folder=os.path.join(UPLOAD_DIR,str(hid)); os.makedirs(folder,exist_ok=True)
                stored=f"logo-{secrets.token_hex(8)}{ext}"
                full=os.path.join(folder,stored)
                with open(full,"wb") as f: f.write(raw)
                old=get_settings(conn,hid).get("hospital_logo_path") or ""
                rel=os.path.relpath(full,BASE)
                for k,v in (("hospital_logo_path",rel),("hospital_logo_type",allowed[ext])):
                    conn.execute("INSERT INTO settings(hospital_pk,key,value) VALUES(?,?,?) ON CONFLICT(hospital_pk,key) DO UPDATE SET value=excluded.value",(hid,k,v))
                log_activity(conn,hid,who,"Updated hospital logo",sess=sess); conn.commit()
                if old and old != rel:
                    try:
                        old_full=os.path.join(BASE,os.path.normpath(old))
                        if os.path.isfile(old_full) and os.path.commonpath([old_full,UPLOAD_DIR])==UPLOAD_DIR:
                            os.remove(old_full)
                    except Exception:
                        pass
                return self.send_json({"ok":True,"logo_url":f"/api/hospital/logo?v={int(os.path.getmtime(full))}"})
            if path == "/api/hospital/logo/remove":
                if not self.require_doctor(sess): return
                old=get_settings(conn,hid).get("hospital_logo_path") or ""
                conn.execute("DELETE FROM settings WHERE hospital_pk=? AND key IN ('hospital_logo_path','hospital_logo_type')",(hid,))
                log_activity(conn,hid,who,"Removed hospital logo",sess=sess); conn.commit()
                if old:
                    try:
                        old_full=os.path.join(BASE,os.path.normpath(old))
                        if os.path.isfile(old_full) and os.path.commonpath([old_full,UPLOAD_DIR])==UPLOAD_DIR:
                            os.remove(old_full)
                    except Exception:
                        pass
                return self.send_json({"ok":True})
            if path == "/api/calls/real":
                if not self.require_doctor(sess): return
                ppk=_clean_int(body.get("patient_pk"),0) or 0
                p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,hid)).fetchone()
                if not p: return self.send_json({"error":"Patient not found"},404)
                if p["archived"]: return self.send_json({"error":"Patient archived hai. Pehle unarchive karein."},400)
                ctype=str(body.get("type") or "Condition Check").strip()
                if ctype not in ("Medicine Reminder","Follow-up","Report Ready","Extra Test","Condition Check"):
                    return self.send_json({"error":"Call type is not valid."},400)
                if not mobile_digits(p["mobile"]):
                    return self.send_json({"error":"Patient ka mobile number nahi hai. Pehle patient edit karke mobile add karein."},400)
                s=get_settings(conn,hid)
                call_settings={"sms_sid":s.get("call_sid") or "","sms_token":s.get("call_token") or ""}
                if not (call_settings["sms_sid"].strip() and call_settings["sms_token"].strip()
                        and (s.get("call_from") or "").strip()):
                    return self.send_json({"error":"Real call ke liye Settings me calling keys (Account SID, Auth Token, From Number) bharein. Bina keys ke browser voice-call test use karein."},400)
                public_base=self.public_base_url(s)
                host=(self.headers.get("Host") or "").strip()
                if not (s.get("call_public_url") or "").strip() and \
                        (host.startswith(("127.0.0.1","localhost")) or not host):
                    return self.send_json({"error":"Real call public HTTPS link (voiceaicare.duckdns.org) se khol kar karein — Twilio localhost tak nahi pahunch sakta. Ya Settings me Public URL bharein."},400)
                # Pehle calls row + random answer token (hash hi save hota
                # hai). Token sirf TwiML/status URL me jata hai, taaki
                # jawab wala endpoint koi aur na khol sake.
                answer_token = secrets.token_urlsafe(24)
                token_hash = hashlib.sha256(answer_token.encode()).hexdigest()
                summary=f"{ctype} real call starting to {p['name']} ({p['patient_id']}) via Twilio."
                conn.execute("""INSERT INTO calls(hospital_pk,patient_pk,patient_id,type,transcript,summary,outcome,duration_sec,channel,created_by,created_at,answer_token_hash,status)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (hid,ppk,p["patient_id"],ctype,"[]",summary,"Call Started",0,
                   "Real Call (Twilio)",who,now_iso(),token_hash,"Starting"))
                cid=conn.execute("SELECT last_insert_rowid() r").fetchone()["r"]
                conn.commit()
                twiml_url=(public_base+"/twiml/call?type="+urllib.parse.quote(ctype)
                           +"&lang="+urllib.parse.quote(p["language"] or "Hindi")
                           +f"&call={cid}&token="+urllib.parse.quote(answer_token))
                status_url=(public_base+"/webhook/twilio/call-status"
                            +f"?call={cid}&token="+urllib.parse.quote(answer_token))
                ok,payload=_twilio_post(call_settings,"Calls.json",{
                    "To":_e164(p["mobile"]),"From":(s.get("call_from") or "").strip(),
                    "Url":twiml_url,"Method":"GET","Timeout":"30",
                    "StatusCallback":status_url,"StatusCallbackMethod":"POST",
                    "StatusCallbackEvent":"completed"})
                if ok:
                    conn.execute("UPDATE calls SET twilio_sid=?, status=?, summary=? WHERE id=?",
                                 (str(payload.get("sid") or ""),
                                  str(payload.get("status") or "queued"),
                                  f"{ctype} real call started to {p['name']} ({p['patient_id']}) via Twilio.",
                                  cid))
                    log_activity(conn,hid,who,f"Real call ({ctype}) started to {p['patient_id']}",sess=sess,patient_pk=ppk,patient_id=p["patient_id"]); conn.commit()
                    invalidate_dashboard(hid)
                    return self.send_json({"ok":True,"call_id":cid,"status":"Call Started",
                        "detail":f"Twilio Call SID {payload.get('sid','')} status {payload.get('status','')}"})
                conn.execute("UPDATE calls SET status='Failed', outcome='Failed', summary=? WHERE id=?",
                             (f"{ctype} real call failed to {p['name']} ({p['patient_id']}): {payload}", cid))
                log_activity(conn,hid,who,f"Real call ({ctype}) failed to {p['patient_id']}: {payload}",sess=sess,patient_pk=ppk,patient_id=p["patient_id"]); conn.commit()
                return self.send_json({"error":f"Real call failed. {payload}"},502)
            if path == "/api/backup/run":
                if not self.require_doctor(sess): return
                status = make_backup(True)
                log_activity(conn,hid,who,"Created database backup",sess=sess); conn.commit()
                return self.send_json({"ok":True,"backup":status})
            if path == "/api/staff":
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                role = (body.get("role") or "").strip()
                if not role: return self.send_json({"error":"Role is required — choose a role or type one"},400)
                if len(role) > 40: return self.send_json({"error":"Role is too long (max 40 characters)"},400)
                sname=str(body.get("name") or "").strip()
                if not sname: return self.send_json({"error":"Staff name is required."},400)
                if len(sname) > 100: return self.send_json({"error":"Staff name is too long (max 100 characters)."},400)
                smobile=str(body.get("mobile") or "").strip()
                if not valid_mobile(smobile): return self.send_json({"error":"Staff mobile number looks wrong. Use 10 digits (or +91 and 10 digits)."},400)
                sid=(body.get("staff_id") or "").strip().lower()
                if not sid: return self.send_json({"error":"Staff ID is required (e.g. sunita01)."},400)
                if not re.fullmatch(r"[a-z0-9_]+", sid): return self.send_json({"error":"Staff ID must be small letters, numbers or underscore only."},400)
                if conn.execute("SELECT 1 FROM staff WHERE hospital_pk=? AND lower(staff_id)=?", (hid,sid)).fetchone():
                    return self.send_json({"error":"This Staff ID is already used in your hospital. Choose another."},400)
                spw=body.get("password") or ""
                if len(spw) < 4: return self.send_json({"error":"Staff password must be at least 4 characters."},400)
                conn.execute("INSERT INTO staff(hospital_pk,name,mobile,role,login_on,staff_id,password) VALUES(?,?,?,?,1,?,?)",
                    (hid,sname,smobile,role,sid,hash_password(spw)))
                log_activity(conn,hid,who,f"Added staff {sname} ({role}, ID {sid})",sess=sess); conn.commit()
                return self.send_json({"ok":True,"staff_id":sid})
            m = re.match(r"/api/staff/(\d+)/reset-password$", path)
            if m:
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                s=conn.execute("SELECT * FROM staff WHERE id=? AND hospital_pk=?",(int(m.group(1)),hid)).fetchone()
                if not s: return self.send_json({"error":"Staff not found"},404)
                npw=body.get("new_password") or ""
                if len(npw) < 4: return self.send_json({"error":"New password must be at least 4 characters."},400)
                conn.execute("UPDATE staff SET password=? WHERE id=?", (hash_password(npw),s["id"]))
                # Old sessions must not survive a password reset.
                conn.execute("DELETE FROM sessions WHERE hospital_pk=? AND lower(staff_id)=lower(?)", (hid, s["staff_id"] or ""))
                log_activity(conn,hid,who,f"Reset password for staff {s['name']} ({s['staff_id']})",sess=sess); conn.commit()
                return self.send_json({"ok":True})
            m = re.match(r"/api/staff/(\d+)/toggle$", path)
            if m:
                if sess["role"]!="Doctor": return self.send_json({"error":"Doctor only"},403)
                s=conn.execute("SELECT * FROM staff WHERE id=? AND hospital_pk=?",(int(m.group(1)),hid)).fetchone()
                if not s: return self.send_json({"error":"Staff not found"},404)
                newv = 0 if s["login_on"] else 1
                conn.execute("UPDATE staff SET login_on=? WHERE id=?", (newv,s["id"]))
                if not newv:
                    # Turning login OFF must also end live sessions now,
                    # not only block the next login.
                    conn.execute("DELETE FROM sessions WHERE hospital_pk=? AND lower(staff_id)=lower(?)", (hid, s["staff_id"] or ""))
                log_activity(conn,hid,who,f"Staff {s['name']} login {'ON' if newv else 'OFF'}",sess=sess); conn.commit()
                return self.send_json({"ok":True,"login_on":newv})
            return self.send_json({"error":"Not found"},404)
        finally: conn.close()

    def do_PUT(self): self._guard(self._put)
    def _put(self):
        path=urlparse(self.path).path; body=self.read_json()
        if self._json_error:
            return self.send_json({"error": self._json_error[1]}, self._json_error[0])
        conn=db()
        try:
            sess=self.session(conn)
            if not sess: return self.send_json({"error":"Not logged in"},401)
            m=re.match(r"/api/patients/(\d+)$",path)
            if not m: return self.send_json({"error":"Not found"},404)
            ppk=int(m.group(1))
            _p=conn.execute("SELECT * FROM patients WHERE id=? AND hospital_pk=?",(ppk,sess["hospital_pk"])).fetchone()
            if not _p: return self.send_json({"error":"Patient not found"},404)
            clean, err = validate_patient(body)
            if err: return self.send_json({"error":err},400)
            conn.execute("""UPDATE patients SET name=?,age=?,gender=?,mobile=?,disease=?,medicine_times=?,medicine_end=?,
              language=?,followup_days=?,followup_at=?,weight=?,height=?,address=?,report_name=? WHERE id=? AND hospital_pk=?""",
              (clean["name"],clean["age"],clean["gender"],clean["mobile"],
               clean["disease"],json.dumps(clean["medicine_times"]),clean["medicine_end"],
               clean["language"],clean["followup_days"],clean["followup_at"],clean["weight"],
               clean["height"],clean["address"],clean["report_name"],ppk,sess["hospital_pk"]))
            schedule_patient_auto(conn, ppk, replace_future=True)
            log_activity(conn,sess["hospital_pk"],sess["who"],f"Edited patient {_p['name']} ({_p['patient_id']})",sess=sess,patient_pk=ppk,patient_id=_p["patient_id"]); conn.commit()
            return self.send_json({"ok":True})
        finally: conn.close()

MANIFEST = json.dumps({
  "name": "Voice AI Care",
  "short_name": "Voice AI Care",
  "start_url": "/",
  "scope": "/",
  "display": "standalone",
  "background_color": "#060607",
  "theme_color": "#060607",
  "icons": [
    {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}
  ]
})

SERVICE_WORKER = """
const CACHE = 'voice-ai-care-v5';
const SHELL = ['/', '/manifest.json', '/icon-192.png', '/icon-512.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))); self.clients.claim(); });
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.pathname.startsWith('/api/') || url.pathname.startsWith('/voice/')) return;
  if (e.request.mode === 'navigate' || url.pathname === '/') {
    e.respondWith(fetch(e.request).then(res => {
      if(res.ok){const copy = res.clone(); caches.open(CACHE).then(c => c.put(e.request, copy));} return res;
    }).catch(() => caches.match(e.request).then(hit => hit || caches.match('/'))));
    return;
  }
  e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request).then(res => {
    if(res.ok){const copy = res.clone(); caches.open(CACHE).then(c => c.put(e.request, copy));} return res;
  }).catch(() => caches.match('/'))));
});
"""

HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#060607">
<link rel="manifest" href="/manifest.json">
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png">
<link rel="apple-touch-icon" href="/icon-192.png">
<title>Voice AI Care</title>
<style>
*{box-sizing:border-box}
:root{
 --bg:#060607; --panel:#0D0D10; --panel2:#101014; --line:#26262B; --line2:#33333B;
 --ink:#F2F2F5; --muted:#94949B; --faint:#6B6B73;
 --violet:#8A3BC3; --violet2:#A855F7; --teal:#2DD4BF; --teal2:#0EA5A4; --coral:#FB7185; --red:#F87171; --amber:#FBBF24;
 --sans:"Segoe UI",Inter,system-ui,-apple-system,Roboto,Arial,sans-serif;
 --serif:Georgia,"Times New Roman",serif;
}
html{scroll-behavior:smooth}
body{margin:0;font-family:var(--sans);color:var(--ink);background:var(--bg);min-height:100vh;overflow-x:hidden;font-size:16px;line-height:1.65;-webkit-font-smoothing:antialiased}
a{color:var(--teal)}
::selection{background:rgba(138,59,195,.45);color:#fff}
.blob{position:fixed;border-radius:50%;filter:blur(100px);opacity:.4;pointer-events:none;z-index:0;animation:floatSlow 22s ease-in-out infinite;will-change:transform}
.b1{width:460px;height:460px;background:#5B21B6;top:-160px;left:-120px;animation-duration:24s}
.b2{width:560px;height:560px;background:#0F766E;top:8%;right:-200px;animation-delay:-7s;animation-duration:28s;opacity:.3}
.b3{width:420px;height:420px;background:#7C3AED;bottom:-160px;left:34%;animation-delay:-13s;animation-duration:20s;animation-name:floatSlow2;opacity:.26}
.b4{width:260px;height:260px;background:#DB2777;bottom:14%;right:14%;animation-delay:-4s;animation-duration:17s;animation-name:floatSlow2;opacity:.17}
@keyframes floatSlow{0%,100%{transform:translate(0,0) scale(1)}33%{transform:translate(24px,-30px) scale(1.06)}66%{transform:translate(-18px,-12px) scale(.97)}}
@keyframes floatSlow2{0%,100%{transform:translate(0,0) scale(1)}50%{transform:translate(-30px,22px) scale(1.09)}}
/* ---------- Motion: entrances ---------- */
@keyframes fadeRise{from{opacity:0;transform:translateY(24px)}to{opacity:1;transform:none}}
@keyframes heroReveal{from{opacity:0;transform:translateY(22px);letter-spacing:.015em}to{opacity:1;transform:none;letter-spacing:-.01em}}
@keyframes silkFlow{0%{background-position:0% 0%,100% 0%,50% 100%,80% 100%,0% 0%}50%{background-position:22% 14%,78% 20%,58% 86%,64% 84%,100% 100%}100%{background-position:0% 0%,100% 0%,50% 100%,80% 100%,0% 0%}}
@keyframes nameFlow{0%{background-position:0% 50%}50%{background-position:100% 50%}100%{background-position:0% 50%}}
@keyframes nameReveal{from{opacity:0;letter-spacing:.34em;transform:translateY(6px)}to{opacity:1;letter-spacing:.22em;transform:none}}
@keyframes nameRevealSide{from{opacity:0;letter-spacing:.3em;transform:translateY(5px)}to{opacity:1;letter-spacing:.2em;transform:none}}
@keyframes badgeFloat{0%,100%{transform:translateY(0);box-shadow:0 8px 24px rgba(124,58,237,.32)}50%{transform:translateY(-3px);box-shadow:0 0 24px rgba(168,85,247,.45),0 12px 30px rgba(45,212,191,.22)}}
@keyframes glowDrift{0%{transform:translate(-6%,-4%) scale(1);opacity:.5}50%{transform:translate(6%,5%) scale(1.12);opacity:.78}100%{transform:translate(-6%,-4%) scale(1);opacity:.5}}
.eyebrow{display:block;font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:var(--muted);font-weight:600;margin:0 0 14px}
.eyebrow.violet{color:#C084FC}
.serif{font-family:var(--serif);font-weight:500;letter-spacing:.01em}
.pid-label{font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:#C084FC;font-weight:700}
/* ---------- Silk gradient ---------- */
.silk{position:relative;overflow:hidden;background:
 radial-gradient(120% 90% at 12% 8%,rgba(168,85,247,.62) 0%,rgba(124,58,237,.34) 34%,transparent 62%),
 radial-gradient(110% 100% at 88% 22%,rgba(45,212,191,.4) 0%,rgba(15,118,110,.2) 42%,transparent 68%),
 radial-gradient(90% 90% at 55% 105%,rgba(219,39,119,.24) 0%,transparent 55%),
 radial-gradient(80% 80% at 70% 90%,rgba(37,99,235,.2) 0%,transparent 60%),
 linear-gradient(145deg,#1B1030 0%,#0B0B12 46%,#06231F 100%);
 background-size:170% 170%,170% 170%,170% 170%,170% 170%,220% 220%;animation:silkFlow 22s ease-in-out infinite}
.silk::after{content:"";position:absolute;inset:0;z-index:0;background:radial-gradient(rgba(192,132,252,.5) 1px,transparent 1.4px);background-size:14px 14px;opacity:.10;mask-image:linear-gradient(135deg,#000 0%,transparent 55%);-webkit-mask-image:linear-gradient(135deg,#000 0%,transparent 55%);pointer-events:none}
.silk::before{content:"";position:absolute;z-index:0;width:72%;height:62%;left:6%;top:16%;background:radial-gradient(closest-side,rgba(168,85,247,.34),rgba(45,212,191,.16) 55%,transparent 76%);filter:blur(32px);pointer-events:none;animation:glowDrift 16s ease-in-out infinite;will-change:transform,opacity}
.authhero>*,.hero-card>*{position:relative;z-index:1}
/* ---------- Auth ---------- */
.authwrap{position:relative;z-index:2;max-width:1500px;margin:0 auto;padding:0 0 88px}
.authsplit{display:grid;grid-template-columns:1.08fr .92fr;min-height:100vh;position:relative;z-index:1}
body.glfx .authside{background:transparent}
body.glfx .authhero.silk{background:transparent}
body.glfx .silk::before,body.glfx .silk::after{display:none}
.authhero{padding:88px 72px;display:flex;flex-direction:column;justify-content:space-between;gap:56px}
.authhero .brandline{display:flex;align-items:center;gap:16px}
.logo-badge{width:56px;height:56px;border-radius:16px;background:linear-gradient(145deg,var(--violet),var(--teal2));display:grid;place-items:center;border:1px solid rgba(255,255,255,.18);flex:0 0 auto;animation:badgeFloat 5s ease-in-out infinite;will-change:transform,box-shadow}
.brandline b{font-size:15px;letter-spacing:.22em;text-transform:uppercase;font-weight:700;background:linear-gradient(92deg,#FFFFFF 0%,#E9D5FF 30%,#C084FC 55%,#5EEAD4 85%,#FFFFFF 100%);background-size:200% 100%;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;color:transparent;animation:nameReveal .9s cubic-bezier(.22,.61,.36,1) both,nameFlow 7s ease-in-out 1s infinite}
.brandline small{display:block;color:var(--muted);letter-spacing:.14em;text-transform:uppercase;font-size:10px;margin-top:3px}
.authhero h1{font-size:clamp(44px,5vw,72px);font-weight:420;line-height:1.05;letter-spacing:-.02em;margin:0 0 26px;max-width:640px;background:linear-gradient(92deg,#FFFFFF 0%,#EDE9FE 42%,#C4B5FD 72%,#99F6E4 92%,#FFFFFF 100%);background-size:200% 100%;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;color:transparent;animation:heroReveal 1.05s cubic-bezier(.22,.61,.36,1) both,nameFlow 9s ease-in-out 1.2s infinite}
.authhero .brandline{animation:fadeRise .8s cubic-bezier(.22,.61,.36,1) both}
.authhero .sig{animation:fadeRise .8s .35s cubic-bezier(.22,.61,.36,1) both}
.authcard>h2,.authcard>.sub{animation:fadeRise .7s cubic-bezier(.22,.61,.36,1) both}
.tagline-mask{height:34px;overflow:hidden;position:relative}
.tagline{font-family:var(--serif);font-style:italic;font-size:25px;color:#D8B4FE;transition:opacity .55s ease,transform .55s ease}
.tagline.out{opacity:0;transform:translateY(14px)}
.authhero .sig{font-family:var(--serif);font-style:italic;color:var(--muted);font-size:16px;border-top:1px solid rgba(255,255,255,.14);padding-top:22px;max-width:460px}
.authside{padding:88px 64px;display:flex;flex-direction:column;justify-content:center;background:var(--bg)}
.authcard{width:100%;max-width:760px;margin:0 auto}
.authcard h2{font-size:36px;font-weight:450;margin:0 0 8px;letter-spacing:-.01em}
.authcard .sub{color:var(--muted);font-size:15px;margin:0 0 34px}
.tabs{display:flex;gap:22px;flex-wrap:wrap;margin-bottom:30px;border-bottom:1px solid var(--line);padding-bottom:0}
.tab{padding:0 0 12px;cursor:pointer;font-size:11px;letter-spacing:.18em;text-transform:uppercase;font-weight:650;color:var(--faint);border-bottom:2px solid transparent;margin-bottom:-1px;transition:color .3s,border-color .3s;min-height:44px;display:flex;align-items:center}
.tab:hover{color:var(--ink)} .tab.on{color:#C084FC;border-bottom-color:var(--violet)}
.glass{background:var(--panel);border:1px solid var(--line);border-radius:20px}
.authside input,.authside select{background:transparent;border:0;border-bottom:1px solid var(--line2);border-radius:0;padding:12px 2px;color:var(--ink)}
.authside input:focus{outline:none;border-bottom-color:var(--violet2);box-shadow:0 1px 0 var(--violet2),0 10px 28px rgba(168,85,247,.16)}
.loginrow{display:grid;grid-template-columns:1fr 1fr;gap:22px;margin-bottom:22px;align-items:start}
.loginpanel{background:var(--panel);border:1px solid var(--line);border-radius:22px;padding:30px 28px;box-shadow:inset 0 1px 0 rgba(255,255,255,.06);animation:fadeRise .7s cubic-bezier(.22,.61,.36,1) both;transition:border-color .45s,box-shadow .45s,transform .45s}
.loginpanel:hover{border-color:rgba(168,85,247,.45);box-shadow:0 18px 44px rgba(0,0,0,.45),0 0 0 1px rgba(168,85,247,.18)}
#doctorPanel{animation-delay:.08s}
#staffPanel{animation-delay:.18s}
.loginpanel h3{font-size:20px;font-weight:550;margin:0 0 18px;letter-spacing:-.01em}
.loginpanel .eyebrow{margin:0 0 8px}
.createbox{background:var(--panel);border:1px solid var(--line);border-radius:22px;padding:30px 28px;max-width:460px;box-shadow:inset 0 1px 0 rgba(255,255,255,.06);margin-left:auto;margin-right:auto;animation:fadeRise .7s .3s cubic-bezier(.22,.61,.36,1) both;transition:border-color .45s,box-shadow .45s}
.createbox:hover{border-color:rgba(168,85,247,.45);box-shadow:0 18px 44px rgba(0,0,0,.45),0 0 0 1px rgba(168,85,247,.18)}
.createbox .eyebrow{margin:0 0 8px}
.createbox h3{font-size:20px;font-weight:550;margin:0 0 18px;letter-spacing:-.01em}
.createbox .cgrid{display:grid;grid-template-columns:1fr 1fr;gap:2px 18px}
.hero{text-align:left;padding:0}
/* ---------- App shell ---------- */
.shell{position:relative;z-index:2;display:grid;grid-template-columns:264px minmax(0,1fr);min-height:100vh;transition:grid-template-columns .35s cubic-bezier(.22,.61,.36,1)}
.side{position:sticky;top:0;height:100vh;padding:34px 22px;background:radial-gradient(120% 60% at 0% 0%,rgba(138,59,195,.20),transparent 55%),radial-gradient(120% 55% at 100% 100%,rgba(45,212,191,.12),transparent 55%),#08080A;background-size:160% 160%,160% 160%,auto;animation:sideSilk 18s ease-in-out infinite alternate;border-right:1px solid var(--line);display:flex;flex-direction:column;gap:4px;transition:padding .35s cubic-bezier(.22,.61,.36,1)}
@keyframes sideSilk{from{background-position:0% 0%,100% 100%,0 0}to{background-position:60% 40%,40% 60%,0 0}}
.side::after{content:"";position:absolute;right:0;top:0;bottom:0;width:1px;background:linear-gradient(180deg,transparent,rgba(168,85,247,.55) 30%,rgba(45,212,191,.45) 70%,transparent);pointer-events:none}
.side .brand{display:flex;gap:14px;align-items:center;padding:2px 8px 28px;border-bottom:1px solid var(--line);margin-bottom:22px}
.side .brand .logo-badge{width:44px;height:44px;border-radius:12px}
.side h2{margin:0;font-size:14px;letter-spacing:.2em;text-transform:uppercase;font-weight:700;background:linear-gradient(92deg,#FFFFFF 0%,#E9D5FF 30%,#C084FC 55%,#5EEAD4 85%,#FFFFFF 100%);background-size:200% 100%;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;color:transparent;animation:nameRevealSide .9s cubic-bezier(.22,.61,.36,1) both,nameFlow 8s ease-in-out 1s infinite}
.side small{color:var(--faint);letter-spacing:.14em;text-transform:uppercase;font-size:9.5px}
.navbtn{display:flex;align-items:center;gap:12px;width:100%;text-align:left;border:0;background:transparent;color:var(--muted);padding:13px 12px 13px 16px;border-left:2px solid transparent;font-size:11.5px;letter-spacing:.16em;text-transform:uppercase;font-weight:650;cursor:pointer;transition:color .3s,border-color .3s,background .3s,padding-left .3s;min-height:46px;font-family:var(--sans)}
.navbtn svg{flex:0 0 auto;opacity:.75;transition:transform .3s,opacity .3s}
.navbtn:hover{color:var(--ink);background:rgba(255,255,255,.03);padding-left:22px}
.navbtn:hover svg{transform:translateX(2px);opacity:1}
.navbtn.on{color:#C084FC;border-left-color:var(--violet);background:linear-gradient(90deg,rgba(138,59,195,.18),rgba(45,212,191,.04) 70%,transparent);padding-left:22px}
.side .spacer{flex:1}
.side .who{font-size:12px;color:var(--muted);padding:16px 10px 8px;border-top:1px solid var(--line);line-height:1.6}
.main{padding:64px clamp(24px,5vw,72px) 120px;max-width:1500px;width:100%;min-width:0;margin:0 auto}
/* ---------- Sidebar collapse (desktop < > toggle) ---------- */
.sidetoggle{position:absolute;right:-15px;top:50%;transform:translateY(-50%);z-index:60;width:30px;height:30px;border-radius:50%;border:1px solid rgba(192,132,252,.55);background:rgba(13,13,18,.92);backdrop-filter:blur(10px);color:#E9D5FF;display:grid;place-items:center;cursor:pointer;box-shadow:0 0 0 1px rgba(45,212,191,.18),0 6px 22px rgba(138,59,195,.45),inset 0 1px 0 rgba(255,255,255,.14);transition:transform .35s cubic-bezier(.22,.61,.36,1),box-shadow .35s,border-color .35s;padding:0}
.sidetoggle:hover{transform:translateY(-50%) scale(1.12);border-color:rgba(94,234,212,.8);box-shadow:0 0 0 1px rgba(45,212,191,.35),0 8px 28px rgba(138,59,195,.6),0 0 18px rgba(45,212,191,.35),inset 0 1px 0 rgba(255,255,255,.18)}
.sidetoggle svg{transition:transform .35s cubic-bezier(.22,.61,.36,1)}
body.side-mini .sidetoggle svg{transform:rotate(180deg)}
.whoMini{display:none}
body.side-mini .shell{grid-template-columns:76px minmax(0,1fr)}
body.side-mini .side{padding:34px 10px;align-items:center}
body.side-mini .side .brand{justify-content:center;padding:2px 0 22px;width:100%}
body.side-mini .side .brand>div:last-child{display:none}
body.side-mini #sideNav{width:100%}
body.side-mini .navbtn{position:relative;justify-content:center;padding:13px 0;gap:0;font-size:0;letter-spacing:0}
body.side-mini .navbtn:hover,body.side-mini .navbtn.on{padding-left:0}
body.side-mini .navbtn:hover svg{transform:none}
body.side-mini .navbtn.on{background:radial-gradient(closest-side,rgba(168,85,247,.28),rgba(45,212,191,.08) 70%,transparent)}
body.side-mini .navbtn.on svg{filter:drop-shadow(0 0 7px rgba(192,132,252,.85))}
body.side-mini .navbadge{position:absolute;top:3px;right:3px;margin:0;min-width:18px;height:18px;font-size:9.5px;padding:0 4px}
body.side-mini .navbtn::after{content:attr(data-tip);position:absolute;left:calc(100% + 14px);top:50%;transform:translateY(-50%) translateX(-5px);background:rgba(13,13,18,.94);backdrop-filter:blur(12px);border:1px solid rgba(192,132,252,.4);color:#EDE9FE;font-size:10.5px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;padding:8px 13px;border-radius:999px;white-space:nowrap;opacity:0;pointer-events:none;transition:opacity .25s,transform .25s;box-shadow:0 10px 30px rgba(0,0,0,.55),0 0 16px rgba(138,59,195,.3);z-index:70}
body.side-mini .navbtn:hover::after{opacity:1;transform:translateY(-50%) translateX(0)}
body.side-mini .side .who,body.side-mini #installHint{display:none}
body.side-mini .whoMini{display:grid;place-items:center;width:42px;height:42px;border-radius:50%;margin:14px auto 6px;background:linear-gradient(145deg,rgba(138,59,195,.5),rgba(45,212,191,.3));border:1px solid rgba(192,132,252,.5);color:#fff;font-size:13px;font-weight:800;letter-spacing:.06em;box-shadow:0 0 16px rgba(138,59,195,.4),inset 0 1px 0 rgba(255,255,255,.2)}
@media(max-width:900px){body.side-mini .shell{grid-template-columns:1fr}}
.page{animation:pageIn .6s cubic-bezier(.22,.61,.36,1) both}
.hidden{display:none!important}
@keyframes pageIn{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
.pagehead{display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap;margin:0 0 36px}
.pagehead h2{font-size:clamp(40px,4vw,56px);font-weight:420;letter-spacing:-.02em;margin:0;letter-spacing:-.01em;line-height:1.1}
.pagehead p{color:var(--muted);margin:10px 0 0;font-size:15.5px;max-width:560px}
.hero-card{padding:56px 64px;border-radius:24px;box-shadow:inset 0 1px 0 rgba(255,255,255,.08);border:1px solid var(--line);position:relative;animation:fadeRise .75s cubic-bezier(.22,.61,.36,1) both}
.hero-card h3{margin:0 0 10px;font-size:clamp(32px,3.2vw,44px);font-weight:450;letter-spacing:-.015em;position:relative;z-index:1;animation:heroReveal 1s .1s cubic-bezier(.22,.61,.36,1) both}
.pagehead{animation:fadeRise .65s cubic-bezier(.22,.61,.36,1) both}
.hero-card p{margin:4px 0;color:#C9C9D1;position:relative;z-index:1}
.marquee{overflow:hidden;border-top:1px solid var(--line);border-bottom:1px solid var(--line);margin:28px 0 6px;padding:13px 0;white-space:nowrap}
.marquee-track{display:inline-block;animation:marq 30s linear infinite;font-size:11px;letter-spacing:.32em;text-transform:uppercase;color:var(--faint)}
@keyframes marq{from{transform:translateX(0)}to{transform:translateX(-50%)}}
.grid{display:grid;gap:28px}
.g4{grid-template-columns:repeat(auto-fit,minmax(205px,1fr))}
.g6{grid-template-columns:repeat(5,minmax(0,1fr));gap:18px}
.g6 .stat{min-width:0;padding:26px 20px;min-height:150px}
.g6 .stat-num{font-size:44px;top:14px;right:16px}
.g6 .stat b{font-size:38px}
.g6 .stat span{font-size:10px;letter-spacing:.14em;overflow-wrap:anywhere}
.stat.clickable{cursor:pointer}
.g2{grid-template-columns:repeat(auto-fit,minmax(330px,1fr))}
.g3{grid-template-columns:repeat(auto-fit,minmax(265px,1fr))}
.stat{padding:36px 32px;border-radius:22px;box-shadow:inset 0 1px 0 rgba(255,255,255,.06);background:var(--panel);border:1px solid var(--line);position:relative;overflow:hidden;transition:border-color .45s,transform .45s,box-shadow .45s;min-height:184px;display:flex;flex-direction:column;justify-content:flex-end;animation:fadeRise .8s cubic-bezier(.22,.61,.36,1) both}
.stat::after{content:"";position:absolute;inset:0;background:radial-gradient(rgba(192,132,252,.55) 1px,transparent 1.4px);background-size:13px 13px;opacity:.08;mask-image:linear-gradient(135deg,#000,transparent 60%);-webkit-mask-image:linear-gradient(135deg,#000,transparent 60%)}
.stat:hover{border-color:rgba(168,85,247,.55);transform:translateY(-5px);box-shadow:0 18px 40px rgba(0,0,0,.45),0 0 0 1px rgba(168,85,247,.25)}
.grid>.stat:nth-child(1){animation-delay:.05s}.grid>.stat:nth-child(2){animation-delay:.13s}.grid>.stat:nth-child(3){animation-delay:.21s}.grid>.stat:nth-child(4){animation-delay:.29s}.grid>.stat:nth-child(5){animation-delay:.37s}.grid>.stat:nth-child(6){animation-delay:.45s}
.stat-num{position:absolute;top:18px;right:24px;font-size:62px;font-weight:300;color:rgba(255,255,255,.10);line-height:1;font-family:var(--sans)}
.stat b{font-size:46px;display:block;line-height:1.05;font-weight:400;position:relative;z-index:1}
.stat span{font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:650;position:relative;z-index:1;margin-top:8px}
.s-teal b{color:var(--teal)} .s-blue b{color:#93C5FD} .s-orange b{color:var(--amber)} .s-pink b{color:var(--red)} .s-violet b{color:#C084FC} .s-cyan b{color:#67E8F9}
.card{padding:40px;margin:28px 0;border-radius:22px;box-shadow:inset 0 1px 0 rgba(255,255,255,.06)}
.glass.card{animation:fadeRise .7s .12s cubic-bezier(.22,.61,.36,1) both;transition:border-color .45s,transform .45s,box-shadow .45s}
.glass.card:hover{border-color:rgba(168,85,247,.45);transform:translateY(-4px);box-shadow:0 18px 40px rgba(0,0,0,.42),0 0 0 1px rgba(168,85,247,.18)}
.page>.glass.card:nth-of-type(2){animation-delay:.2s}.page>.glass.card:nth-of-type(3){animation-delay:.28s}.page>.glass.card:nth-of-type(4){animation-delay:.36s}
.card h3{margin:0 0 18px;font-size:24px;font-weight:500;letter-spacing:-.01em}
.card h4{margin:24px 0 10px;font-size:15px;font-weight:650}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:9px;border:1px solid transparent;border-radius:999px;padding:13px 24px;min-height:48px;font-size:14.5px;font-weight:650;letter-spacing:.02em;cursor:pointer;color:#fff;background:linear-gradient(92deg,var(--violet),var(--teal2));box-shadow:0 10px 30px rgba(138,59,195,.28);margin:5px 8px 5px 0;transition:transform .35s,box-shadow .35s,border-color .35s,color .35s;font-family:var(--sans);position:relative;overflow:hidden;isolation:isolate}
.btn::before{content:"";position:absolute;inset:0;z-index:0;background:linear-gradient(105deg,transparent 30%,rgba(255,255,255,.35) 50%,transparent 70%);transform:translateX(-160%);transition:transform .65s ease;pointer-events:none}
.btn::after{content:"→";font-weight:400;opacity:.85;position:relative;z-index:1}
.btn:hover{transform:translateY(-2px);box-shadow:0 16px 38px rgba(138,59,195,.38)}
.btn:hover::before{transform:translateX(160%)}
.btn:active{transform:scale(.98)}
.btn.alt{background:transparent;color:var(--ink);border-color:var(--line2);box-shadow:none}
.btn.alt:hover{border-color:var(--violet2);color:#E9D5FF}
.btn.red{background:linear-gradient(92deg,#B91C1C,#E11D48)}
.btn.green{background:linear-gradient(92deg,#0F766E,#0EA5A4)}
.btn.violet{background:linear-gradient(92deg,#6D28D9,#A855F7)}
.btn.small{padding:9px 16px;min-height:44px;font-size:13px}
.btn.small::after{content:""}
input,select,textarea{width:100%;padding:13px 15px;border:1px solid var(--line2);border-radius:12px;font-size:15.5px;margin:7px 0 18px;background:var(--panel2);color:var(--ink);font-family:var(--sans);transition:border-color .3s}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--violet2);box-shadow:0 0 0 3px rgba(168,85,247,.18),0 10px 28px rgba(168,85,247,.10)}
input[type="checkbox"]{width:auto;margin:0 8px 0 0;accent-color:var(--violet)}
input[type="file"]{padding:11px}
label{font-weight:600;font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:var(--muted)}
.fgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(235px,1fr));gap:0 26px}
.section-title{margin:38px 0 18px;font-size:11px;letter-spacing:.22em;text-transform:uppercase;font-weight:700;color:#C084FC;border-top:1px solid var(--line);padding-top:24px}
.section-title:first-of-type{border-top:0;padding-top:0;margin-top:6px}
.badge{display:inline-block;padding:4px 11px;border-radius:999px;background:rgba(138,59,195,.14);color:#D8B4FE;font-size:10.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;border:1px solid rgba(168,85,247,.28)}
.badge.red{background:rgba(248,113,113,.12);color:#FCA5A5;border-color:rgba(248,113,113,.35)}
.badge.green{background:rgba(45,212,191,.10);color:#5EEAD4;border-color:rgba(45,212,191,.32)}
.badge.amber{background:rgba(251,191,36,.10);color:#FCD34D;border-color:rgba(251,191,36,.32)}
.badge.grey{background:rgba(255,255,255,.05);color:var(--muted);border-color:var(--line2)}
.err{background:rgba(248,113,113,.09);color:#FCA5A5;border:1px solid rgba(248,113,113,.35);border-radius:12px;padding:13px 15px;margin:12px 0;display:none;font-size:14.5px}
.ok{background:rgba(45,212,191,.08);color:#5EEAD4;border:1px solid rgba(45,212,191,.32);border-radius:12px;padding:13px 15px;margin:12px 0;display:none;font-size:14.5px}
.note{background:var(--panel2);border:1px dashed #4B2A6B;border-radius:16px;padding:18px 20px;font-size:14.5px;line-height:1.6;color:#D6D6DE;margin:14px 0}
.voicegrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;margin-top:14px}
.vitem{background:rgba(255,255,255,.03);border:1px solid var(--line);border-radius:16px;padding:16px}
.vitem b{display:block;margin-bottom:10px;font-size:14px}
.vitem audio{width:100%}
.callmode{display:flex;gap:10px;margin:12px 0;flex-wrap:wrap}
.callmode button{flex:1;min-width:150px}
.callrec{width:100%;margin:8px 0}
.alertbox{background:rgba(248,113,113,.06);border:1px solid rgba(248,113,113,.4);border-left:3px solid var(--red);border-radius:16px;padding:20px 22px;margin:14px 0}
table{width:100%;border-collapse:collapse;font-size:14.5px}
th{text-align:left;color:var(--faint);font-size:10.5px;text-transform:uppercase;letter-spacing:.16em;padding:12px 10px;border-bottom:1px solid var(--line2);font-weight:700}
td{padding:14px 10px;border-bottom:1px solid var(--line);vertical-align:top;color:#E4E4EA}
tr:hover td{background:rgba(138,59,195,.05)}
.pcard{padding:34px;border-radius:22px;box-shadow:inset 0 1px 0 rgba(255,255,255,.06);transition:border-color .45s,transform .45s,box-shadow .45s;animation:fadeRise .7s cubic-bezier(.22,.61,.36,1) both}
.pcard:hover{border-color:rgba(168,85,247,.55);transform:translateY(-5px);box-shadow:0 18px 40px rgba(0,0,0,.45),0 0 0 1px rgba(168,85,247,.25)}
.g3>.pcard:nth-child(1){animation-delay:.05s}.g3>.pcard:nth-child(2){animation-delay:.13s}.g3>.pcard:nth-child(3){animation-delay:.21s}.g3>.pcard:nth-child(4){animation-delay:.29s}.g3>.pcard:nth-child(5){animation-delay:.37s}.g3>.pcard:nth-child(6){animation-delay:.45s}
.avatar{width:60px;height:60px;border-radius:50%;display:grid;place-items:center;color:#fff;font-weight:700;font-size:19px;background:linear-gradient(145deg,var(--violet),var(--teal2));border:2px solid rgba(255,255,255,.16);outline:2px solid rgba(138,59,195,.35);outline-offset:3px;flex:0 0 auto;font-family:var(--serif)}
.rowflex{display:flex;gap:16px;align-items:center;flex-wrap:wrap}
.muted{color:var(--muted)} .small{font-size:13px}
.timeline{border-left:1px solid var(--line2);margin-left:10px;padding-left:28px}
.titem{position:relative;padding:13px 0;border-bottom:1px solid rgba(38,38,43,.6)}
.titem:last-child{border-bottom:0}
.titem:before{content:"";position:absolute;left:-35px;top:21px;width:13px;height:13px;border-radius:50%;background:var(--bg);border:2px solid var(--violet2)}
.ptabs{display:flex;gap:26px;flex-wrap:wrap;margin:26px 0 8px;border-bottom:1px solid var(--line)}
.ptab{padding:0 0 13px;cursor:pointer;font-size:11px;letter-spacing:.18em;text-transform:uppercase;font-weight:650;color:var(--faint);border-bottom:2px solid transparent;margin-bottom:-1px;transition:color .3s,border-color .3s;min-height:44px;display:flex;align-items:center}
.ptab:hover{color:var(--ink)} .ptab.on{color:#C084FC;border-bottom-color:var(--violet)}
.bubble{max-width:84%;padding:13px 16px;border-radius:18px;margin:8px 0;line-height:1.55;animation:pageIn .4s ease both;font-size:15px}
.b-ai{background:rgba(138,59,195,.13);border:1px solid rgba(168,85,247,.25);border-bottom-left-radius:6px}
.b-pat{background:rgba(45,212,191,.09);border:1px solid rgba(45,212,191,.25);margin-left:auto;border-bottom-right-radius:6px}
.modal-bg{position:fixed;inset:0;background:rgba(3,3,5,.78);backdrop-filter:blur(8px);z-index:60;display:grid;place-items:center;padding:18px}
.modal{width:min(680px,100%);max-height:92vh;overflow:auto;border-radius:24px;padding:36px;background:var(--panel);border:1px solid var(--line2);box-shadow:0 40px 100px rgba(0,0,0,.65);animation:fadeRise .5s cubic-bezier(.22,.61,.36,1) both}
.ringwrap{text-align:center;padding:10px 0 4px}
.ring{width:108px;height:108px;margin:0 auto;border-radius:50%;background:linear-gradient(145deg,var(--violet),var(--teal2));display:grid;place-items:center;color:#fff;font-size:34px;font-weight:700;font-family:var(--serif);position:relative;animation:pulse 1.8s ease-in-out infinite}
@keyframes pulse{0%,100%{box-shadow:0 0 0 0 rgba(168,85,247,.35)}50%{box-shadow:0 0 0 28px rgba(168,85,247,0)}}
.eq{display:flex;gap:5px;justify-content:center;align-items:flex-end;height:34px;margin:14px 0}
.eq i{width:6px;border-radius:4px;background:linear-gradient(180deg,var(--teal),var(--violet2));animation:eq .95s ease-in-out infinite}
@keyframes eq{0%,100%{height:9px}50%{height:32px}}
.bottomnav{display:none}
body:not(.inapp) .bottomnav{display:none!important}
/* ---------- Mobile bottom menu: scrollable, active = colour + label, alerts badge ---------- */
.bnbadge{position:absolute;top:4px;right:5px;background:linear-gradient(92deg,#B91C1C,#E11D48);color:#fff;font-size:9.5px;font-weight:800;min-width:18px;height:18px;border-radius:999px;display:inline-grid;place-items:center;padding:0 5px;letter-spacing:0}
.bottomnav button .bnlabel{display:none}
.bottomnav button.on .bnlabel{display:block}
/* ---------- Patients split view ---------- */
.split{display:grid;grid-template-columns:minmax(300px,38%) 1fr;gap:24px;align-items:start}
.plist-panel{position:sticky;top:24px;max-height:calc(100vh - 48px);display:flex;flex-direction:column;padding:24px;border-radius:20px}
.plist-scroll{overflow-y:auto;margin:6px -6px 0;padding:2px 6px 6px;min-height:120px}
.prow{display:flex;gap:13px;align-items:center;width:100%;text-align:left;background:transparent;border:1px solid transparent;border-radius:16px;padding:13px 13px;cursor:pointer;color:var(--ink);font-family:var(--sans);transition:border-color .3s,background .3s,transform .3s;min-height:64px}
.prow:hover{background:rgba(255,255,255,.03);transform:translateX(3px)}
.prow.on{border-color:rgba(168,85,247,.55);background:linear-gradient(90deg,rgba(138,59,195,.16),rgba(45,212,191,.05));box-shadow:inset 3px 0 0 var(--violet2)}
.prow .avatar{width:46px;height:46px;font-size:15px}
.prow .pname{font-family:var(--serif);font-size:17.5px;font-weight:500;line-height:1.25}
.prow .psub{font-size:12px;color:var(--muted);margin-top:2px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.dot{width:9px;height:9px;border-radius:50%;flex:0 0 auto}
.dot.on{background:var(--teal);box-shadow:0 0 8px rgba(45,212,191,.7)}
.dot.off{background:var(--red);box-shadow:0 0 8px rgba(248,113,113,.6)}
.pdetail-panel{min-width:0}
.detail-in{animation:detailIn .55s cubic-bezier(.22,.61,.36,1) both}
@keyframes detailIn{from{opacity:0;transform:translateX(18px)}to{opacity:1;transform:none}}
.placeholder{padding:72px 40px;text-align:center;border-radius:20px;border:1px dashed #3A2A55;background:rgba(138,59,195,.04)}
.placeholder .ph-icon{width:84px;height:84px;margin:0 auto 22px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(145deg,rgba(138,59,195,.25),rgba(45,212,191,.15));border:1px solid rgba(168,85,247,.35);color:#D8B4FE}
.placeholder h3{font-size:24px;font-weight:500;margin:0 0 10px}
.placeholder p{color:var(--muted);max-width:420px;margin:0 auto;line-height:1.6}
.empty{padding:34px 26px;text-align:center;color:var(--muted);border:1px dashed var(--line2);border-radius:16px;line-height:1.6}
.empty b{color:var(--ink);display:block;font-size:16px;margin-bottom:6px}
.navbadge{margin-left:auto;background:linear-gradient(92deg,#B91C1C,#E11D48);color:#fff;font-size:10.5px;font-weight:800;min-width:22px;height:22px;border-radius:999px;display:inline-grid;place-items:center;padding:0 6px;letter-spacing:0}
.kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px 26px}
.kv .k{font-size:10.5px;letter-spacing:.16em;text-transform:uppercase;color:var(--faint);font-weight:700}
.kv .v{font-size:15.5px;margin-top:4px;color:#EDEDF2;font-weight:600;word-break:break-word}
.qstats{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:14px;margin:20px 0 4px}
.qstat{background:rgba(255,255,255,.03);border:1px solid var(--line);border-radius:16px;padding:16px 18px}
.qstat b{font-size:26px;display:block;line-height:1.1;font-weight:500}
.qstat span{font-size:10px;letter-spacing:.16em;text-transform:uppercase;color:var(--muted);font-weight:700}
@media(max-width:900px){
 .split{grid-template-columns:1fr}
 .plist-panel{position:static;max-height:none}
 .plist-scroll{max-height:330px}
 .placeholder{padding:48px 24px}
}

img.preview{max-width:100%;border-radius:16px;margin:10px 0;border:1px solid var(--line2)}
canvas.chart{width:100%;height:220px}
details summary{color:#C084FC}
@media(max-width:900px){
 .shell{grid-template-columns:1fr}.side{display:none}.main{padding:30px 18px 120px}
 .authsplit{grid-template-columns:1fr;min-height:auto}
 .authhero{padding:44px 24px 30px;gap:28px}
 .authside{padding:34px 22px 60px}
 .loginrow{grid-template-columns:1fr}
 .createbox{max-width:none}
 .createbox .cgrid{grid-template-columns:1fr}
 .bottomnav{display:flex;position:fixed;left:10px;right:10px;bottom:10px;z-index:50;background:rgba(10,10,13,.94);backdrop-filter:blur(14px);border:1px solid var(--line2);border-radius:20px;padding:8px;overflow-x:auto;gap:2px;scrollbar-width:none;-webkit-overflow-scrolling:touch;scroll-behavior:smooth}
 .bottomnav::-webkit-scrollbar{display:none}
 .bottomnav button{flex:0 0 auto;position:relative;min-width:56px;border:0;background:transparent;border-radius:14px;padding:8px 6px;font-size:9.5px;letter-spacing:.12em;text-transform:uppercase;font-weight:700;color:var(--faint);cursor:pointer;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;min-height:56px;font-family:var(--sans)}
 .bottomnav button.on{min-width:78px;color:#E9D5FF;background:linear-gradient(145deg,rgba(138,59,195,.38),rgba(45,212,191,.16));box-shadow:inset 0 0 0 1px rgba(192,132,252,.35)}
 .hero-card{padding:30px 24px}.card{padding:26px 22px}
 .g6{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
 .g6 .stat{min-height:120px;padding:20px 16px}
 .g6 .stat b{font-size:32px}
 .hero-card p{font-size:13px;overflow-wrap:anywhere}
 .stat::after{animation:none}
 .stat::before{animation:none}
 .hero-card.silk::after{animation:none}
 .silk{animation:none}
 .silk::before{animation:none}
 .hero-card h3{animation:heroReveal 1s .1s cubic-bezier(.22,.61,.36,1) both}
 .hero-card h3::after{animation:none}
 .authhero h1{animation:heroReveal 1.05s cubic-bezier(.22,.61,.36,1) both}
 .brandline b{animation:nameReveal .9s cubic-bezier(.22,.61,.36,1) both}
 .bottomnav{backdrop-filter:none}
 .blob{display:none}
 body::before{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;background:radial-gradient(70% 45% at 12% 0%,rgba(124,58,237,.16),transparent 62%),radial-gradient(55% 40% at 92% 6%,rgba(45,212,191,.10),transparent 62%)}
 .silk::before,.hero-card.silk::before{filter:none}
 .hero-card h3{filter:drop-shadow(0 2px 0 rgba(124,58,237,.45))}
 .hero-namewrap::before{animation:none}
 .hosp-mono{animation:none;backdrop-filter:none}
 .hchip{backdrop-filter:none}
 .marquee{display:none}
 .stat::after{mask-image:none;-webkit-mask-image:none;background:radial-gradient(130% 120% at 92% 0%,transparent 0%,rgba(13,13,16,.55) 42%,#0D0D10 78%),radial-gradient(var(--dotA) 1.15px,transparent 1.7px),radial-gradient(var(--dotB) 1px,transparent 1.55px);background-size:auto,13px 13px,22px 22px}
 .hero-card{box-shadow:inset 0 1px 0 rgba(255,255,255,.10),0 12px 28px rgba(0,0,0,.4)}
 .stat,.hero-card,.card{will-change:transform}
}
.qstat{transition:border-color .35s,transform .35s}
.qstat:hover{border-color:rgba(168,85,247,.4);transform:translateY(-3px)}
.vitem{transition:border-color .35s,transform .35s}
.vitem:hover{border-color:rgba(168,85,247,.4);transform:translateY(-3px)}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track{background:#0A0A0D}
::-webkit-scrollbar-thumb{background:#2A2A31;border-radius:8px;border:2px solid #0A0A0D}
::-webkit-scrollbar-thumb:hover{background:#4B2A6B}
.hero-card h3{background:linear-gradient(92deg,#F5F3FF 0%,#D8B4FE 35%,#5EEAD4 70%,#F5F3FF 100%);background-size:200% 100%;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;color:transparent;animation:heroReveal 1s .1s cubic-bezier(.22,.61,.36,1) both,nameFlow 8s ease-in-out 1.2s infinite}
/* ===== Premium dashboard: 3D hospital name + animated dot stat cards ===== */
@keyframes dotDrift{0%{background-position:0 0,0 0}100%{background-position:52px 26px,-44px 44px}}
@keyframes dotHue{0%{filter:hue-rotate(0deg)}50%{filter:hue-rotate(38deg)}100%{filter:hue-rotate(0deg)}}
@keyframes washPulse{0%,100%{opacity:.5}50%{opacity:1}}
.stat{--dotA:rgba(192,132,252,.55);--dotB:rgba(94,234,212,.4);--wash:rgba(168,85,247,.16)}
.s-teal{--dotA:rgba(45,212,191,.6);--dotB:rgba(94,234,212,.35);--wash:rgba(45,212,191,.14)}
.s-blue{--dotA:rgba(147,197,253,.55);--dotB:rgba(96,165,250,.35);--wash:rgba(96,165,250,.13)}
.s-cyan{--dotA:rgba(103,232,249,.55);--dotB:rgba(45,212,191,.35);--wash:rgba(103,232,249,.12)}
.s-orange{--dotA:rgba(251,191,36,.5);--dotB:rgba(251,146,60,.32);--wash:rgba(251,191,36,.11)}
.s-violet{--dotA:rgba(192,132,252,.6);--dotB:rgba(168,85,247,.38);--wash:rgba(168,85,247,.16)}
.s-pink{--dotA:rgba(251,113,133,.55);--dotB:rgba(244,114,182,.32);--wash:rgba(251,113,133,.12)}
.stat::before{content:"";position:absolute;inset:0;z-index:0;background:radial-gradient(120% 90% at 88% 0%,var(--wash),transparent 55%);pointer-events:none;animation:washPulse 9s ease-in-out infinite}
.stat::after{background:radial-gradient(var(--dotA) 1.15px,transparent 1.7px),radial-gradient(var(--dotB) 1px,transparent 1.55px);background-size:13px 13px,22px 22px;opacity:.34;mask-image:radial-gradient(130% 120% at 92% 0%,#000 0%,rgba(0,0,0,.55) 42%,transparent 78%);-webkit-mask-image:radial-gradient(130% 120% at 92% 0%,#000 0%,rgba(0,0,0,.55) 42%,transparent 78%);transition:opacity .45s;animation:dotDrift 26s linear infinite,dotHue 16s ease-in-out infinite}
.stat:hover::after{opacity:.58}
.grid>.stat:nth-child(2)::after{animation-delay:-6s,-4s}.grid>.stat:nth-child(3)::after{animation-delay:-12s,-8s}.grid>.stat:nth-child(4)::after{animation-delay:-3s,-11s}.grid>.stat:nth-child(5)::after{animation-delay:-17s,-6s}.grid>.stat:nth-child(6)::after{animation-delay:-9s,-14s}
.grid>.stat:nth-child(2)::before{animation-delay:-2s}.grid>.stat:nth-child(3)::before{animation-delay:-4s}.grid>.stat:nth-child(4)::before{animation-delay:-6s}.grid>.stat:nth-child(5)::before{animation-delay:-3s}.grid>.stat:nth-child(6)::before{animation-delay:-7s}
.stat-num{z-index:1}
.hero-card{box-shadow:inset 0 1px 0 rgba(255,255,255,.10),inset 0 -40px 80px rgba(0,0,0,.28),0 24px 60px rgba(0,0,0,.45),0 0 44px rgba(124,58,237,.14);border-color:rgba(168,85,247,.28)}
.hero-card.silk{background:
 radial-gradient(120% 95% at 10% 0%,rgba(196,141,255,.72) 0%,rgba(124,58,237,.4) 34%,transparent 64%),
 radial-gradient(115% 105% at 90% 18%,rgba(45,212,191,.48) 0%,rgba(13,148,136,.24) 44%,transparent 70%),
 radial-gradient(95% 95% at 58% 108%,rgba(219,39,119,.3) 0%,transparent 56%),
 radial-gradient(85% 85% at 72% 92%,rgba(59,130,246,.3) 0%,transparent 62%),
 linear-gradient(145deg,#221038 0%,#0B0B14 46%,#052A24 100%);
 background-size:170% 170%,170% 170%,170% 170%,170% 170%,220% 220%;animation:silkFlow 22s ease-in-out infinite}
.hero-card.silk::before{width:86%;height:78%;left:4%;top:8%;background:radial-gradient(closest-side,rgba(216,180,254,.42),rgba(45,212,191,.2) 55%,transparent 78%);filter:blur(36px);animation:glowDrift 18s ease-in-out infinite}
body.glfx .hero-card.silk::before,body.glfx .hero-card.silk::after{display:block}
.hero-card.silk::after{background:radial-gradient(rgba(233,213,255,.6) 1px,transparent 1.5px),radial-gradient(rgba(94,234,212,.45) 1px,transparent 1.5px);background-size:15px 15px,26px 26px;opacity:.16;mask-image:linear-gradient(120deg,#000 0%,rgba(0,0,0,.5) 45%,transparent 80%);-webkit-mask-image:linear-gradient(120deg,#000 0%,rgba(0,0,0,.5) 45%,transparent 80%);animation:dotDrift 34s linear infinite}
.hero-card h3{font-size:clamp(34px,3.8vw,56px);font-weight:520;letter-spacing:-.02em;background:linear-gradient(92deg,#FFFFFF 0%,#F5F3FF 18%,#D8B4FE 38%,#A78BFA 55%,#5EEAD4 78%,#FFFFFF 100%);background-size:200% 100%;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;color:transparent;filter:drop-shadow(0 1px 0 rgba(255,255,255,.22)) drop-shadow(0 2px 0 rgba(124,58,237,.45)) drop-shadow(0 4px 2px rgba(0,0,0,.38)) drop-shadow(0 12px 26px rgba(124,58,237,.38));animation:heroReveal 1s .1s cubic-bezier(.22,.61,.36,1) both,nameFlow 8s ease-in-out 1.2s infinite}
/* ===== Hospital name hero: monogram + 3D shine name + address chips ===== */
.hero-namewrap{display:flex;align-items:center;gap:24px;position:relative;z-index:1;margin-top:8px;min-width:0}
.hero-namewrap::before{content:"";position:absolute;left:-30px;top:50%;width:70%;height:230%;transform:translateY(-50%);background:radial-gradient(closest-side,rgba(196,141,255,.34),rgba(45,212,191,.14) 55%,transparent 78%);filter:blur(30px);pointer-events:none;animation:nameGlow 9s ease-in-out infinite;z-index:-1}
@keyframes nameGlow{0%,100%{opacity:.55;transform:translateY(-50%) scale(1)}50%{opacity:.95;transform:translateY(-50%) scale(1.14)}}
.hosp-mono{flex:0 0 auto;width:88px;height:88px;border-radius:24px;display:grid;place-items:center;background:linear-gradient(150deg,rgba(255,255,255,.14),rgba(255,255,255,.03) 55%,rgba(45,212,191,.10));border:1px solid rgba(255,255,255,.28);box-shadow:inset 0 1px 0 rgba(255,255,255,.35),inset 0 -14px 26px rgba(0,0,0,.28),0 0 0 5px rgba(168,85,247,.10),0 14px 34px rgba(0,0,0,.42),0 0 34px rgba(124,58,237,.30);backdrop-filter:blur(10px);animation:monoGlow 6s ease-in-out infinite;position:relative;z-index:1}
@keyframes monoGlow{0%,100%{transform:translateY(0);box-shadow:inset 0 1px 0 rgba(255,255,255,.35),inset 0 -14px 26px rgba(0,0,0,.28),0 0 0 5px rgba(168,85,247,.10),0 14px 34px rgba(0,0,0,.42),0 0 30px rgba(124,58,237,.28)}50%{transform:translateY(-3px);box-shadow:inset 0 1px 0 rgba(255,255,255,.4),inset 0 -14px 26px rgba(0,0,0,.28),0 0 0 6px rgba(94,234,212,.14),0 18px 38px rgba(0,0,0,.42),0 0 46px rgba(45,212,191,.34)}}
.hosp-mono span{font-family:var(--serif);font-size:34px;font-weight:600;letter-spacing:.04em;line-height:1;background:linear-gradient(140deg,#FFFFFF 0%,#E9D5FF 34%,#C084FC 58%,#5EEAD4 100%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;color:transparent;filter:drop-shadow(0 2px 6px rgba(0,0,0,.45))}
.hero-card h3{font-family:var(--serif);font-size:clamp(42px,4.8vw,72px);font-weight:560;letter-spacing:-.012em;line-height:1.08;min-width:0;overflow-wrap:anywhere}
.hero-card h3::after{content:attr(data-text);position:absolute;inset:0;background:linear-gradient(105deg,transparent 40%,rgba(255,255,255,.9) 50%,transparent 60%);background-size:260% 100%;background-position:130% 0;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;color:transparent;pointer-events:none;animation:shineSweep 7.5s ease-in-out 2.2s infinite}
@keyframes shineSweep{0%{background-position:130% 0}45%{background-position:-130% 0}100%{background-position:-130% 0}}
.hero-rule{height:2px;width:min(440px,72%);margin:20px 0 2px;border-radius:2px;background:linear-gradient(90deg,#A855F7,#5EEAD4 55%,transparent);box-shadow:0 0 14px rgba(168,85,247,.5);position:relative;z-index:1;opacity:.9}
.hero-chips{display:flex;flex-wrap:wrap;gap:10px;margin-top:18px;position:relative;z-index:1;max-width:100%}
.hchip{display:inline-flex;align-items:center;gap:8px;padding:9px 16px;border-radius:999px;background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.18);box-shadow:inset 0 1px 0 rgba(255,255,255,.14),0 6px 18px rgba(0,0,0,.25);backdrop-filter:blur(9px);color:#F1F1F6;font-size:13.5px;line-height:1.35;max-width:100%}
.hchip svg{color:#5EEAD4;flex:0 0 auto}
.hchip>span{overflow-wrap:anywhere;min-width:0}
.hchip .hid{font-family:ui-monospace,"Cascadia Mono",Consolas,monospace;letter-spacing:.16em;text-transform:uppercase;font-size:12.5px;color:#E9D5FF}
.hero-tag{margin-top:18px}
@media(max-width:900px){
 .hero-namewrap{gap:14px}
 .hosp-mono{width:60px;height:60px;border-radius:17px}
 .hosp-mono span{font-size:23px}
 .hero-card h3{font-size:clamp(30px,9.5vw,42px)}
 .hero-rule{width:64%;margin-top:14px}
 .hero-chips{gap:8px;margin-top:14px}
 .hchip{font-size:12.5px;padding:8px 12px}
 .hchip .hid{font-size:11.5px}
}
@media (prefers-reduced-motion:reduce){
 *,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}
}

/* ===== Login page: password eye, create button, success ===== */
.pwwrap{position:relative}
.pwwrap input{padding-right:46px}
.pweye{position:absolute;right:8px;top:50%;transform:translateY(-50%);background:none;border:0;cursor:pointer;color:#a5b4fc;padding:6px;display:flex;align-items:center;opacity:.85}
.pweye:hover{opacity:1}
.createbtn{width:100%;margin-top:18px;background:linear-gradient(92deg,var(--violet),var(--teal2));box-shadow:0 10px 30px rgba(138,59,195,.28);color:#fff;font-weight:650}
.createbox{animation:fadeUp .35s ease}
.regsuccess{text-align:center;padding:26px 18px;border:1px solid rgba(52,211,153,.35);background:linear-gradient(180deg,rgba(52,211,153,.07),var(--panel));border-radius:22px;margin-top:18px;animation:fadeUp .35s ease}
.regsuccess h3{color:#6ee7b7;font-size:20px;margin:12px 0 4px}
.rscheck{width:58px;height:58px;margin:0 auto;border-radius:50%;background:linear-gradient(135deg,#34d399,var(--teal2));box-shadow:0 8px 24px rgba(14,165,164,.35);display:flex;align-items:center;justify-content:center}
.rsid{font-size:14.5px;margin:8px 0 16px}
.rsid b{color:#fbbf24}
.regsuccess .btn{max-width:320px;margin:0 auto}
@keyframes fadeUp{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}

/* ===== Login left panel: behta hua rang (Comn Studio style) ===== */
#authFlow{position:absolute;inset:0;width:100%;height:100%;z-index:0;pointer-events:none}

/* ===== v5 wapas + profit/worklist (login ke baad hi; default dark same) ===== */
.topbar{display:flex;gap:14px;align-items:flex-start;justify-content:space-between;margin:0 0 26px;position:relative;z-index:40}
.gsearch{position:relative;flex:1;min-width:0;max-width:560px}
.gsearch input{margin:0}
.gresults{position:absolute;left:0;right:0;top:calc(100% + 8px);background:var(--panel);border:1px solid var(--line2);border-radius:16px;box-shadow:0 24px 60px rgba(0,0,0,.5);overflow:hidden;z-index:80}
.gresults button{display:flex;gap:10px;align-items:center;width:100%;text-align:left;background:transparent;border:0;border-bottom:1px solid var(--line);color:var(--ink);padding:13px 16px;cursor:pointer;font-family:var(--sans);font-size:15px}
.gresults button:last-child{border-bottom:0}
.gresults button:hover{background:rgba(168,85,247,.12)}
.themebtn{flex:0 0 auto;width:48px;height:48px;border-radius:50%;border:1px solid var(--line2);background:var(--panel);color:var(--ink);cursor:pointer;font-size:20px;display:grid;place-items:center}
.hosp-logo{width:100%;height:100%;object-fit:cover;border-radius:inherit;display:block}
.side-logo{width:44px;height:44px;border-radius:12px;object-fit:cover;flex:0 0 auto;border:1px solid var(--line2)}
.workrow{display:flex;gap:10px;align-items:center;justify-content:space-between;padding:12px 0;border-bottom:1px solid var(--line);flex-wrap:wrap}
.workrow:last-child{border-bottom:0}
.reportgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px;margin-top:8px}
.reportcell{background:var(--panel2);border:1px solid var(--line);border-radius:16px;padding:18px}
.reportcell b{display:block;font-size:30px;line-height:1.1}
.reportcell span{color:var(--muted);font-size:12px;letter-spacing:.1em;text-transform:uppercase;font-weight:650}
@keyframes shimmer{0%{background-position:200% 0}100%{background-position:-200% 0}}
.skeleton{color:transparent!important;border-radius:10px;background:linear-gradient(90deg,rgba(255,255,255,.06) 25%,rgba(255,255,255,.16) 50%,rgba(255,255,255,.06) 75%);background-size:200% 100%;animation:shimmer 1.2s infinite;min-width:54px}
.printonly{display:none}
body.light.inapp{--bg:#F5F6FA;--panel:#FFFFFF;--panel2:#F0F2F8;--line:#E1E5F0;--line2:#C9D1E3;--ink:#171923;--muted:#565E73;--faint:#7A8199;background:#F5F6FA}
body.light.inapp .blob{opacity:.14}
body.light.inapp .side{background:#FFFFFF;border-right-color:var(--line)}
body.light.inapp .side h2{background:linear-gradient(92deg,#3B0764,#7C3AED 55%,#0F766E);-webkit-background-clip:text;background-clip:text}
body.light.inapp .navbtn:hover{background:rgba(124,58,237,.06)}
body.light.inapp .navbtn.on{color:#6D28D9;background:linear-gradient(90deg,rgba(124,58,237,.14),rgba(13,148,136,.06) 70%,transparent)}
body.light.inapp .glass,body.light.inapp .card,body.light.inapp .stat,body.light.inapp .pcard,body.light.inapp .plist-panel,body.light.inapp .placeholder{box-shadow:0 10px 34px rgba(30,35,70,.08)}
body.light.inapp .btn.alt{color:var(--ink)}
body.light.inapp .btn.alt:hover{color:#6D28D9}
body.light.inapp .badge{color:#6D28D9}
body.light.inapp .badge.green{color:#0F766E}
body.light.inapp .badge.red{color:#B91C1C}
body.light.inapp .badge.amber{color:#B45309}
body.light.inapp .badge.grey{color:var(--muted);background:rgba(20,24,40,.05)}
body.light.inapp .titem{border-bottom-color:var(--line)}
body.light.inapp .titem:before{background:#fff}
body.light.inapp .modal{background:#fff;color:var(--ink)}
body.light.inapp .modal-bg{background:rgba(30,35,70,.45)}
body.light.inapp .bottomnav{background:rgba(255,255,255,.96)}
body.light.inapp .bottomnav button.on{color:#6D28D9}
body.light.inapp .prow:hover{background:rgba(124,58,237,.05)}
body.light.inapp .hero-card{color:#fff}
body.light.inapp .hero-card p{color:#EDE9FE}
body.light.inapp .eyebrow.violet{color:#E9D5FF}
body.light.inapp .gresults{box-shadow:0 24px 60px rgba(30,35,70,.22)}
body.light.inapp .skeleton{background:linear-gradient(90deg,rgba(20,24,40,.07) 25%,rgba(20,24,40,.16) 50%,rgba(20,24,40,.07) 75%);background-size:200% 100%}
body.light.inapp .sidetoggle{background:#fff;color:#6D28D9}
@media(max-width:900px){.topbar{margin-bottom:18px}.gsearch{max-width:none}.main{padding-top:26px}}

/* ===== Reel-style dashboard additions (dark premium, same places) ===== */
.welcome-line{font-size:15px;font-weight:650;letter-spacing:.01em;color:#EDE9FE;margin:10px 0 2px;position:relative;z-index:1}
.top-actions{display:flex;gap:10px;align-items:center;flex:0 0 auto}
.bellbtn{position:relative;width:48px;height:48px;border-radius:50%;border:1px solid var(--line2);background:var(--panel);color:var(--ink);cursor:pointer;display:grid;place-items:center}
.bellbtn .bellbadge{position:absolute;top:6px;right:6px;min-width:18px;height:18px;border-radius:999px;background:#F43F5E;color:#fff;font-size:11px;font-weight:800;display:grid;place-items:center;padding:0 4px}
.avatarbtn{width:48px;height:48px;border-radius:50%;border:0;cursor:pointer;color:#fff;font-weight:800;font-size:17px;background:linear-gradient(145deg,#7C3AED,#0D9488);display:grid;place-items:center}
.stat-icon{position:relative;z-index:1;width:42px;height:42px;border-radius:13px;display:grid;place-items:center;margin-bottom:14px;background:rgba(168,85,247,.16);color:#C084FC}
.s-teal .stat-icon{background:rgba(45,212,191,.14);color:#5EEAD4}
.s-blue .stat-icon{background:rgba(96,165,250,.14);color:#93C5FD}
.s-cyan .stat-icon{background:rgba(103,232,249,.12);color:#67E8F9}
.s-orange .stat-icon{background:rgba(251,191,36,.13);color:#FBBF24}
.s-pink .stat-icon{background:rgba(244,63,94,.14);color:#FB7185}
.stat .trend{position:relative;z-index:1;margin-top:7px;font-size:12px;font-weight:650;letter-spacing:.01em;text-transform:none;color:var(--muted)}
.stat .trend b{display:inline;font-size:12px;color:#34D399}
.stat .trend.down b{color:#FB7185}
.stat .trend.flat b{color:var(--muted)}
.dash-charts{display:grid;grid-template-columns:2fr 1fr;gap:28px;margin:28px 0}
.dash-charts .card{margin:0}
.chart-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.chart-pill{flex:0 0 auto;font-size:11px;font-weight:750;letter-spacing:.08em;text-transform:uppercase;color:#C084FC;background:rgba(168,85,247,.16);border-radius:999px;padding:6px 12px}
canvas.vchart{width:100%;height:230px;display:block}
.donut-wrap{display:flex;flex-direction:column;align-items:center;gap:16px}
canvas.donut{width:190px;height:190px;display:block}
.donut-legend{width:100%;display:grid;gap:9px;font-size:14px}
.donut-legend div{display:flex;align-items:center;gap:9px}
.donut-legend i{width:11px;height:11px;border-radius:50%;flex:0 0 auto}
.donut-legend b{margin-left:auto;font-size:15px}
body.light.inapp .welcome-line{color:#EDE9FE}
body.light.inapp .stat .trend b{color:#0F766E}
body.light.inapp .stat .trend.down b{color:#BE123C}
body.light.inapp .chart-pill{color:#6D28D9;background:rgba(124,58,237,.12)}
@media(max-width:900px){
 .dash-charts{grid-template-columns:1fr;gap:16px;margin:16px 0}
 canvas.vchart{height:190px}
 .stat-icon{width:36px;height:36px;margin-bottom:10px}
 .bellbtn,.avatarbtn{width:44px;height:44px}
}
@media(hover:none){.stat:hover,.glass.card:hover{transform:none}}
@media print{
 body{background:#fff!important;color:#000!important}
 .side,.bottomnav,.topbar,.marquee,.blob,.btn,.ptabs,.sidetoggle,#callModalRoot{display:none!important}
 .shell{display:block}.main{padding:0;max-width:none}
 .glass,.card,.stat,.hero-card{background:#fff!important;color:#000!important;border:1px solid #ccc!important;box-shadow:none!important;animation:none!important}
 .hero-card p,.muted{color:#333!important}
 .page{animation:none!important}
 body.printing-today .page{display:none!important}
 body.printing-today #page-dashboard{display:block!important}
 body.printing-today #page-dashboard .grid.g6,body.printing-today #page-dashboard .grid.g2{display:none!important}
 body.printing-patient .page{display:none!important}
 body.printing-patient #page-patients{display:block!important}
 body.printing-patient .plist-panel,body.printing-patient .pagehead{display:none!important}
 body.printing-patient .split{display:block}
 .printonly{display:block!important}
 a{color:#000}
}

</style></head><body>
<div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div><div class="blob b4"></div>

<!-- ================= AUTH ================= -->
<div id="authView" class="authwrap">
 <div class="authsplit">
  <div class="authhero silk">
   <canvas id="authFlow" class="flowcv"></canvas>
   <div class="brandline"><div class="logo-badge"><svg width="30" height="30" viewBox="0 0 24 24" fill="none"><path d="M12 21s-7.5-4.9-9.7-9.2C.7 8.6 2.6 5 6.1 5c2 0 3.4 1.1 4.2 2.4l1.7 2.6 1.7-2.6C14.5 6.1 15.9 5 17.9 5c3.5 0 5.4 3.6 3.8 6.8C19.5 16.1 12 21 12 21z" fill="#fff"/><path d="M4 12h4l2-4 3 7 2-3h5" stroke="#0B3B36" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
   <div><b>Voice AI Care</b><small>Care, on time</small></div></div>
   <div>
    <span class="eyebrow violet">Patient care coordination</span>
    <h1>Care that reaches every patient, on time.</h1>
    <div class="tagline-mask"><div class="tagline" id="tagline">Medicine reminders, without the phone tag.</div></div>
   </div>
   <p class="sig">“A helper for your staff — never a burden.”</p>
  </div>
  <div class="authside">
   <div class="authcard">
    <span class="eyebrow" id="authEyebrow">Welcome back</span>
    <h2 id="authTitle">Login to your hospital</h2>
    <p class="sub" id="authSub">Doctor and staff have separate logins. Staff never needs the doctor password.</p>
  <div class="err" id="authErr"></div><div class="ok" id="authOk"></div>
  <div class="loginrow">
   <div class="loginpanel" id="doctorPanel">
    <span class="eyebrow">Doctor</span><h3>Doctor Login</h3>
    <div id="authDoctor">
      <label>Hospital ID (small letters)</label><input id="d_hid" placeholder="yourhospital">
      <label>Password</label><div class="pwwrap"><input id="d_pw" type="password"><button type="button" class="pweye" onclick="togglePw('d_pw',this)" aria-label="Show password"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg></button></div>
      <button class="btn" onclick="doctorLogin()">Login as Doctor</button>
      <p class="muted small" style="margin-top:14px"><a href="#" onclick="showAuth('forgot');return false" style="color:#C084FC;font-weight:650">Forgot Password?</a></p>
      <p class="muted small" id="newHospitalHint" style="margin-top:8px">New hospital? <a href="#" onclick="showAuth('register');return false" style="color:#C084FC;font-weight:650">Create account below</a></p>
    </div>
    <div id="authForgot" class="hidden">
      <p class="muted small" style="margin:0 0 10px">Enter your Gmail, mobile number or Hospital ID. If WhatsApp/SMS is connected, a 6-digit OTP will be sent on WhatsApp/SMS to the hospital mobile.</p>
      <label>Gmail / Mobile Number (or Hospital ID)</label><input id="f_id">
      <button class="btn alt" onclick="forgotReq()">Send OTP</button>
      <div class="ok" id="forgotOtpMsg"></div>
      <label>OTP</label><input id="f_otp" placeholder="6-digit OTP">
      <label>New Password</label><div class="pwwrap"><input id="f_pw" type="password"><button type="button" class="pweye" onclick="togglePw('f_pw',this)" aria-label="Show password"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg></button></div>
      <p class="muted small" style="margin:6px 0 0">Password must have 2 capital letters, 2 small letters, 2 numbers and 2 special characters (like @ # $)</p>
      <button class="btn" onclick="forgotReset()">Set New Password</button>
      <p class="muted small" style="margin-top:14px"><a href="#" onclick="showAuth('doctor');return false" style="color:#C084FC;font-weight:650">← Back to Doctor Login</a></p>
    </div>
   </div>
   <div class="loginpanel" id="staffPanel">
    <span class="eyebrow">Staff</span><h3>Staff Login</h3>
    <div id="authStaff">
      <label>Staff ID (given by the doctor)</label><input id="s_sid" placeholder="e.g. abcxyz01">
      <label>Password</label><div class="pwwrap"><input id="s_pw" type="password"><button type="button" class="pweye" onclick="togglePw('s_pw',this)" aria-label="Show password"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg></button></div>
      <button class="btn" onclick="staffLogin()">Login as Staff</button>
      <p class="muted small" style="margin-top:14px">Your Staff ID + password are created by the doctor.</p>
    </div>
   </div>
  </div>
  <button class="btn createbtn" id="createOpenBtn" onclick="openCreate()">Create Account</button>
  <p class="muted small" style="text-align:center;margin:8px 0 0">New hospital? Create your account first, then login.</p>
  <div class="createbox hidden" id="createBox">
   <span class="eyebrow">New Hospital?</span><h3>Create Account</h3>
   <div id="authRegister">
    <div class="cgrid">
     <div><label>Hospital / Clinic Name</label><input id="r_name"></div>
     <div><label>Address</label><input id="r_address"></div>
     <div><label>Unique Hospital ID (small letters)</label><input id="r_hid" placeholder="myclinic"></div>
     <div><label>Mobile</label><input id="r_mobile"></div>
     <div><label>Email</label><input id="r_email"></div>
     <div><label>Password</label><div class="pwwrap"><input id="r_pw" type="password"><button type="button" class="pweye" onclick="togglePw('r_pw',this)" aria-label="Show password"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg></button></div></div>
     <div><label>Confirm Password</label><div class="pwwrap"><input id="r_pw2" type="password"><button type="button" class="pweye" onclick="togglePw('r_pw2',this)" aria-label="Show password"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg></button></div></div>
    </div>
    <p class="muted small" style="margin:6px 0 0">Password must have 2 capital letters, 2 small letters, 2 numbers and 2 special characters (like @ # $)</p>
    <button class="btn" onclick="register()">Create Account</button>
    <p class="muted small" style="margin-top:10px;text-align:center"><a href="#" onclick="closeCreate();return false" style="color:#C084FC;font-weight:650">&larr; Back to Login</a></p>
   </div>
  </div>
  <div class="regsuccess hidden" id="regSuccess">
   <div class="rscheck"><svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg></div>
   <h3>Account Created Successfully</h3>
   <p class="muted" id="regSuccessLine">Your hospital account is ready.</p>
   <p class="rsid">Hospital ID: <b id="regSuccessId"></b></p>
   <button class="btn" onclick="continueLogin()">Continue Login</button>
  </div>
   </div>
  </div>
 </div>
</div>

<!-- ================= APP ================= -->
<div id="appView" class="shell hidden">
 <aside class="side">
  <div class="brand"><img id="sideLogo" class="side-logo hidden" alt="Hospital logo"><div class="logo-badge" id="sideLogoBadge"><svg width="26" height="26" viewBox="0 0 24 24" fill="none"><path d="M12 21s-7.5-4.9-9.7-9.2C.7 8.6 2.6 5 6.1 5c2 0 3.4 1.1 4.2 2.4l1.7 2.6 1.7-2.6C14.5 6.1 15.9 5 17.9 5c3.5 0 5.4 3.6 3.8 6.8C19.5 16.1 12 21 12 21z" fill="#fff"/><path d="M4 12h4l2-4 3 7 2-3h5" stroke="#0f766e" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
  <div><h2>Voice AI Care</h2><small>Care, on time</small></div></div>
  <div id="sideNav"></div>
  <div class="spacer"></div>
  <div class="who" id="sideWho"></div>
  <div class="whoMini" id="sideWhoMini"></div>
  <button class="navbtn hidden" id="installBtn" data-tip="Install App" onclick="installApp()"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>Install App</button>
  <div class="small muted" id="installHint" style="padding:4px 10px">Install as app: browser menu → Add to Home Screen</div>
  <button class="navbtn" data-tip="Logout" onclick="logout()"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/></svg>Logout</button>
  <button class="sidetoggle" id="sideToggle" onclick="toggleSide()" aria-label="Collapse menu" title="Collapse / expand menu"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg></button>
 </aside>


 <main class="main">
  <div class="topbar">
    <div class="gsearch">
      <input id="globalSearch" placeholder="Search patient — name, ID or mobile (Ctrl+K)" autocomplete="off">
      <div id="globalResults" class="gresults hidden"></div>
    </div>
    <div class="top-actions"><button class="bellbtn" onclick="showPage('alerts')" title="Alerts" aria-label="Alerts"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg><span class="bellbadge hidden" id="bellBadge">0</span></button><button class="themebtn" id="themeBtn" onclick="toggleTheme()" title="Light / dark theme" aria-label="Light or dark theme">☀</button><button class="avatarbtn" id="topAvatar" onclick="showPage('settings')" title="Hospital profile" aria-label="Hospital profile">H</button></div>
  </div>
  <!-- DASHBOARD -->
  <section id="page-dashboard" class="page">
    <div class="hero-card silk"><span class="eyebrow violet" style="position:relative;z-index:1">Dashboard · Today</span><div class="welcome-line">Welcome back 👋</div><div class="hero-namewrap"><div class="hosp-mono" aria-hidden="true"><img id="hospLogo" class="hosp-logo hidden" alt="Hospital logo"><span id="hospMonoTxt">H</span></div><h3 id="hospName">Hospital</h3></div><div class="hero-rule"></div><div class="hero-chips" id="hospChips"></div><p class="small hero-tag" style="opacity:.9">Today at a glance — WhatsApp/SMS messages, follow-ups and alerts.</p></div>
    <div class="marquee"><div class="marquee-track">Medicine Reminders &nbsp;·&nbsp; Follow-up Care &nbsp;·&nbsp; Report Alerts &nbsp;·&nbsp; WhatsApp/SMS Reminders &nbsp;·&nbsp; Red Alerts Only When Needed &nbsp;·&nbsp; Medicine Reminders &nbsp;·&nbsp; Follow-up Care &nbsp;·&nbsp; Report Alerts &nbsp;·&nbsp; WhatsApp/SMS Reminders &nbsp;·&nbsp; Red Alerts Only When Needed &nbsp;·&nbsp;</div></div>
    <div class="grid g6" style="margin-top:18px">
      <div class="stat s-teal clickable" title="Open Patients" onclick="showPage('patients')"><i class="stat-num">01</i><span class="stat-icon"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/></svg></span><b id="stPatients">0</b><span>Total Patients</span><div class="trend" id="trendPatients"></div></div>
      <div class="stat s-blue clickable" title="Open Messages" onclick="showPage('messages')"><i class="stat-num">02</i><span class="stat-icon"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13M22 2l-7 20-4-9-9-4 20-7z"/></svg></span><b id="stMsg">0</b><span>Messages Today</span><div class="trend" id="trendMsg"></div></div>
      <div class="stat s-cyan clickable" title="Open Messages" onclick="showPage('messages')"><i class="stat-num">03</i><span class="stat-icon"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg></span><b id="stReplies">0</b><span>Patient Replies Today</span><div class="trend" id="trendReplies"></div></div>
      <div class="stat s-orange clickable" title="Open Patients" onclick="showPage('patients')"><i class="stat-num">04</i><span class="stat-icon"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg></span><b id="stFu">0</b><span>Follow-ups Today</span><div class="trend" id="trendFu"></div></div>
      <div class="stat s-pink clickable" title="Open Alerts" onclick="showPage('alerts')"><i class="stat-num">05</i><span class="stat-icon"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg></span><b id="stAlert">0</b><span>Active Red Alerts</span><div class="trend" id="trendAlert"></div></div>
    </div>
    <div class="dash-charts">
      <div class="glass card"><div class="chart-head"><div><span class="eyebrow">This Week</span><h3 style="margin-bottom:4px">Patient Visits</h3><p class="muted small" style="margin:0">Follow-up visits (Aaya) — last 7 days</p></div><span class="chart-pill">This Week</span></div><canvas class="vchart" id="visitsCanvas" width="720" height="260"></canvas></div>
      <div class="glass card"><div class="chart-head"><div><span class="eyebrow">This Month</span><h3 style="margin-bottom:4px">Follow-up Status</h3><p class="muted small" style="margin:0">Aaya / nahi aaya / pending</p></div></div><div class="donut-wrap"><canvas class="donut" id="donutCanvas" width="220" height="220"></canvas><div class="donut-legend" id="donutLegend"></div></div></div>
    </div>
    <div class="glass card"><span class="eyebrow">Aaj Ka Kaam</span><h3>Today's Work</h3>
      <h4>Follow-up Today</h4><div id="todayFuList">—</div>
      <h4>Overdue Follow-up (date nikal gayi)</h4><div id="overdueFuList">—</div>
      <h4>Recent Reports</h4><div id="recentReports">—</div>
      <button class="btn small alt" onclick="printToday()">Print Today's List</button>
    </div>
    <div class="glass card"><span class="eyebrow">This Month</span><h3>Monthly Report — clinic ko fayda</h3>
      <div class="reportgrid" id="monthlyReport">—</div>
      <p class="muted small">Follow-up aaya / nahi aaya is mahine ke visit record se gina jata hai — har mark ek alag visit hai, purana mit-ta nahi. Due = is mahine hue visit + is mahine due pending follow-up. Simulated messages alag dikhte hain — real nahi gine jate.</p>
      <a class="btn small alt" href="/api/export/patients.csv">Download Patients (Excel/CSV)</a>
    </div>
    <div class="glass card"><span class="eyebrow">Today's List</span><h3>Messages Going Today</h3><div class="timeline" id="todayMsgs">—</div></div>
    <div class="grid g2">
      <div class="glass card"><span class="eyebrow">Needs Attention</span><h3>Recent Red Alerts</h3><div id="alertList">No alerts.</div><button class="btn small alt" onclick="showPage('alerts')">Open Alerts Page</button></div>
      <div class="glass card"><span class="eyebrow">This Week</span><h3>Messages — Last 7 Days</h3><canvas class="chart" id="chartCanvas" width="640" height="220"></canvas><p class="muted small">How many messages were created each day.</p></div>
    </div>
    <div class="glass card"><span class="eyebrow">Quiet Record</span><h3>Saved Summaries (no action needed)</h3><div id="summaryList">—</div></div>
  </section>

  <!-- PATIENTS (split view: list left, details right — details show on click) -->
  <section id="page-patients" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">Patients</span><h2>Patients</h2><p>Patient list on the left. Click any patient — full details open on the right.</p></div>
    <div id="addPatBtnWrap"><a class="btn alt" id="exportCsvBtn" href="/api/export/patients.csv">Download Excel/CSV</a><button class="btn alt" onclick="toggleImport()">Import Patients</button><button class="btn green" onclick="showPage('addpatient')">+ Add New Patient</button></div></div>
    <div class="glass card hidden" id="importPanel"><h3>Import Patients (Excel/CSV)</h3>
      <p class="muted small">Purane patient ek saath add karein. Pehle template download karke bharein, phir file chunein — pehle <b>preview</b> dikhega (kuch save nahi hoga), confirm karne par hi asal import hoga. Ek baar me max 1000 patient.</p>
      <a class="btn small alt" href="/api/import/template.csv">Download Template CSV</a>
      <div class="fgrid" style="margin-top:10px">
        <div><label>CSV file chunein</label><input type="file" id="importFile" accept=".csv,text/csv"></div>
      </div>
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="importConsent" style="width:auto"> In sab patient ne message ke liye haan kaha hai</label>
      <button class="btn" onclick="previewImport()">Preview Dekho</button>
      <button class="btn green hidden" id="importConfirmBtn" onclick="confirmImport()">Confirm Import</button>
      <div class="ok" id="importOk"></div><div class="err" id="importErr"></div>
      <div id="importResult" class="muted small" style="margin-top:10px"></div>
    </div>
    <div class="split">
      <div class="glass plist-panel" id="patientListPanel">
        <label>Search (Patient ID / Name / Mobile / Disease)</label>
        <input id="searchBox" placeholder="ABC45M or Diabetes" oninput="onPatientSearch()">
        <label id="archivedToggleWrap" style="display:flex;gap:8px;align-items:center;margin:4px 0 10px"><input type="checkbox" id="showArchived" style="width:auto" onchange="loadPatients()"> Show archived patients</label>
        <div class="plist-scroll" id="patientSplitList"></div>
      </div>
      <div class="pdetail-panel" id="patientDetailPanel">
        <div class="placeholder" id="patPlaceholder">
          <div class="ph-icon"><svg width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/></svg></div>
          <span class="eyebrow violet">Patient Details</span>
          <h3>Select a patient from the list to see details</h3>
          <p>Click any patient on the left — their medicine, messages, calls, test results and edit options will open here.</p>
        </div>
        <div id="patDetailWrap" class="hidden">
          <div class="glass card" id="patHeader" style="margin-top:0"></div>
          <div class="ptabs" id="patTabs"></div>
          <div id="patTabBody"></div>
        </div>
      </div>
    </div>
  </section>

  <!-- ADD PATIENT -->
  <section id="page-addpatient" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">New Patient</span><h2>Add New Patient</h2><p>Fill section by section. Patient ID is made automatically.</p></div>
    <button class="btn alt" onclick="showPage('patients')">Back to Patients</button></div>
    <div class="glass card">
      <div class="section-title">Slip Photo</div>
      <label>Slip / Prescription Photo (preview only)</label>
      <input type="file" accept="image/*" onchange="previewSlip(event)"><img id="slipImg" class="preview hidden">
      <p class="muted small">Photo preview only — fill the details manually for now.</p>
      <div class="section-title">Personal Details</div>
      <div class="fgrid">
        <div><label>Name *</label><input id="p_name"></div>
        <div><label>Age *</label><input id="p_age" type="number"></div>
        <div><label>Gender</label><select id="p_gender"><option value="M">Male (M)</option><option value="F">Female (F)</option><option value="O">Other (O)</option></select></div>
        <div><label>Mobile</label><input id="p_mobile"></div>
        <div><label>Language</label><select id="p_lang"><option>Hindi</option><option>Bhojpuri</option><option>Magahi</option></select></div>
        <div><label>Weight (optional)</label><input id="p_weight"></div>
        <div><label>Height (optional)</label><input id="p_height"></div>
        <div><label>Address (optional)</label><input id="p_address"></div>
      </div>
      <div class="section-title">Disease &amp; Medicine</div>
      <div class="fgrid">
        <div><label>Disease (Bimari)</label><input id="p_disease"></div>
        <div><label>Medicine End Date (kab tak)</label><input id="p_medend" type="date"></div>
      </div>
      <label>Medicine Times (time only, up to 3)</label><div id="timesBox" class="fgrid"></div>
      <button class="btn small alt" onclick="addTime()">+ Add medicine time</button>
      <div class="section-title">Follow-up</div>
      <div class="fgrid">
        <div><label>Follow-up — days after (date + 10:00 AM auto)</label><input id="p_days" type="number" value="7" onchange="autoFu()"></div>
        <div><label>Follow-up Date &amp; Time (editable)</label><input id="p_fu" type="datetime-local"></div>
      </div>
      <div class="section-title">Report &amp; Consent</div>
      <label>Report File Name (name only)</label><input id="p_report" placeholder="blood-test.pdf">
      <label><input type="checkbox" id="p_consent" style="width:auto"> Patient agreed to receive AI messages</label><br>
      <div class="err" id="pErr"></div>
      <button class="btn" onclick="savePatient()">Save Patient</button>
    </div>
  </section>

  <!-- MESSAGES -->
  <section id="page-messages" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">Messages</span><h2>Messages</h2><p>WhatsApp is the main channel (default); SMS is also available — channel Settings se chunein. Real message only when provider keys are added in Settings — otherwise clearly Simulated.</p></div></div>
    <div class="glass card"><h3>Compose Message</h3>
      <div class="fgrid">
        <div><label>Patient</label><select id="m_patient"></select></div>
        <div><label>Type</label><select id="m_type" onchange="previewMsg()"><option>Medicine Reminder</option><option>Follow-up</option><option>Report Ready</option><option>Extra Test</option><option>Condition Check</option><option>Custom</option></select></div>
      </div>
      <label>Message Text (preview — edit if you like)</label><textarea id="m_body" rows="3"></textarea>
      <button class="btn" onclick="composeSend()">Send Message</button>
      <div class="ok" id="mOk"></div><div class="err" id="mErr"></div>
    </div>
    <div class="glass card"><h3>Message Log</h3>
      <label>Filter by status</label><select id="m_filter" onchange="loadMsgs()"><option value="">All</option><option>Scheduled</option><option>Sent (Simulated)</option><option>Sent (Real WhatsApp)</option><option>Delivered (Real WhatsApp)</option><option>Failed (Real WhatsApp)</option><option>Sent (Real SMS)</option><option>Delivered (Real SMS)</option><option>Failed (Real SMS)</option><option>Stopped</option></select>
      <div style="overflow-x:auto"><table><thead><tr><th>Status</th><th>Patient</th><th>Type</th><th>Message</th><th>When</th><th>Action</th></tr></thead><tbody id="msgLog"></tbody></table></div>
    </div>
  </section>

  <!-- CALLS -->
  <section id="page-calls" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">Voice Calls</span><h2>Voice Calls</h2><p>Browser voice-call test: the AI speaks in Hindi, the patient answers by mic or typing.</p></div></div>
    <div class="note"><b>Laptop Voice Call Test</b> — this call runs in your browser for testing. Real phone calls to patients need a calling provider (Twilio/Exotel) — add keys in Settings. Use <b>Chrome</b> and allow microphone for voice answers; typing always works.</div>
    <div class="glass card"><h3>AI Voice — Listen</h3>
      <p class="muted small">This is the final AI voice picked by you. Press play and listen — this is exactly how the patient will hear the call. Recordings use sample patient "Ramesh ji", Seva Aspatal.</p>
      <div class="voicegrid">
        <div class="vitem"><b>Final Voice Sample (picked by you)</b><audio controls preload="none" src="/voice/ai_voice_sample.mp3"></audio></div>
        <div class="vitem"><b>Medicine Reminder Call</b><audio controls preload="none" src="/voice/call_medicine.mp3"></audio></div>
        <div class="vitem"><b>Follow-up Call</b><audio controls preload="none" src="/voice/call_followup.mp3"></audio></div>
        <div class="vitem"><b>Report Ready Call</b><audio controls preload="none" src="/voice/call_report.mp3"></audio></div>
        <div class="vitem"><b>Extra Test Call</b><audio controls preload="none" src="/voice/call_test.mp3"></audio></div>
        <div class="vitem"><b>Condition Check Call</b><audio controls preload="none" src="/voice/call_condition.mp3"></audio></div>
      </div>
    </div>
    <div class="glass card"><h3>Start a Call</h3>
      <div class="fgrid">
        <div><label>Patient</label><select id="c_patient"></select></div>
        <div><label>Call Type</label><select id="c_type"><option>Medicine Reminder</option><option>Follow-up</option><option>Report Ready</option><option>Extra Test</option><option>Condition Check</option></select></div>
      </div>
      <button class="btn violet" onclick="startCallFromPage()">Call Patient (Browser Test)</button>
      <button class="btn green" onclick="realCallFromPage()">Real Call (Twilio)</button>
      <p class="muted small">Real Call tabhi chalega jab Settings me calling keys bhare hon aur app public HTTPS link se khula ho. Bina keys ke saaf error aayega — nakli call nahi dikhega. Recording wali awaaz Hindi me hai; live browser script patient ki language (Hindi/Bhojpuri/Magahi) ke hisaab se bolti hai.</p>
      <p class="muted small"><b>Free Link Call:</b> patient page par "Copy Talk Link" ya "Send Talk Link on WhatsApp" dabayein. Patient link khol kar browser me AI se baat karega — call ka paisa nahi lagega. Ye WhatsApp ke andar wali call nahi hai. Default rasta Settings me chuna jata hai, default WhatsApp hai; SMS aur Normal Call bhi rakhe hain.</p>
    </div>
    <div class="glass card"><h3>Call Log</h3><div id="callLog">—</div></div>
  </section>

  <!-- ALERTS -->
  <section id="page-alerts" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">Alerts</span><h2>Red Alerts</h2><p>Only trouble shows here. Mark resolved after the doctor has seen it.</p></div></div>
    <div id="alertPageList">—</div>
  </section>

  <!-- STAFF -->
  <section id="page-staff" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">Staff</span><h2>Staff</h2><p>Doctor only. You create each staff member's Staff ID + password — they login with those. Staff never needs the doctor password.</p></div></div>
    <div class="glass card"><h3>Add Staff</h3>
      <div class="fgrid"><div><label>Staff Name</label><input id="st_name"></div>
      <div><label>Staff ID (small letters/numbers, e.g. abcxyz01)</label><input id="st_sid" placeholder="abcxyz01"></div>
      <div><label>Password (set by you, min 4 characters)</label><input id="st_pw" type="password"></div>
      <div><label>Mobile (optional, contact only)</label><input id="st_mobile"></div>
      <div><label>Role</label><select id="st_role" onchange="staffRoleChanged()"><option>Doctor</option><option>Nurse</option><option>Receptionist</option><option>Pharmacist</option><option>Lab Technician</option><option>Compounder</option><option>Ward Boy</option><option>Manager</option><option>Other</option></select></div>
      <div id="st_role_custom_wrap" class="hidden"><label>Type role</label><input id="st_role_custom" placeholder="e.g. X-Ray Technician" maxlength="40"></div></div>
      <button class="btn" onclick="addStaff()">Add Staff</button></div>
    <div id="staffList" class="grid g3" style="margin-top:16px"></div>
  </section>

  <!-- ACTIVITY -->
  <section id="page-activity" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">Activity</span><h2>Who Did What</h2><p>Every login, patient, message, call and staff change is recorded here.</p></div></div>
    <div class="glass card"><div class="timeline" id="actList">—</div></div>
  </section>

  <!-- SETTINGS -->
  <section id="page-settings" class="page hidden">
    <div class="pagehead"><div><span class="eyebrow">Settings</span><h2>Settings</h2><p>WhatsApp is the main channel; SMS and voice call are also here. Without provider keys, everything stays clearly Simulated.</p></div></div>
    <div class="glass card"><h3>Hospital Profile</h3>
      <div class="fgrid">
        <div><label>Hospital / Clinic Name</label><input id="prof_name"></div>
        <div><label>Address</label><input id="prof_address"></div>
        <div><label>Mobile (doctor alert isi par jayega)</label><input id="prof_mobile"></div>
        <div><label>Email</label><input id="prof_email"></div>
      </div>
      <p class="muted small">Hospital ID: <b id="prof_hid">—</b> — Hospital ID badla nahi ja sakta.</p>
      <button class="btn" onclick="saveProfile()">Save Hospital Profile</button>
      <div class="ok" id="profOk"></div><div class="err" id="profErr"></div>
      <h4>Hospital Logo</h4>
      <p class="muted small">JPG, PNG ya WebP. Photo apne aap 256px chhoti ho jayegi. Logo dashboard aur side menu me dikhega; na ho toh naam ke akshar wala badge dikhega.</p>
      <input type="file" id="logoFile" accept="image/jpeg,image/png,image/webp">
      <button class="btn alt" onclick="uploadLogo()">Upload Logo</button>
      <button class="btn alt" onclick="removeLogo()">Remove Logo</button>
      <div class="ok" id="logoOk"></div><div class="err" id="logoErr"></div>
    </div>
    <div class="glass card"><h3>Default Way to Talk to Patient</h3>
      <p class="muted small">Sab raste rakhe hain — WhatsApp, Free Link Call, SMS aur Normal Call. Yahan sirf default chunein; patient page par default pehle dikhega, baki option bhi wahi rahenge.</p>
      <div class="fgrid">
        <div><label>Default way to talk to patient</label><select id="set_default_talk_channel"><option value="whatsapp">WhatsApp (default)</option><option value="link">Free Link Call</option><option value="sms">SMS</option><option value="call">Normal Call</option></select></div>
      </div>
      <p class="muted small">Free Link Call: patient ko ek link jata hai, link khol kar bada button dabata hai aur browser me AI se baat karta hai — call ka paisa nahi lagta. Ye WhatsApp ke andar wali call nahi hai. Follow-up reminder ke saath link tabhi jayega jab upar Public URL bhara ho aur message free-form channel se jaye; MSG91 template route par link nahi ja sakta.</p>
      <button class="btn" onclick="saveSettings()">Save Settings</button>
    </div>
    <div class="glass card"><h3>Provider Checklist</h3>
      <div id="providerChecklist" class="muted small">Checklist loading…</div>
      <p class="muted small"><b>Salah:</b> WhatsApp main rakho — sabse sasta aur patient wahi padhta hai. SMS aur Call bhi rakhe hain, hataye nahi hain.</p>
      <p class="muted small"><b>Daam ka andaaz:</b> MSG91 WhatsApp lagbhag <b>₹500/mahina per number + Meta utility lagbhag ₹0.115/message</b>; Twilio WhatsApp me Meta charge ke upar lagbhag <b>$0.005/message</b>. SMS me MSG91 lagbhag <b>₹0.16–0.25/message</b> hai (DLT registration alag, lagbhag ₹5,900/saal), jabki Twilio India SMS lagbhag <b>₹7.8/message</b> padta hai — SMS chahiye toh MSG91 salah hai. Real Call ke liye alag Twilio calling keys + paid number lagega.</p>
      <p class="muted small"><b>Steps:</b> 1) Provider account banao (MSG91 ya Twilio). 2) WhatsApp Business number jodo, har type ka template approve karwao, Template Name/SID neeche daalo. 3) SMS chahiye toh DLT registration + sender ID + template ID SMS section me daalo. 4) Call chahiye toh Calling section me keys daalo. 5) Webhook URL Twilio console me daalo taaki patient ke jawab aur delivery status yahan aayein.</p>
    </div>
    <div class="glass card"><h3>WhatsApp Provider (Main)</h3>
      <div class="fgrid">
        <div><label>Message Channel (default WhatsApp)</label><select id="set_message_channel"><option value="whatsapp">WhatsApp (main)</option><option value="sms">SMS</option></select></div>
        <div><label>WhatsApp Provider</label><select id="set_whatsapp_provider"><option value="msg91">MSG91</option><option value="twilio">Twilio</option></select></div>
        <div><label>Per WhatsApp rate ₹ (estimate ke liye, optional)</label><input id="set_rate_whatsapp" placeholder="0.115"></div>
        <div><label>Public URL (optional, jaise https://voiceaicare.duckdns.org)</label><input id="set_call_public_url" placeholder="https://voiceaicare.duckdns.org"></div>
      </div>
      <h4>MSG91 WhatsApp</h4>
      <div class="fgrid">
        <div><label>MSG91 Auth Key</label><input id="set_msg91_auth_key" type="password" placeholder="••••••••"></div>
        <div><label>Integrated WhatsApp Number</label><input id="set_msg91_whatsapp_number" placeholder="919876543210"></div>
        <div><label>Template Language</label><select id="set_msg91_template_language"><option value="hi">Hindi (hi)</option><option value="en">English (en)</option></select></div>
        <div><label>Template Name — Medicine Reminder</label><input id="set_msg91_wa_template_medicine"></div>
        <div><label>Template Name — Follow-up</label><input id="set_msg91_wa_template_followup"></div>
        <div><label>Template Name — Report Ready</label><input id="set_msg91_wa_template_report"></div>
        <div><label>Template Name — Extra Test</label><input id="set_msg91_wa_template_extra_test"></div>
        <div><label>Template Name — Condition Check</label><input id="set_msg91_wa_template_condition"></div>
        <div><label>Template Name — Doctor Alert</label><input id="set_msg91_wa_template_alert"></div>
        <div><label>Template Name — OTP (forgot password)</label><input id="set_msg91_wa_template_otp"></div>
      </div>
      <h4>Twilio WhatsApp</h4>
      <div class="fgrid">
        <div><label>Account SID</label><input id="set_sms_sid" placeholder="ACxxxxxxxx"></div>
        <div><label>Auth Token</label><input id="set_sms_token" type="password" placeholder="••••••••"></div>
        <div><label>WhatsApp From Number</label><input id="set_whatsapp_from" placeholder="+14155238886"></div>
        <div><label>Content Template SID — Medicine (optional)</label><input id="set_twilio_content_medicine"></div>
        <div><label>Content Template SID — Follow-up (optional)</label><input id="set_twilio_content_followup"></div>
        <div><label>Content Template SID — Report Ready (optional)</label><input id="set_twilio_content_report"></div>
        <div><label>Content Template SID — Extra Test (optional)</label><input id="set_twilio_content_extra_test"></div>
        <div><label>Content Template SID — Condition Check (optional)</label><input id="set_twilio_content_condition"></div>
        <div><label>Content Template SID — Doctor Alert (optional)</label><input id="set_twilio_content_alert"></div>
        <div><label>Content Template SID — OTP (optional)</label><input id="set_twilio_content_otp"></div>
      </div>
      <p class="muted small">Template variable: body_1 = patient ka pehla naam (OTP me OTP code), body_2 = hospital ka naam, body_3 = bimari/report/alert jaankari. Twilio par Content Template SID na ho toh aam message jayega, jo sirf patient ke aakhiri message ke 24 ghante ke andar chalega. MSG91 par custom message nahi jata — template wala type hi chalega.</p>
      <button class="btn" onclick="saveSettings()">Save Settings</button>
      <div class="fgrid" style="margin-top:10px"><div><label>Test WhatsApp — send to mobile</label><input id="test_wa_to" placeholder="98xxxxxxxx"></div></div>
      <button class="btn alt" onclick="testWhatsapp()">Send Test WhatsApp</button>
      <div class="ok" id="smsOk"></div><div class="err" id="smsErr"></div>
      <p class="muted small">Keys save hone par chune hue provider se asal WhatsApp jayega aur log me Sent/Delivered/Failed (Real WhatsApp) dikhega. Bina keys ke log honestly Sent (Simulated) kahega. MSG91 ki delivery report MSG91 panel me dikhegi.</p>
      <h4>Patient Reply Webhook (Twilio)</h4>
      <p class="muted small">Patient ke WhatsApp/SMS jawab yahin aayenge. Twilio console me apne number ki <b>Messaging webhook</b> me ye URL daalein, method <b>HTTP POST</b> rakhein:</p>
      <p><b id="webhookUrl">—</b></p>
      <p class="muted small">Jawab serious ho toh red alert + doctor ko chune hue channel (WhatsApp/SMS) par notification jayega. Patient STOP bheje toh messages band, START bheje toh dobara shuru.</p>
    </div>
    <div class="glass card"><h3>SMS Provider</h3>
      <p class="muted small">SMS bhi rakha hai — channel upar se SMS chunne par messages SMS se jayenge. India clinic ke liye MSG91 salah hai (lagbhag ₹0.16–0.25/SMS, DLT registration alag lagbhag ₹5,900/saal); Twilio India SMS lagbhag ₹7.8/SMS padta hai.</p>
      <div class="fgrid">
        <div><label>SMS Provider</label><select id="set_sms_provider"><option value="msg91">MSG91</option><option value="twilio">Twilio</option></select></div>
        <div><label>Per SMS rate ₹ (estimate ke liye, optional)</label><input id="set_rate_sms" placeholder="0.25"></div>
      </div>
      <h4>MSG91 SMS</h4>
      <p class="muted small">Auth Key upar WhatsApp section wala hi lagega (ek hi MSG91 account). Template variable: var1 = patient pehla naam (OTP me code), var2 = hospital naam, var3 = bimari/report/alert jaankari. Custom message MSG91 template se nahi jata.</p>
      <div class="fgrid">
        <div><label>Sender ID (6 akshar DLT header)</label><input id="set_msg91_sender_id" placeholder="SEVAHS"></div>
        <div><label>Template ID — Medicine Reminder</label><input id="set_msg91_template_medicine"></div>
        <div><label>Template ID — Follow-up</label><input id="set_msg91_template_followup"></div>
        <div><label>Template ID — Report Ready</label><input id="set_msg91_template_report"></div>
        <div><label>Template ID — Extra Test</label><input id="set_msg91_template_extra_test"></div>
        <div><label>Template ID — Condition Check</label><input id="set_msg91_template_condition"></div>
        <div><label>Template ID — Doctor Alert</label><input id="set_msg91_template_alert"></div>
        <div><label>Template ID — OTP (forgot password)</label><input id="set_msg91_template_otp"></div>
      </div>
      <h4>Twilio SMS</h4>
      <p class="muted small">Account SID + Auth Token upar Twilio WhatsApp section wale hi lagenge (ek hi Twilio account).</p>
      <div class="fgrid">
        <div><label>SMS From Number</label><input id="set_sms_from" placeholder="+1xxxxxxxxxx"></div>
      </div>
      <button class="btn" onclick="saveSettings()">Save Settings</button>
      <div class="fgrid" style="margin-top:10px"><div><label>Test SMS — send to mobile</label><input id="test_sms_to" placeholder="98xxxxxxxx"></div></div>
      <button class="btn alt" onclick="testSms()">Send Test SMS</button>
      <p class="muted small">Bina keys/template ke test honestly Simulated kahega — nakli Sent nahi dikhega.</p>
    </div>
    <div class="glass card"><h3>Real Phone Calls</h3>
      <p class="muted small">Voice call bhi rakha hai. Real call ke liye paid Twilio account + number chahiye aur app public HTTPS link se khula hona chahiye. Bina keys ke browser voice-call test chalta rahega, nakli call nahi dikhega.</p>
      <div class="fgrid">
        <div><label>Calling Provider</label><input id="set_call_provider" placeholder="Twilio"></div>
        <div><label>Account SID / API Key</label><input id="set_call_sid"></div>
        <div><label>Auth Token</label><input id="set_call_token" type="password" placeholder="••••••••"></div>
        <div><label>From Number (caller number)</label><input id="set_call_from" placeholder="+91xxxxxxxxxx"></div>
        <div><label>Per call minute rate ₹ (estimate ke liye, optional)</label><input id="set_rate_call_minute" placeholder="2"></div>
      </div>
      <button class="btn" onclick="saveSettings()">Save Settings</button>
      <button class="btn alt" onclick="testCall()">Test Calling Settings</button>
      <div class="ok" id="callOk"></div><div class="err" id="callErr"></div>
    </div>
    <div class="glass card"><h3>Server Voice (Optional — Whisper + Piper)</h3>
      <p class="muted small">Free Link Call bina iske bhi chalegi — browser ki awaaz bolegi aur browser hi sunega. Server par Whisper (sunna) aur Piper (bolna) install ho toh yahan command/model daalein, phir talk page server ki awaaz use karegi. Model app ke saath nahi aata; install ke steps README me hain.</p>
      <div class="fgrid">
        <div><label>Whisper Command (optional)</label><input id="set_whisper_command" placeholder="whisper"></div>
        <div><label>Whisper Model (optional, jaise small)</label><input id="set_whisper_model" placeholder="small"></div>
        <div><label>Piper Command (optional)</label><input id="set_piper_command" placeholder="piper"></div>
        <div><label>Piper Hindi Voice Model Path (optional)</label><input id="set_piper_model" placeholder="/home/ubuntu/piper/hi_IN-....onnx"></div>
      </div>
      <p class="muted small" id="voiceToolStatus">Server voice status loading…</p>
      <button class="btn" onclick="saveSettings()">Save Settings</button>
    </div>
    <div class="glass card"><h3>Data Backup</h3>
      <p class="muted small" id="backupStatus">Backup status loading…</p>
      <button class="btn alt" onclick="runBackup()">Create Backup Now</button>
      <a class="btn alt" href="/api/backup/download">Download Latest Backup</a>
      <div class="ok" id="backupOk"></div><div class="err" id="backupErr"></div>
      <p class="muted small">A backup of the database and uploaded report files is created automatically every day. The latest 14 daily backups are kept on the server. <b>Download karke server se alag jagah (apne laptop / Google Drive) rakho</b> — server gaya toh server wala backup bhi jayega.</p>
    </div>
  </section>
 </main>
</div>

<nav class="bottomnav" id="bottomNav"></nav>
<div id="callModalRoot"></div>

<script>
let ME=null, PATIENTS=[], CURPAT=null, CURTAB='overview', SELECTED_ID=null;
const NAV=[
 ['dashboard','Dashboard','M3 12l9-9 9 9M5 10v10h5v-6h4v6h5V10'],
 ['patients','Patients','M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8'],
 ['messages','Messages','M21 11.5a8.4 8.4 0 0 1-9 8.4 8.5 8.5 0 0 1-3.8-.9L3 20l1-5.2a8.4 8.4 0 1 1 17-3.3z'],
 ['calls','Calls','M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.08 4.18 2 2 0 0 1 4.06 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z'],
 ['alerts','Alerts','M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01'],
 ['staff','Staff','M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM19 8v6M22 11h-6'],
 ['activity','Activity','M12 8v4l3 3M12 22a10 10 0 1 1 0-20 10 10 0 0 1 0 20z'],
 ['settings','Settings','M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06A1.7 1.7 0 0 0 15 19.4a1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 9 19.4a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 9a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.51 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 19.4 9c.24.6.86 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1z']
];
function $(id){return document.getElementById(id)}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function err(id,msg){let e=$(id);e.textContent=msg;e.style.display=msg?'block':'none'}
function okbox(id,msg){let e=$(id);e.textContent=msg;e.style.display=msg?'block':'none'}
function icon(d,size){return '<svg width="'+(size||19)+'" height="'+(size||19)+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="'+d+'"/></svg>'}
function statusChip(s){s=String(s||'');let c=(s.indexOf('Sent')===0||s.indexOf('Delivered')===0)?'green':((s==='Stopped'||s.indexOf('Failed')===0)?'red':(s==='Scheduled'?'amber':'grey'));return '<span class="badge '+c+'">'+esc(s)+'</span>'}
function initials(n){let v=(n||'?').trim().split(/\s+/).slice(0,2).map(x=>(x.match(/[A-Za-z0-9]/)||['?'])[0].toUpperCase()).join('');return esc(v||'?')}
async function api(path,method='GET',body){
  let opt={method,headers:{'Content-Type':'application/json'}};
  if(body) opt.body=JSON.stringify(body);
  let r=await fetch(path,opt); let d={}; try{d=await r.json()}catch(e){}
  if(r.status===401&&path.indexOf('/api/login/')!==0&&path.indexOf('/api/forgot/')!==0&&path!=='/api/register'&&path!=='/api/status'&&path!=='/api/me'){location.reload();throw new Error('Session ended. Please login again.')}
  if(!r.ok){let e=new Error(d.error||'Something went wrong');e.status=r.status;e.data=d;throw e} return d;
}
const EYE_ON='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3l18 18"/><path d="M10.6 5.9A9.8 9.8 0 0 1 12 5.5c6.5 0 10 6.5 10 6.5a17.6 17.6 0 0 1-3.2 3.9M6.6 6.9A16.9 16.9 0 0 0 2 12s3.5 6.5 10 6.5c1.5 0 2.9-.3 4.1-.9"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>';
function togglePw(id,btn){let i=$(id);if(!i)return;if(i.type==='password'){i.type='text';btn.innerHTML=EYE_OFF}else{i.type='password';btn.innerHTML=EYE_ON}i.focus()}
function openCreate(){$('regSuccess').classList.add('hidden');$('createBox').classList.remove('hidden');$('createOpenBtn').classList.add('hidden');let b=$('createBox');if(b)b.scrollIntoView({behavior:'smooth',block:'start'});let i=$('r_name');if(i)setTimeout(()=>i.focus(),350)}
function closeCreate(){$('createBox').classList.add('hidden');$('createOpenBtn').classList.remove('hidden');window.scrollTo({top:0,behavior:'smooth'})}
function continueLogin(){let hid=$('regSuccessId').textContent;$('regSuccess').classList.add('hidden');$('createOpenBtn').classList.remove('hidden');$('d_hid').value=hid;window.scrollTo({top:0,behavior:'smooth'});okbox('authOk','Account created. Now login as Doctor.');setTimeout(()=>$('d_pw').focus(),350)}
function showAuth(which){
  if(which==='forgot'){$('authDoctor').classList.add('hidden');$('authForgot').classList.remove('hidden')}
  else if(which==='register'){openCreate()}
  else if(which==='staff'){let p=$('staffPanel');if(p)p.scrollIntoView({behavior:'smooth',block:'center'});let i=$('s_sid');if(i)setTimeout(()=>i.focus(),350)}
  else{$('authForgot').classList.add('hidden');$('authDoctor').classList.remove('hidden')}
  err('authErr','');
}
function doctorPasswordError(pw){pw=pw||'';let counts=[[(pw.match(/[A-Z]/g)||[]).length,'capital letter'],[(pw.match(/[a-z]/g)||[]).length,'small letter'],[(pw.match(/[0-9]/g)||[]).length,'number'],[(pw.match(/[^A-Za-z0-9]/g)||[]).length,'special character']];let missing=[];counts.forEach(c=>{if(c[0]<2){let need=2-c[0];missing.push(need+' '+(c[0]?'more ':'')+c[1]+(need>1?'s':''))}});if(!missing.length)return null;return 'Password is not strong enough. Add '+missing.slice(0,-1).join(', ')+(missing.length>1?' and ':'')+missing[missing.length-1]+'.'}
async function firstRunCheck(){try{let r=await (await fetch('/api/status')).json();showAuth('doctor');if(!r.has_hospital){$('authSub').textContent='No account yet — create your hospital account below, then login here. You will add your own staff and patients after login.'}}catch(e){}}
async function doctorLogin(){try{await api('/api/login/doctor','POST',{hospital_id:$('d_hid').value,password:$('d_pw').value});enterApp()}catch(e){err('authErr',e.message)}}
async function staffLogin(){try{await api('/api/login/staff','POST',{staff_id:$('s_sid').value.trim(),password:$('s_pw').value});enterApp()}catch(e){err('authErr',e.message)}}
async function register(){if($('r_pw').value!==$('r_pw2').value){err('authErr','Passwords do not match. Please type the same password in both boxes.');return}let pwErr=doctorPasswordError($('r_pw').value);if(pwErr){err('authErr',pwErr);return}try{await api('/api/register','POST',{name:$('r_name').value,address:$('r_address').value,hospital_id:$('r_hid').value,mobile:$('r_mobile').value,email:$('r_email').value,password:$('r_pw').value});$('createBox').classList.add('hidden');$('regSuccessId').textContent=$('r_hid').value;$('regSuccessLine').textContent=$('r_name').value+' — your account is ready. Login with your Hospital ID and password.';$('regSuccess').classList.remove('hidden');$('regSuccess').scrollIntoView({behavior:'smooth',block:'center'})}catch(e){err('authErr',e.message)}}
async function forgotReq(){try{let d=await api('/api/forgot/request','POST',{identifier:$('f_id').value});okbox('authOk',d.message)}catch(e){err('authErr',e.message)}}
async function forgotReset(){let pwErr=doctorPasswordError($('f_pw').value);if(pwErr){err('authErr',pwErr);return}try{await api('/api/forgot/reset','POST',{identifier:$('f_id').value,otp:$('f_otp').value,new_password:$('f_pw').value});okbox('authOk','Password changed. Login now.');showAuth('doctor')}catch(e){err('authErr',e.message)}}
async function logout(){if(window.innerWidth<=900&&!confirm('Log out of Voice AI Care?'))return; try{await api('/api/logout','POST',{})}catch(e){} location.reload()}
function buildNav(){
  let staffMode=ME.role!=='Doctor';
  // Staff nav = ONLY "Search Patient" (+ Logout below). Doctor nav unchanged.
  let items=staffMode?[['patients','Search Patient',NAV[1][2]]]:NAV.filter(n=>!(n[0]==='staff'&&ME.role!=='Doctor'));
  $('sideNav').innerHTML=items.map(n=>'<button class="navbtn" data-nav="'+n[0]+'" data-tip="'+esc(n[1])+'" onclick="showPage(\''+n[0]+'\')">'+icon(n[2])+esc(n[1])+(n[0]==='alerts'?'<span class="navbadge hidden" id="alertBadge">0</span>':'')+'</button>').join('');
  $('bottomNav').innerHTML=items.map(n=>'<button data-nav="'+n[0]+'" onclick="showPage(\''+n[0]+'\')">'+icon(n[2],22)+'<span class="bnlabel">'+esc(n[1])+'</span>'+(n[0]==='alerts'?'<span class="bnbadge hidden" id="alertBadgeB">0</span>':'')+'</button>').join('')+'<button onclick="logout()">'+icon('M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',22)+'<span class="bnlabel">Logout</span></button>';
}
function updateAlertBadge(n){['alertBadge','alertBadgeB','bellBadge'].forEach(id=>{let b=$(id);if(!b)return;b.textContent=n;b.classList.toggle('hidden',!n)})}
function updateSideToggle(){let b=$('sideToggle');if(b)b.setAttribute('aria-label',document.body.classList.contains('side-mini')?'Expand menu':'Collapse menu')}
function toggleSide(){document.body.classList.toggle('side-mini');try{localStorage.setItem('vacSideMini',document.body.classList.contains('side-mini')?'1':'0')}catch(e){}updateSideToggle()}

function applyTheme(){
  let light=false;try{light=localStorage.getItem('vacTheme')==='light'}catch(e){}
  document.body.classList.toggle('light',light);
  let b=$('themeBtn');if(b)b.textContent=light?'☾':'☀';
}
function toggleTheme(){
  let light=!document.body.classList.contains('light');
  try{localStorage.setItem('vacTheme',light?'light':'dark')}catch(e){}
  applyTheme();
  if(window._lastDash){drawVisits(window._lastDash.visits_chart||[]);drawDonut(window._lastDash.followup_status||{})}
}
function applyHospital(){
  if(!ME||!ME.hospital)return;
  let hn=ME.hospital.name||'Hospital';
  let nameEl=$('hospName');if(nameEl){nameEl.textContent=hn;nameEl.dataset.text=hn}let av=$('topAvatar');if(av)av.textContent=(hn.trim()[0]||'H').toUpperCase();
  let mono=$('hospMonoTxt');if(mono)mono.textContent=hn.split(/\s+/).filter(Boolean).slice(0,2).map(w=>w[0].toUpperCase()).join('')||'H';
  let logo=ME.hospital.logo_url||'';
  let img=$('hospLogo');if(img){img.src=logo;img.classList.toggle('hidden',!logo)}
  if(mono)mono.classList.toggle('hidden',!!logo);
  let side=$('sideLogo');if(side){side.src=logo;side.classList.toggle('hidden',!logo)}
  let badge=$('sideLogoBadge');if(badge)badge.classList.toggle('hidden',!!logo);
  let chips=$('hospChips');
  if(chips)chips.innerHTML='<span class="hchip">'+icon('M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z M12 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',15)+'<span>'+esc(ME.hospital.address)+'</span></span><span class="hchip">'+icon('M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.08 4.18 2 2 0 0 1 4.06 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z',15)+'<span>'+esc(ME.hospital.mobile)+'</span></span><span class="hchip">'+icon('M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M8 9h8 M8 13h8 M8 17h5',15)+'<span class="hid">ID: '+esc(ME.hospital.hospital_id)+'</span></span>';
  if($('prof_name'))$('prof_name').value=hn;
  if($('prof_address'))$('prof_address').value=ME.hospital.address||'';
  if($('prof_mobile'))$('prof_mobile').value=ME.hospital.mobile||'';
  if($('prof_email'))$('prof_email').value=ME.hospital.email||'';
  if($('prof_hid'))$('prof_hid').textContent=ME.hospital.hospital_id||'—';
}
let _gTimer=null;
function initGlobalSearch(){
  let input=$('globalSearch'),box=$('globalResults');
  if(!input||input.dataset.ready)return;input.dataset.ready='1';
  input.addEventListener('input',()=>{
    clearTimeout(_gTimer);
    let q=input.value.trim();
    if(q.length<2){box.classList.add('hidden');box.innerHTML='';return}
    _gTimer=setTimeout(async()=>{
      try{
        let d=await api('/api/patients?search='+encodeURIComponent(q));
        let rows=d.patients||[];
        box.innerHTML=rows.length?rows.slice(0,8).map(p=>'<button onclick="globalPick('+p.id+')"><span class="pid-label">'+esc(p.patient_id)+'</span><b>'+esc(p.name)+'</b><span class="muted small">'+esc(p.mobile||'')+' '+esc(p.disease||'')+'</span></button>').join(''):'<button disabled>No patient matches</button>';
        box.classList.remove('hidden');
      }catch(e){}
    },300);
  });
  input.addEventListener('keydown',e=>{if(e.key==='Escape'){box.classList.add('hidden');input.blur()}});
  document.addEventListener('click',e=>{if(!e.target.closest('.gsearch'))box.classList.add('hidden')});
  document.addEventListener('keydown',e=>{
    let tag=(document.activeElement&&document.activeElement.tagName)||'';
    let typing=tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT';
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();input.focus();input.select()}
    else if(e.key==='/'&&!typing&&document.body.classList.contains('inapp')){e.preventDefault();input.focus()}
  });
}
async function globalPick(id){
  $('globalResults').classList.add('hidden');$('globalSearch').value='';
  showPage('patients');await selectPatient(id);
}
function printToday(){
  document.body.classList.add('printing-today');
  setTimeout(()=>{window.print();document.body.classList.remove('printing-today')},60);
}
function printPatient(){
  document.body.classList.add('printing-patient');
  setTimeout(()=>{window.print();document.body.classList.remove('printing-patient')},60);
}
async function enterApp(){
  ME=await api('/api/me');
  try{if(localStorage.getItem('vacSideMini')==='1')document.body.classList.add('side-mini')}catch(e){}
  $('authView').classList.add('hidden');$('appView').classList.remove('hidden');document.body.classList.add('inapp');
  applyTheme();initGlobalSearch();
  buildNav();updateSideToggle();
  $('sideWho').textContent='Logged in: '+ME.who+' ('+ME.role+')';
  let wm=$('sideWhoMini');if(wm){wm.textContent=(ME.who||'?').split(/\s+/).map(w=>(w.match(/[A-Za-z]/)||[''])[0].toUpperCase()).filter(Boolean).slice(0,2).join('')||'?';wm.title='Logged in: '+ME.who+' ('+ME.role+')'}
  applyHospital();
  addTime();autoFu();
  let qp=new URLSearchParams(location.search).get('patient');
  if(ME.role!=='Doctor'){
    // Staff: search-only view — no dashboard, no patient list.
    let ab=$('addPatBtnWrap');if(ab)ab.classList.add('hidden');
    let ip=$('importPanel');if(ip)ip.classList.add('hidden');
    let at=$('archivedToggleWrap');if(at)at.classList.add('hidden');
    let ph2=document.querySelector('#page-patients .pagehead h2');if(ph2)ph2.textContent='Search Patient';
    let pp2=document.querySelector('#page-patients .pagehead p');if(pp2)pp2.textContent='Search by Patient ID, name or mobile. Click a patient to view, update or upload a report.';
    let ph=$('patPlaceholder');if(ph){let h=ph.querySelector('h3');if(h)h.textContent='Search a patient to see details';let pp=ph.querySelector('p');if(pp)pp.textContent='Type a Patient ID, name or mobile number in the search box — matching patients will appear. Click one to view, update or upload a report.'}
    await loadPatients();
    // Staff always land on clean search — never auto-open a patient from the URL.
    showPage('patients');return;
  }
  await loadPatients();
  if(qp){let found=PATIENTS.find(x=>String(x.id)===qp||x.patient_id===qp);if(found){showPage('patients');selectPatient(found.id);return}}
  showPage('dashboard');
}
const PAGES=['dashboard','patients','addpatient','messages','calls','alerts','staff','activity','settings'];
function showPage(p){
  if(p==='patient')p='patients';
  if(ME&&ME.role!=='Doctor'&&p!=='patients')p='patients';
  PAGES.forEach(x=>$('page-'+x).classList.toggle('hidden',x!==p));
  document.querySelectorAll('[data-nav]').forEach(b=>b.classList.toggle('on',b.dataset.nav===p||(p==='addpatient'&&b.dataset.nav==='patients')||(p==='patient'&&b.dataset.nav==='patients')));
  let bn=$('bottomNav'),bb=bn?bn.querySelector('button.on'):null;if(bb){bn.scrollTo({left:bb.offsetLeft-bn.clientWidth/2+bb.offsetWidth/2,behavior:'smooth'})}
  window.scrollTo({top:0,behavior:'smooth'});
  if(p==='dashboard')loadDash(); if(p==='patients')loadPatients(); if(p==='messages'){fillPatientSelects();loadMsgs();previewMsg();}
  if(p==='calls'){fillPatientSelects();loadCalls();} if(p==='alerts')loadAlerts(); if(p==='staff')loadStaff();
  if(p==='activity')loadAct(); if(p==='settings')loadSettings();
}
function countUp(el,val){let start=0;let t=setInterval(()=>{start+=Math.max(1,Math.ceil(val/18));if(start>=val){start=val;clearInterval(t)}el.textContent=start},28);if(val===0)el.textContent=0}
function workRow(p){
  let outcome=p.followup_outcome?'<span class="badge '+(p.followup_outcome==='Aaya'?'green':'amber')+'">'+esc(p.followup_outcome)+'</span>':'';
  return '<div class="workrow"><div><button class="btn small alt" onclick="openPatient('+p.id+')">'+esc(p.patient_id)+'</button> <b>'+esc(p.name)+'</b> <span class="muted small">'+esc(p.disease||'')+' · '+esc((p.followup_at||'').replace('T',' '))+'</span> '+outcome+'</div>'
    +'<div><button class="btn small green" onclick="markOutcome('+p.id+',\'Aaya\','+(p.followup_days||7)+')">Aaya</button><button class="btn small alt" onclick="markOutcome('+p.id+',\'Nahi aaya\','+(p.followup_days||7)+')">Nahi aaya</button></div></div>';
}
async function markOutcome(id,outcome,defaultDays){
  let msg=outcome==='Aaya'?'Agla follow-up kitne din baad? (0 = abhi nahi)'
                          :'Kitne din baad dobara bulayein? (0 = overdue list me rakho)';
  let ans=prompt(msg,String(outcome==='Aaya'?(defaultDays||7):0));
  if(ans===null)return;
  let days=parseInt(ans,10);
  if(isNaN(days)||days<0||days>365){alert('Din 0 se 365 ke beech likhein.');return}
  try{await api('/api/patients/'+id+'/followup-outcome','POST',{outcome:outcome,next_followup_days:days});
  if(CURPAT&&CURPAT.patient.id===id)openPatient(id);loadDash();}catch(e){alert(e.message)}
}
async function loadDash(){
  if(ME&&ME.role!=='Doctor')return;
  ['stPatients','stMsg','stReplies','stFu','stAlert'].forEach(id=>{let el=$(id);if(el)el.classList.add('skeleton')});
  let d;
  try{d=await api('/api/dashboard')}finally{
    ['stPatients','stMsg','stReplies','stFu','stAlert'].forEach(id=>{let el=$(id);if(el)el.classList.remove('skeleton')});
  }
  countUp($('stPatients'),d.patients_total);countUp($('stMsg'),d.messages_today);countUp($('stReplies'),d.replies_today);
  countUp($('stFu'),d.followups_today);countUp($('stAlert'),d.active_alerts);
  updateAlertBadge(d.active_alerts);
  $('alertList').innerHTML=d.alerts.length?d.alerts.slice(0,5).map(alertHtml).join(''):'<div class="empty"><b>No alerts</b>All good — nothing needs attention.</div>';
  $('todayMsgs').innerHTML=d.todays_messages.length?d.todays_messages.map(m=>'<div class="titem"><span class="badge">'+esc(m.status)+'</span> <b>'+esc(m.patient_id)+'</b> '+esc(m.type)+'<br>'+esc(m.body)+'</div>').join(''):'No messages today.';
  if($('todayFuList'))$('todayFuList').innerHTML=(d.today_followups&&d.today_followups.length)?d.today_followups.map(workRow).join(''):'<p class="muted small">Aaj koi follow-up nahi hai.</p>';
  if($('overdueFuList'))$('overdueFuList').innerHTML=(d.overdue_followups&&d.overdue_followups.length)?d.overdue_followups.map(workRow).join(''):'<p class="muted small">Koi overdue follow-up nahi hai. Badhiya.</p>';
  if($('recentReports'))$('recentReports').innerHTML=(d.recent_reports&&d.recent_reports.length)?d.recent_reports.map(r=>'<div class="workrow"><div><button class="btn small alt" onclick="openPatient('+r.patient_pk+')">'+esc(r.patient_id)+'</button> <b>'+esc(r.patient_name||'')+'</b> — '+esc(r.name)+(r.result?' · '+esc(r.result):'')+' <span class="muted small">'+esc((r.created_at||'').replace('T',' '))+'</span></div></div>').join(''):'<p class="muted small">Abhi koi report upload nahi hui.</p>';
  if($('monthlyReport')&&d.monthly){let m=d.monthly;
    let cell=(v,label)=>'<div class="reportcell"><b>'+v+'</b><span>'+label+'</span></div>';
    $('monthlyReport').innerHTML=cell(m.followup_aaya,'Follow-up Aaya')+cell(m.followup_nahi_aaya,'Nahi Aaya')
      +cell(m.followup_due,'Follow-up Due (visit + pending)')+cell(m.reports_uploaded,'Reports Uploaded')
      +cell(m.messages.real,'Real Messages')+cell(m.messages.simulated,'Simulated Messages')
      +cell(m.messages.failed,'Failed Messages')+cell(m.alerts,'Red Alerts')
      +(m.cost_estimate?cell('₹'+m.cost_estimate.amount,'Provider Kharcha — Estimate (andaaz)'):'')
      +(m.cost_note?'<p class="muted small">'+esc(m.cost_note)+'</p>':'');
  }
  let s=await api('/api/summaries');
  $('summaryList').innerHTML=s.summaries.length?s.summaries.map(x=>'<div class="titem">'+esc(x.text)+'<br><small class="muted">'+esc(x.created_at)+'</small></div>').join(''):'No summaries yet.';
  drawChart(d.chart||[]);
  if(d.trends){setTrend('trendPatients',d.trends.patients);setTrend('trendMsg',d.trends.messages);setTrend('trendReplies',d.trends.replies);setTrend('trendFu',d.trends.followups)}
  let ta=$('trendAlert');if(ta){ta.innerHTML=d.active_alerts?'<b>● Needs attention</b>':'<b>All clear</b>';ta.className='trend'+(d.active_alerts?' down':' flat')}
  window._lastDash=d;drawVisits(d.visits_chart||[]);drawDonut(d.followup_status||{});
}

function trendHtml(t){
  if(!t)return '';
  if(t.pct===null||t.pct===undefined)return '<b>New</b> '+esc(t.label||'');
  let arrow=t.pct>0?'↑':(t.pct<0?'↓':'→');
  let sign=t.pct>0?'+':'';
  return '<b>'+arrow+' '+sign+t.pct+'%</b> '+esc(t.label||'');
}
function setTrend(id,t){
  let el=$(id);if(!el)return;
  el.innerHTML=trendHtml(t);
  el.className='trend'+((t&&t.pct<0)?' down':((!t||t.pct===0)?' flat':''));
}
function drawVisits(data){
  let cv=$('visitsCanvas');if(!cv)return;let ctx=cv.getContext('2d');
  let W=cv.width,H=cv.height,padL=34,padR=16,padT=18,padB=34;
  ctx.clearRect(0,0,W,H);
  let light=document.body.classList.contains('light');
  let max=Math.max(1,...data.map(x=>x.count));
  let X=i=>padL+(W-padL-padR)*(data.length<2?0:i/(data.length-1));
  let Y=v=>H-padB-(H-padT-padB)*(v/max);
  ctx.strokeStyle=light?'rgba(20,24,40,.12)':'rgba(255,255,255,.10)';ctx.lineWidth=1;
  for(let g=0;g<4;g++){let y=padT+(H-padT-padB)*g/3;ctx.beginPath();ctx.moveTo(padL,y);ctx.lineTo(W-padR,y);ctx.stroke()}
  ctx.font='12px system-ui';ctx.textAlign='center';
  data.forEach((x,i)=>{ctx.fillStyle=light?'#565E73':'#94949B';ctx.fillText(x.day,X(i),H-12);
    ctx.fillStyle=light?'#171923':'#EDEDF2';ctx.font='bold 12px system-ui';ctx.fillText(x.count,X(i),Y(x.count)-10);ctx.font='12px system-ui'});
  if(!data.length)return;
  // smooth curve through points (quadratic midpoints), area fill under
  let pts=data.map((x,i)=>[X(i),Y(x.count)]);
  let path=()=>{ctx.beginPath();ctx.moveTo(pts[0][0],pts[0][1]);
    for(let i=1;i<pts.length-1;i++){let mx=(pts[i][0]+pts[i+1][0])/2,my=(pts[i][1]+pts[i+1][1])/2;ctx.quadraticCurveTo(pts[i][0],pts[i][1],mx,my)}
    if(pts.length>1)ctx.lineTo(pts[pts.length-1][0],pts[pts.length-1][1])};
  path();ctx.lineTo(pts[pts.length-1][0],H-padB);ctx.lineTo(pts[0][0],H-padB);ctx.closePath();
  let ag=ctx.createLinearGradient(0,padT,0,H-padB);ag.addColorStop(0,'rgba(168,85,247,.38)');ag.addColorStop(1,'rgba(45,212,191,.02)');
  ctx.fillStyle=ag;ctx.fill();
  path();let lg=ctx.createLinearGradient(padL,0,W-padR,0);lg.addColorStop(0,'#2DD4BF');lg.addColorStop(1,'#A855F7');
  ctx.strokeStyle=lg;ctx.lineWidth=3;ctx.lineJoin='round';ctx.lineCap='round';ctx.stroke();
  let last=pts[pts.length-1];ctx.beginPath();ctx.arc(last[0],last[1],5,0,7);ctx.fillStyle='#A855F7';ctx.fill();
  ctx.lineWidth=2;ctx.strokeStyle=light?'#fff':'#0D0D10';ctx.stroke();
}
function drawDonut(st){
  let cv=$('donutCanvas');if(!cv)return;let ctx=cv.getContext('2d');
  let W=cv.width,H=cv.height,cx=W/2,cy=H/2,R=88,lw=26;
  ctx.clearRect(0,0,W,H);
  let light=document.body.classList.contains('light');
  let parts=[[st.visited||0,'#A855F7','Visited (Aaya)'],[st.missed||0,'#F59E0B','Missed (Nahi aaya)'],[st.pending||0,light?'#C9D1E3':'#3F3F46','Pending']];
  let total=parts.reduce((a,p)=>a+p[0],0);
  ctx.lineWidth=lw;ctx.lineCap='butt';
  if(!total){ctx.beginPath();ctx.arc(cx,cy,R,0,7);ctx.strokeStyle=light?'#E1E5F0':'#26262E';ctx.stroke()}
  else{let a=-Math.PI/2;parts.forEach(p=>{if(!p[0])return;let sweep=p[0]/total*Math.PI*2;
    ctx.beginPath();ctx.arc(cx,cy,R,a+0.02,a+sweep-0.02);ctx.strokeStyle=p[1];ctx.stroke();a+=sweep})}
  ctx.textAlign='center';ctx.fillStyle=light?'#171923':'#FFFFFF';ctx.font='bold 40px system-ui';
  ctx.fillText(total,cx,cy+6);
  ctx.fillStyle=light?'#565E73':'#94949B';ctx.font='13px system-ui';ctx.fillText('follow-ups',cx,cy+28);
  let lg=$('donutLegend');
  if(lg)lg.innerHTML=parts.map(p=>'<div><i style="background:'+p[1]+'"></i>'+p[2]+'<b>'+p[0]+'</b></div>').join('');
}
function drawChart(data){
  let cv=$('chartCanvas');if(!cv)return;let ctx=cv.getContext('2d');ctx.clearRect(0,0,cv.width,cv.height);
  let max=Math.max(1,...data.map(x=>x.count));let W=cv.width,H=cv.height,pad=34,bw=(W-pad*2)/Math.max(1,data.length);
  ctx.strokeStyle='rgba(255,255,255,.14)';ctx.beginPath();ctx.moveTo(pad,10);ctx.lineTo(pad,H-30);ctx.lineTo(W-8,H-30);ctx.stroke();
  data.forEach((x,i)=>{let h=(H-58)*(x.count/max);let gx=pad+i*bw+bw*0.2;let g=ctx.createLinearGradient(0,H-30-h,0,H-30);g.addColorStop(0,'#A855F7');g.addColorStop(.55,'#8A3BC3');g.addColorStop(1,'#2DD4BF');
    ctx.fillStyle=g;ctx.beginPath();ctx.roundRect(gx,H-30-h,bw*0.6,h,7);ctx.fill();
    ctx.fillStyle='#EDEDF2';ctx.font='bold 13px system-ui';ctx.textAlign='center';ctx.fillText(x.count,gx+bw*0.3,H-38-h);
    ctx.fillStyle='#94949B';ctx.font='12px system-ui';ctx.fillText(x.day,gx+bw*0.3,H-12);});
}
function alertHtml(a){
  return '<div class="alertbox"><div class="rowflex"><span class="badge red">RED ALERT</span><span class="badge grey">'+esc(a.source||'Message')+'</span><b>'+esc(a.patient_id)+'</b>'+(a.resolved?'<span class="badge green">Resolved</span>':'')+'</div><div style="margin-top:6px">'+esc(a.text)+'</div><small class="muted">'+esc(a.created_at)+(a.notified_status?' · Doctor ko: '+esc(a.notified_status):'')+'</small>'+(a.resolved?'':'<br><button class="btn small green" onclick="resolveAlert('+a.id+')">Mark Resolved</button>')+'</div>';
}
async function loadAlerts(){let d=await api('/api/alerts');updateAlertBadge(d.alerts.filter(a=>!a.resolved).length);$('alertPageList').innerHTML=d.alerts.length?d.alerts.map(alertHtml).join(''):'<div class="empty"><b>No alerts</b>All good — nothing needs attention.</div>'}
async function resolveAlert(id){await api('/api/alerts/'+id+'/resolve','POST',{});loadAlerts();loadDash()}
/* ---------- Patient Import ---------- */
let IMPORT_TEXT='';
function toggleImport(){$('importPanel').classList.toggle('hidden')}
async function readImportFile(){
  let f=$('importFile')&&$('importFile').files?$('importFile').files[0]:null;
  if(!f)throw new Error('Pehle CSV file chunein.');
  if(f.size>2*1024*1024)throw new Error('File bahut badi hai (max 2 MB).');
  return await f.text();
}
function importSummary(d,dry){
  let h='<b>'+(dry?'Preview (abhi kuch save nahi hua)':'Import ho gaya')+':</b> kul '+d.total+' row, '
    +(dry?d.ready+' patient add hone ke liye taiyaar':d.added+' patient add hue')
    +', '+d.skipped_duplicates+' duplicate skip, '+d.errors.length+' galat row.';
  if(d.duplicates&&d.duplicates.length)h+='<br>Duplicate: '+d.duplicates.map(x=>'Row '+x.row+' '+esc(x.name)+(x.existing_patient_id?' ('+esc(x.existing_patient_id)+')':'')).join(', ');
  if(d.errors&&d.errors.length)h+='<br>Galat row: '+d.errors.map(x=>'Row '+x.row+': '+esc(x.error)).join('<br>');
  if(!dry&&d.added_patients&&d.added_patients.length)h+='<br>Add hue: '+d.added_patients.map(x=>esc(x.name)+' ('+esc(x.patient_id)+')').join(', ');
  return h;
}
async function previewImport(){
  err('importErr','');okbox('importOk','');$('importResult').innerHTML='';
  try{
    IMPORT_TEXT=await readImportFile();
    let d=await api('/api/patients/import','POST',{csv_text:IMPORT_TEXT,dry_run:true,consent_confirmed:$('importConsent').checked});
    $('importResult').innerHTML=importSummary(d,true);
    $('importConfirmBtn').classList.toggle('hidden',d.ready===0);
  }catch(e){err('importErr',e.message)}
}
async function confirmImport(){
  err('importErr','');okbox('importOk','');
  try{
    if(!IMPORT_TEXT)IMPORT_TEXT=await readImportFile();
    let d=await api('/api/patients/import','POST',{csv_text:IMPORT_TEXT,dry_run:false,consent_confirmed:$('importConsent').checked});
    $('importResult').innerHTML=importSummary(d,false);
    $('importConfirmBtn').classList.add('hidden');
    okbox('importOk',d.added+' patient import ho gaye.');
    loadPatients();loadDash();
  }catch(e){err('importErr',e.message)}
}
/* ---------- Patients ---------- */
async function selectPatient(id){
  SELECTED_ID=id;
  document.querySelectorAll('.prow').forEach(r=>r.classList.toggle('on',+r.dataset.pid===id));
  let d=await api('/api/patients/'+id);CURPAT=d;CURTAB='overview';
  $('patPlaceholder').classList.add('hidden');
  let w=$('patDetailWrap');w.classList.remove('hidden');w.classList.remove('detail-in');void w.offsetWidth;w.classList.add('detail-in');
  renderPatient();
  try{history.replaceState(null,'','?patient='+encodeURIComponent(d.patient.patient_id))}catch(e){}
  if(window.innerWidth<=900){$('patientDetailPanel').scrollIntoView({behavior:'smooth',block:'start'})}
}
let _searchTimer=null;
function onPatientSearch(){
  // Doctor already has the list: filter instantly, no refetch per key.
  // Staff search on the server: wait 300ms so typing sends one request.
  if(ME&&ME.role==='Doctor'){renderPatients();return}
  clearTimeout(_searchTimer);_searchTimer=setTimeout(loadPatients,300);
}
async function loadPatients(){
  let q=(($('searchBox')||{}).value||'').trim();
  // Staff fetch patients ONLY via server search; doctor keeps the full list.
  let arch=(ME&&ME.role==='Doctor'&&$('showArchived')&&$('showArchived').checked)?'1':'';
  let url='/api/patients?search='+encodeURIComponent((ME&&ME.role!=='Doctor')?q:'')+(arch?'&archived=1':'');
  let d=await api(url);
  PATIENTS=d.patients||[];
  fillPatientSelects();
  renderPatients();
}
function renderPatients(){
  let box=$('patientSplitList');if(!box)return;
  let q=(($('searchBox')||{}).value||'').trim().toLowerCase();
  let staffMode=ME&&ME.role!=='Doctor';
  if(staffMode&&!q){box.innerHTML='<div class="empty"><b>Search Patient</b>Type a Patient ID, name or mobile number above — matching patients will appear here.<br><span class="muted">Example: typing "satyam" finds "Satyam Patel".</span></div>';return}
  if(!PATIENTS.length){box.innerHTML=staffMode?'<div class="empty"><b>No patient matches your search</b>Try a Patient ID, name or mobile number.</div>':'<div class="empty"><b>No patients yet</b>Add your first patient to start WhatsApp/SMS reminders.<br><button class="btn small green" style="margin-top:12px" onclick="showPage(\'addpatient\')">+ Add New Patient</button></div>';return}
  // Partial search: every typed word must appear somewhere in ID + name + mobile + disease.
  let words=q.split(/\s+/).filter(Boolean);
  let list=words.length?PATIENTS.filter(p=>{let h=((p.patient_id||'')+' '+(p.name||'')+' '+(p.mobile||'')+' '+(p.disease||'')).toLowerCase();return words.every(w=>h.indexOf(w)>=0)}):PATIENTS;
  if(!list.length){box.innerHTML='<div class="empty"><b>No patient matches your search</b>Try a Patient ID, name or disease.</div>';return}
  box.innerHTML=list.map(p=>'<button class="prow'+(SELECTED_ID===p.id?' on':'')+'" data-pid="'+p.id+'" onclick="selectPatient('+p.id+')"><div class="avatar">'+initials(p.name)+'</div><div style="flex:1;min-width:0"><div class="pname">'+esc(p.name)+'</div><div class="psub"><span class="pid-label">'+esc(p.patient_id)+'</span><span class="badge grey">'+esc(p.disease||'—')+'</span><span>Age '+p.age+'</span>'+(p.archived?'<span class="badge amber">Archived</span>':'')+(p.followup_outcome?'<span class="badge '+(p.followup_outcome==='Aaya'?'green':'amber')+'">'+esc(p.followup_outcome)+'</span>':'')+'</div></div><span class="dot '+(p.messages_off?'off':'on')+'" title="'+(p.messages_off?'Messages OFF':'Messages ON')+'"></span></button>').join('');
}
function fillPatientSelects(){
  let opts=PATIENTS.map(p=>'<option value="'+p.id+'">'+esc(p.patient_id)+' — '+esc(p.name)+'</option>').join('');
  if($('m_patient'))$('m_patient').innerHTML=opts; if($('c_patient'))$('c_patient').innerHTML=opts;
}
function addTime(v){let box=$('timesBox');if(!box||box.children.length>=3)return;let w=document.createElement('div');let i=document.createElement('input');i.type='time';i.className='mtime';if(v)i.value=v;w.appendChild(i);box.appendChild(w)}
function autoFu(){let el=$('p_days');if(!el)return;let days=parseInt(el.value||7);let d=new Date();d.setDate(d.getDate()+days);d.setHours(10,0,0,0);$('p_fu').value=d.toISOString().slice(0,16)}
function previewSlip(e){let f=e.target.files[0];if(!f)return;let img=$('slipImg');img.src=URL.createObjectURL(f);img.classList.remove('hidden')}
async function savePatient(force){
  err('pErr','');
  let times=[...document.querySelectorAll('#timesBox .mtime')].map(x=>x.value).filter(Boolean);
  let body={name:$('p_name').value,age:parseInt($('p_age').value||0),gender:$('p_gender').value,mobile:$('p_mobile').value,disease:$('p_disease').value,medicine_times:times,medicine_end:$('p_medend').value,language:$('p_lang').value,followup_days:parseInt($('p_days').value||7),followup_at:$('p_fu').value,weight:$('p_weight').value,height:$('p_height').value,address:$('p_address').value,report_name:$('p_report').value,consent:$('p_consent').checked,force_duplicate:force?1:0};
  try{
    let d=await api('/api/patients','POST',body);
    alert('Patient saved. Patient ID: '+d.patient_id);await loadPatients();showPage('patients');await selectPatient(d.id);
  }catch(e){
    if(e.status===409&&confirm(e.message)){savePatient(true);return}
    err('pErr',e.message);
  }
}
/* ---------- Patient detail ---------- */
async function openPatient(id){showPage('patients');await selectPatient(id)}
function goSendMessage(id){showPage('messages');setTimeout(()=>{let s=$('m_patient');if(s){s.value=id;previewMsg()}},60)}
function talkActionButtons(p){
  // Sab rakho, default pehle: Settings wala default rasta sabse pehle
  // aur green, baki saare option bhi wahi dikhenge (hatana nahi hai).
  let def=(CURPAT&&CURPAT.default_talk_channel)||'whatsapp';
  let groups={
    whatsapp:'<button class="btn" onclick="goSendMessage('+p.id+')">Send WhatsApp</button>',
    link:'<button class="btn" onclick="copyTalkLink('+p.id+')">Copy Talk Link</button><button class="btn" onclick="sendTalkLink('+p.id+')">Send Talk Link on WhatsApp</button>',
    sms:'<button class="btn alt" onclick="goSendMessage('+p.id+')">Send SMS</button>',
    call:'<button class="btn green" onclick="realCall('+p.id+')">Real Call</button><button class="btn violet" onclick="startCallFor('+p.id+')">Call Patient</button>'
  };
  let order=[def,'whatsapp','link','sms','call'].filter((v,i,a)=>a.indexOf(v)===i);
  return order.map(k=>groups[k]).join('')
    +'<div style="margin-top:8px"><span class="muted small">Free Link Call type: </span>'
    +'<select id="talkType" style="width:auto;display:inline-block;padding:8px 12px">'
    +['Follow-up','Medicine Reminder','Report Ready','Extra Test','Condition Check'].map(t=>'<option>'+t+'</option>').join('')
    +'</select><button class="btn small alt" onclick="revokeTalkLink('+p.id+')">Band Karein Purana Link</button>'
    +'<span class="muted small"> Link 7 din chalega, naya link banne par purana band ho jayega.</span></div>';
}
async function copyTalkLink(id){
  try{let d=await api('/api/patients/'+id+'/talk-link','POST',{type:($('talkType')||{}).value||'Follow-up'});
    try{await navigator.clipboard.writeText(d.url);alert('Talk link copy ho gaya. Patient ko bhej dein:\n'+d.url)}
    catch(e){prompt('Talk link copy karein:',d.url)}
  }catch(e){alert(e.message)}
}
async function sendTalkLink(id){
  try{let d=await api('/api/patients/'+id+'/talk-link/send','POST',{type:($('talkType')||{}).value||'Follow-up'});
    alert('Talk link WhatsApp — '+d.status+'. '+d.detail);
    if(CURPAT&&CURPAT.patient.id===id)openPatient(id);loadDash();
  }catch(e){alert(e.message)}
}
async function revokeTalkLink(id){
  if(!confirm('Is patient ka talk link band kar dein?'))return;
  try{await api('/api/patients/'+id+'/talk-link/revoke','POST',{});alert('Talk link band ho gaya.')}
  catch(e){alert(e.message)}
}
function renderPatient(){
  let p=CURPAT.patient;
  let sentCount=CURPAT.messages.filter(m=>String(m.status||'').indexOf('Sent')===0).length;
  let activeAlerts=CURPAT.alerts.filter(a=>!a.resolved).length;
  $('patHeader').innerHTML='<div class="rowflex"><div class="avatar" style="width:72px;height:72px;font-size:26px">'+initials(p.name)+'</div><div style="flex:1;min-width:220px"><span class="eyebrow">Patient</span><h2 class="serif" style="margin:0 0 8px;font-size:34px;line-height:1.15">'+esc(p.name)+'</h2><span class="pid-label">'+esc(p.patient_id)+'</span> <span class="badge grey">'+esc(p.disease||'—')+'</span> <span class="badge">'+esc(p.language)+'</span> <span class="badge '+(p.consent?'green':'amber')+'">'+(p.consent?'Consent: Yes':'Consent: Not recorded')+'</span>'+(p.messages_off?' <span class="badge red">Messages OFF</span>':'')+(p.archived?' <span class="badge amber">Archived</span>':'')+'<div class="muted small" style="margin-top:8px">Age '+p.age+' · '+esc(p.gender)+' · Mobile '+esc(p.mobile)+'<br>Follow-up: '+esc((p.followup_at||'—').replace('T',' '))+'</div></div></div>'
  +'<div class="qstats"><div class="qstat"><b style="color:var(--teal)">'+((p.medicine_times||[]).length)+'</b><span>Medicine Times / Day</span></div><div class="qstat"><b style="color:#93C5FD">'+sentCount+'</b><span>Messages Sent</span></div><div class="qstat"><b style="color:#C084FC">'+CURPAT.calls.length+'</b><span>Calls Done</span></div><div class="qstat"><b style="color:var(--red)">'+activeAlerts+'</b><span>Active Alerts</span></div></div>'
  +'<div style="margin-top:18px">'+((ME&&ME.role!=='Doctor')?'':talkActionButtons(p))+'<button class="btn alt" onclick="CURTAB=\'edit\';renderPatient()">Edit</button><button class="btn alt" onclick="printPatient()">Print Summary</button>'+((ME&&ME.role!=='Doctor')?'':(p.messages_off?'<button class="btn green" onclick="resumeAll('+p.id+')">Resume Messages</button>':'<button class="btn red" onclick="stopAll('+p.id+')">Stop All Messages</button>')+(p.archived?'<button class="btn green" onclick="archivePatient('+p.id+',false)">Unarchive</button>':'<button class="btn alt" onclick="archivePatient('+p.id+',true)">Archive Patient</button>'))+'</div>'
  +((ME&&ME.role!=='Doctor')?'':'<div style="margin-top:10px"><span class="muted small">Follow-up outcome: </span>'+(p.followup_outcome?'<span class="badge '+(p.followup_outcome==='Aaya'?'green':'amber')+'">'+esc(p.followup_outcome)+'</span> ':'')+'<button class="btn small green" onclick="markOutcome('+p.id+',\'Aaya\','+(p.followup_days||7)+')">Aaya</button><button class="btn small alt" onclick="markOutcome('+p.id+',\'Nahi aaya\','+(p.followup_days||7)+')">Nahi aaya</button></div>');
  let tabs=(ME&&ME.role!=='Doctor')?[['overview','Overview'],['medicine','Medicine'],['reports','Test Results'],['history','History'],['edit','Edit']]:[['overview','Overview'],['medicine','Medicine'],['messages','Messages'],['calls','Calls'],['reports','Test Results'],['history','History'],['edit','Edit']]; if(!tabs.some(t=>t[0]===CURTAB))CURTAB='overview';
  $('patTabs').innerHTML=tabs.map(t=>'<div class="ptab '+(CURTAB===t[0]?'on':'')+'" onclick="CURTAB=\''+t[0]+'\';renderPatient()">'+t[1]+'</div>').join('');
  let b=$('patTabBody');
  if(CURTAB==='overview'){
    b.innerHTML='<div class="grid g2"><div class="glass card"><span class="eyebrow">Overview</span><h3>Patient Details</h3><div class="kv">'
    +kv('Patient ID',p.patient_id)+kv('Age / Gender',p.age+' / '+p.gender)+kv('Mobile',p.mobile)+kv('Disease',p.disease||'—')+kv('Language',p.language)+kv('Weight',p.weight||'—')+kv('Height',p.height||'—')+kv('Address',p.address||'—')+kv('Follow-up',(p.followup_at||'—').replace('T',' '))+kv('Consent',p.consent?'Yes — agreed to AI messages':'Not recorded')+kv('Messages',p.messages_off?'OFF (stopped)':'ON')+kv('Added by',p.created_by||'—')+'</div></div>'
    +((ME&&ME.role!=='Doctor')?'<div class="glass card"><h3>Staff Actions</h3><p class="muted">Search, view, update patient details, or upload a test result from the Test Results tab.</p><button class="btn small" onclick="CURTAB=\'reports\';renderPatient()">Upload Test Result</button></div></div>':'<div class="glass card"><h3>Quick Actions</h3>'
    +['Medicine Reminder','Follow-up','Report Ready','Extra Test','Condition Check'].map(t=>'<button class="btn small alt" onclick="sendMsg('+p.id+',\''+t+'\')">'+t+'</button>').join('')
    +'<button class="btn small alt" onclick="customMsg('+p.id+')">Custom Message</button>'
    +'<h4>Patient Reply Simulator</h4><input id="replyBox" placeholder="Try: Bukhar hai"><button class="btn small green" onclick="simulateReply('+p.id+')">Simulate Patient Reply</button>'
    +'<h4>Recent Summaries</h4>'+(CURPAT.summaries.length?CURPAT.summaries.slice(0,5).map(x=>'<div class="titem">'+esc(x.text)+'</div>').join(''):'None yet.')+'</div></div>')
    +(CURPAT.alerts.length?'<div class="glass card"><h3>Alerts for this patient</h3>'+CURPAT.alerts.map(alertHtml).join('')+'</div>':'');
  } else if(CURTAB==='medicine'){
    let todayStr=new Date().toISOString().slice(0,10);
    let todaysRem=CURPAT.messages.filter(m=>m.type==='Medicine Reminder'&&String(m.scheduled_at||m.created_at||'').slice(0,10)===todayStr);
    let todaysReplies=CURPAT.summaries.filter(x=>String(x.created_at||'').slice(0,10)===todayStr);
    b.innerHTML='<div class="glass card"><span class="eyebrow">Medicine</span><h3>Medicine Schedule</h3><p class="muted">Time only — no medicine name, as designed. Up to 3 times a day.</p>'+((p.medicine_times||[]).length?'<div class="grid g3">'+(p.medicine_times||[]).map((t,i)=>'<div class="stat s-teal"><b>'+esc(t)+'</b><span>Time '+(i+1)+'</span></div>').join('')+'</div>':'<div class="empty"><b>No medicine times set</b>Add times from the Edit tab.</div>')+'<p style="margin-top:16px">Medicine till (kab tak): <b>'+esc(p.medicine_end||'—')+'</b></p><button class="btn small alt" onclick="CURTAB=\'edit\';renderPatient()">Edit Medicine Times</button><h4>Today\'s Medicine Reminders</h4>'+(todaysRem.length?todaysRem.map(m=>'<div class="titem">'+statusChip(m.status)+' '+esc(m.body)+'<br><small class="muted">'+esc(m.scheduled_at||m.created_at)+'</small></div>').join(''):'<p class="muted">No medicine reminder scheduled for today.</p>')+'<h4>Patient Replies Today</h4>'+(todaysReplies.length?todaysReplies.map(x=>'<div class="titem">'+esc(x.text)+'<br><small class="muted">'+esc(x.created_at)+'</small></div>').join(''):'<p class="muted">No reply recorded today yet.</p>')+'</div>';
  } else if(CURTAB==='messages'){
    b.innerHTML='<div class="glass card"><span class="eyebrow">Messages</span><h3>Message Log — this patient</h3><div style="margin-bottom:14px">'+['Medicine Reminder','Follow-up','Report Ready','Extra Test','Condition Check'].map(t=>'<button class="btn small alt" onclick="sendMsg('+p.id+',\''+t+'\')">'+t+'</button>').join('')+'<button class="btn small alt" onclick="customMsg('+p.id+')">Custom</button></div>'+(CURPAT.messages.length?CURPAT.messages.map(m=>'<div class="titem">'+statusChip(m.status)+' <b>'+esc(m.type)+'</b>'+(m.automatic?' (auto)':'')+'<br>'+esc(m.body)+'<br><small class="muted">'+esc(m.created_at)+'</small>'+(m.status==='Scheduled'?' <button class="btn small red" onclick="stopMsg('+m.id+')">Stop</button>':'')+(m.status.indexOf('Failed (Real')===0?' <button class="btn small green" onclick="retryMsg('+m.id+')">Retry</button>':'')+'</div>').join(''):'<div class="empty"><b>No messages yet</b>Use the buttons above to send the first message.</div>')+'</div>';
  } else if(CURTAB==='calls'){
    b.innerHTML='<div class="glass card"><span class="eyebrow">Voice Calls</span><h3>Call Log — this patient</h3><button class="btn violet" onclick="startCallFor('+p.id+')">Call Patient</button>'+(CURPAT.calls.length?CURPAT.calls.map(callHtml).join(''):'<div class="empty" style="margin-top:16px"><b>No calls yet</b>Press Call Patient to start the first voice call test.</div>')+'</div>';
  } else if(CURTAB==='reports'){
    b.innerHTML='<div class="glass card"><span class="eyebrow">Test Results</span><h3>Test Results — this patient</h3>'+(CURPAT.reports.length?CURPAT.reports.map(r=>'<div class="titem"><b>'+esc(r.name)+'</b>'+(r.description?'<br>'+esc(r.description):'')+(r.result?'<br>Result: '+esc(r.result):'')+(r.file_name?'<br><small class="muted">File: '+esc(r.file_name)+'</small>':'')+(r.file_path?'<br><a href="/api/reports/'+r.id+'/file" target="_blank" rel="noopener">Open Report</a>':'')+'<br><small class="muted">Uploaded by '+esc(r.created_by==='Doctor'?'Doctor':((r.created_by||'')+(r.staff_id?' ('+r.staff_id+(r.role?', '+r.role:'')+')':(r.role?' ('+r.role+')':''))))+' — '+esc((r.created_at||'').replace('T',' '))+'</small></div>').join(''):(p.report_name?'<div class="titem"><b>'+esc(p.report_name)+'</b></div>':'<div class="empty"><b>No test results yet</b>Upload the first test result below — a Report Ready message is scheduled automatically.</div>'))+'<h4>Upload Test Result</h4><label>Test Name</label><input id="repTest" placeholder="e.g. Blood Sugar, X-Ray"><label>Description — what is this report? (required)</label><input id="repDesc" placeholder="What is this report? e.g. Blood Sugar report, Chest X-Ray report"><label>Result</label><input id="repResult" placeholder="e.g. Fasting 118 mg/dL"><label>Report Photo / PDF (optional, max 8 MB)</label><input id="repFile" type="file" accept="image/jpeg,image/png,image/webp,application/pdf"><div class="err" id="repErr"></div><button class="btn small" onclick="addReport('+p.id+')">Upload Test Result (auto Report Ready message)</button></div>';
  } else if(CURTAB==='history'){
    b.innerHTML='<div class="glass card"><span class="eyebrow">Visits</span><h3>Visit History — har follow-up ka record</h3>'+((CURPAT.visits||[]).length?CURPAT.visits.map(v=>'<div class="titem"><span class="badge '+(v.outcome==='Aaya'?'green':'amber')+'">'+esc(v.outcome)+'</span> <b>'+esc((v.visit_date||'').replace('T',' '))+'</b>'+(v.next_followup_at?'<br><small class="muted">Agla follow-up: '+esc(v.next_followup_at.replace('T',' '))+'</small>':'')+(v.note?'<br>'+esc(v.note):'')+'<br><small class="muted">Mark kiya: '+esc(v.created_by||'—')+'</small></div>').join(''):'<div class="empty"><b>No visits yet</b>Follow-up par Aaya / Nahi aaya mark karte hi yahan record ban jayega.</div>')+'</div>'
    +'<div class="glass card"><span class="eyebrow">History</span><h3>Change History — this patient</h3>'+((CURPAT.history||[]).length?CURPAT.history.map(a=>'<div class="titem"><b>'+esc(a.what)+'</b><br><small class="muted">Changed by '+esc(actorLabel(a))+' — '+esc((a.created_at||'').replace('T',' '))+'</small></div>').join(''):'<div class="empty"><b>No changes yet</b>Report uploads and edits for this patient will appear here with who made them.</div>')+'</div>';
  } else if(CURTAB==='edit'){
    b.innerHTML='<div class="glass card"><h3>Edit Patient</h3><div class="fgrid">'
    +fld('e_name','Name',p.name)+fld('e_age','Age',p.age,'number')
    +'<div><label>Gender</label><select id="e_gender"><option value="M"'+(p.gender==='M'?' selected':'')+'>Male (M)</option><option value="F"'+(p.gender==='F'?' selected':'')+'>Female (F)</option><option value="O"'+(p.gender==='O'?' selected':'')+'>Other (O)</option></select></div>'
    +fld('e_mobile','Mobile',p.mobile)+fld('e_disease','Disease',p.disease)
    +'<div><label>Language</label><select id="e_lang">'+['Hindi','Bhojpuri','Magahi'].map(l=>'<option'+(p.language===l?' selected':'')+'>'+l+'</option>').join('')+'</select></div>'
    +fld('e_medend','Medicine End Date',p.medicine_end||'','date')+fld('e_days','Follow-up Days After',p.followup_days,'number')
    +fld('e_fu','Follow-up Date & Time',(p.followup_at||''),'datetime-local')
    +fld('e_weight','Weight',p.weight||'')+fld('e_height','Height',p.height||'')+fld('e_address','Address',p.address||'')+fld('e_report','Report File Name',p.report_name||'')
    +'</div><label>Medicine Times (up to 3)</label><div id="eTimes" class="fgrid">'+[0,1,2].map(i=>'<div><input type="time" class="etime" value="'+esc((p.medicine_times||[])[i]||'')+'"></div>').join('')+'</div>'
    +'<div class="err" id="eErr"></div><button class="btn" onclick="saveEdit('+p.id+')">Save Changes</button></div>';
  }
}
function row(k,v){return '<tr><td class="muted" style="width:40%">'+esc(k)+'</td><td><b>'+esc(v==null?'—':v)+'</b></td></tr>'}
function kv(k,v){return '<div><div class="k">'+esc(k)+'</div><div class="v">'+esc(v==null?'—':v)+'</div></div>'}
function fld(id,label,val,type){return '<div><label>'+label+'</label><input id="'+id+'" type="'+(type||'text')+'" value="'+esc(val==null?'':val)+'"></div>'}
async function saveEdit(id){
  try{
    let times=[...document.querySelectorAll('.etime')].map(x=>x.value).filter(Boolean);
    await api('/api/patients/'+id,'PUT',{name:$('e_name').value,age:parseInt($('e_age').value||0),gender:$('e_gender').value,mobile:$('e_mobile').value,disease:$('e_disease').value,medicine_times:times,medicine_end:$('e_medend').value,language:$('e_lang').value,followup_days:parseInt($('e_days').value||7),followup_at:$('e_fu').value,weight:$('e_weight').value,height:$('e_height').value,address:$('e_address').value,report_name:$('e_report').value});
    alert('Patient updated.');openPatient(id);loadPatients();
  }catch(e){err('eErr',e.message)}
}
async function sendMsg(id,type){try{let d=await api('/api/messages/send','POST',{patient_pk:id,type});alert(type+' — '+d.status+'. '+d.detail);if(CURPAT&&CURPAT.patient.id===id)openPatient(id);loadDash()}catch(e){alert(e.message)}}
async function customMsg(id){let t=prompt('Custom message text:');if(!t)return;try{let d=await api('/api/messages/send','POST',{patient_pk:id,type:'Custom',body:t});alert('Custom message — '+d.status)}catch(e){alert(e.message)}}
async function addReport(id){err('repErr','');let t=$('repTest')?$('repTest').value.trim():'';if(!t){err('repErr','Test name is required (e.g. Blood Sugar).');return}let ds=$('repDesc')?$('repDesc').value.trim():'';if(!ds){err('repErr','Description is required — write what this report is (e.g. Blood Sugar report, Chest X-Ray report).');return}let file=$('repFile')&&$('repFile').files?$('repFile').files[0]:null;if(file&&file.size>8*1024*1024){err('repErr','Report file must be smaller than 8 MB.');return}let fileData='';if(file){fileData=await new Promise((resolve,reject)=>{let reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file)})}try{await api('/api/patients/'+id+'/report','POST',{test_name:t,description:ds,result:$('repResult')?$('repResult').value.trim():'',file_name:file?file.name:'',file_data:fileData});alert('Test result uploaded. Report Ready message scheduled.');openPatient(id)}catch(e){err('repErr',e.message)}}
async function stopAll(id){if(!confirm('Stop all messages for this patient?'))return;await api('/api/patients/'+id+'/stop','POST',{});loadPatients();if(CURPAT&&CURPAT.patient.id===id)openPatient(id)}
async function resumeAll(id){try{await api('/api/patients/'+id+'/resume','POST',{});alert('Messages resumed. Auto reminders dobara schedule ho gaye.');loadPatients();if(CURPAT&&CURPAT.patient.id===id)openPatient(id)}catch(e){alert(e.message)}}
async function archivePatient(id,archive){
  if(archive&&!confirm('Archive this patient? Scheduled messages ruk jayenge. Data delete nahi hoga, wapas la sakte hain.'))return;
  try{await api('/api/patients/'+id+(archive?'/archive':'/unarchive'),'POST',{});
  alert(archive?'Patient archived.':'Patient wapas active ho gaya.');loadPatients();loadDash();
  if(CURPAT&&CURPAT.patient.id===id)openPatient(id);}catch(e){alert(e.message)}
}
async function realCall(id){
  let type=($('c_type')&&$('c_type').value)||'Condition Check';
  if(CURPAT&&CURPAT.patient.id===id&&!$('page-calls').classList.contains('hidden')===false)type='Condition Check';
  if(!confirm('Real phone call shuru karein? Twilio keys lagegi aur call ka paisa lagega.'))return;
  try{let d=await api('/api/calls/real','POST',{patient_pk:id,type:type});
  alert('Real call started. '+d.detail);loadCalls();loadDash();
  if(CURPAT&&CURPAT.patient.id===id)openPatient(id);}catch(e){alert(e.message)}
}
function realCallFromPage(){let id=parseInt($('c_patient').value);if(!id){alert('Add a patient first.');return}realCall(id)}
async function simulateReply(id){let t=$('replyBox').value;if(!t)return;let d=await api('/api/reply/simulate','POST',{patient_pk:id,text:t});alert(d.alert?'RED ALERT created! Check Alerts.':'Reply saved quietly (no alert).');openPatient(id);loadDash()}
/* ---------- Messages page ---------- */
const MSG_TEMPLATES={
 Hindi:{'Medicine Reminder':'Namaste {first} ji, {disease}ki dawai time par le lein. - {hospital}','Follow-up':'Namaste {first} ji, doctor ne aapko milne bulaya hai. Kripya hospital aayein. - {hospital}','Report Ready':'Namaste {first} ji, aapki report taiyaar hai. Kripya hospital aakar le lein. - {hospital}','Extra Test':'Namaste {first} ji, ek extra jaanch karwani hai. Kripya hospital aayein. - {hospital}','Condition Check':'Namaste {first} ji, ab aapki tabiyat kaisi hai? Reply karke batayein. - {hospital}'},
 Bhojpuri:{'Medicine Reminder':'Namaste {first} ji, {disease}ke dawai samay par le liha. - {hospital}','Follow-up':'Namaste {first} ji, doctor sahab raua ke milne bulavle bani. Kripya hospital aa jaai. - {hospital}','Report Ready':'Namaste {first} ji, raua ke report taiyaar ba. Kripya hospital aake le jaai. - {hospital}','Extra Test':'Namaste {first} ji, ek aur jaanch karave ke ba. Kripya hospital aa jaai. - {hospital}','Condition Check':'Namaste {first} ji, ab raua ke tabiyat kaisan ba? Reply karke bataai. - {hospital}'},
 Magahi:{'Medicine Reminder':'Namaste {first} ji, {disease}ke dawai samay par le lihu. - {hospital}','Follow-up':'Namaste {first} ji, doctor sahab aapke milne bulailan he. Kripya hospital aa jaahu. - {hospital}','Report Ready':'Namaste {first} ji, aapke report taiyaar he. Kripya hospital aake le jaahu. - {hospital}','Extra Test':'Namaste {first} ji, ek aur jaanch karaave ke he. Kripya hospital aa jaahu. - {hospital}','Condition Check':'Namaste {first} ji, ab aapke tabiyat kaisan he? Reply karke bataahu. - {hospital}'}
};
function previewMsg(){
  let sel=$('m_patient');if(!sel||!sel.value)return;
  let p=PATIENTS.find(x=>x.id==sel.value);if(!p)return;
  let first=p.name.split(' ')[0];let t=$('m_type').value;
  let lang=MSG_TEMPLATES[p.language]?p.language:'Hindi';
  let tpl=(MSG_TEMPLATES[lang][t]||'');
  if(t!=='Custom')$('m_body').value=tpl.replace('{first}',first)
    .replace('{disease}',p.disease?p.disease+' ':'')
    .replace('{hospital}',(ME&&ME.hospital&&ME.hospital.name)||'Your Hospital');
}
async function composeSend(){
  err('mErr','');okbox('mOk','');
  try{let d=await api('/api/messages/send','POST',{patient_pk:parseInt($('m_patient').value),type:$('m_type').value,body:$('m_body').value});
  okbox('mOk','Message saved — '+d.status+'. '+d.detail);loadMsgs();loadDash();}catch(e){err('mErr',e.message)}
}
async function loadMsgs(){
  let d=await api('/api/messages');let f=$('m_filter')?$('m_filter').value:'';
  let rows=d.messages.filter(m=>!f||m.status===f);
  $('msgLog').innerHTML=rows.length?rows.map(m=>'<tr><td>'+statusChip(m.status)+'</td><td><b>'+esc(m.patient_id)+'</b></td><td>'+esc(m.type)+(m.automatic?' (auto)':'')+'</td><td>'+esc(m.body)+'</td><td class="small muted">'+esc(m.created_at)+'</td><td>'+(m.status==='Scheduled'?'<button class="btn small red" onclick="stopMsg('+m.id+')">Stop</button>':'')+(m.status.indexOf('Failed (Real')===0?'<button class="btn small green" onclick="retryMsg('+m.id+')">Retry</button>':'')+'</td></tr>').join(''):'<tr><td colspan="6">No messages.</td></tr>';
}
async function stopMsg(id){await api('/api/messages/'+id+'/stop','POST',{});loadMsgs();if(CURPAT)openPatient(CURPAT.patient.id)}
async function retryMsg(id){try{let d=await api('/api/messages/'+id+'/retry','POST',{});alert('Retry — '+d.status+'. '+d.detail);loadMsgs();if(CURPAT)openPatient(CURPAT.patient.id);loadDash()}catch(e){alert(e.message)}}
/* ---------- Calls ---------- */
function callHtml(c){
  let tr=[];try{tr=JSON.parse(c.transcript||'[]')}catch(e){}
  return '<div class="titem"><span class="badge '+(c.outcome==='Alert'?'red':'green')+'">'+esc(c.outcome)+'</span> <b>'+esc(c.patient_id)+'</b> '+esc(c.type)+' · '+esc(c.channel||'Browser Test')+(c.status?' · Status: '+esc(c.status):'')+' · '+(c.duration_sec||0)+'s <small class="muted">'+esc(c.created_at)+'</small><br>'+esc(c.summary||'')+(tr.length?'<details style="margin-top:6px"><summary style="cursor:pointer;font-weight:700">See transcript</summary>'+tr.map(t=>'<div class="bubble '+(t.who==='AI'?'b-ai':'b-pat')+'"><b>'+esc(t.who)+':</b> '+esc(t.text)+'</div>').join('')+'</details>':'')+'</div>';
}
async function loadCalls(){let d=await api('/api/calls');$('callLog').innerHTML=d.calls.length?d.calls.map(callHtml).join(''):'<div class="empty"><b>No calls yet</b>Start a call above — the transcript and summary will appear here.</div>'}
function startCallFromPage(){let id=parseInt($('c_patient').value);if(!id){alert('Add a patient first.');return}startCallFor(id,$('c_type').value)}
const CALL_SCRIPTS_BY_LANG={
 Hindi:{
  'Medicine Reminder':['Kya aapne aaj ki dawai time par le li?','Dawai lene ke baad koi dikkat toh nahi hui?','Kya aapko kuch aur batana hai?'],
  'Follow-up':['Doctor ne aapko milne bulaya hai. Kya aap hospital aa sakte hain?','Abhi aapki tabiyat kaisi hai?','Koi dikkat ho toh batayein.'],
  'Report Ready':['Aapki report taiyaar hai. Kya aap hospital aakar le sakte hain?','Report ke baare mein kuch poochna hai?'],
  'Extra Test':['Doctor ne ek extra jaanch karwane ko kaha hai. Kya aap aa sakte hain?','Jaanch se pehle kuch poochna hai?'],
  'Condition Check':['Ab aapki tabiyat kaisi hai?','Bukhar ya dard toh nahi hai?','Dawai regular le rahe hain na?']},
 Bhojpuri:{
  'Medicine Reminder':['Ka raua aaj ke dawai samay par le liha?','Dawai lela ke baad koi dikkat ta na bhail?','Raua ke kuch aur bataave ke ba?'],
  'Follow-up':['Doctor sahab raua ke milne bulavle bani. Ka raua hospital aa sakab?','Abhi raua ke tabiyat kaisan ba?','Koi dikkat ho ta bataai.'],
  'Report Ready':['Raua ke report taiyaar ba. Ka raua hospital aake le sakab?','Report ke baare me kuch poochhe ke ba?'],
  'Extra Test':['Doctor sahab ek aur jaanch karave ke kahle bani. Ka raua aa sakab?','Jaanch se pahile kuch poochhe ke ba?'],
  'Condition Check':['Ab raua ke tabiyat kaisan ba?','Bukhar ya dard ta na ba?','Dawai regular le rahal bani na?']},
 Magahi:{
  'Medicine Reminder':['Ka aap aaj ke dawai samay par le lihu?','Dawai lela ke baad koi dikkat ta na hol?','Aapke kuch aur bataave ke he?'],
  'Follow-up':['Doctor sahab aapke milne bulailan he. Ka aap hospital aa sakhu?','Abhi aapke tabiyat kaisan he?','Koi dikkat ho ta bataahu.'],
  'Report Ready':['Aapke report taiyaar he. Ka aap hospital aake le sakhu?','Report ke baare me kuch poochhe ke he?'],
  'Extra Test':['Doctor sahab ek aur jaanch karaave ke kahlan he. Ka aap aa sakhu?','Jaanch se pahile kuch poochhe ke he?'],
  'Condition Check':['Ab aapke tabiyat kaisan he?','Bukhar ya dard ta na he?','Dawai regular le rahal hu na?']}
};
const CALL_SCRIPTS=CALL_SCRIPTS_BY_LANG.Hindi;
function callScriptFor(p,type){
  let lang=CALL_SCRIPTS_BY_LANG[p&&p.language]?p.language:'Hindi';
  return CALL_SCRIPTS_BY_LANG[lang][type]||CALL_SCRIPTS_BY_LANG[lang]['Condition Check'];
}
let CALL=null;
function pickVoice(){
  try{
    let vs=speechSynthesis.getVoices();
    let pref=vs.filter(v=>/hi|hindi|india/i.test(v.lang+' '+v.name));
    let fem=pref.find(v=>/female|woman|zira|lekha|swara/i.test(v.name))||pref[0]||vs.find(v=>/female|woman/i.test(v.name))||vs[0];
    return fem||null;
  }catch(e){return null}
}
function speak(text,done){
  let el=$('callStatus');if(el)el.textContent='AI is speaking…';
  try{
    speechSynthesis.cancel();
    let u=new SpeechSynthesisUtterance(text);let v=pickVoice();if(v)u.voice=v;
    u.lang=(v&&v.lang)?v.lang:'hi-IN';u.rate=0.9;u.pitch=1.05;
    u.onend=()=>{if(done)done()};u.onerror=()=>{if(done)done()};
    speechSynthesis.speak(u);
    setTimeout(()=>{if(done&&!speechSynthesis.speaking){done();done=null}},Math.max(2500,text.length*110));
  }catch(e){if(done)done()}
}
function startCallFor(id,type){
  let p=PATIENTS.find(x=>x.id===id)||(CURPAT&&CURPAT.patient.id===id?CURPAT.patient:null);
  if(!p){alert('Patient not loaded. Open Patients first.');return}
  type=type||'Condition Check';
  let first=p.name.split(' ')[0];let hosp=ME.hospital.name;
  let qs=callScriptFor(p,type);
  let lines=['Namaste '+first+' ji, hum '+hosp+' se bol rahe hain. Aapki tabiyat ke baare mein kuch sawal poochne ke liye call kiya hai.'].concat(qs);
  CALL={patient:p,type:type,lines:lines,idx:0,transcript:[],start:Date.now(),rec:null,mode:'rec',recShown:false};
  $('callModalRoot').innerHTML='<div class="modal-bg"><div class="modal">'
  +'<div class="ringwrap"><div class="ring">'+initials(p.name)+'</div><h3 style="margin:14px 0 2px">'+esc(p.name)+'</h3><div class="muted">'+esc(p.mobile)+' · '+esc(p.patient_id)+'</div>'
  +'<div class="eq"><i></i><i style="animation-delay:.15s"></i><i style="animation-delay:.3s"></i><i style="animation-delay:.45s"></i><i style="animation-delay:.6s"></i></div>'
  +'<div id="callStatus" style="font-weight:800">Ringing…</div>'
  +'<div class="note" style="text-align:left;margin-top:12px"><b>Laptop Voice Call Test</b> — this call runs in your browser for testing. Real phone calls to patients need a calling provider (Twilio/Exotel) — add keys in Settings.</div></div>'
  +'<label>Call Type</label><select id="callTypeSel">'+Object.keys(CALL_SCRIPTS).map(t=>'<option'+(t===type?' selected':'')+'>'+t+'</option>').join('')+'</select>'
  +'<div class="callmode"><button class="btn violet" id="modeRecBtn" onclick="setCallMode(\'rec\')">▶ Play Recording (Final Voice)</button><button class="btn alt" id="modeLiveBtn" onclick="setCallMode(\'live\')">Live Voice Test</button></div>'
  +'<audio id="callRec" class="callrec" controls preload="auto" style="display:none"></audio>'
  +'<div id="callTranscript" style="margin:12px 0;min-height:90px"></div>'
  +'<label>Patient answer — speak (mic) or type here</label><input id="callReply" placeholder="Patient answer… e.g. Haan dawai le li / Bukhar hai">'
  +'<button class="btn alt" onclick="listenReply()">Listen (Mic)</button><button class="btn" onclick="submitReply()">Send Answer</button>'
  +'<button class="btn red" onclick="endCall()">End Call &amp; Save</button>'
  +'<p class="muted small">Chrome + microphone permission gives voice answers (Hindi). Typing always works. The AI asks only fixed questions — no advice, no diagnosis.</p>'
  +'</div></div>';
  $('callTypeSel').onchange=()=>{CALL.type=$('callTypeSel').value;CALL.lines=['Namaste '+first+' ji, hum '+hosp+' se bol rahe hain. Aapki tabiyat ke baare mein kuch sawal poochne ke liye call kiya hai.'].concat(callScriptFor(CALL.patient,CALL.type));CALL.idx=0;CALL.transcript=[];CALL.recShown=false;$('callTranscript').innerHTML='';startCallFlow();};
  setTimeout(startCallFlow,1500);
}
const CALL_REC={'Medicine Reminder':'/voice/call_medicine.mp3','Follow-up':'/voice/call_followup.mp3','Report Ready':'/voice/call_report.mp3','Extra Test':'/voice/call_test.mp3','Condition Check':'/voice/call_condition.mp3'};
function setCallMode(m){
  if(!CALL)return;CALL.mode=m;
  let rb=$('modeRecBtn'),lb=$('modeLiveBtn');
  if(rb)rb.className='btn '+(m==='rec'?'violet':'alt');if(lb)lb.className='btn '+(m==='live'?'violet':'alt');
  try{speechSynthesis.cancel()}catch(e){}
  let a=$('callRec');if(a&&m!=='rec'){a.pause()}
  CALL.idx=0;CALL.transcript=[];CALL.recShown=false;let box=$('callTranscript');if(box)box.innerHTML='';
  startCallFlow();
}
function startCallFlow(){if(!CALL)return;if(CALL.mode==='rec')playRecording();else askNext();}
function playRecording(){
  if(!CALL)return;
  let a=$('callRec');let el=$('callStatus');
  if(!CALL.recShown){
    CALL.lines.forEach(q=>addBubble('AI',q));
    let first=CALL.patient.name.split(' ')[0];
    addBubble('AI','Dhanyavaad '+first+' ji. Apna khayal rakhein. Kuch dikkat ho toh hospital call karein.');
    CALL.recShown=true;
  }
  if(a){a.style.display='block';a.src=CALL_REC[CALL.type]||CALL_REC['Condition Check'];a.play().catch(()=>{});
    a.onended=()=>{if(el)el.textContent='Recording finished. Patient answer — mic or type, then End Call & Save.'};}
  if(el)el.textContent='Playing final voice recording… listen, then give patient answer (mic or type).';
}
function addBubble(who,text){
  CALL.transcript.push({who:who,text:text});
  let box=$('callTranscript');if(!box)return;
  box.innerHTML+= '<div class="bubble '+(who==='AI'?'b-ai':'b-pat')+'"><b>'+esc(who)+':</b> '+esc(text)+'</div>';
  box.scrollTop=box.scrollHeight;
}
function askNext(){
  if(!CALL)return;
  if(CALL.idx>=CALL.lines.length){finishSpeak();return}
  let q=CALL.lines[CALL.idx];addBubble('AI',q);
  speak(q,()=>{let el=$('callStatus');if(el)el.textContent='Waiting for patient answer… (mic or type)'});
}
function finishSpeak(){
  let first=CALL.patient.name.split(' ')[0];
  let close='Dhanyavaad '+first+' ji. Apna khayal rakhein. Kuch dikkat ho toh hospital call karein.';
  addBubble('AI',close);speak(close,()=>{let el=$('callStatus');if(el)el.textContent='Call finished — press End Call & Save.'});
}
function submitReply(){
  let t=$('callReply').value.trim();if(!t||!CALL)return;
  $('callReply').value='';addBubble('Patient',t);
  if(CALL.mode==='rec'){let el=$('callStatus');if(el)el.textContent='Answer noted. Add more answers or press End Call & Save.';return}
  CALL.idx++;askNext();
}
function listenReply(){
  let SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){alert('Voice recognition is not available in this browser. Please use Chrome, or type the answer.');return}
  try{
    let rec=new SR();rec.lang='hi-IN';rec.interimResults=false;rec.maxAlternatives=1;
    let el=$('callStatus');if(el)el.textContent='Listening… speak now';
    rec.onresult=(e)=>{let t=e.results[0][0].transcript;$('callReply').value=t;submitReply()};
    rec.onerror=()=>{if(el)el.textContent='Mic could not hear. Type the answer instead.'};
    rec.start();CALL.rec=rec;
  }catch(e){alert('Mic could not start. Type the answer instead.')}
}
async function endCall(){
  if(!CALL)return;
  try{speechSynthesis.cancel()}catch(e){}
  let ra=$('callRec');if(ra){try{ra.pause()}catch(e){}}
  if(CALL.rec){try{CALL.rec.stop()}catch(e){}}
  let dur=Math.round((Date.now()-CALL.start)/1000);
  let payload={patient_pk:CALL.patient.id,type:CALL.type,transcript:CALL.transcript,duration_sec:dur,channel:'Browser Test'};
  let pid=CALL.patient.id;CALL=null;
  try{
    let d=await api('/api/calls','POST',payload);
    $('callModalRoot').innerHTML='';
    alert(d.alert?'Call saved. RED ALERT created — check Alerts.\n\nSummary: '+d.summary:'Call saved.\n\nSummary: '+d.summary);
    loadCalls();loadDash();if(CURPAT&&CURPAT.patient.id===pid)openPatient(pid);
  }catch(e){alert(e.message)}
}
/* ---------- Staff / Activity / Settings ---------- */
async function loadStaff(){
  if(ME.role!=='Doctor')return;
  let d=await api('/api/staff');
  $('staffList').innerHTML=d.staff.length?d.staff.map(s=>'<div class="glass pcard"><div class="rowflex"><div class="avatar">'+initials(s.name)+'</div><div><b>'+esc(s.name)+'</b><br><span class="badge">'+esc(s.role)+'</span> <span class="badge '+(s.login_on?'green':'red')+'">Login '+(s.login_on?'ON':'OFF')+'</span></div></div><p class="muted small">Staff ID: <b>'+esc(s.staff_id||'—')+'</b>'+(s.mobile?'<br>Mobile: '+esc(s.mobile):'')+'</p><button class="btn small '+(s.login_on?'red':'green')+'" onclick="toggleStaff('+s.id+')">'+(s.login_on?'Turn Login OFF':'Turn Login ON')+'</button><button class="btn small alt" onclick="resetStaffPw('+s.id+')">Reset Password</button></div>').join(''):'<div class="empty"><b>No staff yet</b>Add your first staff member above — you set their Staff ID + password, and they login with those.</div>';
}
function staffRoleChanged(){$('st_role_custom_wrap').classList.toggle('hidden',$('st_role').value!=='Other');if($('st_role').value==='Other')$('st_role_custom').focus()}
async function addStaff(){let role=$('st_role').value==='Other'?$('st_role_custom').value.trim():$('st_role').value;if(!role){alert('Please type the role');return}try{let d=await api('/api/staff','POST',{name:$('st_name').value.trim(),staff_id:$('st_sid').value.trim(),password:$('st_pw').value,mobile:$('st_mobile').value.trim(),role:role});alert('Staff added. Tell them: Staff ID = '+d.staff_id+' (password is the one you set).');$('st_name').value='';$('st_sid').value='';$('st_pw').value='';$('st_mobile').value='';$('st_role_custom').value='';$('st_role').value='Doctor';staffRoleChanged();loadStaff()}catch(e){alert(e.message)}}
async function toggleStaff(id){await api('/api/staff/'+id+'/toggle','POST',{});loadStaff()}
async function resetStaffPw(id){let np=prompt('New password for this staff member (min 4 characters):');if(!np)return;try{await api('/api/staff/'+id+'/reset-password','POST',{new_password:np});alert('Password reset. Tell the staff member the new password.')}catch(e){alert(e.message)}}
function actorLabel(a){let n=a.actor_name||a.who||'';if(a.actor_id)return n+' ('+a.actor_id+(a.actor_role?', '+a.actor_role:'')+')';return n}
async function loadAct(){let d=await api('/api/activity');$('actList').innerHTML=d.activity.length?d.activity.map(a=>'<div class="titem"><b>'+esc(a.what)+'</b><br><small class="muted">Changed by '+esc(actorLabel(a))+' — '+esc((a.created_at||'').replace('T',' '))+'</small></div>').join(''):'No activity yet.'}
function showBackup(b){let el=$('backupStatus');if(!el)return;el.textContent=b&&b.last_backup?('Last backup: '+b.last_backup+' · '+String(b.modified_at||'').replace('T',' ')+' · '+b.count+' backup(s) kept'):'No backup created yet.'}
async function loadSettings(){
  let d=await api('/api/settings');let s=d.settings||{};
  ['message_channel','default_talk_channel','whisper_command','whisper_model','piper_command','piper_model','whatsapp_provider','msg91_auth_key','msg91_whatsapp_number','msg91_template_language','msg91_wa_template_medicine','msg91_wa_template_followup','msg91_wa_template_report','msg91_wa_template_extra_test','msg91_wa_template_condition','msg91_wa_template_alert','msg91_wa_template_otp','sms_sid','sms_token','whatsapp_from','twilio_content_medicine','twilio_content_followup','twilio_content_report','twilio_content_extra_test','twilio_content_condition','twilio_content_alert','twilio_content_otp','rate_whatsapp','call_public_url','sms_provider','rate_sms','msg91_sender_id','msg91_template_medicine','msg91_template_followup','msg91_template_report','msg91_template_extra_test','msg91_template_condition','msg91_template_alert','msg91_template_otp','sms_from','call_provider','call_sid','call_token','call_from','rate_call_minute'].forEach(k=>{let el=$('set_'+k);if(el&&s[k])el.value=s[k]});
  applyHospital();
  if($('webhookUrl'))$('webhookUrl').textContent=d.webhook_url||'—';
  let pc=$('providerChecklist');
  if(pc){let tick=b=>b?'✅':'⬜';
pc.innerHTML='<div>'+tick(d.whatsapp_provider==='msg91'?d.has_msg91_keys:d.has_whatsapp_keys)+' WhatsApp provider ('+esc(d.whatsapp_provider==='msg91'?'MSG91':'Twilio')+') '+(d.whatsapp_provider==='msg91'?(d.has_msg91_keys?'Auth Key + number bhare hain':'Auth Key + Integrated Number daalo'):(d.has_whatsapp_keys?'keys bhare hain':'SID/token/WhatsApp number daalo'))+'</div>'
    +'<div>'+tick(d.msg91_templates_filled>0)+' MSG91 WhatsApp Template Name: '+d.msg91_templates_filled+'/'+d.msg91_templates_total+' bhare hain</div>'
    +'<div>'+tick(!!d.webhook_url)+' Patient reply webhook URL: <b>'+esc(d.webhook_url||'—')+'</b> — Twilio console me Messaging webhook me daalo (HTTP POST)</div>'
    +'<div>⬜ WhatsApp Business number jodna + template approve karwana — ye provider ki website par hoga, bina iske real WhatsApp nahi chalega</div>'
    +'<div>'+tick(true)+' Message channel: <b>'+esc(d.message_channel==='sms'?'SMS':'WhatsApp (main)')+'</b> — Settings se badal sakte ho</div>'
    +'<div>'+tick(true)+' Default way to talk: <b>'+esc({whatsapp:'WhatsApp (default)',link:'Free Link Call',sms:'SMS',call:'Normal Call'}[d.default_talk_channel]||'WhatsApp (default)')+'</b> — baki option bhi rakhe hain</div>'
    +'<div>'+tick(d.whisper_available||d.piper_available)+' Server voice: Whisper '+(d.whisper_available?'chal raha hai':'install nahi — browser sunega')+', Piper '+(d.piper_available?'chal raha hai':'install nahi — browser bolega')+'</div>'
    +'<div>'+tick(d.sms_provider==='msg91'?d.has_msg91_sms_keys:d.has_sms_keys)+' SMS provider ('+esc(d.sms_provider==='msg91'?'MSG91':'Twilio')+') '+(d.sms_provider==='msg91'?(d.has_msg91_sms_keys?'Auth Key + Sender ID bhare hain, Template ID '+d.msg91_sms_templates_filled+'/'+d.msg91_sms_templates_total:'Auth Key + Sender ID + DLT Template ID daalo'):(d.has_sms_keys?'keys bhare hain':'SID/token/SMS number daalo'))+'</div>'
    +'<div>'+tick(d.has_call_keys)+' Real Call keys '+(d.has_call_keys?'bhare hain':'nahi bhare — browser call test chalega')+'</div>';}
  showBackup(d.backup);
  if($('voiceToolStatus'))$('voiceToolStatus').textContent='Abhi: Whisper '+(d.whisper_available?'server par chal raha hai':'server par nahi hai — browser sunega')+' · Piper '+(d.piper_available?'server par chal raha hai':'server par nahi hai — browser bolega')+'.';
}
async function runBackup(){err('backupErr','');okbox('backupOk','');try{let d=await api('/api/backup/run','POST',{});showBackup(d.backup);okbox('backupOk','Backup created.')}catch(e){err('backupErr',e.message)}}
async function saveSettings(){
  let body={};['message_channel','default_talk_channel','whisper_command','whisper_model','piper_command','piper_model','whatsapp_provider','msg91_auth_key','msg91_whatsapp_number','msg91_template_language','msg91_wa_template_medicine','msg91_wa_template_followup','msg91_wa_template_report','msg91_wa_template_extra_test','msg91_wa_template_condition','msg91_wa_template_alert','msg91_wa_template_otp','sms_sid','sms_token','whatsapp_from','twilio_content_medicine','twilio_content_followup','twilio_content_report','twilio_content_extra_test','twilio_content_condition','twilio_content_alert','twilio_content_otp','rate_whatsapp','call_public_url','sms_provider','rate_sms','msg91_sender_id','msg91_template_medicine','msg91_template_followup','msg91_template_report','msg91_template_extra_test','msg91_template_condition','msg91_template_alert','msg91_template_otp','sms_from','call_provider','call_sid','call_token','call_from','rate_call_minute'].forEach(k=>{let el=$('set_'+k);body[k]=el?el.value:''});
  await api('/api/settings','POST',body);okbox('smsOk','Settings saved.');loadSettings();
}
async function testSms(){
  err('smsErr','');okbox('smsOk','');
  let d=await api('/api/settings/test-sms','POST',{to:$('test_sms_to').value});
  if(d.ok)okbox('smsOk',d.message);else err('smsErr',d.message);
}
async function testWhatsapp(){
  err('smsErr','');okbox('smsOk','');
  let d=await api('/api/settings/test-whatsapp','POST',{to:$('test_wa_to').value});
  if(d.ok)okbox('smsOk',d.message);else err('smsErr',d.message);
}
async function saveProfile(){
  err('profErr','');okbox('profOk','');
  try{
    let d=await api('/api/hospital/profile','POST',{name:$('prof_name').value,address:$('prof_address').value,mobile:$('prof_mobile').value,email:$('prof_email').value});
    ME.hospital.name=d.hospital.name;ME.hospital.address=d.hospital.address;
    ME.hospital.mobile=d.hospital.mobile;ME.hospital.email=d.hospital.email;
    applyHospital();okbox('profOk','Hospital profile saved.');
  }catch(e){err('profErr',e.message)}
}
async function uploadLogo(){
  err('logoErr','');okbox('logoOk','');
  let file=$('logoFile')&&$('logoFile').files?$('logoFile').files[0]:null;
  if(!file){err('logoErr','Pehle logo photo choose karein.');return}
  try{
    let dataUrl=await new Promise((resolve,reject)=>{
      let img=new Image();let url=URL.createObjectURL(file);
      img.onload=()=>{
        let scale=Math.min(1,256/Math.max(img.width,img.height));
        let cv=document.createElement('canvas');
        cv.width=Math.max(1,Math.round(img.width*scale));
        cv.height=Math.max(1,Math.round(img.height*scale));
        cv.getContext('2d').drawImage(img,0,0,cv.width,cv.height);
        URL.revokeObjectURL(url);
        resolve(cv.toDataURL(file.type==='image/png'?'image/png':'image/jpeg',0.9));
      };
      img.onerror=reject;img.src=url;
    });
    let ext=dataUrl.indexOf('data:image/png')===0?'.png':'.jpg';
    let d=await api('/api/hospital/logo','POST',{file_name:'logo'+ext,file_data:dataUrl});
    ME.hospital.logo_url=d.logo_url;applyHospital();okbox('logoOk','Logo saved.');
  }catch(e){err('logoErr',e.message||'Logo upload nahi hua.')}
}
async function removeLogo(){
  err('logoErr','');okbox('logoOk','');
  try{await api('/api/hospital/logo/remove','POST',{});
  ME.hospital.logo_url='';applyHospital();okbox('logoOk','Logo removed.');}
  catch(e){err('logoErr',e.message)}
}
async function testCall(){
  err('callErr','');okbox('callOk','');
  let d=await api('/api/settings/test-call','POST',{});
  if(d.ok)okbox('callOk',d.message);else err('callErr',d.message);
}
const TAGLINES=['Medicine reminders, without the phone tag.','Follow-ups that never slip.','Reports, announced the moment they are ready.','A calm voice call, in their own language.'];
let _ti=0;setInterval(()=>{let el=$('tagline');if(!el||$('authView').classList.contains('hidden'))return;el.classList.add('out');setTimeout(()=>{_ti=(_ti+1)%TAGLINES.length;el.textContent=TAGLINES[_ti];el.classList.remove('out')},560)},4200);
let _deferredInstall=null;
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();_deferredInstall=e;let b=$('installBtn');if(b)b.classList.remove('hidden');let h=$('installHint');if(h)h.classList.add('hidden')});
async function installApp(){if(!_deferredInstall){alert('Install as app: browser menu → Add to Home Screen');return}_deferredInstall.prompt();try{await _deferredInstall.userChoice}catch(e){}_deferredInstall=null;let b=$('installBtn');if(b)b.classList.add('hidden')}
if('serviceWorker' in navigator){window.addEventListener('load',()=>{navigator.serviceWorker.register('/sw.js').catch(()=>{})})}
(async()=>{try{await api('/api/me');enterApp()}catch(e){firstRunCheck()}})();
if(window.speechSynthesis){speechSynthesis.getVoices();speechSynthesis.onvoiceschanged=()=>speechSynthesis.getVoices();}


/* ===== Left panel: asal Comn Studio wala gradient (simplex noise, unhi ki technique) ===== */
(function(){
  let cv=document.getElementById('authFlow');if(!cv)return;
  if(window.matchMedia('(max-width:900px)').matches||(navigator.deviceMemory&&navigator.deviceMemory<=2))return;
  let gl;
  try{gl=cv.getContext('webgl',{alpha:false,antialias:false,depth:false,powerPreference:'low-power'})}catch(e){return}
  if(!gl)return;
  let vs='attribute vec2 a_position;void main(){gl_Position=vec4(a_position,0.0,1.0);}';
  let fs=[
  'precision highp float;',
  'uniform vec2 u_resolution;',
  'uniform float u_time;',
  'uniform vec3 u_colors[5];',
  'vec3 permute(vec3 x){return mod(((x*34.0)+1.0)*x,289.0);}',
  'float snoise(vec2 v){',
  '  const vec4 C=vec4(0.211324865405187,0.366025403784439,-0.577350269189626,0.024390243902439);',
  '  vec2 i=floor(v+dot(v,C.yy));',
  '  vec2 x0=v-i+dot(i,C.xx);',
  '  vec2 i1=(x0.x>x0.y)?vec2(1.0,0.0):vec2(0.0,1.0);',
  '  vec4 x12=x0.xyxy+C.xxzz;',
  '  x12.xy-=i1;',
  '  i=mod(i,289.0);',
  '  vec3 p=permute(permute(i.y+vec3(0.0,i1.y,1.0))+i.x+vec3(0.0,i1.x,1.0));',
  '  vec3 m=max(0.5-vec3(dot(x0,x0),dot(x12.xy,x12.xy),dot(x12.zw,x12.zw)),0.0);',
  '  m=m*m;m=m*m;',
  '  vec3 x=2.0*fract(p*C.www)-1.0;',
  '  vec3 h=abs(x)-0.5;',
  '  vec3 ox=floor(x+0.5);',
  '  vec3 a0=x-ox;',
  '  m*=1.79284291400159-0.85373472095314*(a0*a0+h*h);',
  '  vec3 g;',
  '  g.x=a0.x*x0.x+h.x*x0.y;',
  '  g.yz=a0.yz*x12.xz+h.yz*x12.yw;',
  '  return 130.0*dot(m,g);',
  '}',
  'float fbm(vec2 q){',
  '  float v=0.0;float a=0.55;',
  '  for(int i=0;i<4;i++){v+=a*snoise(q);q=q*2.03+vec2(17.3,9.1);a*=0.5;}',
  '  return v;',
  '}',
  'float cH(vec2 p,float t){',
  '  float A=u_resolution.x/u_resolution.y;',
  '  vec2 cc=vec2(A*0.30,0.42);',
  '  vec2 q=p-cc;',
  '  float r=length(q)*2.2;',
  '  float ang=atan(q.y,q.x);',
  '  float w=snoise(q*2.2+vec2(t*0.06,0.0));',
  '  float tw=ang+7.0*log(r+0.12)-t*0.22+w*1.1;',
  '  float a=sin(tw)+sin(tw*2.0)*0.18;',
  '  float b=sin(ang*2.0-5.0*log(r+0.12)+t*0.16+w*0.7);',
  '  float c=sin(ang*3.0+9.0*log(r+0.12)+t*0.36)*exp(-r*2.6);',
  '  float rip=sin(r*13.0-t*0.55);',
  '  return a*0.66+b*0.26+c*0.38+rip*0.20+snoise(q*5.0+vec2(t*0.09,0.0))*0.20;',
  '}',
  'void main(){',
  '  vec2 st=gl_FragCoord.xy/u_resolution.xy;',
  '  float A=u_resolution.x/u_resolution.y;',
  '  vec2 p=st*vec2(A,1.0);',
  '  float t=u_time;',
  '  vec2 cc=vec2(A*0.30,0.42);',
  '  vec2 q=p-cc;',
  '  float r=length(q)*2.2;',
  '  float ang=atan(q.y,q.x);',
  '  float fall=exp(-r*0.70);',
  '  vec2 mq=(p-vec2(A*0.22,0.62))/vec2(A*0.27,0.20);',
  '  float mask=smoothstep(1.0,0.55,length(mq));',
  '  vec2 mqB=(p-vec2(A*0.20,0.345))/vec2(A*0.26,0.055);',
  '  mask=max(mask,smoothstep(1.0,0.5,length(mqB))*0.9);',
  '  float dimF=1.0-0.8*mask;',
  '  vec3 col=vec3(0.005,0.005,0.016);',
  '  vec2 nw=p*1.6+fbm(p*1.1-vec2(t*0.008,0.0))*1.3;',
  '  float neb=fbm(nw+vec2(t*0.01,0.0))*0.5+0.5;',
  '  col+=mix(vec3(0.020,0.010,0.100),u_colors[2],neb)*neb*0.34*(1.0-0.3*mask);',
  '  col+=u_colors[3]*pow(max(fbm(nw*1.7+4.7),0.0),2.0)*0.10;',
  '  float e=0.012;',
  '  float hC=cH(p,t);',
  '  float hX=cH(p+vec2(e,0.0),t);',
  '  float hY=cH(p+vec2(0.0,e),t);',
  '  vec3 N=normalize(vec3((hC-hX)/e*0.035,1.0,(hC-hY)/e*0.035));',
  '  vec3 L=normalize(vec3(-0.5,0.8,0.6));',
  '  float diff=max(dot(N,L),0.0);',
  '  float spec=pow(max(dot(reflect(-L,N),vec3(0.0,0.0,1.0)),0.0),60.0);',
  '  float w=snoise(q*2.2+vec2(t*0.06,0.0));',
  '  float twp=ang+7.0*log(r+0.12)-t*0.22+w*1.1;',
  '  float far1=pow(sin(twp*0.9+1.7)*0.5+0.5,3.0)*exp(-r*1.1);',
  '  col+=u_colors[2]*far1*0.35*dimF;',
  '  vec3 body=mix(u_colors[4],u_colors[2],smoothstep(-0.15,1.15,hC));',
  '  body=mix(body,u_colors[3],pow(smoothstep(0.2,1.2,hC),2.0)*0.7);',
  '  col+=body*(0.22+0.78*diff)*fall*1.6*(1.0-0.6*mask);',
  '  col+=mix(u_colors[3],u_colors[2],smoothstep(0.0,1.4,r))*(0.5+0.5*sin(ang-t*0.22-r*1.5))*(exp(-r*0.30)*0.10+0.028)*(1.0-0.5*mask);',
  '  float streak=pow(max(sin(twp),0.0),14.0);',
  '  col+=vec3(0.85,0.98,0.96)*streak*fall*0.55*dimF;',
  '  col+=vec3(0.80,0.97,0.94)*pow(max(sin(twp-1.9),0.0),18.0)*fall*0.30*dimF;',
  '  col+=u_colors[3]*exp(-r*r*3.5)*(0.5+0.5*sin(twp))*0.08*dimF;',
  '  col+=u_colors[2]*pow(max(sin(twp-0.45),0.0),10.0)*fall*0.35*dimF;',
  '  float near1=pow(sin(ang*1.0+5.0*log(r+0.30)-t*0.30+w)*0.5+0.5,2.0)*exp(-r*0.45);',
  '  col+=u_colors[3]*near1*0.13*dimF;',
  '  for(int k=0;k<3;k++){',
  '    float ph=fract(t*0.055+float(k)*0.3333);',
  '    float R=ph*2.7;',
  '    float band=exp(-pow((r-R)*5.5,2.0));',
  '    col+=mix(u_colors[3],vec3(0.88,0.99,0.97),0.4)*band*mix(0.60,0.34,ph)*0.5*dimF;',
  '  }',
  '  col+=vec3(0.92,0.95,1.0)*spec*fall*0.8*dimF;',
  '  float g=snoise(p*36.0+vec2(t*0.25,-t*0.15));',
  '  col+=vec3(1.0)*smoothstep(0.94,1.0,g)*(0.3+0.7*abs(sin(t*1.0+g*40.0)))*0.28;',
  '  float g2=snoise(p*95.0-vec2(t*0.1,0.0));',
  '  col+=vec3(0.9,0.95,1.0)*smoothstep(0.965,1.0,g2)*0.35;',
  '  col*=0.97+0.03*sin(t*0.18);',
  '  col=mix(col,col*0.60+vec3(0.003,0.003,0.010),mask*0.42);',
  '  vec2 mq2=(p-vec2(A*0.75,0.52))/vec2(A*0.24,0.44);',
  '  float mask2=smoothstep(1.0,0.6,length(mq2));',
  '  col=mix(col,col*0.55+vec3(0.003,0.003,0.010),mask2*0.38);',
  '  float vig=1.0-length(st-0.5)*0.28;',
  '  col*=vig;',
  '  col*=1.0-0.15*exp(-r*r*3.0);',
  '  col=mix(col,smoothstep(0.0,1.0,col),0.18);',
  '  col=mix(vec3(dot(col,vec3(0.299,0.587,0.114))),col,1.08);',
  '  col+=(fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453)-0.5)*0.010;',
  '  gl_FragColor=vec4(col,1.0);',
  '}'
  ].join('\n');
  function sh(type,s){let o=gl.createShader(type);gl.shaderSource(o,s);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS)){return null}return o}
  let vsh=sh(gl.VERTEX_SHADER,vs),fsh=sh(gl.FRAGMENT_SHADER,fs);
  if(!vsh||!fsh)return;
  let pr=gl.createProgram();gl.attachShader(pr,vsh);gl.attachShader(pr,fsh);gl.linkProgram(pr);
  if(!gl.getProgramParameter(pr,gl.LINK_STATUS))return;
  gl.useProgram(pr);let wrap=document.querySelector('.authwrap');if(wrap){wrap.prepend(cv)}document.body.classList.add('glfx');
  /* Rang: page ke apne violet/indigo, Comn wale style me */
  let PALETTE=new Float32Array([
    0.58,0.35,0.95,
    0.05,0.10,0.32,
    0.30,0.12,0.55,
    0.10,0.72,0.69,
    0.03,0.015,0.08
  ]);
  gl.uniform3fv(gl.getUniformLocation(pr,'u_colors'),PALETTE);
  let buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,-1,1,1,-1,1,1]),gl.STATIC_DRAW);
  let loc=gl.getAttribLocation(pr,'a_position');gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
  let uT=gl.getUniformLocation(pr,'u_time'),uR=gl.getUniformLocation(pr,'u_resolution');
  function size(){let d=0.5;let w=Math.min(cv.clientWidth*d,1600)|0,hh=Math.min(cv.clientHeight*d,1200)|0;if(cv.width!==w||cv.height!==hh){cv.width=w;cv.height=hh;gl.viewport(0,0,w,hh);gl.uniform2f(uR,w,hh)}}
  let start=performance.now(),last=start,elapsed=0,lastDraw=0;
  (function loop(now){
    requestAnimationFrame(loop);
    if(document.hidden||!cv.clientWidth){last=now;return}
    if(now-lastDraw<33)return;
    lastDraw=now;
    let delta=Math.min((now-last)/1000,0.1);last=now;elapsed+=delta;
    size();
    gl.uniform1f(uT,elapsed*1.8);
    gl.drawArrays(gl.TRIANGLES,0,6);
  })(start);
})();

</script></body></html>
"""

# Precompute once at startup: homepage bytes, its gzip form (sent as-is
# to browsers that accept gzip — no per-request compression CPU), ETags.
HTML_BYTES = HTML.encode()
HTML_GZIP = gzip.compress(HTML_BYTES, 9)
HTML_ETAG = '"' + hashlib.sha256(HTML_BYTES).hexdigest()[:16] + '"'
MANIFEST_BYTES = MANIFEST.encode()
MANIFEST_ETAG = '"' + hashlib.sha256(MANIFEST_BYTES).hexdigest()[:16] + '"'
SW_BYTES = SERVICE_WORKER.encode()
SW_ETAG = '"' + hashlib.sha256(SW_BYTES).hexdigest()[:16] + '"'

class Server(ThreadingHTTPServer):
    # Default accept queue is only 5 — under a burst most connections
    # timed out before the app ever saw them. 2048 lets them queue.
    request_queue_size = 2048
    daemon_threads = True
    allow_reuse_address = True

def main():
    init_db()
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    os.makedirs(BACKUP_DIR, exist_ok=True)
    threading.Thread(target=scheduler_loop, daemon=True).start()
    threading.Thread(target=backup_loop, daemon=True).start()
    server = Server((HOST, PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"Voice AI Care running at http://127.0.0.1:{PORT}", flush=True)
    try:
        import socket as _s
        _sk = _s.socket(_s.AF_INET, _s.SOCK_DGRAM); _sk.connect(("8.8.8.8", 80))
        _ip = _sk.getsockname()[0]; _sk.close()
        print(f"On your phone (same Wi-Fi): http://{_ip}:{PORT}", flush=True)
    except Exception:
        pass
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
