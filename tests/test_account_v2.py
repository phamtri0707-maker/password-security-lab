"""Kiểm tra V2 bằng tài khoản, secrets và SQLite tạm; không dùng database thật."""

import hashlib
import json
import os
import secrets
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

with patch.dict(os.environ, {
    "PASSWORD_PEPPER": secrets.token_hex(32),
    "FLASK_SECRET_KEY": secrets.token_hex(32),
}):
    from src import app as app_module
    from src import database, init_db


class AccountTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="blue-v2-test-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.db_path = self.directory / "users-v2.db"
        self.pepper = secrets.token_hex(32)
        self.password = secrets.token_urlsafe(24)
        self.secret_key = secrets.token_hex(32)
        self.now = 1_800_000_000

        for test_patch in [
            patch.object(app_module, "DB_PATH", self.db_path),
            patch.object(app_module, "PEPPER", self.pepper),
            patch.object(app_module, "current_time", side_effect=self.clock),
            patch.dict(app_module.app.config, {
                "TESTING": True,
                "SECRET_KEY": self.secret_key,
                "SERVER_NAME": "127.0.0.1",
                "PREFERRED_URL_SCHEME": "https",
            }),
        ]:
            test_patch.start()
            self.addCleanup(test_patch.stop)
        init_db.initialize_database(self.db_path)
        self.client = app_module.app.test_client()

    def clock(self):
        return self.now

    def rows(self, sql, parameters=()):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        try:
            return connection.execute(sql, parameters).fetchall()
        finally:
            connection.close()

    def execute(self, sql, parameters=()):
        connection = sqlite3.connect(self.db_path)
        try:
            connection.execute(sql, parameters)
            connection.commit()
        finally:
            connection.close()

    def post(self, path, data, client=None, source="127.0.0.1", headers=None):
        if client is None:
            client = self.client
        if path in ("/register", "/change-password"):
            client.get(path)
        else:
            client.get("/")
        with client.session_transaction() as state:
            token = state["csrf_token"]
        payload = dict(data)
        payload["csrf_token"] = token
        return client.post(
            path, data=payload, headers=headers,
            environ_overrides={"REMOTE_ADDR": source},
        )

    def register(self, username="student", password=None):
        if password is None:
            password = self.password
        response = self.post("/register", {
            "username": username, "password": password,
            "confirm_password": password,
        })
        self.assertEqual(response.status_code, 302)
        return database.get_user_by_username(self.db_path, username)

    def login(self, username="student", password=None, client=None, source="127.0.0.1"):
        if password is None:
            password = self.password
        return self.post("/", {"username": username, "password": password}, client, source)

    def change(self, new_password, current_password=None, confirmation=None):
        if current_password is None:
            current_password = self.password
        if confirmation is None:
            confirmation = new_password
        return self.post("/change-password", {
            "current_password": current_password,
            "new_password": new_password,
            "confirm_password": confirmation,
        })

    def create_legacy_database(self, password="old-short"):
        legacy = self.directory / "legacy.db"
        password_hash = app_module.PASSWORD_HASHER.hash(password + self.pepper)
        connection = sqlite3.connect(legacy)
        try:
            connection.execute(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, "
                "username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL)"
            )
            connection.execute("INSERT INTO users VALUES (?, ?, ?)",
                               (7, "legacy_student", password_hash))
            connection.commit()
        finally:
            connection.close()
        return legacy, password_hash


