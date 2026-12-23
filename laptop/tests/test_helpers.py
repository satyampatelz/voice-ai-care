"""Helper tests for Voice AI Care (laptop/app.py).

Run from the repo root:
    python -m unittest discover -s laptop/tests -v
or from the laptop folder:
    python -m unittest discover -s tests -v

Importing app.py is safe: it only defines constants/functions and starts
the server under `if __name__ == "__main__"`.
"""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app  # noqa: E402


class PasswordRuleTests(unittest.TestCase):
    def test_strong_doctor_password_passes(self):
        self.assertIsNone(app.password_ok("ABcd12@#"))

    def test_weak_password_names_what_is_missing(self):
        error = app.password_ok("abc123")
        self.assertIsNotNone(error)
        self.assertIn("capital", error)
        self.assertIn("special", error)

    def test_empty_password_is_rejected(self):
        self.assertIsNotNone(app.password_ok(""))


class PasswordHashTests(unittest.TestCase):
    def test_hash_is_not_plaintext_and_verifies(self):
        stored = app.hash_password("Secret1!")
        self.assertNotIn("Secret1!", stored)
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        self.assertTrue(app.verify_password("Secret1!", stored))
        self.assertFalse(app.verify_password("wrong", stored))

    def test_same_password_hashes_differently_each_time(self):
        self.assertNotEqual(app.hash_password("x"), app.hash_password("x"))

    def test_hashed_password_needs_no_rehash(self):
        self.assertFalse(app.password_needs_rehash(app.hash_password("x")))
        self.assertTrue(app.password_needs_rehash("plain-old-password"))


class PatientIdTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute(
            "CREATE TABLE patients (hospital_pk INTEGER, patient_id TEXT)"
        )

    def tearDown(self):
        self.conn.close()

    def test_id_is_name_age_gender(self):
        self.assertEqual(
            app.make_patient_id(self.conn, 1, "Ramesh", 45, "Male"), "RAM45M"
        )

    def test_duplicate_id_gets_suffix(self):
        self.conn.execute("INSERT INTO patients VALUES (1, 'RAM45M')")
        self.assertEqual(
            app.make_patient_id(self.conn, 1, "Ramesh", 45, "Male"), "RAM45M-1"
        )

    def test_same_id_allowed_in_another_hospital(self):
        self.conn.execute("INSERT INTO patients VALUES (2, 'RAM45M')")
        self.assertEqual(
            app.make_patient_id(self.conn, 1, "Ramesh", 45, "Male"), "RAM45M"
        )


class OtpHashTests(unittest.TestCase):
    def test_otp_is_stored_hashed_not_plain(self):
        digest = app.otp_hash(1, "123456")
        self.assertNotEqual(digest, "123456")
        self.assertEqual(len(digest), 64)

    def test_otp_hash_depends_on_hospital(self):
        self.assertNotEqual(app.otp_hash(1, "123456"), app.otp_hash(2, "123456"))


if __name__ == "__main__":
    unittest.main()


class ValidationTests(unittest.TestCase):
    def test_valid_patient_is_cleaned(self):
        clean, err = app.validate_patient({
            "name": " Ramesh Kumar ", "age": "45", "gender": "Male",
            "mobile": "+91 98765 43210", "medicine_times": ["21:00", "9:00", "09:00"],
            "followup_days": 7})
        self.assertIsNone(err)
        self.assertEqual(clean["name"], "Ramesh Kumar")
        self.assertEqual(clean["age"], 45)
        self.assertEqual(clean["gender"], "M")
        self.assertEqual(clean["medicine_times"], ["09:00", "21:00"])

    def test_bad_age_is_friendly_error_not_crash(self):
        for age in ("abc", -5, 9999, 4.5):
            clean, err = app.validate_patient({"name": "Ram", "age": age})
            self.assertIsNone(clean)
            self.assertIn("Age", err)

    def test_bad_medicine_time_rejected(self):
        clean, err = app.validate_patient(
            {"name": "Ram", "age": 30, "medicine_times": ["99:99"]})
        self.assertIsNone(clean)
        self.assertIn("Medicine time", err)

    def test_empty_name_rejected(self):
        clean, err = app.validate_patient({"name": "  ", "age": 30})
        self.assertIsNone(clean)
        self.assertIn("name", err)

    def test_mobile_and_email_validation(self):
        self.assertTrue(app.valid_mobile(""))
        self.assertTrue(app.valid_mobile("9876543210"))
        self.assertTrue(app.valid_mobile("+91 98765-43210"))
        self.assertFalse(app.valid_mobile("abc"))
        self.assertFalse(app.valid_mobile("12345"))
        self.assertTrue(app.valid_email(""))
        self.assertTrue(app.valid_email("a@b.com"))
        self.assertFalse(app.valid_email("bad-email"))


