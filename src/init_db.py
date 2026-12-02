"""Chỉ phục vụ kiểm tra schema, khởi tạo và nhập tài khoản V1; không phải route."""

import argparse
import sqlite3
from pathlib import Path

if __package__:
    from . import config, database
else:
    import config
    import database


DB_PATH = config.DB_PATH


def check_schema(connection):
    """SELECT không đọc bản ghi; chỉ xác nhận đủ cột và đúng phiên bản V2."""
    try:
        connection.execute(
            "SELECT id, username, password_hash, created_at, last_login_at, "
            "status, auth_version FROM users LIMIT 0"
        )
        connection.execute(
            "SELECT id, user_id, event_type, occurred_at, status "
            "FROM security_events LIMIT 0"
        )
        connection.execute(
            "SELECT id, username, source_ip, occurred_at FROM login_attempts LIMIT 0"
        )
    except sqlite3.OperationalError:
        raise RuntimeError(
            "Database chưa có schema V2. Chạy python src/init_db.py "
            "với users-v2.db riêng; không sửa users.db của V1."
        )
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version != 2:
        raise RuntimeError("Database không phải schema V2 (user_version = 2).")


def check_database(db_path):
    """Được gọi một lần trước khi chạy web, không tự thay đổi database."""
    if not Path(db_path).is_file():
        raise RuntimeError("Chưa có database V2. Chạy python src/init_db.py trước.")
    connection = database.connect_database(db_path)
    try:
        check_schema(connection)
    finally:
        connection.close()


def initialize_database(db_path):
    """Tạo schema V2 riêng; không nâng cấp hoặc ghi đè database V1 tại chỗ."""
    path = Path(db_path).resolve()
    if path == Path(config.LEGACY_DB_PATH).resolve():
        raise RuntimeError("Không khởi tạo V2 lên users.db của V1. Hãy dùng users-v2.db.")

    connection = sqlite3.connect(path, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        # Kiểm tra schema cũ và tạo bảng phải nằm trong cùng một transaction.
        connection.execute("BEGIN IMMEDIATE")
        existing_tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()
        if existing_tables is not None:
            check_schema(connection)

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT,
                last_login_at TEXT,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'disabled')),
                auth_version INTEGER NOT NULL DEFAULT 1 CHECK (auth_version >= 1)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS security_events (
                id INTEGER PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                event_type TEXT NOT NULL CHECK (event_type IN (
                    'register_success', 'login_success', 'login_failure', 'login_limited',
                    'password_change_success', 'password_change_failure', 'logout'
                )),
                occurred_at TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('success', 'failure', 'blocked'))
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                source_ip TEXT NOT NULL,
                occurred_at INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS events_by_user ON security_events(user_id, id DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS attempts_by_source ON login_attempts(source_ip, occurred_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS attempts_by_pair "
            "ON login_attempts(username, source_ip, occurred_at)"
        )
        connection.execute("PRAGMA user_version = 2")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def import_legacy_users(source_path, destination_path):
    """Đọc V1 ở mode=ro; giữ nguyên ID/hash, không đoán ngày tạo tài khoản cũ."""
    source = Path(source_path).resolve()
    destination = Path(destination_path).resolve()
    if source == destination:
        raise ValueError("Database V1 và V2 phải là hai file khác nhau.")
    if not source.is_file():
        raise FileNotFoundError("Không tìm thấy database V1 để chuyển tài khoản.")
    check_database(destination)

    legacy = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
    legacy.row_factory = sqlite3.Row
    try:
        users = legacy.execute(
            "SELECT id, username, password_hash FROM users ORDER BY id"
        ).fetchall()
    finally:
        legacy.close()

    connection = database.connect_database(destination)
    try:
        # Khóa ghi trước khi kiểm tra rỗng, tránh hai lần nhập cùng vượt kiểm tra.
        connection.execute("BEGIN IMMEDIATE")
        user_count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        event_count = connection.execute("SELECT COUNT(*) FROM security_events").fetchone()[0]
        attempt_count = connection.execute("SELECT COUNT(*) FROM login_attempts").fetchone()[0]
        if user_count or event_count or attempt_count:
            raise RuntimeError("V2 đã có dữ liệu; không nhập đè tài khoản hoặc lịch sử hiện có.")
        for user in users:
            connection.execute(
                "INSERT INTO users (id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user["id"], user["username"], user["password_hash"], None),
            )
        connection.commit()
        return len(users)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    initialize_database(DB_PATH)
    print(f"Database: {DB_PATH}")


def main():
    parser = argparse.ArgumentParser(description="Khởi tạo users-v2.db; giữ nguyên users.db của V1.")
    parser.add_argument(
        "--import-legacy", action="store_true",
        help="Nhập ID/username/hash từ users.db vào V2 rỗng; không ghi đè tài khoản.",
    )
    arguments = parser.parse_args()
    try:
        init_db()
        if arguments.import_legacy:
            count = import_legacy_users(config.LEGACY_DB_PATH, DB_PATH)
            print(f"Imported {count} accounts. V1 unchanged; use the original PASSWORD_PEPPER.")
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as error:
        raise SystemExit(str(error))


if __name__ == "__main__":
    main()