class PasswordPolicyTests(AccountTestCase):
    def test_registration_policy_is_enforced_at_backend(self):
        invalid_passwords = [
            "too-short", "a" * 14, "x" * 129, "passwordpassword", "123456789012345",
            "qwertyuiopasdfgh", " " * 20, "long-password\x00here",
        ]
        for password in invalid_passwords:
            with self.subTest(password_length=len(password)):
                response = self.post("/register", {
                    "username": "student", "password": password,
                    "confirm_password": password,
                })
                self.assertEqual(response.status_code, 200)
                self.assertIn('role="alert"', response.get_data(as_text=True))
                self.assertEqual(self.rows("SELECT id FROM users"), [])

    def test_passwords_of_15_64_and_128_characters_are_supported(self):
        for length in (15, 64, 128):
            with self.subTest(length=length):
                password = "a" * (length - 1) + "Z"
                user = self.register("student_" + str(length), password)
                self.assertTrue(app_module.PASSWORD_HASHER.verify(
                    user["password_hash"], password + self.pepper
                ))

    def test_unicode_and_password_spaces_are_preserved(self):
        password = "  cà phê và mật khẩu ☕  "
        self.register(password=password)
        self.assertEqual(self.login(password=password.strip()).status_code, 200)
        self.assertEqual(self.login(password=password).location, "/home")

    def test_imported_short_password_still_logs_in(self):
        legacy, _ = self.create_legacy_database()
        init_db.import_legacy_users(legacy, self.db_path)
        response = self.login("legacy_student", "old-short")
        self.assertEqual(response.location, "/home")
        self.assertEqual(self.client.get("/home").status_code, 200)


