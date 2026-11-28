import { useMemo, useRef, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fileToBase64 } from "@hatch/space-sdk/client";
import { actionFields } from "@hatch/space-sdk/fields" with { type: "macro" };
import type { Actions } from "../../server/src/actions";
import { api, type ApiResponse } from "./api";

const FIELDS = actionFields<typeof Actions>();

// ---------- types ----------

type Session = ApiResponse<typeof api, "doctorLogin">["session"];
type Dashboard = ApiResponse<typeof api, "getDashboard">;
type Patient = Dashboard["patients"][number];
type Msg = Dashboard["allMessages"][number];
type StaffMember = Dashboard["staffList"][number];

type View =
  | { name: "home" }
  | { name: "patients" }
  | { name: "addPatient" }
  | { name: "patient"; id: number }
  | { name: "editPatient"; id: number }
  | { name: "messages" }
  | { name: "staff" }
  | { name: "activity" };

// ---------- date helpers (viewer-local) ----------

function localToday(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function localNow(): string {
  const d = new Date();
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${localToday()}T${hh}:${mm}`;
}

function localTime(): string {
  return localNow().slice(11);
}

function addDaysStr(dateStr: string, days: number): string {
  const d = new Date(`${dateStr}T00:00:00`);
  d.setDate(d.getDate() + days);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function fmtDate(dateStr: string | null): string {
  if (!dateStr) return "—";
  return new Date(`${dateStr}T00:00:00`).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function fmtTime(time: string): string {
  const [hRaw = "0", mRaw = "00"] = time.split(":");
  let h = Number(hRaw);
  const suffix = h >= 12 ? "PM" : "AM";
  h = h % 12 === 0 ? 12 : h % 12;
  return `${h}:${mRaw} ${suffix}`;
}

function fmtDateTime(iso: string): string {
  const d = new Date(iso);
  return `${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}, ${d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}`;
}

function slotLabel(time: string): string {
  const hour = Number(time.split(":")[0] ?? 0);
  if (hour < 11) return "Morning";
  if (hour < 16) return "Afternoon";
  if (hour < 20) return "Evening";
  return "Night";
}

function errText(e: unknown): string {
  if (e instanceof Error) return e.message;
  return "Something went wrong. Please try again.";
}

// ---------- small UI pieces ----------

function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: ReactNode;
  hint?: string;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-bold text-[var(--text)]">
        {label}
      </span>
      {children}
      {hint ? (
        <span className="mt-1 block text-xs text-[var(--dim)]">{hint}</span>
      ) : null}
    </label>
  );
}

const inputCls =
  "w-full rounded-xl border border-[var(--border)] bg-white px-3 py-2 text-base text-[var(--text)] shadow-sm outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-200";

function ErrorNote({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <p className="rounded-xl bg-red-50 px-3 py-2 text-sm font-semibold text-red-700 ring-1 ring-red-200">
      {text}
    </p>
  );
}

function KindBadge({ kind }: { kind: Msg["kind"] }) {
  const map: Record<Msg["kind"], { label: string; cls: string }> = {
    medicine: { label: "Medicine reminder", cls: "bg-teal-100 text-teal-800" },
    followup: { label: "Follow-up visit", cls: "bg-sky-100 text-sky-800" },
    report: { label: "Report ready", cls: "bg-violet-100 text-violet-800" },
    test: { label: "Extra test", cls: "bg-amber-100 text-amber-800" },
    condition: { label: "Condition check", cls: "bg-rose-100 text-rose-800" },
    manual: { label: "Message", cls: "bg-slate-200 text-slate-700" },
  };
  const m = map[kind];
  return <span className={`chip ${m.cls}`}>{m.label}</span>;
}

function StatusChip({ status }: { status: Msg["status"] }) {
  const map: Record<Msg["status"], { label: string; cls: string }> = {
    scheduled: { label: "Scheduled", cls: "bg-amber-100 text-amber-800" },
    sent: { label: "Sent", cls: "bg-emerald-100 text-emerald-800" },
    cancelled: { label: "Stopped", cls: "bg-slate-200 text-slate-600" },
    stopped: { label: "Stopped", cls: "bg-slate-200 text-slate-600" },
  };
  const m = map[status];
  return <span className={`chip ${m.cls}`}>{m.label}</span>;
}

/** Groups the SMS + WhatsApp pair of one logical message into one row. */
function groupMessages(list: Msg[]): Msg[][] {
  const groups = new Map<string, Msg[]>();
  for (const m of list) {
    const key = `${m.patientId}|${m.kind}|${m.dueDate}|${m.dueTime}|${m.body}`;
    const g = groups.get(key);
    if (g) g.push(m);
    else groups.set(key, [m]);
  }
  return [...groups.values()];
}

// ---------- session storage ----------

const SESSION_KEY = "voice-ai-care-session";

function loadSession(): Session | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

function saveSession(s: Session | null) {
  try {
    if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s));
    else localStorage.removeItem(SESSION_KEY);
  } catch {
    /* storage unavailable */
  }
}

// ---------- root ----------

export function App() {
  const [session, setSession] = useState<Session | null>(() => loadSession());
  const seeded = useQuery({
    queryKey: ["seed"],
    queryFn: () => api.ensureSeed({ today: localToday() }),
    staleTime: Infinity,
  });

  if (!seeded.isSuccess) {
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <div className="glass-card p-8 text-center">
          <div className="font-display text-2xl font-bold text-teal-800">
            Voice AI Care
          </div>
          <p className="mt-2 text-sm text-[var(--dim)]">
            {seeded.isError
              ? "Could not start. Please reload the page."
              : "Preparing your demo hospital…"}
          </p>
        </div>
      </div>
    );
  }

  if (!session) {
    return (
      <AuthScreens
        onLogin={(s) => {
          saveSession(s);
          setSession(s);
        }}
      />
    );
  }

  return (
    <MainApp
      session={session}
      onLogout={() => {
        saveSession(null);
        setSession(null);
      }}
    />
  );
}

// ---------- auth screens ----------

function AuthScreens({ onLogin }: { onLogin: (s: Session) => void }) {
  const [mode, setMode] = useState<"doctor" | "staff" | "register" | "forgot">(
    "doctor",
  );

  return (
    <div className="mx-auto w-full max-w-md px-4 pb-10 pt-safe">
      <div className="hero-gradient mt-4 rounded-3xl p-6 text-white shadow-xl">
        <div className="flex items-center gap-3">
          <svg width="52" height="52" viewBox="0 0 64 64" aria-hidden="true">
            <defs>
              <linearGradient id="lg-heart" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stopColor="#ffffff" />
                <stop offset="100%" stopColor="#a7f3d0" />
              </linearGradient>
            </defs>
            <circle cx="32" cy="32" r="30" fill="rgba(255,255,255,0.18)" />
            <path
              d="M32 50s-14-8.6-14-19a8 8 0 0 1 14-4.6A8 8 0 0 1 46 31c0 10.4-14 19-14 19z"
              fill="url(#lg-heart)"
            />
            <path
              d="M22 34h6l3-6 4 10 3-4h4"
              fill="none"
              stroke="#0f766e"
              strokeWidth="2.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <div>
            <h1 className="font-display text-3xl font-extrabold leading-none">
              Voice AI Care
            </h1>
            <p className="mt-1 text-sm text-teal-50">
              Patient care messages, made automatic.
            </p>
          </div>
        </div>
        <p className="mt-4 rounded-2xl bg-white/15 px-3 py-2 text-sm font-semibold">
          Demo version — messages are simulated here, not really sent on SMS
          or WhatsApp.
        </p>
      </div>

      <div className="mt-5 grid grid-cols-2 gap-2" role="tablist" aria-label="Login type">
        <button
          type="button"
          role="tab"
          aria-selected={mode === "doctor"}
          onClick={() => setMode("doctor")}
          className={`rounded-2xl px-3 py-3 font-display text-lg font-bold shadow ${
            mode === "doctor"
              ? "btn-primary"
              : "bg-white text-teal-900 ring-1 ring-teal-100"
          }`}
        >
          Doctor Login
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === "staff"}
          onClick={() => setMode("staff")}
          className={`rounded-2xl px-3 py-3 font-display text-lg font-bold shadow ${
            mode === "staff"
              ? "btn-primary"
              : "bg-white text-teal-900 ring-1 ring-teal-100"
          }`}
        >
          Staff Login
        </button>
      </div>

      <div className="glass-card mt-4 p-5">
        {mode === "doctor" && <DoctorLogin onLogin={onLogin} onForgot={() => setMode("forgot")} />}
        {mode === "staff" && <StaffLogin onLogin={onLogin} />}
        {mode === "register" && (
          <RegisterForm onLogin={onLogin} onBack={() => setMode("doctor")} />
        )}
        {mode === "forgot" && <ForgotForm onBack={() => setMode("doctor")} />}
      </div>

      {mode !== "register" && (
        <button
          type="button"
          onClick={() => setMode("register")}
          className="mt-4 w-full rounded-2xl bg-white px-4 py-3 font-display text-lg font-bold text-teal-800 shadow ring-1 ring-teal-100"
        >
          New hospital? Create account
        </button>
      )}
    </div>
  );
}

function DoctorLogin({
  onLogin,
  onForgot,
}: {
  onLogin: (s: Session) => void;
  onForgot: () => void;
}) {
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const login = useMutation({
    mutationFn: () => api.doctorLogin({ hospitalCode: code.trim(), password }),
    onSuccess: (r) => onLogin(r.session),
    onError: (e) => setError(errText(e)),
  });

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        if (!code.trim() || !password) {
          setError("Please fill the Hospital ID and password.");
          return;
        }
        login.mutate();
      }}
      className="space-y-4"
    >
      <h2 className="font-display text-xl font-bold">Doctor Login</h2>
      <div className="rounded-2xl bg-gradient-to-r from-amber-50 to-teal-50 px-4 py-3 ring-1 ring-amber-200">
        <p className="text-sm font-bold text-amber-900">Try the demo hospital:</p>
        <p className="mt-1 text-sm text-[var(--text)]">
          Hospital ID: <strong>sevaaspatal</strong>
          <br />
          Password: <strong>Seva@1234</strong>
        </p>
        <button
          type="button"
          className="btn-amber mt-2 rounded-xl px-4 py-2 text-sm font-bold"
          onClick={() => {
            setCode("sevaaspatal");
            setPassword("Seva@1234");
          }}
        >
          Fill demo login
        </button>
      </div>
      <Field label="Hospital ID (small letters)">
        <input
          className={inputCls}
          value={code}
          onChange={(e) => setCode(e.target.value.toLowerCase())}
          placeholder="e.g. sevaaspatal"
          autoComplete="username"
          {...FIELDS.doctorLogin.hospitalCode}
        />
      </Field>
      <Field label="Password">
        <input
          className={inputCls}
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Your password"
          autoComplete="current-password"
          {...FIELDS.doctorLogin.password}
        />
      </Field>
      <ErrorNote text={error} />
      <button
        type="submit"
        disabled={login.isPending}
        className="btn-primary w-full rounded-2xl px-4 py-3 font-display text-xl font-bold disabled:opacity-60"
      >
        {login.isPending ? "Logging in…" : "Login"}
      </button>
      <button
        type="button"
        onClick={onForgot}
        className="w-full rounded-xl px-4 py-2 text-sm font-bold text-teal-700"
      >
        Forgot password?
      </button>
    </form>
  );
}

function StaffLogin({ onLogin }: { onLogin: (s: Session) => void }) {
  const [mobile, setMobile] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [staffName, setStaffName] = useState("");
  const [error, setError] = useState<string | null>(null);

  const sendOtp = useMutation({
    mutationFn: () => api.staffRequestOtp({ mobile: mobile.trim() }),
    onSuccess: (r) => {
      setOtpSent(true);
      setStaffName(r.staffName);
      setOtp(r.otp);
      setError(null);
    },
    onError: (e) => setError(errText(e)),
  });
  const login = useMutation({
    mutationFn: () => api.staffLogin({ mobile: mobile.trim(), otp: otp.trim() }),
    onSuccess: (r) => onLogin(r.session),
    onError: (e) => setError(errText(e)),
  });

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        if (!otpSent) {
          if (!/^\d{10}$/.test(mobile.trim())) {
            setError("Please enter a 10-digit mobile number.");
            return;
          }
          sendOtp.mutate();
        } else {
          login.mutate();
        }
      }}
      className="space-y-4"
    >
      <h2 className="font-display text-xl font-bold">Staff Login</h2>
      <p className="text-sm text-[var(--dim)]">
        Staff login with mobile number and OTP only. No password is needed.
        Demo staff: Sunita Nurse — <strong>9812345678</strong>
      </p>
      <Field label="Mobile number">
        <input
          className={inputCls}
          value={mobile}
          onChange={(e) => {
            setMobile(e.target.value.replace(/\D/g, "").slice(0, 10));
            setOtpSent(false);
          }}
          placeholder="10-digit mobile number"
          inputMode="numeric"
          {...FIELDS.staffRequestOtp.mobile}
        />
      </Field>
      {otpSent && (
        <>
          <p className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-semibold text-teal-800 ring-1 ring-teal-200">
            OTP sent to {mobile} for {staffName}. Demo OTP is filled for you:{" "}
            <strong>1234</strong>
          </p>
          <Field label="OTP">
            <input
              className={inputCls}
              value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
              placeholder="Enter OTP"
              inputMode="numeric"
              {...FIELDS.staffLogin.otp}
            />
          </Field>
        </>
      )}
      <ErrorNote text={error} />
      <button
        type="submit"
        disabled={sendOtp.isPending || login.isPending}
        className="btn-primary w-full rounded-2xl px-4 py-3 font-display text-xl font-bold disabled:opacity-60"
      >
        {otpSent ? "Login with OTP" : "Send OTP"}
      </button>
    </form>
  );
}

function passwordProblem(pw: string): string | null {
  if (pw.length < 10) return "Password must be at least 10 characters.";
  const upper = (pw.match(/[A-Z]/g) ?? []).length;
  const lower = (pw.match(/[a-z]/g) ?? []).length;
  const digit = (pw.match(/[0-9]/g) ?? []).length;
  const special = (pw.match(/[^A-Za-z0-9]/g) ?? []).length;
  if (upper < 3 || lower < 3 || digit < 2 || special < 2) {
    return "Password needs: 3 capital letters, 3 small letters, 2 numbers, 2 special characters (like @ # $).";
  }
  return null;
}

function RegisterForm({
  onLogin,
  onBack,
}: {
  onLogin: (s: Session) => void;
  onBack: () => void;
}) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [code, setCode] = useState("");
  const [mobile, setMobile] = useState("");
  const [email, setEmail] = useState("");
  const [mobileOtp, setMobileOtp] = useState("");
  const [emailOtp, setEmailOtp] = useState("");
  const [otpsSent, setOtpsSent] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const register = useMutation({
    mutationFn: () =>
      api.registerHospital({
        name: name.trim(),
        address: address.trim(),
        hospitalCode: code.trim(),
        mobile: mobile.trim(),
        email: email.trim(),
        mobileOtp: mobileOtp.trim(),
        emailOtp: emailOtp.trim(),
        password,
      }),
    onSuccess: (r) => onLogin(r.session),
    onError: (e) => setError(errText(e)),
  });

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        if (!name.trim() || !address.trim() || !code.trim()) {
          setError("Please fill hospital name, address and Hospital ID.");
          return;
        }
        if (!/^[a-z0-9]+$/.test(code.trim())) {
          setError("Hospital ID can use small letters and numbers only.");
          return;
        }
        if (!/^\d{10}$/.test(mobile.trim())) {
          setError("Please enter a 10-digit mobile number.");
          return;
        }
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) {
          setError("Please enter a correct email address.");
          return;
        }
        if (!otpsSent) {
          setOtpsSent(true);
          setMobileOtp("1234");
          setEmailOtp("1234");
          return;
        }
        if (mobileOtp.trim() !== "1234" || emailOtp.trim() !== "1234") {
          setError("Wrong OTP. In this demo every OTP is 1234.");
          return;
        }
        const pwErr = passwordProblem(password);
        if (pwErr) {
          setError(pwErr);
          return;
        }
        register.mutate();
      }}
      className="space-y-4"
    >
      <h2 className="font-display text-xl font-bold">Create Hospital Account</h2>
      <p className="text-sm text-[var(--dim)]">
        Please fill the hospital / clinic details.
      </p>
      <Field label="Hospital / Clinic name">
        <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. City Care Hospital" {...FIELDS.registerHospital.name} />
      </Field>
      <Field label="Address">
        <input className={inputCls} value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Full address" {...FIELDS.registerHospital.address} />
      </Field>
      <Field label="Unique Hospital ID (small letters, your choice)" hint="You will use this ID for Doctor Login.">
        <input
          className={inputCls}
          value={code}
          onChange={(e) => setCode(e.target.value.toLowerCase().replace(/[^a-z0-9]/g, ""))}
          placeholder="e.g. citycare"
          {...FIELDS.registerHospital.hospitalCode}
        />
      </Field>
      <Field label="Mobile number">
        <input className={inputCls} value={mobile} onChange={(e) => setMobile(e.target.value.replace(/\D/g, "").slice(0, 10))} placeholder="10-digit mobile number" inputMode="numeric" {...FIELDS.registerHospital.mobile} />
      </Field>
      <Field label="Email (Gmail)">
        <input className={inputCls} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@gmail.com" {...FIELDS.registerHospital.email} />
      </Field>
      {otpsSent && (
        <>
          <p className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-semibold text-teal-800 ring-1 ring-teal-200">
            OTP sent on mobile and email. Demo OTP is filled for you: <strong>1234</strong>
          </p>
          <Field label="Mobile OTP">
            <input className={inputCls} value={mobileOtp} onChange={(e) => setMobileOtp(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" {...FIELDS.registerHospital.mobileOtp} />
          </Field>
          <Field label="Email OTP">
            <input className={inputCls} value={emailOtp} onChange={(e) => setEmailOtp(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" {...FIELDS.registerHospital.emailOtp} />
          </Field>
          <Field label="Set password" hint="At least 10 characters: 3 capital, 3 small, 2 numbers, 2 special (like @ # $). Example: Seva@1234 has 1 capital — use one like SeVA@1234xy!">
            <input className={inputCls} type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Create a strong password" {...FIELDS.registerHospital.password} />
          </Field>
        </>
      )}
      <ErrorNote text={error} />
      <button
        type="submit"
        disabled={register.isPending}
        className="btn-primary w-full rounded-2xl px-4 py-3 font-display text-xl font-bold disabled:opacity-60"
      >
        {otpsSent ? "Create account" : "Send OTP on mobile & email"}
      </button>
      <button type="button" onClick={onBack} className="w-full rounded-xl px-4 py-2 text-sm font-bold text-teal-700">
        Back to login
      </button>
    </form>
  );
}

function ForgotForm({ onBack }: { onBack: () => void }) {
  const [code, setCode] = useState("");
  const [contact, setContact] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [newPassword, setNewPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const reset = useMutation({
    mutationFn: () =>
      api.resetPassword({
        hospitalCode: code.trim(),
        contact: contact.trim(),
        otp: otp.trim(),
        newPassword,
      }),
    onSuccess: () => setDone(true),
    onError: (e) => setError(errText(e)),
  });

  if (done) {
    return (
      <div className="space-y-4">
        <h2 className="font-display text-xl font-bold">Password changed</h2>
        <p className="text-sm text-[var(--dim)]">
          Your new password is set. Please login with the new password.
        </p>
        <button type="button" onClick={onBack} className="btn-primary w-full rounded-2xl px-4 py-3 font-display text-lg font-bold">
          Back to login
        </button>
      </div>
    );
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        if (!code.trim() || !contact.trim()) {
          setError("Please fill Hospital ID and your mobile number or email.");
          return;
        }
        if (!otpSent) {
          setOtpSent(true);
          setOtp("1234");
          return;
        }
        if (otp.trim() !== "1234") {
          setError("Wrong OTP. In this demo the OTP is 1234.");
          return;
        }
        const pwErr = passwordProblem(newPassword);
        if (pwErr) {
          setError(pwErr);
          return;
        }
        reset.mutate();
      }}
      className="space-y-4"
    >
      <h2 className="font-display text-xl font-bold">Forgot Password</h2>
      <p className="text-sm text-[var(--dim)]">
        We will verify with an OTP on your mobile number or email.
      </p>
      <Field label="Hospital ID">
        <input className={inputCls} value={code} onChange={(e) => setCode(e.target.value.toLowerCase())} placeholder="e.g. sevaaspatal" {...FIELDS.resetPassword.hospitalCode} />
      </Field>
      <Field label="Mobile number or email">
        <input className={inputCls} value={contact} onChange={(e) => setContact(e.target.value)} placeholder="Registered mobile or email" {...FIELDS.resetPassword.contact} />
      </Field>
      {otpSent && (
        <>
          <p className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-semibold text-teal-800 ring-1 ring-teal-200">
            OTP sent. Demo OTP is filled for you: <strong>1234</strong>
          </p>
          <Field label="OTP">
            <input className={inputCls} value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" {...FIELDS.resetPassword.otp} />
          </Field>
          <Field label="New password" hint="At least 10 characters: 3 capital, 3 small, 2 numbers, 2 special characters.">
            <input className={inputCls} type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} placeholder="New password" {...FIELDS.resetPassword.newPassword} />
          </Field>
        </>
      )}
      <ErrorNote text={error} />
      <button type="submit" disabled={reset.isPending} className="btn-primary w-full rounded-2xl px-4 py-3 font-display text-xl font-bold disabled:opacity-60">
        {otpSent ? "Set new password" : "Send OTP"}
      </button>
      <button type="button" onClick={onBack} className="w-full rounded-xl px-4 py-2 text-sm font-bold text-teal-700">
        Back to login
      </button>
    </form>
  );
}

// ---------- main app ----------

function MainApp({
  session,
  onLogout,
}: {
  session: Session;
  onLogout: () => void;
}) {
  const [view, setView] = useState<View>({ name: "home" });
  const hospitalId = session.hospital.id;

  const dash = useQuery({
    queryKey: ["dashboard", hospitalId],
    queryFn: () =>
      api.getDashboard({ hospitalId, today: localToday(), now: localNow() }),
    // Refetch in place every 30 seconds so due messages flip to "Sent" on
    // their own — the key stays stable, so open forms are never remounted.
    refetchInterval: 30000,
  });

  const isDoctor = session.role === "doctor";
  const unseenAlerts = dash.data?.alerts.filter((a) => !a.seen).length ?? 0;

  const navBtn = (target: View["name"], label: string, badge?: number) => (
    <button
      key={target}
      type="button"
      onClick={() => setView({ name: target } as View)}
      aria-current={view.name === target ? "page" : undefined}
      className={`relative flex-1 rounded-2xl px-2 py-2.5 text-center font-display text-sm font-bold sm:text-base ${
        view.name === target
          ? "btn-primary"
          : "bg-white/80 text-teal-900 ring-1 ring-teal-100"
      }`}
    >
      {label}
      {badge != null && badge > 0 && (
        <span className="absolute -right-1 -top-1 flex h-6 min-w-6 items-center justify-center rounded-full bg-red-600 px-1 text-xs font-extrabold text-white shadow">
          {badge}
        </span>
      )}
    </button>
  );

  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-28 pt-safe">
      <header className="hero-gradient mt-3 rounded-3xl p-4 text-white shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="font-display truncate text-2xl font-extrabold leading-tight">
              {session.hospital.name}
            </h1>
            <p className="truncate text-sm text-teal-50">
              {session.hospital.address}
            </p>
            <p className="text-sm text-teal-50">
              Mobile: {session.hospital.mobile} · ID:{" "}
              {session.hospital.hospitalCode}
            </p>
          </div>
          <button
            type="button"
            onClick={onLogout}
            className="shrink-0 rounded-xl bg-white/20 px-3 py-2 text-sm font-bold text-white ring-1 ring-white/40"
          >
            Logout
          </button>
        </div>
        <p className="mt-2 text-sm font-semibold text-teal-50">
          Logged in as {session.userName} ({isDoctor ? "Doctor" : "Nurse"})
        </p>
      </header>

      <nav className="mt-3 flex gap-2" aria-label="Main">
        {navBtn("home", "Today", unseenAlerts)}
        {navBtn("patients", "Patients")}
        {navBtn("messages", "Messages")}
        {isDoctor && navBtn("staff", "Staff")}
        {navBtn("activity", "Activity")}
      </nav>

      <main className="mt-4">
        {dash.isPending && (
          <div className="glass-card p-8 text-center text-[var(--dim)]">
            Loading…
          </div>
        )}
        {dash.isError && (
          <div className="glass-card p-8 text-center">
            <p className="font-semibold text-red-700">
              Could not load. Please try again.
            </p>
            <button
              type="button"
              onClick={() => dash.refetch()}
              className="btn-primary mt-3 rounded-xl px-4 py-2 font-bold"
            >
              Retry
            </button>
          </div>
        )}
        {dash.data && (
          <>
            {view.name === "home" && (
              <HomeView
                session={session}
                data={dash.data}
                goPatient={(id) => setView({ name: "patient", id })}
                goAdd={() => setView({ name: "addPatient" })}
              />
            )}
            {view.name === "patients" && (
              <PatientsView
                data={dash.data}
                goPatient={(id) => setView({ name: "patient", id })}
                goAdd={() => setView({ name: "addPatient" })}
              />
            )}
            {view.name === "addPatient" && (
              <PatientForm
                session={session}
                onDone={(id) => setView({ name: "patient", id })}
                onCancel={() => setView({ name: "patients" })}
              />
            )}
            {view.name === "patient" && (
              <PatientDetail
                session={session}
                data={dash.data}
                patientId={view.id}
                goEdit={(id) => setView({ name: "editPatient", id })}
                goBack={() => setView({ name: "patients" })}
              />
            )}
            {view.name === "editPatient" && (
              <PatientForm
                session={session}
                existing={dash.data.patients.find((p) => p.id === view.id)}
                onDone={(id) => setView({ name: "patient", id })}
                onCancel={() => setView({ name: "patient", id: view.id })}
              />
            )}
            {view.name === "messages" && (
              <MessagesView session={session} data={dash.data} />
            )}
            {view.name === "staff" && isDoctor && (
              <StaffView session={session} data={dash.data} />
            )}
            {view.name === "activity" && <ActivityView data={dash.data} />}
          </>
        )}
      </main>

      <button
        type="button"
        onClick={() => setView({ name: "addPatient" })}
        className="btn-amber fixed bottom-5 right-5 z-30 rounded-full px-6 py-4 font-display text-lg font-extrabold shadow-2xl"
        aria-label="Add new patient"
      >
        + Add Patient
      </button>
    </div>
  );
}

// ---------- home: today's list ----------

function HomeView({
  session,
  data,
  goPatient,
  goAdd,
}: {
  session: Session;
  data: Dashboard;
  goPatient: (id: number) => void;
  goAdd: () => void;
}) {
  const queryClient = useQueryClient();
  const today = localToday();
  const [stopError, setStopError] = useState<string | null>(null);
  const groups = useMemo(
    () => groupMessages(data.todayMessages),
    [data.todayMessages],
  );
  const sentGroups = groups.filter((g) => g[0]?.status === "sent");
  const upcomingGroups = groups.filter((g) => g[0]?.status === "scheduled");
  const tookIds = new Set(
    sentGroups
      .filter(
        (g) =>
          g[0]?.kind === "medicine" &&
          g.some((m) => m.reply && !/nahi|miss|bhool/i.test(m.reply)),
      )
      .map((g) => g[0]?.patientId),
  );
  const missedIds = new Set(
    sentGroups
      .filter(
        (g) =>
          g[0]?.kind === "medicine" &&
          g.some((m) => m.reply && /nahi|miss|bhool/i.test(m.reply ?? "")),
      )
      .map((g) => g[0]?.patientId),
  );
  const noReplyGroups = sentGroups.filter((g) => !g.some((m) => m.reply));
  const unseen = data.alerts.filter((a) => !a.seen);

  const markSeen = useMutation({
    mutationFn: (alertId: number) =>
      api.markAlertSeen({ hospitalId: session.hospital.id, alertId }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
  });
  const stop = useMutation({
    mutationFn: (messageId: number) =>
      api.stopMessage({
        hospitalId: session.hospital.id,
        actor: session.userName,
        messageId,
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
    onError: (e) => setStopError(errText(e)),
  });

  return (
    <div className="space-y-5">
      <div className="flex items-end justify-between gap-3">
        <div>
          <h2 className="font-display text-2xl font-extrabold">Today's List</h2>
          <p className="text-sm text-[var(--dim)]">{fmtDate(today)}</p>
        </div>
        <button
          type="button"
          onClick={goAdd}
          className="btn-primary rounded-2xl px-4 py-2.5 font-display font-bold"
        >
          + New Patient
        </button>
      </div>

      <ErrorNote text={stopError} />

      {unseen.length > 0 && (
        <section aria-label="Alerts" className="space-y-2">
          {unseen.map((a) => (
            <div
              key={a.id}
              className="rounded-3xl bg-gradient-to-r from-red-600 to-rose-500 p-4 text-white shadow-lg"
            >
              <div className="flex items-start justify-between gap-3">
                <p className="font-display text-lg font-extrabold">
                  Alert: {a.reason}
                </p>
                <span className="chip bg-white/25 text-white">
                  {fmtDateTime(a.createdAt)}
                </span>
              </div>
              <p className="mt-1 text-sm font-semibold">{a.text}</p>
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  onClick={() => goPatient(a.patientId)}
                  className="rounded-xl bg-white px-3 py-2 text-sm font-extrabold text-red-700"
                >
                  Open {a.patientName}
                </button>
                <button
                  type="button"
                  onClick={() => markSeen.mutate(a.id)}
                  className="rounded-xl bg-white/20 px-3 py-2 text-sm font-bold text-white ring-1 ring-white/50"
                >
                  Mark checked
                </button>
              </div>
            </div>
          ))}
        </section>
      )}

      <section className="grid grid-cols-3 gap-2" aria-label="Today summary">
        <div className="glass-card p-3 text-center">
          <p className="font-display text-3xl font-extrabold text-teal-700">
            {groups.length}
          </p>
          <p className="text-xs font-bold text-[var(--dim)]">
            Messages today
          </p>
        </div>
        <div className="glass-card p-3 text-center">
          <p className="font-display text-3xl font-extrabold text-emerald-600">
            {tookIds.size}
          </p>
          <p className="text-xs font-bold text-[var(--dim)]">Medicine taken</p>
        </div>
        <div className="glass-card p-3 text-center">
          <p className="font-display text-3xl font-extrabold text-red-600">
            {missedIds.size + unseen.length}
          </p>
          <p className="text-xs font-bold text-[var(--dim)]">Need attention</p>
        </div>
      </section>

      <section aria-label="Messages going today" className="space-y-3">
        <h3 className="font-display text-lg font-bold">
          Messages going today ({upcomingGroups.length} waiting)
        </h3>
        {groups.length === 0 && (
          <div className="glass-card p-5 text-sm text-[var(--dim)]">
            No messages today. Add a patient with medicine times to see
            automatic reminders here.
          </div>
        )}
        {groups.map((g) => {
          const first = g[0];
          if (!first) return null;
          return (
            <div key={first.id} className="glass-card p-4">
              <div className="flex flex-wrap items-center gap-2">
                <KindBadge kind={first.kind} />
                <StatusChip status={first.status} />
                <span className="chip bg-slate-100 text-slate-600">
                  SMS + WhatsApp
                </span>
                <span className="ml-auto text-sm font-bold text-teal-800">
                  {fmtTime(first.dueTime)}
                </span>
              </div>
              <button
                type="button"
                onClick={() => goPatient(first.patientId)}
                className="mt-2 text-left font-display text-lg font-bold text-[var(--text)]"
              >
                {first.patientName}
                <span className="ml-2 text-sm font-semibold text-[var(--dim)]">
                  {first.patientCode}
                </span>
              </button>
              <p className="mt-1 text-sm text-[var(--dim)]">{first.body}</p>
              {first.status === "scheduled" && (
                <button
                  type="button"
                  onClick={() => stop.mutate(first.id)}
                  className="mt-3 rounded-xl bg-red-50 px-4 py-2 text-sm font-extrabold text-red-700 ring-1 ring-red-200"
                >
                  Stop this message
                </button>
              )}
              {first.reply && (
                <p className="mt-2 rounded-xl bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-100">
                  Patient reply: “{first.reply}”
                </p>
              )}
            </div>
          );
        })}
      </section>

      <section aria-label="Sent, waiting for reply" className="space-y-2">
        <h3 className="font-display text-lg font-bold">
          Sent, no reply yet ({noReplyGroups.length})
        </h3>
        {noReplyGroups.length === 0 ? (
          <p className="text-sm text-[var(--dim)]">
            Every sent message has a reply. Good.
          </p>
        ) : (
          noReplyGroups.map((g) => {
            const first = g[0];
            if (!first) return null;
            return (
              <div
                key={first.id}
                className="glass-card flex items-center justify-between gap-3 p-3"
              >
                <div>
                  <p className="font-bold">
                    {first.patientName}{" "}
                    <span className="text-sm font-semibold text-[var(--dim)]">
                      {first.patientCode}
                    </span>
                  </p>
                  <p className="text-sm text-[var(--dim)]">
                    {first.kind === "medicine"
                      ? "Medicine not confirmed yet"
                      : "No reply yet"}{" "}
                    · sent {fmtTime(first.dueTime)}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => goPatient(first.patientId)}
                  className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-extrabold text-teal-800 ring-1 ring-teal-200"
                >
                  Open
                </button>
              </div>
            );
          })
        )}
      </section>

      <section aria-label="Follow-ups today" className="space-y-2">
        <h3 className="font-display text-lg font-bold">Follow-up visits today</h3>
        {data.patients.filter((p) => p.followUpDate === today).length === 0 ? (
          <p className="text-sm text-[var(--dim)]">No follow-up visit today.</p>
        ) : (
          data.patients
            .filter((p) => p.followUpDate === today)
            .map((p) => (
              <div key={p.id} className="glass-card flex items-center justify-between gap-3 p-3">
                <p className="font-bold">
                  {p.name}{" "}
                  <span className="text-sm font-semibold text-[var(--dim)]">
                    {p.patientCode} · {fmtTime(p.followUpTime)}
                  </span>
                </p>
                <button
                  type="button"
                  onClick={() => goPatient(p.id)}
                  className="rounded-xl bg-teal-50 px-3 py-2 text-sm font-extrabold text-teal-800 ring-1 ring-teal-200"
                >
                  Open
                </button>
              </div>
            ))
        )}
      </section>

      <p className="text-center text-xs text-[var(--dim)]">
        Demo: all messages are simulated inside this app.
      </p>
    </div>
  );
}

// ---------- patients list ----------

function PatientsView({
  data,
  goPatient,
  goAdd,
}: {
  data: Dashboard;
  goPatient: (id: number) => void;
  goAdd: () => void;
}) {
  const [search, setSearch] = useState("");
  const q = search.trim().toUpperCase();
  const list = data.patients.filter(
    (p) =>
      !q ||
      p.patientCode.toUpperCase().includes(q) ||
      p.name.toUpperCase().includes(q) ||
      p.mobile.includes(q),
  );

  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between gap-3">
        <h2 className="font-display text-2xl font-extrabold">
          Patients ({data.patients.length})
        </h2>
        <button
          type="button"
          onClick={goAdd}
          className="btn-primary rounded-2xl px-4 py-2.5 font-display font-bold"
        >
          + New Patient
        </button>
      </div>
      <Field label="Search by Patient ID, name or mobile">
        <input
          className={inputCls}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="e.g. RAM45M"
          
        />
      </Field>
      {list.length === 0 && (
        <div className="glass-card p-6 text-center text-[var(--dim)]">
          No patient found. Check the Patient ID or add a new patient.
        </div>
      )}
      <div className="space-y-3">
        {list.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => goPatient(p.id)}
            className="glass-card block w-full p-4 text-left"
          >
            <div className="flex items-center justify-between gap-3">
              <p className="font-display text-lg font-bold">
                {p.name}
                <span className="ml-2 rounded-lg bg-teal-700 px-2 py-0.5 text-sm font-extrabold text-white">
                  {p.patientCode}
                </span>
              </p>
              {p.messagesOff && (
                <span className="chip bg-slate-200 text-slate-600">
                  Messages OFF
                </span>
              )}
            </div>
            <p className="mt-1 text-sm text-[var(--dim)]">
              Age {p.age} · {p.gender === "M" ? "Male" : p.gender === "F" ? "Female" : "Other"} ·{" "}
              {p.disease || "No disease written"} · {p.language}
            </p>
            <p className="text-sm text-[var(--dim)]">
              Medicine:{" "}
              {p.medicineTimes.length
                ? p.medicineTimes.map((t) => fmtTime(t)).join(", ")
                : "no time set"}
              {p.followUpDate
                ? ` · Follow-up: ${fmtDate(p.followUpDate)}`
                : ""}
            </p>
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------- patient form (add / edit) ----------

type SlipPick = { label: string; apply: (set: (patch: Partial<FormState>) => void) => void };

type FormState = {
  name: string;
  age: string;
  gender: "M" | "F" | "O";
  mobile: string;
  disease: string;
  language: "Hindi" | "Bhojpuri" | "Magahi";
  times: string[];
  medicineUntil: string;
  followDays: string;
  followTime: string;
  weight: string;
  height: string;
  address: string;
  consent: boolean;
  conditionDays: string;
};

const emptyForm: FormState = {
  name: "",
  age: "",
  gender: "M",
  mobile: "",
  disease: "",
  language: "Hindi",
  times: ["08:00"],
  medicineUntil: "",
  followDays: "",
  followTime: "10:00",
  weight: "",
  height: "",
  address: "",
  consent: false,
  conditionDays: "",
};

function formFromPatient(p: Patient): FormState {
  return {
    name: p.name,
    age: String(p.age),
    gender: p.gender,
    mobile: p.mobile,
    disease: p.disease,
    language: p.language,
    times: p.medicineTimes.length ? [...p.medicineTimes] : ["08:00"],
    medicineUntil: p.medicineUntil ?? "",
    followDays: p.followUpDays != null ? String(p.followUpDays) : "",
    followTime: p.followUpTime,
    weight: p.weight ?? "",
    height: p.height ?? "",
    address: p.address ?? "",
    consent: p.consent,
    conditionDays: p.conditionEveryDays != null ? String(p.conditionEveryDays) : "",
  };
}

function PatientForm({
  session,
  existing,
  onDone,
  onCancel,
}: {
  session: Session;
  existing?: Patient;
  onDone: (id: number) => void;
  onCancel: () => void;
}) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<FormState>(() =>
    existing ? formFromPatient(existing) : emptyForm,
  );
  const [slip, setSlip] = useState<{ dataBase64: string; mimeType: string } | null>(null);
  const [slipPreview, setSlipPreview] = useState<string | null>(null);
  const [slipNote, setSlipNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const set = (patch: Partial<FormState>) =>
    setForm((f) => ({ ...f, ...patch }));

  const demoSlips: SlipPick[] = [
    {
      label: "Sample slip 1 — Ramesh Kumar, 45, Sugar",
      apply: (s) =>
        s({
          name: "Ramesh Kumar",
          age: "45",
          gender: "M",
          disease: "Sugar (Diabetes)",
          language: "Bhojpuri",
          times: ["08:00", "21:00"],
          followDays: "7",
        }),
    },
    {
      label: "Sample slip 2 — Sunita Devi, 32, BP",
      apply: (s) =>
        s({
          name: "Sunita Devi",
          age: "32",
          gender: "F",
          disease: "BP (High Blood Pressure)",
          language: "Hindi",
          times: ["09:00"],
          followDays: "5",
        }),
    },
    {
      label: "Sample slip 3 — Kamla Devi, 55, Joint pain",
      apply: (s) =>
        s({
          name: "Kamla Devi",
          age: "55",
          gender: "F",
          disease: "Joint pain",
          language: "Magahi",
          times: ["08:00", "14:00", "21:00"],
          followDays: "10",
        }),
    },
  ];

  const onSlipFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      const enc = await fileToBase64(file);
      setSlip({ dataBase64: enc.dataBase64, mimeType: enc.mimeType });
      if (file.type.startsWith("image/")) {
        setSlipPreview(URL.createObjectURL(file));
      } else {
        setSlipPreview(null);
      }
      // Demo auto-fill: rotate through the sample slips so testing is easy.
      const pick = demoSlips[Math.floor(Math.random() * demoSlips.length)];
      if (pick) {
        pick.apply(set);
        setSlipNote(
          "Photo added. The form is auto-filled from the slip (demo reading). Please check every field and correct anything that is wrong.",
        );
      }
    } catch {
      setError("Could not read this photo. Please try again.");
    }
  };

  const buildPayload = () => ({
    name: form.name.trim(),
    age: Number(form.age),
    gender: form.gender,
    mobile: form.mobile.trim(),
    disease: form.disease.trim(),
    language: form.language,
    medicineTimes: form.times.filter(Boolean),
    medicineUntil: form.medicineUntil ? form.medicineUntil : null,
    followUpDays: form.followDays === "" ? null : Number(form.followDays),
    followUpTime: form.followTime || "10:00",
    weight: form.weight.trim() ? form.weight.trim() : null,
    height: form.height.trim() ? form.height.trim() : null,
    address: form.address.trim() ? form.address.trim() : null,
    consent: form.consent,
    conditionEveryDays:
      form.conditionDays === "" ? null : Number(form.conditionDays),
  });

  const save = useMutation({
    mutationFn: async () => {
      if (existing) {
        const r = await api.updatePatient({
          hospitalId: session.hospital.id,
          actor: session.userName,
          today: localToday(),
          patientId: existing.id,
          patient: buildPayload(),
        });
        return r.patient;
      }
      const r = await api.addPatient({
        hospitalId: session.hospital.id,
        actor: session.userName,
        today: localToday(),
        patient: buildPayload(),
        slipImage: slip,
      });
      return r.patient;
    },
    onSuccess: (p) => {
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      onDone(p.id);
    },
    onError: (e) => setError(errText(e)),
  });

  const submit = () => {
    setError(null);
    if (!form.name.trim()) return setError("Please write the patient name.");
    const age = Number(form.age);
    if (!form.age || Number.isNaN(age) || age < 0 || age > 130)
      return setError("Please write a correct age.");
    if (!/^\d{10}$/.test(form.mobile.trim()))
      return setError("Please write a 10-digit mobile number.");
    if (form.times.filter(Boolean).length === 0)
      return setError("Please add at least one medicine time.");
    if (!form.consent)
      return setError(
        "Please tick the consent box — the patient must agree before messages are sent.",
      );
    save.mutate();
  };

  const today = localToday();
  const followPreview =
    form.followDays !== "" && !Number.isNaN(Number(form.followDays))
      ? `${fmtDate(addDaysStr(today, Number(form.followDays)))} at ${fmtTime(form.followTime || "10:00")}`
      : null;

  return (
    <div className="space-y-4">
      <h2 className="font-display text-2xl font-extrabold">
        {existing ? `Edit Patient — ${existing.patientCode}` : "Add New Patient"}
      </h2>

      {!existing && (
        <div className="glass-card p-4">
          <p className="font-display text-lg font-bold">
            Step 1: Add the doctor's slip photo
          </p>
          <p className="mt-1 text-sm text-[var(--dim)]">
            Take a photo of the prescription slip. The form below will fill
            itself — check it and correct anything wrong.
          </p>
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="hidden"
            aria-label="Upload slip photo"
            onChange={(e) => onSlipFile(e.target.files?.[0])}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="btn-amber mt-3 w-full rounded-2xl px-4 py-3 font-display text-lg font-bold"
          >
            Add slip photo
          </button>
          <div className="mt-3 space-y-2">
            <p className="text-xs font-bold text-[var(--dim)]">
              No photo handy? Try a sample slip:
            </p>
            {demoSlips.map((s) => (
              <button
                key={s.label}
                type="button"
                onClick={() => {
                  s.apply(set);
                  setSlipNote(
                    "Sample slip loaded. The form is filled — please check and correct anything wrong.",
                  );
                }}
                className="w-full rounded-xl bg-teal-50 px-3 py-2 text-left text-sm font-bold text-teal-800 ring-1 ring-teal-200"
              >
                {s.label}
              </button>
            ))}
          </div>
          {slipPreview && (
            <img
              src={slipPreview}
              alt="Doctor slip uploaded by staff"
              className="mt-3 max-h-56 w-full rounded-2xl object-cover ring-1 ring-teal-100"
            />
          )}
          {slipNote && (
            <p className="mt-3 rounded-xl bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-100">
              {slipNote}
            </p>
          )}
        </div>
      )}

      <div className="glass-card space-y-4 p-4">
        <p className="font-display text-lg font-bold">
          {existing ? "Patient details" : "Step 2: Check the details"}
        </p>
        <Field label="Patient name">
          <input className={inputCls} value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder="Full name" {...FIELDS.addPatient.patient.name} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Age (years)">
            <input className={inputCls} value={form.age} onChange={(e) => set({ age: e.target.value.replace(/\D/g, "").slice(0, 3) })} placeholder="e.g. 45" inputMode="numeric" {...FIELDS.addPatient.patient.age} />
          </Field>
          <Field label="Gender">
            <select className={inputCls} value={form.gender} onChange={(e) => set({ gender: e.target.value as FormState["gender"] })} aria-label="Gender">
              <option value="M">Male</option>
              <option value="F">Female</option>
              <option value="O">Other</option>
            </select>
          </Field>
        </div>
        <Field label="Mobile number">
          <input className={inputCls} value={form.mobile} onChange={(e) => set({ mobile: e.target.value.replace(/\D/g, "").slice(0, 10) })} placeholder="10-digit mobile number" inputMode="numeric" {...FIELDS.addPatient.patient.mobile} />
        </Field>
        <Field label="Disease (Bimari)">
          <input className={inputCls} value={form.disease} onChange={(e) => set({ disease: e.target.value })} placeholder="e.g. Sugar (Diabetes), BP" {...FIELDS.addPatient.patient.disease} />
        </Field>

        <div>
          <span className="mb-1 block text-sm font-bold">
            Medicine time (only time — no medicine name needed)
          </span>
          <div className="space-y-2">
            {form.times.map((t, i) => (
              <div key={i} className="flex items-center gap-2">
                <span className="w-20 text-sm font-bold text-teal-800">
                  {slotLabel(t || "08:00")}
                </span>
                <input
                  type="time"
                  className={inputCls}
                  value={t}
                  aria-label={`Medicine time ${i + 1}`}
                  onChange={(e) => {
                    const next = [...form.times];
                    next[i] = e.target.value;
                    set({ times: next });
                  }}
                />
                {form.times.length > 1 && (
                  <button
                    type="button"
                    aria-label={`Remove medicine time ${i + 1}`}
                    onClick={() =>
                      set({ times: form.times.filter((_, j) => j !== i) })
                    }
                    className="rounded-xl bg-red-50 px-3 py-2 font-extrabold text-red-600 ring-1 ring-red-200"
                  >
                    ✕
                  </button>
                )}
              </div>
            ))}
          </div>
          {form.times.length < 3 && (
            <button
              type="button"
              onClick={() => set({ times: [...form.times, "21:00"] })}
              className="mt-2 rounded-xl bg-teal-50 px-4 py-2 text-sm font-extrabold text-teal-800 ring-1 ring-teal-200"
            >
              + Add one more time (max 3)
            </button>
          )}
          <Field label="Medicine will run until (date)">
            <input type="date" className={inputCls} value={form.medicineUntil} onChange={(e) => set({ medicineUntil: e.target.value })} aria-label="Medicine end date" />
          </Field>
        </div>

        <Field label="Patient language">
          <select className={inputCls} value={form.language} onChange={(e) => set({ language: e.target.value as FormState["language"] })} aria-label="Patient language">
            <option value="Hindi">Hindi</option>
            <option value="Bhojpuri">Bhojpuri</option>
            <option value="Magahi">Magahi</option>
          </select>
        </Field>

        <div className="rounded-2xl bg-gradient-to-r from-sky-50 to-teal-50 p-3 ring-1 ring-sky-100">
          <Field label="Follow-up: call the patient after how many days?" hint="Only the days are needed. The date and 10:00 AM time are set automatically — change the time only if needed.">
            <input className={inputCls} value={form.followDays} onChange={(e) => set({ followDays: e.target.value.replace(/\D/g, "").slice(0, 3) })} placeholder="e.g. 7" inputMode="numeric" {...FIELDS.addPatient.patient.followUpDays} />
          </Field>
          <div className="mt-3">
            <Field label="Follow-up message time">
              <input type="time" className={inputCls} value={form.followTime} onChange={(e) => set({ followTime: e.target.value })} aria-label="Follow-up time" />
            </Field>
          </div>
          {followPreview && (
            <p className="mt-2 text-sm font-bold text-teal-800">
              Follow-up message will go on: {followPreview}
            </p>
          )}
        </div>

        <Field label="Condition check: send a health-check message every how many days? (optional)">
          <input className={inputCls} value={form.conditionDays} onChange={(e) => set({ conditionDays: e.target.value.replace(/\D/g, "").slice(0, 2) })} placeholder="e.g. 3 — leave empty for none" inputMode="numeric" {...FIELDS.addPatient.patient.conditionEveryDays} />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Weight (optional)">
            <input className={inputCls} value={form.weight} onChange={(e) => set({ weight: e.target.value })} placeholder="e.g. 62 kg" {...FIELDS.addPatient.patient.weight} />
          </Field>
          <Field label="Height (optional)">
            <input className={inputCls} value={form.height} onChange={(e) => set({ height: e.target.value })} placeholder="e.g. 5 ft 6 in" {...FIELDS.addPatient.patient.height} />
          </Field>
        </div>
        <Field label="Address (optional)">
          <input className={inputCls} value={form.address} onChange={(e) => set({ address: e.target.value })} placeholder="Village / town" {...FIELDS.addPatient.patient.address} />
        </Field>

        <label className="flex items-start gap-3 rounded-2xl bg-amber-50 p-3 ring-1 ring-amber-200">
          <input
            type="checkbox"
            checked={form.consent}
            onChange={(e) => set({ consent: e.target.checked })}
            aria-label="Patient consent"
          />
          <span className="text-sm font-bold text-amber-900">
            The patient has agreed to receive care messages on SMS and
            WhatsApp.
          </span>
        </label>

        <ErrorNote text={error} />
        <div className="flex gap-2">
          <button
            type="button"
            onClick={submit}
            disabled={save.isPending}
            className="btn-primary flex-1 rounded-2xl px-4 py-3 font-display text-xl font-bold disabled:opacity-60"
          >
            {save.isPending
              ? "Saving…"
              : existing
                ? "Save changes"
                : "Save patient"}
          </button>
          <button
            type="button"
            onClick={onCancel}
            className="rounded-2xl bg-white px-4 py-3 font-display text-lg font-bold text-teal-900 ring-1 ring-teal-100"
          >
            Cancel
          </button>
        </div>
        {!existing && (
          <p className="text-xs text-[var(--dim)]">
            The Patient ID is created automatically from the name, age and
            gender (for example: Ramesh, 45, Male → RAM45M). You never have to
            type it.
          </p>
        )}
      </div>
    </div>
  );
}

// ---------- patient detail ----------

function PatientDetail({
  session,
  data,
  patientId,
  goEdit,
  goBack,
}: {
  session: Session;
  data: Dashboard;
  patientId: number;
  goEdit: (id: number) => void;
  goBack: () => void;
}) {
  const queryClient = useQueryClient();
  const patient = data.patients.find((p) => p.id === patientId);
  const [testName, setTestName] = useState("");
  const [customText, setCustomText] = useState("");
  const [reportName, setReportName] = useState("");
  const [reportFile, setReportFile] = useState<{ dataBase64: string; mimeType: string } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [replyFor, setReplyFor] = useState<number | null>(null);
  const [replyText, setReplyText] = useState("");
  const reportRef = useRef<HTMLInputElement>(null);

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ["dashboard"] });

  const sendNow = useMutation({
    mutationFn: (args: { kind: "followup" | "test" | "condition" | "manual" }) =>
      api.sendMessageNow({
        hospitalId: session.hospital.id,
        actor: session.userName,
        patientId,
        today: localToday(),
        nowTime: localTime(),
        kind: args.kind,
        testName: testName.trim(),
        customText: customText.trim(),
      }),
    onSuccess: (_r, args) => {
      invalidate();
      if (args.kind === "test") setTestName("");
      if (args.kind === "manual") setCustomText("");
      setNote("Message sent on SMS + WhatsApp (demo). See it in the history below.");
    },
    onError: (e) => setNote(errText(e)),
  });

  const toggleOff = useMutation({
    mutationFn: (off: boolean) =>
      api.setMessagesOff({
        hospitalId: session.hospital.id,
        actor: session.userName,
        patientId,
        off,
      }),
    onSuccess: () => invalidate(),
    onError: (e) => setNote(errText(e)),
  });

  const uploadReport = useMutation({
    mutationFn: () =>
      api.uploadReport({
        hospitalId: session.hospital.id,
        actor: session.userName,
        patientId,
        today: localToday(),
        nowTime: localTime(),
        reportName: reportName.trim(),
        file: reportFile,
      }),
    onSuccess: () => {
      invalidate();
      setReportName("");
      setReportFile(null);
      setNote(
        "Report saved. A 'report ready' message will go automatically in about 5 minutes — you can stop it from Today's List.",
      );
    },
    onError: (e) => setNote(errText(e)),
  });

  const reply = useMutation({
    mutationFn: (messageId: number) =>
      api.simulateReply({
        hospitalId: session.hospital.id,
        messageId,
        reply: replyText.trim(),
      }),
    onSuccess: (r) => {
      invalidate();
      setReplyFor(null);
      setReplyText("");
      setNote(
        r.alertCreated
          ? "Red alert created — please check the top of Today's List."
          : `Reply saved. Summary: ${r.summary}`,
      );
    },
    onError: (e) => setNote(errText(e)),
  });

  const viewFile = useMutation({
    mutationFn: (which: "slip" | "report") =>
      api.getBlobUrl({ hospitalId: session.hospital.id, patientId, which }),
    onSuccess: (r) => {
      if (r.url) window.open(r.url, "_blank");
      else setNote("No file found.");
    },
    onError: (e) => setNote(errText(e)),
  });

  if (!patient) {
    return (
      <div className="glass-card p-6 text-center">
        <p className="font-semibold">Patient not found.</p>
        <button type="button" onClick={goBack} className="btn-primary mt-3 rounded-xl px-4 py-2 font-bold">
          Back to patients
        </button>
      </div>
    );
  }

  const history = groupMessages(
    data.allMessages.filter((m) => m.patientId === patient.id),
  );
  const patientAlerts = data.alerts.filter((a) => a.patientId === patient.id);
  const patientSummaries = data.summaries.filter((s) => s.patientId === patient.id);

  return (
    <div className="space-y-4">
      <button type="button" onClick={goBack} className="rounded-xl bg-white px-3 py-2 text-sm font-extrabold text-teal-800 ring-1 ring-teal-100">
        ← All patients
      </button>

      <div className="glass-card p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-display text-2xl font-extrabold">{patient.name}</h2>
          <span className="rounded-lg bg-teal-700 px-2 py-0.5 font-display text-base font-extrabold text-white">
            {patient.patientCode}
          </span>
          {patient.messagesOff && (
            <span className="chip bg-slate-200 text-slate-600">Messages OFF</span>
          )}
        </div>
        <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
          <p><strong>Age:</strong> {patient.age} years</p>
          <p><strong>Gender:</strong> {patient.gender === "M" ? "Male" : patient.gender === "F" ? "Female" : "Other"}</p>
          <p><strong>Mobile:</strong> {patient.mobile}</p>
          <p><strong>Language:</strong> {patient.language}</p>
          <p><strong>Disease:</strong> {patient.disease || "—"}</p>
          <p><strong>Consent:</strong> {patient.consent ? "Yes" : "No"}</p>
          <p>
            <strong>Medicine times:</strong>{" "}
            {patient.medicineTimes.length
              ? patient.medicineTimes.map((t) => `${slotLabel(t)} ${fmtTime(t)}`).join(", ")
              : "—"}
          </p>
          <p><strong>Medicine until:</strong> {fmtDate(patient.medicineUntil)}</p>
          <p>
            <strong>Follow-up:</strong>{" "}
            {patient.followUpDate
              ? `${fmtDate(patient.followUpDate)} at ${fmtTime(patient.followUpTime)}`
              : "Not set"}
          </p>
          <p><strong>Added by:</strong> {patient.createdBy || "—"}</p>
          {patient.weight && <p><strong>Weight:</strong> {patient.weight}</p>}
          {patient.height && <p><strong>Height:</strong> {patient.height}</p>}
          {patient.address && <p><strong>Address:</strong> {patient.address}</p>}
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={() => goEdit(patient.id)} className="btn-primary rounded-xl px-4 py-2 font-display font-bold">
            Edit details
          </button>
          <button
            type="button"
            onClick={() => toggleOff.mutate(!patient.messagesOff)}
            className={`rounded-xl px-4 py-2 font-display font-bold ${
              patient.messagesOff
                ? "bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300"
                : "bg-red-50 text-red-700 ring-1 ring-red-200"
            }`}
          >
            {patient.messagesOff ? "Start messages again" : "Stop all messages"}
          </button>
          {patient.hasSlip && (
            <button type="button" onClick={() => viewFile.mutate("slip")} className="rounded-xl bg-white px-4 py-2 font-bold text-teal-800 ring-1 ring-teal-200">
              View slip photo
            </button>
          )}
          {patient.hasReport && (
            <button type="button" onClick={() => viewFile.mutate("report")} className="rounded-xl bg-white px-4 py-2 font-bold text-teal-800 ring-1 ring-teal-200">
              View report{patient.reportName ? `: ${patient.reportName}` : ""}
            </button>
          )}
        </div>
        <p className="mt-2 text-xs text-[var(--dim)]">
          "Stop all messages" is for when the treatment is over — no more
          reminders will go to this patient.
        </p>
      </div>

      {note && (
        <p className="rounded-2xl bg-teal-50 px-4 py-3 text-sm font-semibold text-teal-900 ring-1 ring-teal-200">
          {note}
        </p>
      )}

      <div className="glass-card space-y-3 p-4">
        <h3 className="font-display text-lg font-bold">Send a message now</h3>
        <p className="text-sm text-[var(--dim)]">
          Automatic messages go only once. Any extra message needs a button
          press — use these buttons.
        </p>
        <button type="button" onClick={() => sendNow.mutate({ kind: "followup" })} disabled={sendNow.isPending} className="w-full rounded-2xl bg-sky-600 px-4 py-3 font-display text-lg font-bold text-white shadow disabled:opacity-60">
          Send follow-up visit message
        </button>
        <button type="button" onClick={() => sendNow.mutate({ kind: "condition" })} disabled={sendNow.isPending} className="w-full rounded-2xl bg-rose-500 px-4 py-3 font-display text-lg font-bold text-white shadow disabled:opacity-60">
          Send condition check message
        </button>
        <div className="flex gap-2">
          <input className={inputCls} value={testName} onChange={(e) => setTestName(e.target.value)} placeholder="Test name, e.g. Blood sugar test" aria-label="Extra test name" {...FIELDS.sendMessageNow.testName} />
          <button type="button" onClick={() => sendNow.mutate({ kind: "test" })} disabled={sendNow.isPending} className="btn-amber shrink-0 rounded-xl px-4 py-2 font-display font-bold">
            Send test message
          </button>
        </div>
        <div className="flex gap-2">
          <input className={inputCls} value={customText} onChange={(e) => setCustomText(e.target.value)} placeholder="Write your own message…" aria-label="Custom message" {...FIELDS.sendMessageNow.customText} />
          <button type="button" onClick={() => sendNow.mutate({ kind: "manual" })} disabled={sendNow.isPending} className="shrink-0 rounded-xl bg-slate-700 px-4 py-2 font-display font-bold text-white">
            Send
          </button>
        </div>
      </div>

      <div className="glass-card space-y-3 p-4">
        <h3 className="font-display text-lg font-bold">Upload report</h3>
        <p className="text-sm text-[var(--dim)]">
          When a report is uploaded, the "report ready" message goes
          automatically after about 5 minutes. You can stop it from Today's
          List.
        </p>
        <input
          ref={reportRef}
          type="file"
          className="hidden"
          aria-label="Upload report file"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            try {
              const enc = await fileToBase64(f);
              setReportFile({ dataBase64: enc.dataBase64, mimeType: enc.mimeType });
              if (!reportName) setReportName(f.name);
            } catch {
              setNote("Could not read this file. Please try again.");
            }
          }}
        />
        <div className="flex gap-2">
          <input className={inputCls} value={reportName} onChange={(e) => setReportName(e.target.value)} placeholder="Report name, e.g. Blood test report" aria-label="Report name" {...FIELDS.uploadReport.reportName} />
          <button type="button" onClick={() => reportRef.current?.click()} className="shrink-0 rounded-xl bg-white px-4 py-2 font-bold text-teal-800 ring-1 ring-teal-200">
            Choose file
          </button>
        </div>
        {reportFile && <p className="text-sm font-semibold text-emerald-700">File attached and ready.</p>}
        <button
          type="button"
          disabled={uploadReport.isPending || !reportName.trim()}
          onClick={() => uploadReport.mutate()}
          className="btn-primary w-full rounded-2xl px-4 py-3 font-display text-lg font-bold disabled:opacity-60"
        >
          Save report
        </button>
      </div>

      {patientAlerts.length > 0 && (
        <div className="space-y-2">
          <h3 className="font-display text-lg font-bold text-red-700">Alerts for this patient</h3>
          {patientAlerts.map((a) => (
            <div key={a.id} className={`rounded-2xl p-3 ring-1 ${a.seen ? "bg-white ring-slate-200" : "bg-red-50 ring-red-300"}`}>
              <p className="font-bold text-red-700">{a.reason}</p>
              <p className="text-sm">{a.text}</p>
              <p className="text-xs text-[var(--dim)]">{fmtDateTime(a.createdAt)}</p>
            </div>
          ))}
        </div>
      )}

      {patientSummaries.length > 0 && (
        <div className="glass-card p-4">
          <h3 className="font-display text-lg font-bold">Saved summaries</h3>
          <ul className="mt-2 space-y-2">
            {patientSummaries.map((s) => (
              <li key={s.id} className="rounded-xl bg-[var(--space-surface-alt)] px-3 py-2 text-sm ring-1 ring-[var(--border)]">
                {s.text}
                <span className="block text-xs text-[var(--dim)]">{fmtDateTime(s.createdAt)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="space-y-3">
        <h3 className="font-display text-lg font-bold">Message history</h3>
        {history.length === 0 && (
          <p className="text-sm text-[var(--dim)]">No messages yet for this patient.</p>
        )}
        {history.map((g) => {
          const first = g[0];
          if (!first) return null;
          return (
            <div key={first.id} className="glass-card p-4">
              <div className="flex flex-wrap items-center gap-2">
                <KindBadge kind={first.kind} />
                <StatusChip status={first.status} />
                <span className="chip bg-slate-100 text-slate-600">SMS + WhatsApp</span>
                <span className="ml-auto text-sm font-bold text-teal-800">
                  {fmtDate(first.dueDate)} · {fmtTime(first.dueTime)}
                </span>
              </div>
              <p className="mt-2 text-sm text-[var(--dim)]">{first.body}</p>
              {first.reply ? (
                <p className="mt-2 rounded-xl bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-100">
                  Patient reply: “{first.reply}”
                </p>
              ) : first.status === "sent" ? (
                <div className="mt-3">
                  {replyFor === first.id ? (
                    <div className="space-y-2">
                      <input
                        className={inputCls}
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        placeholder='Type what the patient replied, e.g. "Bukhar hai" or "Yes, medicine taken"'
                        aria-label="Patient reply text"
                        {...FIELDS.simulateReply.reply}
                      />
                      <div className="flex flex-wrap gap-2">
                        <button type="button" onClick={() => setReplyText("Yes, medicine taken")} className="rounded-lg bg-emerald-100 px-3 py-1.5 text-sm font-bold text-emerald-800">
                          Yes, taken
                        </button>
                        <button type="button" onClick={() => setReplyText("Medicine nahi li")} className="rounded-lg bg-amber-100 px-3 py-1.5 text-sm font-bold text-amber-800">
                          Medicine missed
                        </button>
                        <button type="button" onClick={() => setReplyText("Bukhar hai")} className="rounded-lg bg-red-100 px-3 py-1.5 text-sm font-bold text-red-800">
                          Bukhar hai (fever)
                        </button>
                        <button
                          type="button"
                          disabled={reply.isPending || !replyText.trim()}
                          onClick={() => reply.mutate(first.id)}
                          className="btn-primary rounded-lg px-4 py-1.5 text-sm font-bold disabled:opacity-60"
                        >
                          Save reply
                        </button>
                        <button type="button" onClick={() => setReplyFor(null)} className="rounded-lg bg-white px-3 py-1.5 text-sm font-bold text-slate-600 ring-1 ring-slate-200">
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        setReplyFor(first.id);
                        setReplyText("");
                      }}
                      className="rounded-xl bg-violet-600 px-4 py-2 text-sm font-extrabold text-white shadow"
                    >
                      Add patient reply (demo)
                    </button>
                  )}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------- messages log ----------

function MessagesView({
  session,
  data,
}: {
  session: Session;
  data: Dashboard;
}) {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<"all" | Msg["status"]>("all");
  const [stopError, setStopError] = useState<string | null>(null);
  const groups = groupMessages(data.allMessages).filter(
    (g) => filter === "all" || g[0]?.status === filter,
  );
  const stop = useMutation({
    mutationFn: (messageId: number) =>
      api.stopMessage({
        hospitalId: session.hospital.id,
        actor: session.userName,
        messageId,
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
    onError: (e) => setStopError(errText(e)),
  });

  const filterBtn = (value: "all" | Msg["status"], label: string) => (
    <button
      key={value}
      type="button"
      onClick={() => setFilter(value)}
      aria-pressed={filter === value}
      className={`rounded-full px-4 py-2 text-sm font-extrabold ${
        filter === value
          ? "btn-primary"
          : "bg-white text-teal-900 ring-1 ring-teal-100"
      }`}
    >
      {label}
    </button>
  );

  return (
    <div className="space-y-4">
      <h2 className="font-display text-2xl font-extrabold">Message Log</h2>
      <p className="text-sm text-[var(--dim)]">
        Every message is shown once here — it goes on both SMS and WhatsApp.
        This is a demo, so messages are simulated.
      </p>
      <div className="flex flex-wrap gap-2">
        {filterBtn("all", "All")}
        {filterBtn("sent", "Sent")}
        {filterBtn("scheduled", "Scheduled")}
        {filterBtn("cancelled", "Stopped")}
      </div>
      <ErrorNote text={stopError} />
      {groups.length === 0 && (
        <div className="glass-card p-6 text-center text-[var(--dim)]">
          No messages in this list yet.
        </div>
      )}
      <div className="space-y-3">
        {groups.map((g) => {
          const first = g[0];
          if (!first) return null;
          return (
            <div key={first.id} className="glass-card p-4">
              <div className="flex flex-wrap items-center gap-2">
                <KindBadge kind={first.kind} />
                <StatusChip status={first.status} />
                <span className="chip bg-slate-100 text-slate-600">SMS + WhatsApp</span>
                {first.auto ? (
                  <span className="chip bg-teal-50 text-teal-700 ring-1 ring-teal-200">Automatic</span>
                ) : (
                  <span className="chip bg-slate-100 text-slate-600">By button</span>
                )}
                <span className="ml-auto text-sm font-bold text-teal-800">
                  {fmtDate(first.dueDate)} · {fmtTime(first.dueTime)}
                </span>
              </div>
              <p className="mt-2 font-display text-lg font-bold">
                {first.patientName}
                <span className="ml-2 text-sm font-semibold text-[var(--dim)]">{first.patientCode}</span>
              </p>
              <p className="mt-1 text-sm text-[var(--dim)]">{first.body}</p>
              {first.reply && (
                <p className="mt-2 rounded-xl bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-100">
                  Patient reply: “{first.reply}”
                </p>
              )}
              {!first.reply && first.status === "sent" && (
                <p className="mt-2 text-sm font-semibold text-amber-700">
                  No reply yet.
                </p>
              )}
              {first.status === "scheduled" && (
                <button
                  type="button"
                  onClick={() => stop.mutate(first.id)}
                  className="mt-3 rounded-xl bg-red-50 px-4 py-2 text-sm font-extrabold text-red-700 ring-1 ring-red-200"
                >
                  Stop this message
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------- staff ----------

function StaffView({
  session,
  data,
}: {
  session: Session;
  data: Dashboard;
}) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [mobile, setMobile] = useState("");
  const [role, setRole] = useState<"doctor" | "nurse">("nurse");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const add = useMutation({
    mutationFn: () =>
      api.addStaff({
        hospitalId: session.hospital.id,
        actor: session.userName,
        name: name.trim(),
        mobile: mobile.trim(),
        role,
      }),
    onSuccess: (r) => {
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setName("");
      setMobile("");
      setNote(
        `${r.staff.name} is added. They can now login with Staff Login using mobile ${r.staff.mobile} and OTP 1234 (demo).`,
      );
    },
    onError: (e) => setError(errText(e)),
  });

  const toggle = useMutation({
    mutationFn: (s: StaffMember) =>
      api.setStaffActive({
        hospitalId: session.hospital.id,
        actor: session.userName,
        staffId: s.id,
        active: !s.active,
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
    onError: (e) => setError(errText(e)),
  });

  return (
    <div className="space-y-4">
      <h2 className="font-display text-2xl font-extrabold">Staff</h2>
      <p className="text-sm text-[var(--dim)]">
        Only the doctor can see this page. Staff login with mobile + OTP only —
        they never need the hospital password. A nurse can add patients, set
        medicine times, and see today's list and summaries, but cannot change
        hospital settings or staff.
      </p>

      <form
        className="glass-card space-y-4 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          setNote(null);
          if (!name.trim()) return setError("Please write the staff name.");
          if (!/^\d{10}$/.test(mobile.trim()))
            return setError("Please write a 10-digit mobile number.");
          add.mutate();
        }}
      >
        <h3 className="font-display text-lg font-bold">Add staff</h3>
        <Field label="Staff name">
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Sunita Nurse" {...FIELDS.addStaff.name} />
        </Field>
        <Field label="Mobile number">
          <input className={inputCls} value={mobile} onChange={(e) => setMobile(e.target.value.replace(/\D/g, "").slice(0, 10))} placeholder="10-digit mobile number" inputMode="numeric" {...FIELDS.addStaff.mobile} />
        </Field>
        <Field label="Role">
          <select className={inputCls} value={role} onChange={(e) => setRole(e.target.value as "doctor" | "nurse")} aria-label="Staff role">
            <option value="nurse">Nurse</option>
            <option value="doctor">Doctor</option>
          </select>
        </Field>
        <ErrorNote text={error} />
        {note && (
          <p className="rounded-xl bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-100">
            {note}
          </p>
        )}
        <button type="submit" disabled={add.isPending} className="btn-primary w-full rounded-2xl px-4 py-3 font-display text-lg font-bold disabled:opacity-60">
          Add staff
        </button>
      </form>

      <div className="space-y-3">
        {data.staffList.map((s) => (
          <div key={s.id} className="glass-card flex items-center justify-between gap-3 p-4">
            <div>
              <p className="font-display text-lg font-bold">
                {s.name}
                <span className={`chip ml-2 ${s.role === "doctor" ? "bg-sky-100 text-sky-800" : "bg-teal-100 text-teal-800"}`}>
                  {s.role === "doctor" ? "Doctor" : "Nurse"}
                </span>
              </p>
              <p className="text-sm text-[var(--dim)]">
                Mobile: {s.mobile} · Login: {s.active ? "ON" : "OFF"}
              </p>
            </div>
            <button
              type="button"
              onClick={() => toggle.mutate(s)}
              className={`shrink-0 rounded-xl px-4 py-2 font-display font-bold ${
                s.active
                  ? "bg-red-50 text-red-700 ring-1 ring-red-200"
                  : "bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300"
              }`}
            >
              {s.active ? "Switch OFF login" : "Switch ON login"}
            </button>
          </div>
        ))}
        {data.staffList.length === 0 && (
          <p className="text-sm text-[var(--dim)]">No staff added yet.</p>
        )}
      </div>
    </div>
  );
}

// ---------- activity & summaries ----------

function ActivityView({ data }: { data: Dashboard }) {
  return (
    <div className="space-y-5">
      <div>
        <h2 className="font-display text-2xl font-extrabold">Who did what</h2>
        <p className="text-sm text-[var(--dim)]">
          Latest work done in this hospital account.
        </p>
        <div className="mt-3 space-y-2">
          {data.activity.map((a) => (
            <div key={a.id} className="glass-card flex items-start justify-between gap-3 p-3">
              <p className="text-sm">
                <strong>{a.actor}</strong> — {a.text}
              </p>
              <span className="shrink-0 text-xs font-semibold text-[var(--dim)]">
                {fmtDateTime(a.createdAt)}
              </span>
            </div>
          ))}
          {data.activity.length === 0 && (
            <p className="text-sm text-[var(--dim)]">Nothing yet.</p>
          )}
        </div>
      </div>

      <div>
        <h2 className="font-display text-2xl font-extrabold">Saved summaries</h2>
        <p className="text-sm text-[var(--dim)]">
          Summaries are saved here quietly. An alert is raised only when there
          is a problem — when all is well, nothing disturbs you.
        </p>
        <div className="mt-3 space-y-2">
          {data.summaries.map((s) => (
            <div key={s.id} className="glass-card p-3">
              <p className="text-sm">{s.text}</p>
              <p className="mt-1 text-xs text-[var(--dim)]">
                {s.patientName} ({s.patientCode}) · {fmtDateTime(s.createdAt)}
              </p>
            </div>
          ))}
          {data.summaries.length === 0 && (
            <p className="text-sm text-[var(--dim)]">
              No summaries yet. Summaries appear when a patient replies to a
              message.
            </p>
          )}
        </div>
      </div>

      {data.alerts.length > 0 && (
        <div>
          <h2 className="font-display text-2xl font-extrabold">All alerts</h2>
          <div className="mt-3 space-y-2">
            {data.alerts.map((a) => (
              <div key={a.id} className={`rounded-2xl p-3 ring-1 ${a.seen ? "bg-white ring-slate-200" : "bg-red-50 ring-red-300"}`}>
                <p className="font-bold text-red-700">
                  {a.reason} — {a.patientName} ({a.patientCode})
                </p>
                <p className="text-sm">{a.text}</p>
                <p className="text-xs text-[var(--dim)]">{fmtDateTime(a.createdAt)}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
