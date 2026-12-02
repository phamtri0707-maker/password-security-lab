"""Sinh hash cho ba mật khẩu tổng hợp; không dùng database hoặc pepper."""

import base64
import hashlib
import hmac
import secrets
from pathlib import Path

import bcrypt
from argon2 import PasswordHasher
from argon2.low_level import Type


ROOT_DIR = Path(__file__).resolve().parent.parent
BCRYPT_ROUNDS = 10
ARGON2_PARAMETERS = {
    "time_cost": 3,
    "memory_cost": 65536,  # KiB: tổng cộng 64 MiB cho mỗi lần băm.
    "parallelism": 4,
    "hash_len": 32,
    "salt_len": 16,
}
PBKDF2_ITERATIONS = 600000
SCRYPT_N = 131072
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 256 * 1024 * 1024
SALT_LENGTH = 16
HASH_LENGTH = 32


def validate_targets(targets):
    """Kiểm tra ba mật khẩu trước khi bắt đầu ghi file."""
    if len(targets) != 3 or len(set(targets)) != 3:
        raise ValueError("targets.txt must contain exactly 3 distinct passwords.")
    for line, password in enumerate(targets, start=1):
        if not password.strip() or "\x00" in password or "\ufeff" in password:
            raise ValueError(f"Target line {line}: blank, NUL, or BOM is not allowed.")
        if len(password.encode("utf-8")) > 72:
            raise ValueError(f"Target line {line}: bcrypt supports at most 72 UTF-8 bytes.")


def read_targets(path):
    """Đọc từng dòng và giữ nguyên khoảng trắng là một phần mật khẩu."""
    targets = Path(path).read_text(encoding="utf-8").splitlines()
    validate_targets(targets)
    return targets


def hash_md5(password):
    """MD5 không salt, chỉ để minh họa thuật toán không phù hợp lưu mật khẩu."""
    password_bytes = password.encode("utf-8")
    return hashlib.md5(password_bytes, usedforsecurity=False).hexdigest()


def hash_bcrypt(password):
    """bcrypt tự sinh salt ngẫu nhiên; số 10 là hệ số chi phí."""
    password_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    result = bcrypt.hashpw(password_bytes, salt)
    if not bcrypt.checkpw(password_bytes, result):
        raise ValueError("bcrypt hash verification failed")
    return result.decode("ascii")


def hash_argon2id(password):
    """Thư viện tự sinh salt ngẫu nhiên; kết quả chứa salt và tham số."""
    hasher = PasswordHasher(type=Type.ID, **ARGON2_PARAMETERS)
    result = hasher.hash(password)
    if not hasher.verify(result, password):
        raise ValueError("Argon2id hash verification failed")
    return result


def hash_pbkdf2(password):
    """PBKDF2-HMAC-SHA256, 600.000 vòng, salt 16 byte và kết quả 32 byte."""
    password_bytes = password.encode("utf-8")
    salt = secrets.token_bytes(SALT_LENGTH)
    result = hashlib.pbkdf2_hmac(
        "sha256", password_bytes, salt, PBKDF2_ITERATIONS, dklen=HASH_LENGTH
    )
    # Base64 biến byte thành chữ để lưu cùng tham số theo định dạng Hashcat.
    salt_text = base64.b64encode(salt).decode("ascii")
    result_text = base64.b64encode(result).decode("ascii")
    encoded = f"sha256:{PBKDF2_ITERATIONS}:{salt_text}:{result_text}"
    # Đọc lại dòng vừa tạo và kiểm tra nó thực sự khớp mật khẩu đầu vào.
    parts = encoded.split(":")
    decoded_salt = base64.b64decode(parts[2], validate=True)
    decoded_result = base64.b64decode(parts[3], validate=True)
    check = hashlib.pbkdf2_hmac(
        "sha256", password_bytes, decoded_salt, int(parts[1]), dklen=len(decoded_result)
    )
    if not hmac.compare_digest(check, decoded_result):
        raise ValueError("PBKDF2 hash verification failed")
    return encoded


def hash_scrypt(password):
    """scrypt dùng N=131072, r=8, p=1; salt 16 byte, kết quả 32 byte."""
    password_bytes = password.encode("utf-8")
    salt = secrets.token_bytes(SALT_LENGTH)
    # maxmem là giới hạn bộ nhớ của Python/OpenSSL, không phải tham số hash.
    result = hashlib.scrypt(
        password_bytes, salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
        maxmem=SCRYPT_MAXMEM, dklen=HASH_LENGTH
    )
    salt_text = base64.b64encode(salt).decode("ascii")
    result_text = base64.b64encode(result).decode("ascii")
    encoded = f"SCRYPT:{SCRYPT_N}:{SCRYPT_R}:{SCRYPT_P}:{salt_text}:{result_text}"
    parts = encoded.split(":")
    decoded_salt = base64.b64decode(parts[4], validate=True)
    decoded_result = base64.b64decode(parts[5], validate=True)
    check = hashlib.scrypt(
        password_bytes, salt=decoded_salt, n=int(parts[1]), r=int(parts[2]),
        p=int(parts[3]), maxmem=SCRYPT_MAXMEM, dklen=len(decoded_result)
    )
    if not hmac.compare_digest(check, decoded_result):
        raise ValueError("scrypt hash verification failed")
    return encoded


def generate_hashes(targets):
    """Băm lần lượt từng mật khẩu bằng năm thuật toán; giữ thứ tự dòng."""
    validate_targets(targets)
    hashes = {"md5": [], "bcrypt": [], "argon2id": [], "pbkdf2": [], "scrypt": []}
    for password in targets:
        hashes["md5"].append(hash_md5(password))
        hashes["bcrypt"].append(hash_bcrypt(password))
        hashes["argon2id"].append(hash_argon2id(password))
        hashes["pbkdf2"].append(hash_pbkdf2(password))
        hashes["scrypt"].append(hash_scrypt(password))
    return hashes


def write_hashes(data_dir):
    """Sinh và kiểm tra trước, sau đó ghi mỗi thuật toán vào một file."""
    data_dir = Path(data_dir)
    targets = read_targets(data_dir / "targets.txt")
    hashes = generate_hashes(targets)
    hashes_dir = data_dir / "hashes"
    hashes_dir.mkdir(parents=True, exist_ok=True)
    for algorithm, lines in hashes.items():
        # Giữ đúng tên file Argon2id hiện có trong bộ dữ liệu của nhóm.
        if algorithm == "argon2id":
            filename = "argon2id-p4.txt"
        else:
            filename = f"{algorithm}.txt"
        path = hashes_dir / filename
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    try:
        write_hashes(ROOT_DIR / "data")
    except (OSError, ValueError) as error:
        raise SystemExit(f"Cannot generate hashes: {error}") from error
    print("Created 15 hashes in data/hashes (3 lines for each algorithm).")
    print("Hash line n belongs to targets.txt line n; salted hashes change on rerun.")


if __name__ == "__main__":
    main()