class ForwardedIpTests(unittest.TestCase):
    def test_direct_client_cannot_spoof_forwarded_for(self):
        self.assertEqual(
            app.forwarded_client_ip("203.0.113.9", "1.2.3.4"), "203.0.113.9")

    def test_behind_local_proxy_last_entry_wins(self):
        self.assertEqual(
            app.forwarded_client_ip("127.0.0.1", "1.2.3.4, 203.0.113.9"),
            "203.0.113.9")

    def test_https_proto_only_trusted_from_loopback(self):
        self.assertTrue(app.forwarded_proto_is_https("127.0.0.1", "https"))
        self.assertFalse(app.forwarded_proto_is_https("203.0.113.9", "https"))


class FirstNameTests(unittest.TestCase):
    def test_first_name_never_crashes_on_empty(self):
        self.assertEqual(app.first_name(""), "Patient")
        self.assertEqual(app.first_name("   "), "Patient")
        self.assertEqual(app.first_name("Ramesh Kumar"), "Ramesh")


class SeriousWordsTests(unittest.TestCase):
    def test_roman_serious(self):
        self.assertTrue(app.is_serious("Bukhar hai"))
        self.assertTrue(app.is_serious("seene me dard hai"))
        self.assertTrue(app.is_serious("saans phool raha hai"))

    def test_devanagari_serious(self):
        self.assertTrue(app.is_serious("बुखार है"))
        self.assertTrue(app.is_serious("सांस फूल रही है"))
        self.assertTrue(app.is_serious("उल्टी हो रही है"))

    def test_negation_no_alert(self):
        self.assertFalse(app.is_serious("bukhar nahi hai"))
        self.assertFalse(app.is_serious("बुखार नहीं है"))
        self.assertFalse(app.is_serious("no fever"))
        self.assertFalse(app.is_serious("dard nahi hai, sab theek hai"))

    def test_mixed_clauses_alert(self):
        self.assertTrue(app.is_serious("bukhar hai, dard nahi hai"))
        self.assertTrue(app.is_serious("dard nahi hai lekin bukhar hai"))

    def test_negation_that_is_trouble(self):
        self.assertTrue(app.is_serious("saans nahi aa raha"))
        self.assertTrue(app.is_serious("सांस नहीं आ रही"))
        self.assertTrue(app.is_serious("bukhar kam nahi ho raha"))

    def test_normal_reply_no_alert(self):
        self.assertFalse(app.is_serious("Haan dawai le li, sab theek hai"))
        self.assertFalse(app.is_serious(""))


class TemplateTests(unittest.TestCase):
    def test_all_languages_all_types(self):
        for lang in ("Hindi", "Bhojpuri", "Magahi"):
            for mtype in ("Medicine Reminder", "Follow-up", "Report Ready",
                          "Extra Test", "Condition Check"):
                text = app.message_template(lang, mtype, "Ramesh", "Seva Aspatal", "Sugar")
                self.assertIn("Ramesh", text)
                self.assertIn("Seva Aspatal", text)
                self.assertNotIn("{", text)

    def test_languages_differ(self):
        hindi = app.message_template("Hindi", "Follow-up", "Ramesh", "Seva")
        bhojpuri = app.message_template("Bhojpuri", "Follow-up", "Ramesh", "Seva")
        magahi = app.message_template("Magahi", "Follow-up", "Ramesh", "Seva")
        self.assertEqual(len({hindi, bhojpuri, magahi}), 3)

    def test_unknown_language_falls_back_hindi(self):
        self.assertEqual(
            app.message_template("English", "Follow-up", "Ramesh", "Seva"),
            app.message_template("Hindi", "Follow-up", "Ramesh", "Seva"))

    def test_call_scripts_all_languages(self):
        for lang in ("Hindi", "Bhojpuri", "Magahi"):
            self.assertEqual(len(app.CALL_SCRIPTS[lang]), 5)


