"""Cấu hình chung; file này không chứa pepper, khóa session hoặc private key."""

import json
import os
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
LEGACY_DB_PATH = ROOT_DIR / "users.db"
DB_PATH = ROOT_DIR / "users-v2.db"
ARGON2_PARAMETERS = json.loads(
    (ROOT_DIR / "src" / "argon2_config.json").read_text(encoding="utf-8")
)

PASSWORD_MIN_LENGTH = 15
PASSWORD_MAX_LENGTH = 128
USERNAME_MAX_LENGTH = 64
LOGIN_WINDOW_SECONDS = 60
LOGIN_PAIR_LIMIT = 5
LOGIN_SOURCE_LIMIT = 20
MAX_REQUEST_BYTES = 16 * 1024


def required_environment(name):
    """Lấy bí mật từ môi trường; không tạo bí mật mới cho tài khoản cũ."""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError("Set " + name + " before starting the app.")
    return value
