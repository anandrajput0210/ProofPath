from __future__ import annotations

import tempfile
import unittest
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import database
from app import auth_api
from app.auth_api import SESSION_COOKIE
from app.database import UserSession
from app.main import app


class AuthenticationApiTests(unittest.TestCase):
    def setUp(self):
        self.previous_cookie_secure = os.environ.get("SESSION_COOKIE_SECURE")
        os.environ["SESSION_COOKIE_SECURE"] = "false"
        with auth_api._LOGIN_ATTEMPTS_LOCK:
            auth_api._LOGIN_ATTEMPTS.clear()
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
            headers={"X-CSRF-Token": self.client.cookies.get("proofpath_csrf")},
        )
        self.assertEqual(bad_login.status_code, 401)

        login = self.client.post(
            "/api/auth/login",
            json={"email": "STUDENT@example.test", "password": "correct horse battery"},
            headers={"X-CSRF-Token": self.client.cookies.get("proofpath_csrf")},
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
            headers={"X-CSRF-Token": self.client.cookies.get("proofpath_csrf")},
        )
        invalid = self.client.post(
            "/api/auth/register",
            json={"email": "not-an-email", "password": "correct horse battery"},
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(invalid.status_code, 422)

    def test_auth_mutations_reject_untrusted_origins_and_require_csrf_for_existing_sessions(self):
        blocked_origin = self.client.post(
            "/api/auth/register",
            headers={"Origin": "https://attacker.example"},
            json={"email": "origin@example.test", "password": "correct horse battery"},
        )
        self.assertEqual(blocked_origin.status_code, 403)

        self.register()
        missing_csrf = self.client.post(
            "/api/auth/login",
            json={"email": "student@example.test", "password": "correct horse battery"},
        )
        self.assertEqual(missing_csrf.status_code, 403)

    def test_login_rate_limit_applies_per_ip_and_email(self):
        statuses = [
            self.client.post(
                "/api/auth/login",
                json={"email": "unknown@example.test", "password": "incorrect horse battery"},
            ).status_code
            for _ in range(6)
        ]
        self.assertEqual(statuses, [401, 401, 401, 401, 401, 429])

    def test_unknown_account_still_runs_password_verification(self):
        with patch.object(auth_api.PasswordHasher, "verify", return_value=True) as verify:
            response = self.client.post(
                "/api/auth/login",
                json={"email": "unknown@example.test", "password": "correct horse battery"},
            )
        self.assertEqual(response.status_code, 401)
        verify.assert_called_once_with(auth_api._DUMMY_PASSWORD_HASH, "correct horse battery")

    def test_cookie_flags_follow_environment_and_production_uses_host_prefix(self):
        previous_samesite = os.environ.get("SESSION_COOKIE_SAMESITE")
        previous_app_env = os.environ.get("APP_ENV")
        try:
            os.environ["SESSION_COOKIE_SAMESITE"] = "strict"
            response = self.client.post(
                "/api/auth/register",
                json={"email": "cookie@example.test", "password": "correct horse battery"},
            )
            self.assertIn("SameSite=strict", response.headers["set-cookie"])
            self.assertNotIn("Secure", response.headers["set-cookie"])

            os.environ["APP_ENV"] = "production"
            os.environ["SESSION_COOKIE_SECURE"] = "true"
            production_response = self.client.post(
                "/api/auth/register",
                headers={"X-CSRF-Token": response.json()["csrf_token"]},
                json={"email": "production-cookie@example.test", "password": "correct horse battery"},
            )
            self.assertIn("__Host-proofpath_session=", production_response.headers["set-cookie"])
            self.assertIn("Secure", production_response.headers["set-cookie"])
        finally:
            if previous_samesite is None:
                os.environ.pop("SESSION_COOKIE_SAMESITE", None)
            else:
                os.environ["SESSION_COOKIE_SAMESITE"] = previous_samesite
            if previous_app_env is None:
                os.environ.pop("APP_ENV", None)
            else:
                os.environ["APP_ENV"] = previous_app_env

    def test_cors_preflight_allows_put_and_csrf_header_for_configured_origin_only(self):
        allowed = self.client.options(
            "/api/profile/me",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "content-type,x-csrf-token",
            },
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertIn("PUT", allowed.headers["access-control-allow-methods"])
        self.assertIn("x-csrf-token", allowed.headers["access-control-allow-headers"].casefold())
        self.assertEqual(allowed.headers["access-control-allow-origin"], "http://localhost:5173")
        self.assertEqual(allowed.headers["access-control-allow-credentials"], "true")

        denied = self.client.options(
            "/api/profile/me",
            headers={
                "Origin": "https://attacker.example",
                "Access-Control-Request-Method": "PUT",
            },
        )
        self.assertNotIn("access-control-allow-origin", denied.headers)

    def test_idle_and_absolute_session_expiry_revoke_sessions(self):
        self.register()
        with database.get_session_factory()() as db:
            session = db.scalar(select(UserSession))
            session.last_seen_at = database.utc_now() - auth_api.SESSION_IDLE_TTL - timedelta(seconds=1)
            db.commit()
        idle_expired = self.client.get("/api/auth/me")
        self.assertEqual(idle_expired.status_code, 401)
        with database.get_session_factory()() as db:
            self.assertIsNotNone(db.scalar(select(UserSession)).revoked_at)

        self.client.cookies.clear()
        self.register("absolute@example.test")
        session_token = self.client.cookies.get(SESSION_COOKIE)
        with database.get_session_factory()() as db:
            session = db.scalar(select(UserSession).where(
                UserSession.session_token_hash == auth_api._token_hash(session_token)
            ))
            session.expires_at = database.utc_now() - timedelta(seconds=1)
            db.commit()
        absolute_expired = self.client.get("/api/auth/me")
        self.assertEqual(absolute_expired.status_code, 401)


if __name__ == "__main__":
    unittest.main()
