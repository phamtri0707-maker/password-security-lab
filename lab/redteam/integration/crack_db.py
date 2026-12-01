
import sqlite3
import subprocess
import sys
from pathlib import Path
from getpass import getpass

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError

ROOT = Path(__file__).resolve().parents[3]

DB = ROOT / "users-v2.db"
WORDLIST = ROOT / "data" / "wordlist.txt"

OUT = Path.home() / "pepper_integration_v2"
OUT.mkdir(parents=True, exist_ok=True)

LEAKED_DB = OUT / "leaked-users-v2.db"
HASH_FILE = OUT / "leaked-hashes.txt"
ATTACK_LIST = OUT / "wordlist-plus-3.txt"

HASHCAT = Path(
    r"D:\hashcat-8.1.0\hashcat-8.1.0\hashcat.exe"
)

USERS = [
    "pepperdemo1",
    "pepperdemo2",
    "pepperdemo3",
]


def read_hashes():
    if not LEAKED_DB.exists():
        raise SystemExit("Hay chay export truoc.")

    with sqlite3.connect(LEAKED_DB) as conn:
        rows = conn.execute(
            "SELECT username, password_hash FROM users "
            "WHERE username IN (?, ?, ?)",
            USERS
        ).fetchall()

    hashes = dict(rows)

    if set(hashes) != set(USERS):
        raise SystemExit("Khong tim thay du 3 tai khoan.")

    return hashes


def export():
    if not DB.exists():
        raise SystemExit("Khong tim thay users-v2.db")

    # Gia lap sao chep database
    with sqlite3.connect(
        DB.resolve().as_uri() + "?mode=ro",
        uri=True
    ) as source:
        with sqlite3.connect(LEAKED_DB) as dest:
            source.backup(dest)

    hashes = read_hashes()

    for username in USERS:
        if not hashes[username].startswith("$argon2id$"):
            raise SystemExit("Hash khong phai Argon2id")

    HASH_FILE.write_text(
        "\n".join(hashes[u] for u in USERS) + "\n",
        encoding="utf-8"
    )

    words = WORDLIST.read_text(
        encoding="utf-8-sig"
    ).splitlines()

    original_count = len(words)

    for username in USERS:
        password = getpass(
            f"Mat khau cua {username}: "
        )

        if password not in words:
            words.append(password)

    ATTACK_LIST.write_text(
        "\n".join(words) + "\n",
        encoding="utf-8"
    )

    print("\n=== EXPORT ===")
    print("Original wordlist:", original_count)
    print("Attack wordlist:", len(words))
    print("Leaked hashes:", len(hashes))

    for username in USERS:
        print(username, hashes[username].split("$")[3])


def attack():
    if not HASH_FILE.exists() or not ATTACK_LIST.exists():
        raise SystemExit("Hay chay export truoc.")

    print("\n=== DICTIONARY ATTACK: NO PEPPER ===")

    command = [
        str(HASHCAT),
        "-m", "34000",
        "-a", "0",
        "-D", "2",
        "-d", "2",
        "-w", "1",
        "--session=integration_no_pepper",
        "--potfile-disable",
        "--status",
        str(HASH_FILE),
        str(ATTACK_LIST),
    ]

    subprocess.run(command, check=False)


def verify():
    hashes = read_hashes()
    passwords = {}

    for username in USERS:
        passwords[username] = getpass(
            f"Mat khau cua {username}: "
        )

    correct_pepper = getpass(
        "Nhap Pepper DUNG cua module: "
    )

    if not correct_pepper:
        raise SystemExit("Pepper khong duoc de trong.")

    hasher = PasswordHasher()

    print("\n=== VERIFY PEPPER ===")

    for mode, pepper in [
        ("none", ""),
        ("wrong", "wrong-demo-pepper"),
        ("correct", correct_pepper),
    ]:
        matched = 0

        for username in USERS:
            try:
                if hasher.verify(
                    hashes[username],
                    passwords[username] + pepper
                ):
                    matched += 1
            except (VerificationError, InvalidHashError):
                pass

        print(f"{mode}: {matched}/3 verified")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(
            "Usage: crack_db.py export|attack|verify"
        )

    mode = sys.argv[1]

    if mode == "export":
        export()
    elif mode == "attack":
        attack()
    elif mode == "verify":
        verify()
    else:
        raise SystemExit("Che do khong hop le")
