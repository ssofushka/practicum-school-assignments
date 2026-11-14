"""Unit tests for password hashing; use only synthetic credentials."""

import unittest

from practicum.passwords import hash_password, verify_password


class PasswordTests(unittest.TestCase):
    def test_round_trip_and_wrong_password(self):
        stored = hash_password("synthetic-strong-password")
        self.assertTrue(verify_password("synthetic-strong-password", stored))
        self.assertFalse(verify_password("incorrect-password", stored))
        self.assertNotIn("synthetic-strong-password", stored)

    def test_salts_are_unique(self):
        first = hash_password("same-password")
        second = hash_password("same-password")
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password("same-password", first))
        self.assertTrue(verify_password("same-password", second))

    def test_unicode_password(self):
        stored = hash_password("Пароль-пример-123")
        self.assertTrue(verify_password("Пароль-пример-123", stored))
        self.assertFalse(verify_password("пароль-пример-123", stored))

    def test_invalid_passwords(self):
        for password in ("", "short", "x" * 1025):
            with self.subTest(password_length=len(password)):
                with self.assertRaises(ValueError):
                    hash_password(password)
        with self.assertRaises(ValueError):
            hash_password(None)

    def test_malformed_hashes_are_rejected(self):
        good = hash_password("valid-password")
        for stored in (
            "", "plain-text", "scrypt$999999999$8$1$" + "00" * 16 + "$" + "00" * 32,
            good.replace("scrypt", "md5", 1),
            good[:-2], good + "$extra", None,
        ):
            with self.subTest(stored=str(stored)[:32]):
                self.assertFalse(verify_password("valid-password", stored))
        self.assertFalse(verify_password(None, good))
