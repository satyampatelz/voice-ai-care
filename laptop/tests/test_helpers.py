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
