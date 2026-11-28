import { integer, sqliteTable, text } from "drizzle-orm/sqlite-core";

export const hospitals = sqliteTable("hospitals", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  name: text("name").notNull(),
  address: text("address").notNull(),
  hospitalCode: text("hospital_code").notNull().unique(),
  mobile: text("mobile").notNull(),
  email: text("email").notNull(),
  password: text("password").notNull(),
  createdAt: integer("created_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});

export const staff = sqliteTable("staff", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  hospitalId: integer("hospital_id")
    .notNull()
    .references(() => hospitals.id),
  name: text("name").notNull(),
  mobile: text("mobile").notNull(),
  role: text("role", { enum: ["doctor", "nurse"] }).notNull(),
  active: integer("active", { mode: "boolean" }).notNull().default(true),
  createdAt: integer("created_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});

export const patients = sqliteTable("patients", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  hospitalId: integer("hospital_id")
    .notNull()
    .references(() => hospitals.id),
  patientCode: text("patient_code").notNull(),
  name: text("name").notNull(),
  age: integer("age").notNull(),
  gender: text("gender", { enum: ["M", "F", "O"] }).notNull(),
  mobile: text("mobile").notNull(),
  disease: text("disease").notNull().default(""),
  language: text("language", { enum: ["Hindi", "Bhojpuri", "Magahi"] })
    .notNull()
    .default("Hindi"),
  medicineTimes: text("medicine_times").notNull().default("[]"),
  medicineUntil: text("medicine_until"),
  followUpDate: text("follow_up_date"),
  followUpTime: text("follow_up_time").notNull().default("10:00"),
  followUpDays: integer("follow_up_days"),
  weight: text("weight"),
  height: text("height"),
  address: text("address"),
  consent: integer("consent", { mode: "boolean" }).notNull().default(false),
  messagesOff: integer("messages_off", { mode: "boolean" })
    .notNull()
    .default(false),
  conditionEveryDays: integer("condition_every_days"),
  slipBlobKey: text("slip_blob_key"),
  reportBlobKey: text("report_blob_key"),
  reportName: text("report_name"),
  createdBy: text("created_by").notNull().default(""),
  createdAt: integer("created_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});

export const messages = sqliteTable("messages", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  hospitalId: integer("hospital_id")
    .notNull()
    .references(() => hospitals.id),
  patientId: integer("patient_id")
    .notNull()
    .references(() => patients.id),
  kind: text("kind", {
    enum: ["medicine", "followup", "report", "test", "condition", "manual"],
  }).notNull(),
  channel: text("channel", { enum: ["SMS", "WhatsApp"] }).notNull(),
  body: text("body").notNull(),
  status: text("status", {
    enum: ["scheduled", "sent", "cancelled", "stopped"],
  })
    .notNull()
    .default("scheduled"),
  dueDate: text("due_date").notNull(),
  dueTime: text("due_time").notNull(),
  auto: integer("auto", { mode: "boolean" }).notNull().default(true),
  reply: text("reply"),
  replyAt: integer("reply_at", { mode: "timestamp_ms" }),
  createdAt: integer("created_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});

export const alerts = sqliteTable("alerts", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  hospitalId: integer("hospital_id")
    .notNull()
    .references(() => hospitals.id),
  patientId: integer("patient_id")
    .notNull()
    .references(() => patients.id),
  text: text("text").notNull(),
  reason: text("reason").notNull(),
  seen: integer("seen", { mode: "boolean" }).notNull().default(false),
  createdAt: integer("created_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});

export const activity = sqliteTable("activity", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  hospitalId: integer("hospital_id")
    .notNull()
    .references(() => hospitals.id),
  actor: text("actor").notNull(),
  text: text("text").notNull(),
  createdAt: integer("created_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});

export const summaries = sqliteTable("summaries", {
  id: integer("id").primaryKey({ autoIncrement: true }),
  hospitalId: integer("hospital_id")
    .notNull()
    .references(() => hospitals.id),
  patientId: integer("patient_id")
    .notNull()
    .references(() => patients.id),
  text: text("text").notNull(),
  createdAt: integer("created_at", { mode: "timestamp_ms" })
    .notNull()
    .$defaultFn(() => new Date()),
});
