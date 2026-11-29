"""Hàm bảo mật dùng chung cho đăng ký, đăng nhập, đổi mật khẩu và tạo demo."""

import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

if __package__:
    from . import config
else:
    import config


PASSWORD_HASHER = PasswordHasher(**config.ARGON2_PARAMETERS)

# Danh sách nhỏ để minh họa; không phải cơ sở dữ liệu mật khẩu rò rỉ đầy đủ.
COMMON_PASSWORDS = (
    "passwordpassword",
    "passwordpassword123",
    "123456789012345",
    "1234567890123456",
    "qwertyuiopasdfgh",
    "qwertyuiopasdfghjkl",
    "letmeinletmein123",
    "iloveyouiloveyou",
    "adminadminadmin",
    "111111111111111",
)


def hash_password(password, pepper):
    # Argon2id tự tạo salt mới; chỉ chuỗi hash được đưa vào database.
    return PASSWORD_HASHER.hash(password + pepper)


def verify_password(stored_hash, password, pepper):
    # verify() đọc cost và salt trong hash, nên vẫn kiểm tra được hash V1.
    try:
        return PASSWORD_HASHER.verify(stored_hash, password + pepper)
    except (VerificationError, InvalidHashError):
        return False


def username_error(username):
    if not username:
        return "Vui lòng nhập username."
    if len(username) > config.USERNAME_MAX_LENGTH:
        return "Username không được dài quá 64 ký tự."
    if not username.isprintable():
        return "Username không được chứa ký tự điều khiển."
    return None


def password_error(password, confirmation):
    # strip() chỉ kiểm tra mật khẩu toàn khoảng trắng, không sửa mật khẩu gốc.
    if not password.strip():
        return "Vui lòng nhập password."
    if password != confirmation:
        return "Password xác nhận không khớp."
    if len(password) < config.PASSWORD_MIN_LENGTH:
        return "Mật khẩu phải có ít nhất 15 ký tự."
    if len(password) > config.PASSWORD_MAX_LENGTH:
        return "Mật khẩu không được dài quá 128 ký tự."
    for character in password:
        if not character.isprintable():
            return "Mật khẩu không được chứa ký tự điều khiển."
    if password.casefold() in COMMON_PASSWORDS:
        return "Mật khẩu quá phổ biến. Hãy chọn một cụm mật khẩu khác."
    return None


def new_csrf_token():
    return secrets.token_urlsafe(32)


def csrf_token_matches(expected, submitted):
    if not expected or not submitted:
        return False
    # So sánh bytes để token sai chứa Unicode cũng bị từ chối bình thường.
    return hmac.compare_digest(expected.encode("utf-8"), submitted.encode("utf-8"))
