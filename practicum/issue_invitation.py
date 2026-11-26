"""Issue a single-use invitation from the trusted deployment console."""
import os
from pathlib import Path

from practicum import db, groups, invitations


def main():
    database = Path(os.getenv("DATABASE_PATH", str(Path(__file__).resolve().parent.parent / "data" / "practicum.db")))
    db.initialize_database(database)
    groups.initialize(database)
    invitations.initialize(database)
    print(invitations.issue(database))


if __name__ == "__main__":
    main()
