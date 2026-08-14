import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core import security


class TestPasswords(unittest.TestCase):
    def test_hash_and_verify(self):
        h = security.get_password_hash("secret123")
        self.assertTrue(h.startswith("$2"))
        self.assertTrue(security.verify_password("secret123", h))
        self.assertFalse(security.verify_password("wrong", h))

    def test_php_prefix_normalization(self):
        h = security.get_password_hash("secret123").replace("$2b$", "$2y$")
        self.assertTrue(security.verify_password("secret123", h))

    def test_long_password_truncation(self):
        long_pw = "x" * 200
        h = security.get_password_hash(long_pw)
        self.assertTrue(security.verify_password(long_pw, h))

    def test_empty_hash_rejected(self):
        self.assertFalse(security.verify_password("x", ""))

    def test_token_generation(self):
        t = security.generate_token()
        self.assertEqual(len(t), 64)
        self.assertNotEqual(t, security.generate_token())


class TestHelpers(unittest.TestCase):
    def test_split_modules(self):
        self.assertEqual(security.split_modules(None), [])
        self.assertEqual(security.split_modules("lager,dispo"), ["lager", "dispo"])

    def test_is_admin(self):
        self.assertTrue(security.is_admin({"role": "ADMIN"}))
        self.assertFalse(security.is_admin({"role": "user"}))
        self.assertFalse(security.is_admin(None))


if __name__ == "__main__":
    unittest.main()
