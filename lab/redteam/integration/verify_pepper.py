
import sqlite3
from pathlib import Path
from getpass import getpass
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError

DB = Path.home() / "pepper_integration_v2" / "leaked-users-v2.db"

users = ["pepperdemo1", "pepperdemo2", "pepperdemo3"]

with sqlite3.connect(DB) as conn:
    hashes = dict(conn.execute(
        "SELECT username, password_hash FROM users "
        "WHERE username IN (?, ?, ?)",
        users
    ).fetchall())

if set(hashes) != set(users):
    raise SystemExit("Khong tim thay du 3 hash")

passwords = {}
for user in users:
    passwords[user] = getpass(f"Mat khau cua {user}: ")

correct_pepper = getpass("Nhap Pepper DUNG cua module: ")

if not correct_pepper:
    raise SystemExit("Pepper khong duoc de trong")

hasher = PasswordHasher()

for mode, pepper in [
    ("none", ""),
    ("wrong", "wrong-demo-pepper"),
    ("correct", correct_pepper)
]:
    recovered = 0

    for user in users:
        try:
            if hasher.verify(
                hashes[user],
                passwords[user] + pepper
            ):
                recovered += 1
        except (VerificationError, InvalidHashError):
            pass

    print(f"{mode}: {recovered}/3 verified")