class AccountPageTests(AccountTestCase):
    def test_account_and_change_password_require_login(self):
        for path in ("/home", "/account", "/change-password"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.location, "/")
        response = self.post("/change-password", {
            "current_password": self.password, "new_password": self.password,
            "confirm_password": self.password,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/")

    def test_account_only_displays_own_metadata_and_events(self):
        own = self.register()
        other = self.register("other_private_account")
        self.execute("UPDATE security_events SET occurred_at = ? WHERE user_id = ?",
                     ("2099-01-01 00:00:00 UTC", other["id"]))
        self.assertEqual(self.login().location, "/home")
        response = self.client.get("/account?user_id=" + str(other["id"]))
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(own["username"], html)
        self.assertIn(own["created_at"].split(" ")[0], html)
        self.assertNotIn(other["username"], html)
        self.assertNotIn("2099-01-01", html)
        for secret in (self.password, self.pepper, self.secret_key, own["password_hash"]):
            self.assertNotIn(secret, html)
        stored = database.get_user_by_id(self.db_path, own["id"])
        self.assertIsNotNone(stored["last_login_at"])

    def test_disabled_and_deleted_accounts_lose_access(self):
        user = self.register()
        self.login()
        self.execute("UPDATE users SET status = ? WHERE id = ?", ("disabled", user["id"]))
        self.assertEqual(self.client.get("/home").location, "/")
        self.execute("UPDATE users SET status = ? WHERE id = ?", ("active", user["id"]))
        self.login()
        self.execute("DELETE FROM security_events WHERE user_id = ?", (user["id"],))
        self.execute("DELETE FROM users WHERE id = ?", (user["id"],))
        self.assertEqual(self.client.get("/home").location, "/")

    def test_logout_keeps_other_session_active(self):
        self.register()
        other_client = app_module.app.test_client()
        self.login()
        self.login(client=other_client)
        self.assertEqual(self.post("/logout", {}).location, "/")
        self.assertEqual(other_client.get("/home").status_code, 200)

    def test_v1_cookie_does_not_authenticate_into_v2(self):
        user = self.register()
        self.assertNotEqual(app_module.app.config["SESSION_COOKIE_NAME"], "session")
        serializer = app_module.app.session_interface.get_signing_serializer(app_module.app)
        old_cookie = serializer.dumps({"user_id": user["id"], "username": user["username"]})
        self.client.set_cookie("session", old_cookie, domain="127.0.0.1")
        self.assertEqual(self.client.get("/home").location, "/")

    def test_username_is_html_escaped_on_account_page(self):
        username = "<script>alert(1)</script>"
        self.register(username)
        self.assertEqual(self.login(username).location, "/home")
        html = self.client.get("/home").get_data(as_text=True)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn(username, html)

    def test_oversized_post_is_rejected_before_hashing(self):
        with patch.object(app_module.security, "hash_password") as hash_password:
            response = self.post("/register", {
                "username": "student", "password": "x" * 20000,
                "confirm_password": "x" * 20000,
            })
        self.assertEqual(response.status_code, 413)
        hash_password.assert_not_called()
        self.assertEqual(self.rows("SELECT id FROM users"), [])


class ChangePasswordTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.register()
        self.login()

    def test_form_contains_only_required_password_fields(self):
        response = self.client.get("/change-password")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        for field in ("current_password", "new_password", "confirm_password", "csrf_token"):
            self.assertIn('name="' + field + '"', html)
        self.assertNotIn(self.user["password_hash"], html)

    def test_invalid_change_does_not_update_hash(self):
        cases = [
            ("valid new passphrase here", "wrong-current", None),
            ("short", self.password, None),
            ("valid new passphrase here", self.password, "different confirmation"),
        ]
        for new_password, current, confirmation in cases:
            with self.subTest(current_is_correct=current == self.password):
                response = self.change(new_password, current, confirmation)
                self.assertEqual(response.status_code, 200)
                self.assertIn('role="alert"', response.get_data(as_text=True))
                stored = database.get_user_by_id(self.db_path, self.user["id"])
                self.assertEqual(stored["password_hash"], self.user["password_hash"])
                self.assertEqual(stored["auth_version"], 1)

    def test_success_uses_new_salt_and_requires_login_again(self):
        new_password = "new passphrase for account V2"
        response = self.change(new_password)
        self.assertEqual(response.location, "/")
        stored = database.get_user_by_id(self.db_path, self.user["id"])
        self.assertNotEqual(stored["password_hash"].split("$")[4],
                            self.user["password_hash"].split("$")[4])
        self.assertEqual(stored["auth_version"], 2)
        self.assertTrue(app_module.PASSWORD_HASHER.verify(
            stored["password_hash"], new_password + self.pepper
        ))
        self.assertEqual(self.client.get("/home").location, "/")
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.login(password=new_password).location, "/home")

    def test_change_revokes_other_session_and_replayed_cookie(self):
        other_client = app_module.app.test_client()
        self.login(client=other_client)
        cookie_name = app_module.app.config["SESSION_COOKIE_NAME"]
        old_cookie = other_client.get_cookie(cookie_name, domain="127.0.0.1").value
        self.assertEqual(self.change("a different new passphrase").location, "/")
        self.assertEqual(other_client.get("/home").location, "/")
        other_client.set_cookie(cookie_name, old_cookie, domain="127.0.0.1")
        self.assertEqual(other_client.get("/home").location, "/")

    def test_change_password_rejects_missing_or_wrong_csrf(self):
        payload = {
            "current_password": self.password,
            "new_password": "new passphrase that is valid",
            "confirm_password": "new passphrase that is valid",
        }
        self.assertEqual(self.client.post("/change-password", data=payload).status_code, 400)
        payload["csrf_token"] = "wrong-token"
        self.assertEqual(self.client.post("/change-password", data=payload).status_code, 400)
        stored = database.get_user_by_id(self.db_path, self.user["id"])
        self.assertEqual(stored["password_hash"], self.user["password_hash"])
        self.assertEqual(self.client.get("/home").status_code, 200)

    def test_current_password_verification_is_rate_limited(self):
        new_password = "a valid different passphrase"
        for _ in range(5):
            self.assertEqual(self.change(new_password, "wrong-current").status_code, 200)
        self.assertEqual(self.change(new_password).status_code, 429)
        self.now += 60
        self.assertEqual(self.change(new_password).location, "/")


class LoginLimitTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.register()

    def fail_five_times(self, username="student", client=None, source="127.0.0.1"):
        for _ in range(5):
            response = self.login(username, "wrong-password", client, source)
            self.assertEqual(response.status_code, 200)

    def test_limit_is_uniform_for_known_and_unknown_usernames(self):
        blocked = []
        for username in ("student", "nonexistent_user"):
            self.fail_five_times(username)
            response = self.login(username, "wrong-password")
            self.assertEqual(response.status_code, 429)
            self.assertTrue(1 <= int(response.headers["Retry-After"]) <= 60)
            blocked.append(response.get_data(as_text=True))
        self.assertEqual(blocked[0], blocked[1])

    def test_limit_expires_automatically(self):
        self.fail_five_times()
        self.assertEqual(self.login().status_code, 429)
        self.now += 60
        self.assertEqual(self.login().location, "/home")

    def test_successful_login_resets_pair_failures(self):
        for _ in range(4):
            self.assertEqual(self.login(password="wrong").status_code, 200)
        self.assertEqual(self.login().location, "/home")
        self.post("/logout", {})
        for _ in range(4):
            self.assertEqual(self.login(password="wrong").status_code, 200)
        self.assertEqual(self.login().location, "/home")

    def test_other_source_can_login_without_account_wide_lock(self):
        self.fail_five_times(source="192.0.2.10")
        self.assertEqual(self.login(source="192.0.2.10").status_code, 429)
        self.assertEqual(self.login(source="192.0.2.11").location, "/home")

    def test_forwarded_for_header_does_not_bypass_limit(self):
        self.fail_five_times()
        response = self.post("/", {
            "username": "student", "password": self.password,
        }, headers={"X-Forwarded-For": "198.51.100.100"})
        self.assertEqual(response.status_code, 429)

    def test_counter_is_shared_by_new_clients(self):
        self.fail_five_times()
        new_client = app_module.app.test_client()
        self.assertEqual(self.login(client=new_client).status_code, 429)

    def test_source_limit_blocks_rotating_usernames(self):
        for index in range(20):
            response = self.login("unknown_" + str(index), "wrong-password")
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.login("another_unknown", "wrong-password").status_code, 429)


