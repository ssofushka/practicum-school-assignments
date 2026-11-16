"""Provision a teacher account without placing passwords in shell history.

Run: python -m practicum.provision_teacher <username>
The database path is the same DATABASE_PATH setting used by the web service.
"""

import argparse
import getpass
import os
import sqlite3
from pathlib import Path

from practicum import db
from practicum.passwords import hash_password


BASE_DIR = Path(__file__).resolve().parent.parent


def create_teacher_account(database_path: Path, username: str, password: str) -> dict:
    """Create one teacher account and return only public account fields."""
    db.initialize_database(database_path)
    return db.create_user(database_path, username, hash_password(password), "teacher")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a Practicum teacher account")
    parser.add_argument("username", help="Teacher login (3–80 characters, no spaces)")
    args = parser.parse_args(argv)

    password = getpass.getpass("New password (at least 8 characters): ")
    confirmation = getpass.getpass("Repeat password: ")
    if password != confirmation:
        parser.exit(2, "Passwords do not match.\n")

    database_path = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "practicum.db")))
    try:
        account = create_teacher_account(database_path, args.username, password)
    except sqlite3.IntegrityError:
        parser.exit(1, "A user with this username already exists.\n")
    except ValueError as error:
        parser.exit(2, f"Cannot create teacher account: {error}\n")

    print(f"Teacher account created: {account['username']} (id={account['id']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