class CsvAndChannelTests(unittest.TestCase):
    def test_csv_injection_guard(self):
        self.assertEqual(app.csv_safe("=2+2"), "'=2+2")
        self.assertEqual(app.csv_safe("+91"), "'+91")
        self.assertEqual(app.csv_safe("@name"), "'@name")
        self.assertEqual(app.csv_safe("Ramesh"), "Ramesh")
        self.assertEqual(app.csv_safe(None), "")

    def test_mobile_digits(self):
        self.assertEqual(app.mobile_digits("+91 98765-43210"), "9876543210")
        self.assertEqual(app.mobile_digits(""), "")

    def test_whatsapp_without_keys_is_simulated(self):
        ok, detail, label = app.send_via_channel(
            {"message_channel": "whatsapp"}, "9876543210", "Namaste")
        self.assertFalse(ok)
        self.assertEqual(label, "Real WhatsApp")
        self.assertEqual(app.message_status(ok, detail, label), "Sent (Simulated)")

    def test_default_channel_whatsapp_without_keys_is_simulated(self):
        # Default/main channel WhatsApp hai; SMS hataya nahi gaya hai.
        self.assertEqual(app.message_channel({}), "whatsapp")
        ok, detail, label = app.send_via_channel({}, "9876543210", "Namaste")
        self.assertFalse(ok)
        self.assertEqual(label, "Real WhatsApp")
        self.assertEqual(app.message_status(ok, detail, label), "Sent (Simulated)")

    def test_sms_channel_without_keys_is_simulated(self):
        self.assertEqual(app.message_channel({"message_channel": "sms"}), "sms")
        ok, detail, label = app.send_via_channel(
            {"message_channel": "sms"}, "9876543210", "Namaste")
        self.assertFalse(ok)
        self.assertEqual(label, "Real SMS")
        self.assertEqual(app.message_status(ok, detail, label), "Sent (Simulated)")

    def test_force_channel_sms_and_whatsapp(self):
        r = app.send_message({}, "9876543210", "x", force_channel="sms")
        self.assertEqual(r["label"], "Real SMS")
        self.assertTrue(r["simulated"])
        r = app.send_message({"message_channel": "sms"}, "9876543210", "x",
                             force_channel="whatsapp")
        self.assertEqual(r["label"], "Real WhatsApp")
        self.assertTrue(r["simulated"])


class TwilioSignatureTests(unittest.TestCase):
    def _sign(self, url, params, token):
        import base64 as b64
        import hashlib as hl
        import hmac as hm
        data = url + "".join(k + params[k] for k in sorted(params))
        return b64.b64encode(
            hm.new(token.encode(), data.encode(), hl.sha1).digest()).decode()

    def test_valid_signature_passes(self):
        url = "https://voiceaicare.duckdns.org/webhook/twilio"
        params = {"From": "+919876543210", "To": "+14155238886",
                  "Body": "बुखार है"}
        sig = self._sign(url, params, "test-token")
        self.assertTrue(app.twilio_signature_valid(url, params, "test-token", sig))

    def test_wrong_token_or_body_fails(self):
        url = "https://voiceaicare.duckdns.org/webhook/twilio"
        params = {"From": "+919876543210", "Body": "bukhar hai"}
        sig = self._sign(url, params, "test-token")
        self.assertFalse(app.twilio_signature_valid(url, params, "galat-token", sig))
        changed = dict(params, Body="sab theek hai")
        self.assertFalse(app.twilio_signature_valid(url, changed, "test-token", sig))
        self.assertFalse(app.twilio_signature_valid(url, params, "test-token", ""))
        self.assertFalse(app.twilio_signature_valid(url, params, "", sig))


