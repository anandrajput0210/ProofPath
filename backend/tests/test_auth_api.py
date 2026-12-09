from __future__ import annotations

import tempfile
import unittest
import os
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import database
from app.auth_api import SESSION_COOKIE
from app.database import UserSession
from app.main import app


class AuthenticationApiTests(unittest.TestCase):
    def setUp(self):
        self.previous_cookie_secure = os.environ.get("SESSION_COOKIE_SECURE")
        os.environ["SESSION_COOKIE_SECURE"] = "false"
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "auth-test.db"
        database.reset_database_for_tests(f"sqlite:///{db_path.as_posix()}")
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        database.reset_database_for_tests("sqlite:///:memory:")
        self.temp_dir.cleanup()
        if self.previous_cookie_secure is None:
            os.environ.pop("SESSION_COOKIE_SECURE", None)
        else:
            os.environ["SESSION_COOKIE_SECURE"] = self.previous_cookie_secure

    def register(self, email: str = "student@example.test") -> dict:
        response = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": "correct horse battery"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_registration_normalizes_email_and_stores_only_hashed_session_tokens(self):
        payload = self.register(" Student@Example.Test ")

        self.assertEqual(payload["user"]["email"], "student@example.test")
        self.assertTrue(self.client.cookies.get(SESSION_COOKIE))
        with database.get_session_factory()() as db:
            session = db.scalar(select(UserSession))
            self.assertIsNotNone(session)
            self.assertNotEqual(session.session_token_hash, self.client.cookies[SESSION_COOKIE])
            self.assertNotEqual(session.csrf_token_hash, payload["csrf_token"])

    def test_login_rejects_bad_password_and_csrf_protects_logout(self):
        self.register()

        bad_login = self.client.post(
            "/api/auth/login",
            json={"email": "student@example.test", "password": "incorrect horse battery"},
        )
        self.assertEqual(bad_login.status_code, 401)

        login = self.client.post(
            "/api/auth/login",
            json={"email": "STUDENT@example.test", "password": "correct horse battery"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        csrf_token = login.json()["csrf_token"]
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

        blocked_logout = self.client.post("/api/auth/logout")
        self.assertEqual(blocked_logout.status_code, 403)
        logout = self.client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
        self.assertEqual(logout.status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_duplicate_accounts_are_conflict_and_invalid_email_is_rejected(self):
        self.register()
        duplicate = self.client.post(
            "/api/auth/register",
            json={"email": "STUDENT@example.test", "password": "another horse battery"},
        )
        invalid = self.client.post(
            "/api/auth/register",
            json={"email": "not-an-email", "password": "correct horse battery"},
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(invalid.status_code, 422)


if __name__ == "__main__":
    unittest.main()
