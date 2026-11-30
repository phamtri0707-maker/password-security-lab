"""SQL dùng khi chạy web: tài khoản, sự kiện và giới hạn lượt thử; không có schema/import."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from . import config
else:
    import config


EVENT_TYPES = (
    "register_success",
    "login_success",
    "login_failure",
    "login_limited",
    "password_change_success",
    "password_change_failure",
    "logout",
)
EVENT_STATUSES = ("success", "failure", "blocked")


def format_utc_time(now):
    """Chuyển số giây Unix thành thời gian UTC để hiển thị và ghi nhật ký."""
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def connect_database(db_path):
    """Chỉ mở database đã có; đường dẫn sai không tạo một database rỗng mới."""
    path = Path(db_path).resolve()
    # timeout=5: chờ khóa tối đa 5 giây; mặc định DML mở transaction để commit/rollback.
    connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def get_user_by_username(db_path, username):
    connection = connect_database(db_path)
    try:
        return connection.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
    finally:
        connection.close()


def get_user_by_id(db_path, user_id):
    connection = connect_database(db_path)
    try:
        return connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    finally:
        connection.close()


def insert_event(connection, user_id, event_type, status, now):
    """Chỉ nhận loại sự kiện/trạng thái cố định; không nhận nội dung form để ghi log."""
    if event_type not in EVENT_TYPES or status not in EVENT_STATUSES:
        raise ValueError("Loại hoặc trạng thái sự kiện không hợp lệ.")
    connection.execute(
        "INSERT INTO security_events (user_id, event_type, occurred_at, status) "
        "VALUES (?, ?, ?, ?)",
        (user_id, event_type, format_utc_time(now), status),
    )


def record_event(db_path, user_id, event_type, status, now):
    connection = connect_database(db_path)
    try:
        insert_event(connection, user_id, event_type, status, now)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def create_user(db_path, username, password_hash, now):
    """Tạo tài khoản và sự kiện đăng ký trong cùng một transaction."""
    connection = connect_database(db_path)
    try:
        cursor = connection.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, password_hash, format_utc_time(now)),
        )
        user_id = cursor.lastrowid
        insert_event(connection, user_id, "register_success", "success", now)
        connection.commit()
        return user_id
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_recent_events(db_path, user_id, limit=10):
    connection = connect_database(db_path)
    try:
        return connection.execute(
            "SELECT id, event_type, occurred_at, status FROM security_events "
            "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    finally:
        connection.close()


def reserve_login_attempt(db_path, username, source_ip, now):
    """Trả (ID lượt thử, 0); hết lượt trả (None, số giây phải chờ)."""
    connection = connect_database(db_path)
    try:
        # 1. Đọc, đếm và đặt chỗ phải liền nhau, không để request khác chen vào.
        # Không giữ transaction này trong lúc chạy Argon2.
        connection.execute("BEGIN IMMEDIATE")
        cutoff = now - config.LOGIN_WINDOW_SECONDS
        connection.execute("DELETE FROM login_attempts WHERE occurred_at <= ?", (cutoff,))

        # 2. Chỉ đọc lượt của nguồn hiện tại, từ cũ đến mới.
        attempts = connection.execute(
            "SELECT username, occurred_at FROM login_attempts "
            "WHERE source_ip = ? ORDER BY occurred_at, id", (source_ip,),
        ).fetchall()
        source_count = len(attempts)
        pair_count = 0
        first_pair_time = None
        for attempt in attempts:
            if attempt["username"] == username:
                pair_count += 1
                if first_pair_time is None:
                    first_pair_time = attempt["occurred_at"]

        # 3. Nếu cả hai ngưỡng đều chạm, phải đợi đủ lâu để cả hai cho phép thử lại.
        retry_after = 0
        if pair_count >= config.LOGIN_PAIR_LIMIT:
            retry_after = first_pair_time + config.LOGIN_WINDOW_SECONDS - now
        if source_count >= config.LOGIN_SOURCE_LIMIT:
            first_source_time = attempts[0]["occurred_at"]
            source_retry = first_source_time + config.LOGIN_WINDOW_SECONDS - now
            if source_retry > retry_after:
                retry_after = source_retry
        if retry_after > 0:
            connection.commit()
            return None, max(1, int(retry_after))

        # 4. Giữ một lượt trước khi verify; đăng nhập đúng sẽ xóa lượt của cặp này.
        cursor = connection.execute(
            "INSERT INTO login_attempts (username, source_ip, occurred_at) VALUES (?, ?, ?)",
            (username, source_ip, now),
        )
        attempt_id = cursor.lastrowid
        connection.commit()
        return attempt_id, 0
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def clear_login_attempts(db_path, username, source_ip, through_id):
    """Không xóa các lượt mới hơn đã được request khác đặt chỗ."""
    connection = connect_database(db_path)
    try:
        connection.execute(
            "DELETE FROM login_attempts WHERE username = ? AND source_ip = ? AND id <= ?",
            (username, source_ip, through_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def complete_login(db_path, user_id, username, source_ip, attempt_id, now, expected_auth_version):
    """Chỉ tạo phiên nếu mật khẩu chưa bị đổi trong lúc Argon2 đang verify."""
    connection = connect_database(db_path)
    try:
        # UPDATE đầu tiên tự mở transaction và lấy quyền ghi.
        # Điều kiện version/status và các thao tác sau giữ cùng connection đến commit.
        cursor = connection.execute(
            "UPDATE users SET last_login_at = ? "
            "WHERE id = ? AND auth_version = ? AND status = 'active'",
            (format_utc_time(now), user_id, expected_auth_version),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            return None
        insert_event(connection, user_id, "login_success", "success", now)
        connection.execute(
            "DELETE FROM login_attempts WHERE username = ? AND source_ip = ? AND id <= ?",
            (username, source_ip, attempt_id),
        )
        user = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        connection.commit()
        return user
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def change_password(db_path, user_id, new_hash, expected_auth_version, now):
    """Tăng auth_version để mọi cookie cũ bị từ chối ở request tiếp theo."""
    connection = connect_database(db_path)
    try:
        # UPDATE đầu tiên tự mở transaction và lấy quyền ghi.
        # Điều kiện version/status và các thao tác sau giữ cùng connection đến commit.
        cursor = connection.execute(
            "UPDATE users SET password_hash = ?, auth_version = auth_version + 1 "
            "WHERE id = ? AND auth_version = ? AND status = 'active'",
            (new_hash, user_id, expected_auth_version),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            return False
        insert_event(connection, user_id, "password_change_success", "success", now)
        connection.commit()
        return True
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
