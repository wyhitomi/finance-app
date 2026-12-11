"""Admin commands. They connect as the table owner (FINAPP_MIGRATIONS_DATABASE_URL).

python -m app.cli seed              # dev data (fictitious) + passkey enrollment links
python -m app.cli enroll EMAIL      # one-time link to register a passkey for a user
"""

import argparse
import datetime as dt
import sys

import psycopg

from app.auth.crypto import hash_token, new_token
from app.config import get_settings
from app.db.urls import to_libpq
from app.seed.dev import USERS, seed


def _connect() -> psycopg.Connection:
    return psycopg.connect(to_libpq(get_settings().migrations_database_url))


def enrollment_link(conn: psycopg.Connection, email: str, hours: int = 72) -> str:
    """Creates a one-time invitation bound to an existing user (passkey enrollment)."""
    row = conn.execute("SELECT id FROM users WHERE email = %s", (email.lower(),)).fetchone()
    if row is None:
        raise SystemExit(f"user not found: {email}")
    token = new_token("inv_")
    conn.execute(
        "INSERT INTO invitations (token_hash, email, user_id, expires_at) VALUES (%s, %s, %s, %s)",
        (
            hash_token(token),
            email.lower(),
            row[0],
            dt.datetime.now(dt.UTC) + dt.timedelta(hours=hours),
        ),
    )
    return f"{get_settings().public_origin}/invite/{token}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    seed_cmd = sub.add_parser("seed", help="load fictitious development data")
    seed_cmd.add_argument("--force", action="store_true", help="allow outside dev")
    enroll_cmd = sub.add_parser("enroll", help="print a one-time passkey enrollment link")
    enroll_cmd.add_argument("email")
    args = parser.parse_args(argv)

    with _connect() as conn:
        if args.command == "seed":
            if get_settings().env not in ("dev", "test") and not args.force:
                print("refusing to seed fictitious data outside dev (use --force)", file=sys.stderr)
                return 2
            seed(conn)
            print("Seed OK (fictitious data). Passkey enrollment links, valid for 72h:")
            for user in USERS:
                print(f"  {user.display_name:<20} {enrollment_link(conn, user.email)}")
        elif args.command == "enroll":
            print(enrollment_link(conn, args.email))
        conn.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