class ReplyCommandTests(unittest.TestCase):
    def test_stop_words(self):
        for text in ("STOP", "stop.", "band karo", "message band karo",
                     "unsubscribe", "बंद करो", "रोक दो"):
            self.assertEqual(app.reply_command(text), "stop", text)

    def test_start_words(self):
        for text in ("START", "shuru karo", "शुरू करो", "चालू करो"):
            self.assertEqual(app.reply_command(text), "start", text)

    def test_normal_sentence_is_not_command(self):
        self.assertIsNone(app.reply_command("dawai band kar di hai"))
        self.assertIsNone(app.reply_command("bukhar hai"))
        self.assertIsNone(app.reply_command(""))


class MonthlyVisitsTests(unittest.TestCase):
    """Monthly paribhasha: aaya/nahi visits se; due = visits + pending.
    Aaya mark karke followup aage badhane par due ghata nahi."""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE messages(hospital_pk INTEGER, status TEXT, created_at TEXT);
            CREATE TABLE reports(hospital_pk INTEGER, created_at TEXT);
            CREATE TABLE alerts(hospital_pk INTEGER, created_at TEXT);
            CREATE TABLE calls(hospital_pk INTEGER, created_at TEXT);
            CREATE TABLE patients(id INTEGER, hospital_pk INTEGER,
                followup_at TEXT, archived INTEGER DEFAULT 0);
            CREATE TABLE visits(id INTEGER, hospital_pk INTEGER, patient_pk INTEGER,
                visit_date TEXT, outcome TEXT);
        """)
        self.today = app.today_ist().isoformat()

    def tearDown(self):
        self.conn.close()

    def test_due_does_not_drop_after_aaya(self):
        # Patient aaj due tha, Aaya mark hua, agla follow-up 7 din baad
        # (mahine ke andar ho ya bahar, due kam se kam 1 rahega).
        self.conn.execute("INSERT INTO patients VALUES(1,1,?,0)",
                          (app.today_ist().isoformat() + "T10:00",))
        before = app.monthly_report(self.conn, 1)
        self.assertEqual(before["followup_due"], 1)
        self.assertEqual(before["followup_aaya"], 0)
        # Aaya visit + followup_at aage badha diya
        from datetime import timedelta
        nxt = (app.today_ist() + timedelta(days=7)).isoformat() + "T10:00"
        self.conn.execute("INSERT INTO visits VALUES(1,1,1,?,'Aaya')",
                          (self.today + "T11:00:00",))
        self.conn.execute("UPDATE patients SET followup_at=? WHERE id=1", (nxt,))
        after = app.monthly_report(self.conn, 1)
        self.assertEqual(after["followup_aaya"], 1)
        self.assertGreaterEqual(after["followup_due"], 1)

    def test_two_visits_both_counted(self):
        self.conn.execute("INSERT INTO patients VALUES(1,1,'',0)")
        self.conn.execute("INSERT INTO visits VALUES(1,1,1,?,'Aaya')",
                          (self.today + "T10:00:00",))
        self.conn.execute("INSERT INTO visits VALUES(2,1,1,?,'Nahi aaya')",
                          (self.today + "T12:00:00",))
        m = app.monthly_report(self.conn, 1)
        self.assertEqual(m["followup_aaya"], 1)
        self.assertEqual(m["followup_nahi_aaya"], 1)
        self.assertEqual(m["followup_due"], 2)


class FollowupReminderTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime
        self.dt = datetime

    def test_two_reminders_day_before_evening_and_morning(self):
        fu = self.dt(2026, 12, 20, 10, 0)
        now = self.dt(2026, 12, 18, 12, 0)
        self.assertEqual(app.followup_reminder_times(fu, now),
                         [self.dt(2026, 12, 19, 19, 0),
                          self.dt(2026, 12, 20, 8, 0)])

    def test_tomorrow_after_evening_only_morning(self):
        fu = self.dt(2026, 12, 20, 10, 0)
        now = self.dt(2026, 12, 19, 20, 0)
        self.assertEqual(app.followup_reminder_times(fu, now),
                         [self.dt(2026, 12, 20, 8, 0)])

    def test_today_more_than_two_hours_one_reminder(self):
        fu = self.dt(2026, 12, 20, 15, 0)
        now = self.dt(2026, 12, 20, 10, 0)
        self.assertEqual(app.followup_reminder_times(fu, now),
                         [self.dt(2026, 12, 20, 13, 0)])

    def test_today_too_soon_and_past_no_reminder(self):
        self.assertEqual(app.followup_reminder_times(
            self.dt(2026, 12, 20, 11, 0), self.dt(2026, 12, 20, 10, 0)), [])
        self.assertEqual(app.followup_reminder_times(
            self.dt(2026, 12, 19, 10, 0), self.dt(2026, 12, 20, 10, 0)), [])
        self.assertEqual(app.followup_reminder_times("", self.dt(2026, 12, 20)), [])

    def test_early_morning_followup_skips_morning_reminder(self):
        fu = self.dt(2026, 12, 20, 7, 0)
        now = self.dt(2026, 12, 18, 12, 0)
        self.assertEqual(app.followup_reminder_times(fu, now),
                         [self.dt(2026, 12, 19, 19, 0)])


class Msg91WhatsAppTests(unittest.TestCase):
    SETTINGS = {"whatsapp_provider": "msg91", "msg91_auth_key": "key123",
                "msg91_whatsapp_number": "919876543210",
                "msg91_template_language": "hi",
                "msg91_wa_template_followup": "followup_reminder",
                "msg91_wa_template_otp": "otp_code",
                "msg91_wa_template_condition": "condition_check"}

    def test_payload_variable_mapping(self):
        payload, err = app.msg91_whatsapp_payload(
            self.SETTINGS, "+91 98765-43210", "Follow-up",
            var1="Ramesh", var2="Seva Aspatal", var3="Sugar")
        self.assertIsNone(err)
        self.assertEqual(payload["integrated_number"], "919876543210")
        self.assertEqual(payload["content_type"], "template")
        tpl = payload["payload"]["template"]
        self.assertEqual(tpl["name"], "followup_reminder")
        self.assertEqual(tpl["language"], {"code": "hi",
                                           "policy": "deterministic"})
        comp = tpl["to_and_components"][0]
        self.assertEqual(comp["to"], ["919876543210"])
        self.assertEqual(comp["components"]["body_1"]["value"], "Ramesh")
        self.assertEqual(comp["components"]["body_2"]["value"], "Seva Aspatal")
        self.assertEqual(comp["components"]["body_3"]["value"], "Sugar")

    def test_otp_template_body1_is_code(self):
        payload, err = app.msg91_whatsapp_payload(
            self.SETTINGS, "9876543210", "OTP", var1="123456",
            var2="Seva Aspatal", var3="sevaaspatal")
        self.assertIsNone(err)
        tpl = payload["payload"]["template"]
        self.assertEqual(tpl["name"], "otp_code")
        self.assertEqual(
            tpl["to_and_components"][0]["components"]["body_1"]["value"],
            "123456")

    def test_custom_message_clear_error_msg91(self):
        payload, err = app.msg91_whatsapp_payload(
            self.SETTINGS, "9876543210", "Custom")
        self.assertIsNone(payload)
        self.assertIn("Custom message MSG91 WhatsApp", err)
        r = app.send_message(self.SETTINGS, "9876543210", "hello",
                             msg_type="Custom")
        self.assertFalse(r["ok"])
        self.assertFalse(r["simulated"])
        self.assertEqual(r["provider"], "MSG91")
        self.assertEqual(r["label"], "Real WhatsApp")

    def test_missing_keys_or_template_is_simulated(self):
        r = app.send_message({"whatsapp_provider": "msg91"}, "9876543210",
                             "x", msg_type="Follow-up")
        self.assertFalse(r["ok"])
        self.assertTrue(r["simulated"])
        self.assertEqual(app.message_status(r["ok"], r["detail"], r["label"]),
                         "Sent (Simulated)")
        s = dict(self.SETTINGS)
        del s["msg91_wa_template_followup"]
        r = app.send_message(s, "9876543210", "x", msg_type="Follow-up")
        self.assertTrue(r["simulated"])

    def test_alert_falls_back_to_condition_template(self):
        payload, err = app.msg91_whatsapp_payload(
            self.SETTINGS, "9876543210", "Alert", var1="Ramesh",
            var2="Seva", var3="RAM45M: bukhar hai")
        self.assertIsNone(err)
        self.assertEqual(payload["payload"]["template"]["name"],
                         "condition_check")

    def test_provider_choice(self):
        self.assertEqual(app.whatsapp_provider_name({}), "msg91")
        self.assertEqual(app.whatsapp_provider_name(
            {"whatsapp_provider": "twilio"}), "twilio")
        self.assertEqual(app.whatsapp_provider_name(
            {"sms_sid": "ACx", "whatsapp_from": "+1415"}), "twilio")


class AllChannelsUiTests(unittest.TestCase):
    def test_sms_call_and_whatsapp_all_in_ui(self):
        # User ka correction: "Hatana nhi hai" — SMS aur Call screen par
        # wapas hain, WhatsApp main/default hai.
        html = app.HTML
        self.assertIn("set_sms_provider", html)
        self.assertIn("set_message_channel", html)
        self.assertIn('<option value="whatsapp">WhatsApp (main)</option>', html)
        self.assertIn("Real Phone Calls", html)
        self.assertIn("['calls','Calls'", html)
        self.assertIn("Send Test SMS", html)
        self.assertIn("Send Test WhatsApp", html)
        self.assertIn("Send WhatsApp", html)
        self.assertIn("Call Patient", html)
        self.assertIn("Real Call", html)
        self.assertIn("WhatsApp Provider (Main)", html)
        self.assertIn("msg91_wa_template_followup", html)
        self.assertIn("set_msg91_sender_id", html)
        self.assertIn("set_call_from", html)


class CostEstimateTests(unittest.TestCase):
    def test_estimate_with_rates(self):
        est = app.cost_estimate(100, 10, 5, {"sms": "0.25",
                                              "whatsapp": "0.80",
                                              "call_minute": "2"})
        self.assertEqual(est["amount"], 43.0)
        self.assertIn("Estimate", est["label"])

    def test_missing_needed_rate_is_none(self):
        self.assertIsNone(app.cost_estimate(10, 0, 0, {}))
        self.assertIsNone(app.cost_estimate(0, 5, 0, {"sms": "0.25"}))
        self.assertIsNone(app.cost_estimate(0, 0, 0, {}))

    def test_zero_use_with_rate_is_zero(self):
        est = app.cost_estimate(0, 0, 0, {"sms": "0.25"})
        self.assertEqual(est["amount"], 0.0)


class ImportParseTests(unittest.TestCase):
    CSV = ("Name,Age,Gender,Mobile,Disease,Language,Medicine Times,"
           "Medicine End,Follow-up Days,Consent\n"
           "राम कुमार,45,Male,+91 98765-43210,Sugar,Hindi,09:00;21:00,,7,Yes\n"
           "Sunita,32,F,9812345678,Bukhar,English,08:00,,5,No\n"
           ",20,M,9812345679,X,Hindi,,,7,Yes\n")

    def test_parse_hindi_plus91_semicolon_and_consent(self):
        r = app.parse_import_rows(self.CSV)
        self.assertEqual(r["total"], 3)
        self.assertEqual(len(r["candidates"]), 1)
        clean = r["candidates"][0]["clean"]
        self.assertEqual(clean["name"], "राम कुमार")
        self.assertEqual(clean["mobile"], "+919876543210")
        self.assertEqual(clean["medicine_times"], ["09:00", "21:00"])
        self.assertEqual(clean["gender"], "M")
        rows = {e["row"] for e in r["errors"]}
        self.assertEqual(rows, {3, 4})

    def test_consent_confirmed_and_language_fallback(self):
        r = app.parse_import_rows(self.CSV, consent_confirmed=True)
        self.assertEqual(len(r["candidates"]), 2)
        self.assertEqual(r["candidates"][1]["clean"]["language"], "Hindi")

    def test_bom_and_header_case_space(self):
        text = "\ufeff name , AGE ,Gender\nAsha,30,F\n"
        r = app.parse_import_rows(text, consent_confirmed=True)
        self.assertEqual(len(r["candidates"]), 1)

    def test_missing_header_and_bad_age(self):
        r = app.parse_import_rows("Foo,Bar\nx,y\n")
        self.assertEqual(len(r["candidates"]), 0)
        self.assertTrue(r["errors"])
        r = app.parse_import_rows("Name,Age,Gender\nAsha,abc,F\n",
                                  consent_confirmed=True)
        self.assertEqual(len(r["candidates"]), 0)
        self.assertEqual(r["errors"][0]["row"], 2)

    def test_duplicate_reason(self):
        clean = {"name": "Ram Kumar", "age": 45, "gender": "M",
                 "mobile": "+919876543210"}
        existing = [{"name": "Other", "age": 45, "gender": "M",
                     "mobile": "9876543210", "patient_id": "OTH45M"}]
        self.assertIsNotNone(app.import_duplicate_reason(clean, existing))
        clean2 = dict(clean, age=46, name="Different")
        self.assertIsNone(app.import_duplicate_reason(clean2, existing))


class TalkChannelTests(unittest.TestCase):
    def test_default_is_whatsapp(self):
        self.assertEqual(app.default_talk_channel({}), "whatsapp")
        self.assertEqual(app.default_talk_channel(None), "whatsapp")
        self.assertEqual(
            app.default_talk_channel({"default_talk_channel": "galat"}),
            "whatsapp")

    def test_all_channels_kept(self):
        for value in ("whatsapp", "link", "sms", "call"):
            self.assertEqual(
                app.default_talk_channel({"default_talk_channel": value}),
                value)
        self.assertEqual(
            app.default_talk_channel({"default_talk_channel": "Free Link Call"}),
            "link")


class TalkLinkHelperTests(unittest.TestCase):
    def test_token_hash_is_not_token(self):
        digest = app.talk_token_hash("secret-token")
        self.assertNotEqual(digest, "secret-token")
        self.assertEqual(len(digest), 64)

    def test_expiry(self):
        past = (app.now_dt() - app.timedelta(days=1)).isoformat()
        future = (app.now_dt() + app.timedelta(days=7)).isoformat()
        self.assertTrue(app.talk_link_expired(past))
        self.assertFalse(app.talk_link_expired(future))
        self.assertTrue(app.talk_link_expired(""))
        self.assertTrue(app.talk_link_expired(None))

    def test_call_type_selection(self):
        self.assertEqual(app.talk_call_type(""), "Follow-up")
        self.assertEqual(app.talk_call_type("followup"), "Follow-up")
        self.assertEqual(app.talk_call_type("medicine"), "Medicine Reminder")
        self.assertEqual(app.talk_call_type("Report Ready"), "Report Ready")
        self.assertEqual(app.talk_call_type("test"), "Extra Test")
        self.assertEqual(app.talk_call_type("condition"), "Condition Check")
        self.assertEqual(app.talk_call_type("kuch bhi"), "Follow-up")

    def test_questions_fixed_and_language(self):
        hindi = app.talk_questions("Hindi", "Follow-up")
        self.assertTrue(hindi)
        self.assertEqual(hindi, app.CALL_SCRIPTS["Hindi"]["Follow-up"])
        # Galat language par Hindi fallback, sawal hamesha fixed list se.
        self.assertEqual(app.talk_questions("English", "condition"),
                         app.CALL_SCRIPTS["Hindi"]["Condition Check"])
        self.assertEqual(app.talk_questions("Bhojpuri", "medicine"),
                         app.CALL_SCRIPTS["Bhojpuri"]["Medicine Reminder"])


class VoiceHookTests(unittest.TestCase):
    def test_not_installed_is_honest_error(self):
        self.assertFalse(app.whisper_available({}))
        self.assertFalse(app.piper_available({}))
        text, err = app.transcribe_audio({}, b"audio")
        self.assertIsNone(text)
        self.assertIn("install", err)
        data, err = app.synthesize_speech({}, "Namaste")
        self.assertIsNone(data)
        self.assertIn("install", err)

    def test_only_whisper_piper_commands_allowed(self):
        self.assertIsNone(app._voice_cmd_parts("rm -rf /"))
        self.assertIsNone(app._voice_cmd_parts("python3 evil.py"))
        self.assertIsNone(app._voice_cmd_parts(""))


class DashboardExtrasTests(unittest.TestCase):
    def test_pct_change(self):
        self.assertEqual(app.pct_change(110, 100), 10.0)
        self.assertEqual(app.pct_change(90, 100), -10.0)
        self.assertEqual(app.pct_change(0, 0), 0.0)
        self.assertIsNone(app.pct_change(5, 0))  # naya data, jhootha % nahi

    def _conn(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE patients(id INTEGER PRIMARY KEY, hospital_pk INT,"
            " archived INT DEFAULT 0, followup_at TEXT, created_at TEXT);"
            "CREATE TABLE messages(id INTEGER PRIMARY KEY, hospital_pk INT,"
            " scheduled_at TEXT);"
            "CREATE TABLE summaries(id INTEGER PRIMARY KEY, hospital_pk INT,"
            " created_at TEXT);"
            "CREATE TABLE visits(id INTEGER PRIMARY KEY, hospital_pk INT,"
            " outcome TEXT, visit_date TEXT);")
        return conn

    def test_extras_real_data_and_tenant_scope(self):
        from datetime import date, timedelta
        conn = self._conn()
        today = date(2026, 12, 23)
        yday = (today - timedelta(days=1)).isoformat()
        # Hospital 1: mahine se pehle 10 patient, is mahine 2 naye = +20%
        for i in range(10):
            conn.execute("INSERT INTO patients(hospital_pk,created_at) VALUES(1,'2026-11-01')")
        for i in range(2):
            conn.execute("INSERT INTO patients(hospital_pk,created_at,followup_at)"
                         " VALUES(1,'2026-12-02',?)", (today.isoformat(),))
        conn.execute("INSERT INTO patients(hospital_pk,created_at,followup_at)"
                     " VALUES(1,'2026-11-01',?)", (yday,))
        # Messages: aaj 3, kal 2 = +50%; dusre hospital ka data na gine
        for _ in range(3):
            conn.execute("INSERT INTO messages(hospital_pk,scheduled_at) VALUES(1,?)",
                         (today.isoformat(),))
        for _ in range(2):
            conn.execute("INSERT INTO messages(hospital_pk,scheduled_at) VALUES(1,?)",
                         (yday,))
        for _ in range(9):
            conn.execute("INSERT INTO messages(hospital_pk,scheduled_at) VALUES(2,?)",
                         (today.isoformat(),))
        # Visits: aaj 2 Aaya, kal 1 Aaya, 1 Nahi aaya (chart me nahi)
        for _ in range(2):
            conn.execute("INSERT INTO visits(hospital_pk,outcome,visit_date)"
                         " VALUES(1,'Aaya',?)", (today.isoformat(),))
        conn.execute("INSERT INTO visits(hospital_pk,outcome,visit_date)"
                     " VALUES(1,'Aaya',?)", (yday,))
        conn.execute("INSERT INTO visits(hospital_pk,outcome,visit_date)"
                     " VALUES(1,'Nahi aaya',?)", (today.isoformat(),))
        conn.execute("INSERT INTO visits(hospital_pk,outcome,visit_date)"
                     " VALUES(2,'Aaya',?)", (today.isoformat(),))
        monthly = {"followup_aaya": 3, "followup_nahi_aaya": 1, "followup_due": 6}
        x = app.dashboard_extras(conn, 1, today, monthly)
        self.assertEqual(x["trends"]["patients"]["pct"], 18.2)  # 11 purane + 2 naye
        self.assertEqual(x["trends"]["messages"]["pct"], 50.0)
        self.assertEqual(x["trends"]["followups"]["pct"], 100.0)
        self.assertEqual(len(x["visits_chart"]), 7)
        self.assertEqual(x["visits_chart"][-1]["count"], 2)
        self.assertEqual(x["visits_chart"][-2]["count"], 1)
        self.assertEqual(x["followup_status"],
                         {"visited": 3, "missed": 1, "pending": 2, "total": 6})

    def test_extras_zero_data_graceful(self):
        from datetime import date
        conn = self._conn()
        x = app.dashboard_extras(conn, 1, date(2026, 12, 23), {})
        self.assertEqual(x["trends"]["patients"]["pct"], 0.0)
        self.assertTrue(all(c["count"] == 0 for c in x["visits_chart"]))
        self.assertEqual(x["followup_status"]["total"], 0)