class SecurityEventTests(AccountTestCase):
    def test_authentication_events_are_recorded_without_secrets(self):
        user = self.register()
        self.login(password="wrong-password")
        self.login()
        with self.client.session_transaction() as state:
            csrf_token = state["csrf_token"]
        cookie_name = app_module.app.config["SESSION_COOKIE_NAME"]
        session_cookie = self.client.get_cookie(cookie_name, domain="127.0.0.1").value
        self.change("new secure passphrase for log test", current_password="wrong-current")
        self.change("new secure passphrase for log test")
        self.login(password="new secure passphrase for log test")
        self.post("/logout", {})
        events = self.rows("SELECT * FROM security_events WHERE user_id = ? ORDER BY id",
                           (user["id"],))
        event_types = [row["event_type"] for row in events]
        for expected in ("register_success", "login_failure", "login_success",
                         "password_change_failure", "password_change_success", "logout"):
            self.assertIn(expected, event_types)
        serialized = json.dumps([dict(row) for row in events])
        for forbidden in (self.password, "wrong-password", "wrong-current", self.pepper,
                          self.secret_key, user["password_hash"], "new secure passphrase for log test",
                          csrf_token, session_cookie):
            self.assertNotIn(forbidden, serialized)
        columns = [row["name"] for row in self.rows("PRAGMA table_info(security_events)")]
        self.assertEqual(set(columns), {"id", "user_id", "event_type", "occurred_at", "status"})
        self.assertNotIn(self.password.encode(), self.db_path.read_bytes())
        self.assertNotIn(self.pepper.encode(), self.db_path.read_bytes())

    def test_unknown_user_and_limited_attempts_are_logged(self):
        user = self.register()
        for _ in range(5):
            self.login(password="wrong-password")
        self.assertEqual(self.login().status_code, 429)
        self.assertTrue(self.rows(
            "SELECT id FROM security_events WHERE user_id = ? AND event_type = ?",
            (user["id"], "login_limited"),
        ))
        self.login("unknown_account", "wrong-password")
        self.assertTrue(self.rows(
            "SELECT id FROM security_events WHERE user_id IS NULL AND event_type = ?",
            ("login_failure",),
        ))


