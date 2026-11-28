// Voice AI Care Demo — server actions.
//
// Demo only: passwords and OTPs are stored/checked in plain form so the
// demo is testable end to end. Messages are simulated (no real SMS or
// WhatsApp is sent); sending is modelled as scheduled rows that flip to
// "sent" when their due time arrives.

import {
defineAction,
z,
type ActionsModule,
type SpaceDb,
} from "@hatch/space-sdk";
import { and, asc, desc, eq } from "drizzle-orm";
import * as schema from "./schema";

type Db = SpaceDb<typeof schema>;

// ---------- shared helpers ----------

function addDays(dateStr: string, days: number): string {
  const d = new Date(`${dateStr}T00:00:00`);
  d.setDate(d.getDate() + days);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function slotLabel(time: string): string {
  const hour = Number(time.split(":")[0] ?? 0);
  if (hour < 11) return "morning";
  if (hour < 16) return "afternoon";
  if (hour < 20) return "evening";
  return "night";
}

function fmtTime(time: string): string {
  const [hRaw = "0", mRaw = "00"] = time.split(":");
  let h = Number(hRaw);
  const suffix = h >= 12 ? "PM" : "AM";
  h = h % 12 === 0 ? 12 : h % 12;
  return `${h}:${mRaw} ${suffix}`;
}

function fmtDate(dateStr: string): string {
  const d = new Date(`${dateStr}T00:00:00`);
  return d.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

type PatientRow = typeof schema.patients.$inferSelect;
type HospitalRow = typeof schema.hospitals.$inferSelect;

function medicineBody(h: HospitalRow, p: PatientRow, time: string): string {
  return `Namaste ${p.name} ji, this is ${h.name}. It is time for your ${slotLabel(time)} medicine (${fmtTime(time)}). Please take it on time. Reply YES after taking it.`;
}

function followUpBody(h: HospitalRow, p: PatientRow): string {
  return `Namaste ${p.name} ji, this is ${h.name}. The doctor has asked you to come for a check-up on ${p.followUpDate ? fmtDate(p.followUpDate) : "the scheduled date"} at ${fmtTime(p.followUpTime)}. Please visit the hospital.`;
}

function reportBody(h: HospitalRow, p: PatientRow): string {
  return `Namaste ${p.name} ji, this is ${h.name}. Your report${p.reportName ? ` (${p.reportName})` : ""} is ready. Please visit the hospital and meet the doctor.`;
}

function testBody(h: HospitalRow, p: PatientRow, testName: string): string {
  return `Namaste ${p.name} ji, this is ${h.name}. The doctor has advised one more test: ${testName}. Please get it done soon and visit the hospital.`;
}

function conditionBody(h: HospitalRow, p: PatientRow): string {
  return `Namaste ${p.name} ji, this is ${h.name}. How are you feeling today? Please reply and tell us — do you have fever, pain, or any breathing problem?`;
}

async function logActivity(
  db: Db,
  hospitalId: number,
  actor: string,
  text: string,
) {
  await db.insert(schema.activity).values({ hospitalId, actor, text });
}

async function getPatient(db: Db, patientId: number): Promise<PatientRow> {
  const rows = await db
    .select()
    .from(schema.patients)
    .where(eq(schema.patients.id, patientId))
    .limit(1);
  const p = rows[0];
  if (!p) throw new Error("Patient not found.");
  return p;
}

async function getHospital(db: Db, hospitalId: number): Promise<HospitalRow> {
  const rows = await db
    .select()
    .from(schema.hospitals)
    .where(eq(schema.hospitals.id, hospitalId))
    .limit(1);
  const h = rows[0];
  if (!h) throw new Error("Hospital not found.");
  return h;
}

function patientTimes(p: PatientRow): string[] {
  try {
    const parsed: unknown = JSON.parse(p.medicineTimes);
    if (Array.isArray(parsed)) {
      return parsed.filter((t): t is string => typeof t === "string");
    }
  } catch {
    /* fall through */
  }
  return [];
}

/** Create the daily medicine reminder rows (SMS + WhatsApp) for one day. */
async function ensureMedicineMessages(
  db: Db,
  h: HospitalRow,
  p: PatientRow,
  date: string,
) {
  if (p.messagesOff || !p.consent) return;
  if (p.medicineUntil && date > p.medicineUntil) return;
  const times = patientTimes(p);
  for (const time of times) {
    const existing = await db
      .select({ id: schema.messages.id })
      .from(schema.messages)
      .where(
        and(
          eq(schema.messages.patientId, p.id),
          eq(schema.messages.kind, "medicine"),
          eq(schema.messages.dueDate, date),
          eq(schema.messages.dueTime, time),
        ),
      )
      .limit(1);
    if (existing.length > 0) continue;
    const body = medicineBody(h, p, time);
    await db.insert(schema.messages).values([
      {
        hospitalId: h.id,
        patientId: p.id,
        kind: "medicine",
        channel: "WhatsApp",
        body,
        dueDate: date,
        dueTime: time,
        auto: true,
      },
      {
        hospitalId: h.id,
        patientId: p.id,
        kind: "medicine",
        channel: "SMS",
        body,
        dueDate: date,
        dueTime: time,
        auto: true,
      },
    ]);
  }
}

/** Create the follow-up reminder rows for the follow-up day. */
async function ensureFollowUpMessages(db: Db, h: HospitalRow, p: PatientRow) {
  if (p.messagesOff || !p.consent || !p.followUpDate) return;
  const existing = await db
    .select({ id: schema.messages.id })
    .from(schema.messages)
    .where(
      and(
        eq(schema.messages.patientId, p.id),
        eq(schema.messages.kind, "followup"),
        eq(schema.messages.dueDate, p.followUpDate),
      ),
    )
    .limit(1);
  if (existing.length > 0) return;
  const body = followUpBody(h, p);
  await db.insert(schema.messages).values([
    {
      hospitalId: h.id,
      patientId: p.id,
      kind: "followup",
      channel: "WhatsApp",
      body,
      dueDate: p.followUpDate,
      dueTime: p.followUpTime,
      auto: true,
    },
    {
      hospitalId: h.id,
      patientId: p.id,
      kind: "followup",
      channel: "SMS",
      body,
      dueDate: p.followUpDate,
      dueTime: p.followUpTime,
      auto: true,
    },
  ]);
}

/** Create today's condition-check rows when the patient's schedule says so. */
async function ensureConditionMessages(
  db: Db,
  h: HospitalRow,
  p: PatientRow,
  today: string,
) {
  if (p.messagesOff || !p.consent || !p.conditionEveryDays) return;
  const created = p.createdAt;
  const createdDate = `${created.getFullYear()}-${String(created.getMonth() + 1).padStart(2, "0")}-${String(created.getDate()).padStart(2, "0")}`;
  const daysSince = Math.round(
    (new Date(`${today}T00:00:00`).getTime() -
      new Date(`${createdDate}T00:00:00`).getTime()) /
      86400000,
  );
  if (daysSince <= 0 || daysSince % p.conditionEveryDays !== 0) return;
  const existing = await db
    .select({ id: schema.messages.id })
    .from(schema.messages)
    .where(
      and(
        eq(schema.messages.patientId, p.id),
        eq(schema.messages.kind, "condition"),
        eq(schema.messages.dueDate, today),
      ),
    )
    .limit(1);
  if (existing.length > 0) return;
  const body = conditionBody(h, p);
  await db.insert(schema.messages).values([
    {
      hospitalId: h.id,
      patientId: p.id,
      kind: "condition",
      channel: "WhatsApp",
      body,
      dueDate: today,
      dueTime: "11:00",
      auto: true,
    },
    {
      hospitalId: h.id,
      patientId: p.id,
      kind: "condition",
      channel: "SMS",
      body,
      dueDate: today,
      dueTime: "11:00",
      auto: true,
    },
  ]);
}

/** Flip every due scheduled message to "sent" (the simulated sending). */
async function processDueMessages(db: Db, hospitalId: number, now: string) {
  const today = now.slice(0, 10);
  const rows = await db
    .select()
    .from(schema.messages)
    .where(
      and(
        eq(schema.messages.hospitalId, hospitalId),
        eq(schema.messages.status, "scheduled"),
      ),
    );
  for (const m of rows) {
    if (`${m.dueDate}T${m.dueTime}` <= now) {
      await db
        .update(schema.messages)
        .set({ status: "sent" })
        .where(eq(schema.messages.id, m.id));
    }
  }
  void today;
}

/** Seed the demo hospital, staff and sample patients exactly once. */
async function ensureSeed(db: Db, today: string) {
  const existing = await db
    .select({ id: schema.hospitals.id })
    .from(schema.hospitals)
    .where(eq(schema.hospitals.hospitalCode, "sevaaspatal"))
    .limit(1);
  if (existing.length > 0) return;

  const hospRows = await db
    .insert(schema.hospitals)
    .values({
      name: "Seva Hospital",
      address: "Main Road, Aurangabad, Bihar 824101",
      hospitalCode: "sevaaspatal",
      mobile: "9876543210",
      email: "seva.hospital@gmail.com",
      password: "Seva@1234",
    })
    .returning({ id: schema.hospitals.id });
  const hosp = hospRows[0];
  if (!hosp) throw new Error("Seed failed: hospital not created.");
  const hid = hosp.id;

  await db.insert(schema.staff).values([
    { hospitalId: hid, name: "Dr. Sharma", mobile: "9876543210", role: "doctor" },
    { hospitalId: hid, name: "Sunita Nurse", mobile: "9812345678", role: "nurse" },
  ]);

  const h = await getHospital(db, hid);
  const tomorrow = addDays(today, 1);
  const inThreeDays = addDays(today, 3);
  const inFiveDays = addDays(today, 5);

  const seedPatients: Array<typeof schema.patients.$inferInsert> = [
    {
      hospitalId: hid,
      patientCode: "RAM45M",
      name: "Ramesh Kumar",
      age: 45,
      gender: "M",
      mobile: "9811111111",
      disease: "Sugar (Diabetes)",
      language: "Bhojpuri",
      medicineTimes: JSON.stringify(["08:00", "21:00"]),
      medicineUntil: addDays(today, 30),
      followUpDate: tomorrow,
      followUpTime: "10:00",
      followUpDays: 1,
      consent: true,
      createdBy: "Dr. Sharma",
    },
    {
      hospitalId: hid,
      patientCode: "SUN32F",
      name: "Sunita Devi",
      age: 32,
      gender: "F",
      mobile: "9822222222",
      disease: "BP (High Blood Pressure)",
      language: "Hindi",
      medicineTimes: JSON.stringify(["09:00"]),
      medicineUntil: addDays(today, 30),
      followUpDate: inThreeDays,
      followUpTime: "10:00",
      followUpDays: 3,
      consent: true,
      createdBy: "Sunita Nurse",
    },
    {
      hospitalId: hid,
      patientCode: "MOH60M",
      name: "Mohd Salim",
      age: 60,
      gender: "M",
      mobile: "9833333333",
      disease: "Sugar (Diabetes)",
      language: "Hindi",
      medicineTimes: JSON.stringify(["08:00", "20:00"]),
      medicineUntil: addDays(today, 30),
      followUpDate: inFiveDays,
      followUpTime: "10:00",
      followUpDays: 5,
      consent: true,
      createdBy: "Dr. Sharma",
    },
    {
      hospitalId: hid,
      patientCode: "GEE28F",
      name: "Geeta Kumari",
      age: 28,
      gender: "F",
      mobile: "9844444444",
      disease: "Thyroid",
      language: "Magahi",
      medicineTimes: JSON.stringify(["07:00"]),
      medicineUntil: addDays(today, 30),
      followUpDate: null,
      followUpTime: "10:00",
      consent: true,
      createdBy: "Sunita Nurse",
    },
  ];

  for (const sp of seedPatients) {
    const inserted = await db
      .insert(schema.patients)
      .values(sp)
      .returning({ id: schema.patients.id });
    const row = inserted[0];
    if (!row) continue;
    const p = await getPatient(db, row.id);
    await ensureMedicineMessages(db, h, p, today);
    await ensureFollowUpMessages(db, h, p);
  }

  await logActivity(db, hid, "System", "Demo hospital created with sample patients.");
}

// ---------- response shapes ----------

const hospitalShape = z.object({
  id: z.number(),
  name: z.string(),
  address: z.string(),
  hospitalCode: z.string(),
  mobile: z.string(),
  email: z.string(),
});

const sessionShape = z.object({
  hospital: hospitalShape,
  userName: z.string(),
  role: z.enum(["doctor", "nurse"]),
  staffId: z.number().nullable(),
});

const staffShape = z.object({
  id: z.number(),
  name: z.string(),
  mobile: z.string(),
  role: z.enum(["doctor", "nurse"]),
  active: z.boolean(),
});

const patientShape = z.object({
  id: z.number(),
  patientCode: z.string(),
  name: z.string(),
  age: z.number(),
  gender: z.enum(["M", "F", "O"]),
  mobile: z.string(),
  disease: z.string(),
  language: z.enum(["Hindi", "Bhojpuri", "Magahi"]),
  medicineTimes: z.array(z.string()),
  medicineUntil: z.string().nullable(),
  followUpDate: z.string().nullable(),
  followUpTime: z.string(),
  followUpDays: z.number().nullable(),
  weight: z.string().nullable(),
  height: z.string().nullable(),
  address: z.string().nullable(),
  consent: z.boolean(),
  messagesOff: z.boolean(),
  conditionEveryDays: z.number().nullable(),
  reportName: z.string().nullable(),
  hasReport: z.boolean(),
  hasSlip: z.boolean(),
  createdBy: z.string(),
});

const messageShape = z.object({
  id: z.number(),
  patientId: z.number(),
  patientName: z.string(),
  patientCode: z.string(),
  kind: z.enum(["medicine", "followup", "report", "test", "condition", "manual"]),
  channel: z.enum(["SMS", "WhatsApp"]),
  body: z.string(),
  status: z.enum(["scheduled", "sent", "cancelled", "stopped"]),
  dueDate: z.string(),
  dueTime: z.string(),
  auto: z.boolean(),
  reply: z.string().nullable(),
});

const alertShape = z.object({
  id: z.number(),
  patientId: z.number(),
  patientName: z.string(),
  patientCode: z.string(),
  text: z.string(),
  reason: z.string(),
  seen: z.boolean(),
  createdAt: z.string(),
});

const activityShape = z.object({
  id: z.number(),
  actor: z.string(),
  text: z.string(),
  createdAt: z.string(),
});

const summaryShape = z.object({
  id: z.number(),
  patientId: z.number(),
  patientName: z.string(),
  patientCode: z.string(),
  text: z.string(),
  createdAt: z.string(),
});

function toPatient(p: PatientRow): z.infer<typeof patientShape> {
  return {
    id: p.id,
    patientCode: p.patientCode,
    name: p.name,
    age: p.age,
    gender: p.gender,
    mobile: p.mobile,
    disease: p.disease,
    language: p.language,
    medicineTimes: patientTimes(p),
    medicineUntil: p.medicineUntil,
    followUpDate: p.followUpDate,
    followUpTime: p.followUpTime,
    followUpDays: p.followUpDays,
    weight: p.weight,
    height: p.height,
    address: p.address,
    consent: p.consent,
    messagesOff: p.messagesOff,
    conditionEveryDays: p.conditionEveryDays,
    reportName: p.reportName,
    hasReport: !!p.reportBlobKey,
    hasSlip: !!p.slipBlobKey,
    createdBy: p.createdBy,
  };
}

const patientInput = z.object({
  name: z.string().trim().min(1, "Patient name is required.").max(80),
  age: z.number().int().min(0).max(130),
  gender: z.enum(["M", "F", "O"]),
  mobile: z
    .string()
    .trim()
    .max(10)
    .regex(/^\d{10}$/, "Enter a 10-digit mobile number."),
  disease: z.string().trim().max(120).default(""),
  language: z.enum(["Hindi", "Bhojpuri", "Magahi"]).default("Hindi"),
  medicineTimes: z.array(z.string().regex(/^\d{2}:\d{2}$/)).max(3).default([]),
  medicineUntil: z.string().regex(/^\d{4}-\d{2}-\d{2}$/).nullable().default(null),
  followUpDays: z.number().int().min(0).max(365).nullable().default(null),
  followUpTime: z.string().regex(/^\d{2}:\d{2}$/).default("10:00"),
  weight: z.string().trim().max(20).nullable().default(null),
  height: z.string().trim().max(20).nullable().default(null),
  address: z.string().trim().max(200).nullable().default(null),
  consent: z.boolean().default(false),
  conditionEveryDays: z.number().int().min(1).max(30).nullable().default(null),
});

function passwordError(password: string): string | null {
  if (password.length < 10) return "Password must be at least 10 characters.";
  const upper = (password.match(/[A-Z]/g) ?? []).length;
  const lower = (password.match(/[a-z]/g) ?? []).length;
  const digit = (password.match(/[0-9]/g) ?? []).length;
  const special = (password.match(/[^A-Za-z0-9]/g) ?? []).length;
  if (upper < 3 || lower < 3 || digit < 2 || special < 2) {
    return "Password needs at least 3 capital letters, 3 small letters, 2 numbers and 2 special characters (like @ # $).";
  }
  return null;
}

const okResponse = z.object({ ok: z.literal(true) });

// ---------- actions ----------

export const Actions = {
  ensureSeed: defineAction({
    description:
      "Creates the demo hospital, staff and sample patients the first time the app is opened.",
    request: z.object({ today: z.string().regex(/^\d{4}-\d{2}-\d{2}$/) }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      await ensureSeed(db, args.today);
      return { ok: true };
    },
  }),

  doctorLogin: defineAction({
    description: "Doctor login with Hospital ID and password.",
    request: z.object({
      hospitalCode: z.string().trim().min(1).max(40),
      password: z.string().min(1).max(100),
    }),
    response: z.object({ session: sessionShape }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      const code = args.hospitalCode.toLowerCase();
      const rows = await db
        .select()
        .from(schema.hospitals)
        .where(eq(schema.hospitals.hospitalCode, code))
        .limit(1);
      const h = rows[0];
      if (!h || h.password !== args.password) {
        throw new Error("Wrong Hospital ID or password. Please check and try again.");
      }
      return {
        session: {
          hospital: {
            id: h.id,
            name: h.name,
            address: h.address,
            hospitalCode: h.hospitalCode,
            mobile: h.mobile,
            email: h.email,
          },
          userName: "Doctor (Owner)",
          role: "doctor" as const,
          staffId: null,
        },
      };
    },
  }),

  staffRequestOtp: defineAction({
    description: "Sends a demo OTP for staff login (the OTP is shown on screen).",
    request: z.object({
      mobile: z
        .string()
        .trim()
        .max(10)
        .regex(/^\d{10}$/, "Enter a 10-digit mobile number."),
    }),
    response: z.object({ otp: z.string(), staffName: z.string() }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      const rows = await db
        .select()
        .from(schema.staff)
        .where(eq(schema.staff.mobile, args.mobile))
        .limit(1);
      const s = rows[0];
      if (!s) {
        throw new Error(
          "This mobile number is not added as staff. Please ask the doctor to add you first.",
        );
      }
      if (!s.active) {
        throw new Error("This staff login is switched off. Please ask the doctor.");
      }
      return { otp: "1234", staffName: s.name };
    },
  }),

  staffLogin: defineAction({
    description: "Staff login with mobile number and OTP.",
    request: z.object({
      mobile: z.string().trim().regex(/^\d{10}$/),
      otp: z.string().trim().min(1).max(10),
    }),
    response: z.object({ session: sessionShape }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      if (args.otp !== "1234") {
        throw new Error("Wrong OTP. In this demo the OTP is 1234.");
      }
      const rows = await db
        .select()
        .from(schema.staff)
        .where(eq(schema.staff.mobile, args.mobile))
        .limit(1);
      const s = rows[0];
      if (!s) throw new Error("Staff not found for this mobile number.");
      if (!s.active) throw new Error("This staff login is switched off.");
      const h = await getHospital(db, s.hospitalId);
      return {
        session: {
          hospital: {
            id: h.id,
            name: h.name,
            address: h.address,
            hospitalCode: h.hospitalCode,
            mobile: h.mobile,
            email: h.email,
          },
          userName: s.name,
          role: s.role,
          staffId: s.id,
        },
      };
    },
  }),

  registerHospital: defineAction({
    description:
      "Creates a new hospital account after mobile and email OTP checks, then logs the doctor in.",
    request: z.object({
      name: z.string().trim().min(1, "Hospital name is required.").max(120),
      address: z.string().trim().min(1, "Address is required.").max(300),
      hospitalCode: z
        .string()
        .trim()
        .min(3, "Hospital ID must be at least 3 characters.")
        .max(40)
        .regex(/^[a-z0-9]+$/, "Hospital ID can use small letters and numbers only."),
      mobile: z
        .string()
        .trim()
        .max(10)
        .regex(/^\d{10}$/, "Enter a 10-digit mobile number."),
      email: z.string().trim().email("Enter a correct email address.").max(120),
      mobileOtp: z.string().trim().min(1).max(6),
      emailOtp: z.string().trim().min(1).max(6),
      password: z.string().min(1).max(100),
    }),
    response: z.object({ session: sessionShape }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      if (args.mobileOtp !== "1234" || args.emailOtp !== "1234") {
        throw new Error("Wrong OTP. In this demo every OTP is 1234.");
      }
      const pwErr = passwordError(args.password);
      if (pwErr) throw new Error(pwErr);
      const code = args.hospitalCode.toLowerCase();
      const existing = await db
        .select({ id: schema.hospitals.id })
        .from(schema.hospitals)
        .where(eq(schema.hospitals.hospitalCode, code))
        .limit(1);
      if (existing.length > 0) {
        throw new Error("This Hospital ID is already taken. Please choose another one.");
      }
      const inserted = await db
        .insert(schema.hospitals)
        .values({
          name: args.name,
          address: args.address,
          hospitalCode: code,
          mobile: args.mobile,
          email: args.email,
          password: args.password,
        })
        .returning({ id: schema.hospitals.id });
      const row = inserted[0];
      if (!row) throw new Error("Could not create the account. Please try again.");
      const h = await getHospital(db, row.id);
      await logActivity(db, h.id, "Doctor (Owner)", "Created the hospital account.");
      return {
        session: {
          hospital: {
            id: h.id,
            name: h.name,
            address: h.address,
            hospitalCode: h.hospitalCode,
            mobile: h.mobile,
            email: h.email,
          },
          userName: "Doctor (Owner)",
          role: "doctor" as const,
          staffId: null,
        },
      };
    },
  }),

  resetPassword: defineAction({
    description: "Resets the doctor password after an OTP check on mobile or email.",
    request: z.object({
      hospitalCode: z.string().trim().min(1).max(40),
      contact: z.string().trim().min(1).max(120),
      otp: z.string().trim().min(1).max(10),
      newPassword: z.string().min(1).max(100),
    }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      if (args.otp !== "1234") {
        throw new Error("Wrong OTP. In this demo the OTP is 1234.");
      }
      const pwErr = passwordError(args.newPassword);
      if (pwErr) throw new Error(pwErr);
      const rows = await db
        .select()
        .from(schema.hospitals)
        .where(eq(schema.hospitals.hospitalCode, args.hospitalCode.toLowerCase()))
        .limit(1);
      const h = rows[0];
      if (!h) throw new Error("Hospital ID not found.");
      if (args.contact !== h.mobile && args.contact !== h.email) {
        throw new Error("This mobile number / email does not match this hospital.");
      }
      await db
        .update(schema.hospitals)
        .set({ password: args.newPassword })
        .where(eq(schema.hospitals.id, h.id));
      await logActivity(db, h.id, "Doctor (Owner)", "Reset the login password.");
      return { ok: true };
    },
  }),

  getDashboard: defineAction({
    description:
      "Returns everything the home screen needs: today's list, alerts, patients, staff, message log, activity and summaries.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      today: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
      now: z.string().regex(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/),
    }),
    response: z.object({
      hospital: hospitalShape,
      patients: z.array(patientShape),
      staffList: z.array(staffShape),
      todayMessages: z.array(messageShape),
      allMessages: z.array(messageShape),
      alerts: z.array(alertShape),
      activity: z.array(activityShape),
      summaries: z.array(summaryShape),
    }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      const h = await getHospital(db, args.hospitalId);
      const patientRows = await db
        .select()
        .from(schema.patients)
        .where(eq(schema.patients.hospitalId, h.id))
        .orderBy(asc(schema.patients.name));
      // Make sure today's automatic messages exist, then "send" the due ones.
      for (const p of patientRows) {
        await ensureMedicineMessages(db, h, p, args.today);
        await ensureFollowUpMessages(db, h, p);
        await ensureConditionMessages(db, h, p, args.today);
      }
      await processDueMessages(db, h.id, args.now);

      const nameById = new Map(patientRows.map((p) => [p.id, p]));
      const msgRows = await db
        .select()
        .from(schema.messages)
        .where(eq(schema.messages.hospitalId, h.id))
        .orderBy(desc(schema.messages.id))
        .limit(300);
      const toMsg = (m: (typeof msgRows)[number]): z.infer<typeof messageShape> => {
        const p = nameById.get(m.patientId);
        return {
          id: m.id,
          patientId: m.patientId,
          patientName: p?.name ?? "Patient",
          patientCode: p?.patientCode ?? "",
          kind: m.kind,
          channel: m.channel,
          body: m.body,
          status: m.status,
          dueDate: m.dueDate,
          dueTime: m.dueTime,
          auto: m.auto,
          reply: m.reply,
        };
      };
      const allMessages = msgRows.map(toMsg);
      const todayMessages = allMessages
        .filter((m) => m.dueDate === args.today)
        .sort((a, b) => a.dueTime.localeCompare(b.dueTime));

      const alertRows = await db
        .select()
        .from(schema.alerts)
        .where(eq(schema.alerts.hospitalId, h.id))
        .orderBy(desc(schema.alerts.id))
        .limit(50);
      const staffRows = await db
        .select()
        .from(schema.staff)
        .where(eq(schema.staff.hospitalId, h.id))
        .orderBy(asc(schema.staff.name));
      const actRows = await db
        .select()
        .from(schema.activity)
        .where(eq(schema.activity.hospitalId, h.id))
        .orderBy(desc(schema.activity.id))
        .limit(30);
      const sumRows = await db
        .select()
        .from(schema.summaries)
        .where(eq(schema.summaries.hospitalId, h.id))
        .orderBy(desc(schema.summaries.id))
        .limit(50);

      return {
        hospital: {
          id: h.id,
          name: h.name,
          address: h.address,
          hospitalCode: h.hospitalCode,
          mobile: h.mobile,
          email: h.email,
        },
        patients: patientRows.map(toPatient),
        staffList: staffRows.map((s) => ({
          id: s.id,
          name: s.name,
          mobile: s.mobile,
          role: s.role,
          active: s.active,
        })),
        todayMessages,
        allMessages,
        alerts: alertRows.map((a) => {
          const p = nameById.get(a.patientId);
          return {
            id: a.id,
            patientId: a.patientId,
            patientName: p?.name ?? "Patient",
            patientCode: p?.patientCode ?? "",
            text: a.text,
            reason: a.reason,
            seen: a.seen,
            createdAt: a.createdAt.toISOString(),
          };
        }),
        activity: actRows.map((a) => ({
          id: a.id,
          actor: a.actor,
          text: a.text,
          createdAt: a.createdAt.toISOString(),
        })),
        summaries: sumRows.map((s) => {
          const p = nameById.get(s.patientId);
          return {
            id: s.id,
            patientId: s.patientId,
            patientName: p?.name ?? "Patient",
            patientCode: p?.patientCode ?? "",
            text: s.text,
            createdAt: s.createdAt.toISOString(),
          };
        }),
      };
    },
  }),

  addStaff: defineAction({
    description: "Doctor adds a staff member (name, mobile, role) who can log in with OTP.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      name: z.string().trim().min(1, "Staff name is required.").max(80),
      mobile: z
        .string()
        .trim()
        .max(10)
        .regex(/^\d{10}$/, "Enter a 10-digit mobile number."),
      role: z.enum(["doctor", "nurse"]),
    }),
    response: z.object({ staff: staffShape }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      await getHospital(db, args.hospitalId);
      const dup = await db
        .select({ id: schema.staff.id })
        .from(schema.staff)
        .where(eq(schema.staff.mobile, args.mobile))
        .limit(1);
      if (dup.length > 0) {
        throw new Error("This mobile number is already added as staff.");
      }
      const inserted = await db
        .insert(schema.staff)
        .values({
          hospitalId: args.hospitalId,
          name: args.name,
          mobile: args.mobile,
          role: args.role,
        })
        .returning();
      const s = inserted[0];
      if (!s) throw new Error("Could not add staff. Please try again.");
      await logActivity(
        db,
        args.hospitalId,
        args.actor,
        `Added staff ${s.name} (${s.role === "doctor" ? "Doctor" : "Nurse"}).`,
      );
      ctx.invalidateQueries();
      return {
        staff: { id: s.id, name: s.name, mobile: s.mobile, role: s.role, active: s.active },
      };
    },
  }),

  setStaffActive: defineAction({
    description: "Doctor switches a staff member's login on or off with one tap.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      staffId: z.number().int().positive(),
      active: z.boolean(),
    }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      const rows = await db
        .select()
        .from(schema.staff)
        .where(
          and(
            eq(schema.staff.id, args.staffId),
            eq(schema.staff.hospitalId, args.hospitalId),
          ),
        )
        .limit(1);
      const s = rows[0];
      if (!s) throw new Error("Staff member not found.");
      await db
        .update(schema.staff)
        .set({ active: args.active })
        .where(eq(schema.staff.id, s.id));
      await logActivity(
        db,
        args.hospitalId,
        args.actor,
        `${args.active ? "Switched ON" : "Switched OFF"} the login of ${s.name}.`,
      );
      ctx.invalidateQueries();
      return { ok: true };
    },
  }),

  addPatient: defineAction({
    description:
      "Adds a patient, auto-creates the Patient ID, saves an optional slip photo, and schedules the automatic messages.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      today: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
      patient: patientInput,
      slipImage: z
        .object({ dataBase64: z.string().min(1), mimeType: z.string() })
        .nullable()
        .default(null),
    }),
    response: z.object({ patient: patientShape }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      const h = await getHospital(db, args.hospitalId);
      const inp = args.patient;

      // Patient ID rule: first letters of name + 2-digit age + gender letter.
      const letters = inp.name.replace(/[^A-Za-z]/g, "").toUpperCase().slice(0, 3);
      const agePart =
        inp.age < 10 ? String(inp.age).padStart(2, "0") : String(inp.age);
      const base = `${letters}${agePart}${inp.gender}`;
      const existing = await db
        .select({ patientCode: schema.patients.patientCode })
        .from(schema.patients)
        .where(eq(schema.patients.hospitalId, h.id));
      const used = new Set(existing.map((r) => r.patientCode));
      let code = base;
      let n = 1;
      while (used.has(code)) {
        code = `${base}-${n}`;
        n += 1;
      }

      let slipKey: string | null = null;
      if (args.slipImage) {
        const bytes = Buffer.from(args.slipImage.dataBase64, "base64");
        slipKey = `slips/${h.id}/${code}-${Date.now()}`;
        await ctx.blobs.put(slipKey, bytes, {
          contentType: args.slipImage.mimeType,
        });
      }

      const followUpDate =
        inp.followUpDays != null ? addDays(args.today, inp.followUpDays) : null;
      const inserted = await db
        .insert(schema.patients)
        .values({
          hospitalId: h.id,
          patientCode: code,
          name: inp.name,
          age: inp.age,
          gender: inp.gender,
          mobile: inp.mobile,
          disease: inp.disease,
          language: inp.language,
          medicineTimes: JSON.stringify(inp.medicineTimes),
          medicineUntil: inp.medicineUntil,
          followUpDate,
          followUpTime: inp.followUpTime,
          followUpDays: inp.followUpDays,
          weight: inp.weight,
          height: inp.height,
          address: inp.address,
          consent: inp.consent,
          conditionEveryDays: inp.conditionEveryDays,
          slipBlobKey: slipKey,
          createdBy: args.actor,
        })
        .returning({ id: schema.patients.id });
      const row = inserted[0];
      if (!row) throw new Error("Could not add the patient. Please try again.");
      const p = await getPatient(db, row.id);
      await ensureMedicineMessages(db, h, p, args.today);
      await ensureFollowUpMessages(db, h, p);
      await logActivity(db, h.id, args.actor, `Added patient ${p.name} (${p.patientCode}).`);
      ctx.invalidateQueries();
      return { patient: toPatient(p) };
    },
  }),

  updatePatient: defineAction({
    description: "Edits a patient's details, medicine times and follow-up.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      today: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
      patientId: z.number().int().positive(),
      patient: patientInput,
    }),
    response: z.object({ patient: patientShape }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      const h = await getHospital(db, args.hospitalId);
      const old = await getPatient(db, args.patientId);
      if (old.hospitalId !== h.id) throw new Error("Patient not found.");
      const inp = args.patient;
      const followUpDate =
        inp.followUpDays != null ? addDays(args.today, inp.followUpDays) : null;
      await db
        .update(schema.patients)
        .set({
          name: inp.name,
          age: inp.age,
          gender: inp.gender,
          mobile: inp.mobile,
          disease: inp.disease,
          language: inp.language,
          medicineTimes: JSON.stringify(inp.medicineTimes),
          medicineUntil: inp.medicineUntil,
          followUpDate,
          followUpTime: inp.followUpTime,
          followUpDays: inp.followUpDays,
          weight: inp.weight,
          height: inp.height,
          address: inp.address,
          consent: inp.consent,
          conditionEveryDays: inp.conditionEveryDays,
        })
        .where(eq(schema.patients.id, old.id));
      // Future scheduled medicine/follow-up rows are rebuilt from new settings.
      const future = await db
        .select()
        .from(schema.messages)
        .where(
          and(
            eq(schema.messages.patientId, old.id),
            eq(schema.messages.status, "scheduled"),
          ),
        );
      for (const m of future) {
        if (m.kind === "medicine" || m.kind === "followup") {
          await db
            .update(schema.messages)
            .set({ status: "cancelled" })
            .where(eq(schema.messages.id, m.id));
        }
      }
      const p = await getPatient(db, old.id);
      await ensureMedicineMessages(db, h, p, args.today);
      await ensureFollowUpMessages(db, h, p);
      await logActivity(db, h.id, args.actor, `Edited patient ${p.name} (${p.patientCode}).`);
      ctx.invalidateQueries();
      return { patient: toPatient(p) };
    },
  }),

  setMessagesOff: defineAction({
    description: "Stops or restarts all automatic messages for one patient (treatment over button).",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      patientId: z.number().int().positive(),
      off: z.boolean(),
    }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      const p = await getPatient(db, args.patientId);
      if (p.hospitalId !== args.hospitalId) throw new Error("Patient not found.");
      await db
        .update(schema.patients)
        .set({ messagesOff: args.off })
        .where(eq(schema.patients.id, p.id));
      if (args.off) {
        const pending = await db
          .select()
          .from(schema.messages)
          .where(
            and(
              eq(schema.messages.patientId, p.id),
              eq(schema.messages.status, "scheduled"),
            ),
          );
        for (const m of pending) {
          await db
            .update(schema.messages)
            .set({ status: "stopped" })
            .where(eq(schema.messages.id, m.id));
        }
      }
      await logActivity(
        db,
        args.hospitalId,
        args.actor,
        `${args.off ? "Stopped all messages for" : "Restarted messages for"} ${p.name} (${p.patientCode}).`,
      );
      ctx.invalidateQueries();
      return { ok: true };
    },
  }),

  uploadReport: defineAction({
    description:
      "Uploads a patient report; a report-ready message is scheduled a few minutes later and can be stopped with one tap.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      patientId: z.number().int().positive(),
      today: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
      nowTime: z.string().regex(/^\d{2}:\d{2}$/),
      reportName: z.string().trim().min(1).max(120),
      file: z
        .object({ dataBase64: z.string().min(1), mimeType: z.string() })
        .nullable()
        .default(null),
    }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      const h = await getHospital(db, args.hospitalId);
      const p = await getPatient(db, args.patientId);
      if (p.hospitalId !== h.id) throw new Error("Patient not found.");
      let blobKey: string | null = p.reportBlobKey;
      if (args.file) {
        const bytes = Buffer.from(args.file.dataBase64, "base64");
        blobKey = `reports/${h.id}/${p.patientCode}-${Date.now()}`;
        await ctx.blobs.put(blobKey, bytes, { contentType: args.file.mimeType });
      }
      await db
        .update(schema.patients)
        .set({ reportBlobKey: blobKey, reportName: args.reportName })
        .where(eq(schema.patients.id, p.id));
      const updated = await getPatient(db, p.id);
      if (!updated.messagesOff && updated.consent) {
        // Short delay (5 minutes) so a half-ready report never triggers a message.
        const [hh = 0, mm = 0] = args.nowTime.split(":").map(Number);
        const total = hh * 60 + mm + 5;
        const dueTime = `${String(Math.floor(total / 60) % 24).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
        const dueDate = total >= 24 * 60 ? addDays(args.today, 1) : args.today;
        const body = reportBody(h, updated);
        await db.insert(schema.messages).values([
          {
            hospitalId: h.id,
            patientId: p.id,
            kind: "report",
            channel: "WhatsApp",
            body,
            dueDate,
            dueTime,
            auto: true,
          },
          {
            hospitalId: h.id,
            patientId: p.id,
            kind: "report",
            channel: "SMS",
            body,
            dueDate,
            dueTime,
            auto: true,
          },
        ]);
      }
      await logActivity(
        db,
        h.id,
        args.actor,
        `Uploaded report "${args.reportName}" for ${p.name} (${p.patientCode}).`,
      );
      ctx.invalidateQueries();
      return { ok: true };
    },
  }),

  sendMessageNow: defineAction({
    description:
      "Sends one message right now by button press (extra test, condition check, follow-up again, or a custom message). Only one automatic message is ever sent; more always need this button.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      patientId: z.number().int().positive(),
      today: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
      nowTime: z.string().regex(/^\d{2}:\d{2}$/),
      kind: z.enum(["followup", "test", "condition", "manual"]),
      testName: z.string().trim().max(120).default(""),
      customText: z.string().trim().max(500).default(""),
    }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      const h = await getHospital(db, args.hospitalId);
      const p = await getPatient(db, args.patientId);
      if (p.hospitalId !== h.id) throw new Error("Patient not found.");
      let body: string;
      if (args.kind === "test") {
        if (!args.testName) throw new Error("Please write the test name first.");
        body = testBody(h, p, args.testName);
      } else if (args.kind === "condition") {
        body = conditionBody(h, p);
      } else if (args.kind === "manual") {
        if (!args.customText) throw new Error("Please write the message first.");
        body = args.customText;
      } else {
        body = followUpBody(h, p);
      }
      await db.insert(schema.messages).values([
        {
          hospitalId: h.id,
          patientId: p.id,
          kind: args.kind,
          channel: "WhatsApp",
          body,
          status: "sent",
          dueDate: args.today,
          dueTime: args.nowTime,
          auto: false,
        },
        {
          hospitalId: h.id,
          patientId: p.id,
          kind: args.kind,
          channel: "SMS",
          body,
          status: "sent",
          dueDate: args.today,
          dueTime: args.nowTime,
          auto: false,
        },
      ]);
      const label =
        args.kind === "test"
          ? `Sent extra test message (${args.testName}) to`
          : args.kind === "condition"
            ? "Sent condition check message to"
            : args.kind === "manual"
              ? "Sent a custom message to"
              : "Sent follow-up message again to";
      await logActivity(db, h.id, args.actor, `${label} ${p.name} (${p.patientCode}).`);
      ctx.invalidateQueries();
      return { ok: true };
    },
  }),

  stopMessage: defineAction({
    description: "Stops one scheduled message before it goes (one-tap stop).",
    request: z.object({
      hospitalId: z.number().int().positive(),
      actor: z.string().trim().min(1).max(80),
      messageId: z.number().int().positive(),
    }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      const rows = await db
        .select()
        .from(schema.messages)
        .where(eq(schema.messages.id, args.messageId))
        .limit(1);
      const m = rows[0];
      if (!m || m.hospitalId !== args.hospitalId) {
        throw new Error("Message not found.");
      }
      // Stopping one channel row stops its SMS/WhatsApp pair too.
      const pair = await db
        .select()
        .from(schema.messages)
        .where(
          and(
            eq(schema.messages.patientId, m.patientId),
            eq(schema.messages.kind, m.kind),
            eq(schema.messages.dueDate, m.dueDate),
            eq(schema.messages.dueTime, m.dueTime),
            eq(schema.messages.status, "scheduled"),
          ),
        );
      for (const row of pair) {
        await db
          .update(schema.messages)
          .set({ status: "cancelled" })
          .where(eq(schema.messages.id, row.id));
      }
      const p = await getPatient(db, m.patientId);
      await logActivity(
        db,
        args.hospitalId,
        args.actor,
        `Stopped a scheduled message for ${p.name} (${p.patientCode}).`,
      );
      ctx.invalidateQueries();
      return { ok: true };
    },
  }),

  simulateReply: defineAction({
    description:
      "Demo patient-reply simulator: records a reply to a sent message, saves a summary, and raises a red alert when the reply mentions fever, pain, breathing trouble or a missed medicine.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      messageId: z.number().int().positive(),
      reply: z.string().trim().min(1, "Please write a reply first.").max(500),
    }),
    response: z.object({ alertCreated: z.boolean(), summary: z.string() }),
    handler: async (ctx, args) => {
      const db = ctx.db<typeof schema>();
      const rows = await db
        .select()
        .from(schema.messages)
        .where(eq(schema.messages.id, args.messageId))
        .limit(1);
      const m = rows[0];
      if (!m || m.hospitalId !== args.hospitalId) {
        throw new Error("Message not found.");
      }
      const p = await getPatient(db, m.patientId);
      const lower = args.reply.toLowerCase();
      const troubleWords = [
        "bukhar",
        "fever",
        "dard",
        "pain",
        "saans",
        "breath",
        "nahi li",
        "nahin li",
        "miss",
        "bhool",
        "forgot",
        "ulti",
        "vomit",
        "chakkar",
        "dizzy",
      ];
      const trouble = troubleWords.some((w) => lower.includes(w));
      const tookMedicine =
        m.kind === "medicine" &&
        /\b(yes|ha|haan|li|liya|kha)\b/.test(lower) &&
        !lower.includes("nahi");

      // Apply the same reply to the SMS/WhatsApp pair.
      const pair = await db
        .select()
        .from(schema.messages)
        .where(
          and(
            eq(schema.messages.patientId, m.patientId),
            eq(schema.messages.kind, m.kind),
            eq(schema.messages.dueDate, m.dueDate),
            eq(schema.messages.dueTime, m.dueTime),
          ),
        );
      for (const row of pair) {
        await db
          .update(schema.messages)
          .set({ reply: args.reply, replyAt: new Date() })
          .where(eq(schema.messages.id, row.id));
      }

      let summary: string;
      if (trouble) {
        summary = `${p.name} (${p.patientCode}) replied: "${args.reply}" — needs attention.`;
      } else if (tookMedicine) {
        summary = `${p.name} (${p.patientCode}) took the medicine. All well.`;
      } else {
        summary = `${p.name} (${p.patientCode}) replied: "${args.reply}"`;
      }
      await db.insert(schema.summaries).values({
        hospitalId: args.hospitalId,
        patientId: p.id,
        text: summary,
      });

      let alertCreated = false;
      if (trouble) {
        const reason = lower.includes("bukhar") || lower.includes("fever")
          ? "Fever reported"
          : lower.includes("dard") || lower.includes("pain")
            ? "Pain reported"
            : lower.includes("saans") || lower.includes("breath")
              ? "Breathing problem reported"
              : "Medicine missed";
        await db.insert(schema.alerts).values({
          hospitalId: args.hospitalId,
          patientId: p.id,
          text: `${p.name} (${p.patientCode}) — ${reason}. Patient said: "${args.reply}". Please check soon. Alert also sent on WhatsApp (demo).`,
          reason,
        });
        alertCreated = true;
      } else if (m.kind === "medicine" && !tookMedicine) {
        // No clear "yes" on a medicine reminder counts as not confirmed.
        summary = `${p.name} (${p.patientCode}) did not confirm taking the medicine. Reply: "${args.reply}"`;
      }
      ctx.invalidateQueries();
      return { alertCreated, summary };
    },
  }),

  markAlertSeen: defineAction({
    description: "Marks an alert as seen after the staff has checked it.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      alertId: z.number().int().positive(),
    }),
    response: okResponse,
    handler: async (ctx, args): Promise<z.infer<typeof okResponse>> => {
      const db = ctx.db<typeof schema>();
      await db
        .update(schema.alerts)
        .set({ seen: true })
        .where(
          and(
            eq(schema.alerts.id, args.alertId),
            eq(schema.alerts.hospitalId, args.hospitalId),
          ),
        );
      ctx.invalidateQueries();
      return { ok: true };
    },
  }),

  getBlobUrl: defineAction({
    description: "Returns a viewable URL for an uploaded slip or report file.",
    request: z.object({
      hospitalId: z.number().int().positive(),
      patientId: z.number().int().positive(),
      which: z.enum(["slip", "report"]),
    }),
    response: z.object({ url: z.string().nullable() }),
    handler: async (ctx, args) => {
      const p = await getPatient(ctx.db<typeof schema>(), args.patientId);
      if (p.hospitalId !== args.hospitalId) throw new Error("Patient not found.");
      const key = args.which === "slip" ? p.slipBlobKey : p.reportBlobKey;
      if (!key) return { url: null };
      const url = await ctx.blobs.getUrl(key);
      return { url };
    },
  }),
} satisfies ActionsModule;
