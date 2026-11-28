DROP TABLE IF EXISTS entries;
--> statement-breakpoint
CREATE TABLE hospitals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  address TEXT NOT NULL,
  hospital_code TEXT NOT NULL UNIQUE,
  mobile TEXT NOT NULL,
  email TEXT NOT NULL,
  password TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE staff (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
  name TEXT NOT NULL,
  mobile TEXT NOT NULL,
  role TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE patients (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
  patient_code TEXT NOT NULL,
  name TEXT NOT NULL,
  age INTEGER NOT NULL,
  gender TEXT NOT NULL,
  mobile TEXT NOT NULL,
  disease TEXT NOT NULL DEFAULT '',
  language TEXT NOT NULL DEFAULT 'Hindi',
  medicine_times TEXT NOT NULL DEFAULT '[]',
  medicine_until TEXT,
  follow_up_date TEXT,
  follow_up_time TEXT NOT NULL DEFAULT '10:00',
  follow_up_days INTEGER,
  weight TEXT,
  height TEXT,
  address TEXT,
  consent INTEGER NOT NULL DEFAULT 0,
  messages_off INTEGER NOT NULL DEFAULT 0,
  condition_every_days INTEGER,
  slip_blob_key TEXT,
  report_blob_key TEXT,
  report_name TEXT,
  created_by TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
  patient_id INTEGER NOT NULL REFERENCES patients(id),
  kind TEXT NOT NULL,
  channel TEXT NOT NULL,
  body TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'scheduled',
  due_date TEXT NOT NULL,
  due_time TEXT NOT NULL,
  auto INTEGER NOT NULL DEFAULT 1,
  reply TEXT,
  reply_at INTEGER,
  created_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
  patient_id INTEGER NOT NULL REFERENCES patients(id),
  text TEXT NOT NULL,
  reason TEXT NOT NULL,
  seen INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE activity (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
  actor TEXT NOT NULL,
  text TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE summaries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
  patient_id INTEGER NOT NULL REFERENCES patients(id),
  text TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
