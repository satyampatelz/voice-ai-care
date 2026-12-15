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

    def test_sms_without_keys_is_simulated(self):
        ok, detail, label = app.send_via_channel({}, "9876543210", "Namaste")
        self.assertFalse(ok)
        self.assertEqual(app.message_status(ok, detail, label), "Sent (Simulated)")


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