class DatabaseSafetyTests(AccountTestCase):
    def test_migration_preserves_source_and_unknown_creation_time(self):
        legacy, password_hash = self.create_legacy_database()
        before = hashlib.sha256(legacy.read_bytes()).digest()
        self.assertEqual(init_db.import_legacy_users(legacy, self.db_path), 1)
        user = database.get_user_by_id(self.db_path, 7)
        self.assertEqual(user["username"], "legacy_student")
        self.assertEqual(user["password_hash"], password_hash)
        self.assertIsNone(user["created_at"])
        self.assertIsNone(user["last_login_at"])
        self.assertEqual(user["auth_version"], 1)
        self.assertEqual(hashlib.sha256(legacy.read_bytes()).digest(), before)

    def test_migration_never_overwrites_existing_v2_accounts(self):
        legacy, _ = self.create_legacy_database()
        own = self.register()
        with self.assertRaises((ValueError, RuntimeError, sqlite3.IntegrityError)):
            init_db.import_legacy_users(legacy, self.db_path)
        self.assertEqual(len(self.rows("SELECT id FROM users")), 1)
        self.assertEqual(database.get_user_by_id(self.db_path, own["id"])["password_hash"],
                         own["password_hash"])

    def test_schema_initialization_and_import_do_not_modify_legacy_file(self):
        legacy, _ = self.create_legacy_database()
        before = legacy.read_bytes()
        with self.assertRaises((ValueError, RuntimeError)):
            init_db.initialize_database(legacy)
        self.assertEqual(legacy.read_bytes(), before)
        with self.assertRaises((ValueError, RuntimeError)):
            init_db.import_legacy_users(legacy, legacy)
        self.assertEqual(legacy.read_bytes(), before)

    def test_parallel_reservations_cannot_exceed_pair_limit(self):
        def reserve(_):
            return database.reserve_login_attempt(
                self.db_path, "student", "192.0.2.77", self.now
            )
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(reserve, range(8)))
        allowed = [attempt for attempt, retry in results if attempt is not None]
        blocked = [retry for attempt, retry in results if attempt is None]
        self.assertEqual(len(allowed), 5)
        self.assertEqual(len(blocked), 3)
        self.assertTrue(all(retry > 0 for retry in blocked))

    def test_stale_password_change_cannot_overwrite_newer_hash(self):
        user = self.register()
        first_hash = app_module.PASSWORD_HASHER.hash("first new secure passphrase" + self.pepper)
        second_hash = app_module.PASSWORD_HASHER.hash("second new secure passphrase" + self.pepper)
        self.assertTrue(database.change_password(self.db_path, user["id"], first_hash, 1, self.now))
        self.assertFalse(database.change_password(self.db_path, user["id"], second_hash, 1, self.now))
        stored = database.get_user_by_id(self.db_path, user["id"])
        self.assertEqual(stored["password_hash"], first_hash)
        self.assertEqual(stored["auth_version"], 2)

    def test_stale_login_cannot_succeed_after_password_change(self):
        user = self.register()
        attempt_id, _ = database.reserve_login_attempt(
            self.db_path, user["username"], "192.0.2.50", self.now
        )
        new_hash = app_module.PASSWORD_HASHER.hash("new secure password for race" + self.pepper)
        self.assertTrue(database.change_password(self.db_path, user["id"], new_hash, 1, self.now))
        result = database.complete_login(
            self.db_path, user["id"], user["username"], "192.0.2.50",
            attempt_id, self.now, 1,
        )
        self.assertIsNone(result)
        self.assertEqual(self.rows(
            "SELECT id FROM security_events WHERE event_type = ?", ("login_success",)
        ), [])


if __name__ == "__main__":
    unittest.main()
