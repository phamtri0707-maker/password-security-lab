"""Tạo tài khoản demo trong database V2 bằng cùng chính sách và hàm băm của web."""

import os
import sqlite3
import sys
import time
from getpass import getpass
from pathlib import Path

# Script nằm trong scripts/, còn các hàm dùng chung nằm trong src/.
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
from src import config, database, init_db, security

DB_PATH = config.DB_PATH


def create_demo_user():
    pepper = os.environ.get("PASSWORD_PEPPER")
    if not pepper:
        raise SystemExit("Set PASSWORD_PEPPER before creating the demo user.")
    if not DB_PATH.is_file():
        raise SystemExit("Database missing. Run src/init_db.py first.")
    try:
        init_db.check_database(DB_PATH)
    except RuntimeError as error:
        raise SystemExit(str(error))

    password = getpass("Password for demo (15-128 characters): ")
    message = security.password_error(password, password)
    if message is not None:
        raise SystemExit(message)

    existing_user = database.get_user_by_username(DB_PATH, "demo")
    if existing_user is not None:
        print("User 'demo' already exists. No changes made.")
        return

    password_hash = security.hash_password(password, pepper)
    try:
        database.create_user(DB_PATH, "demo", password_hash, int(time.time()))
    except sqlite3.IntegrityError:
        print("User 'demo' already exists. No changes made.")
    else:
        print("Created demo user: demo")


if __name__ == "__main__":
    create_demo_user()
