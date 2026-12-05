"""Create the first PostgreSQL Admin using the migration operator's connection."""

import argparse
from getpass import getpass

import psycopg
from fastapi import HTTPException

from app.config import Settings
from app.relational_identity import bootstrap_admin
from app.security import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--employee-no", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument(
        "--operator", required=True, help="Operator identity recorded in audit history"
    )
    parser.add_argument("--organisation-slug", default="default")
    parser.add_argument("--organisation-name")
    args = parser.parse_args()
    fields = [
        (args.employee_no, 80),
        (args.name, 160),
        (args.operator, 160),
        (args.organisation_slug, 80),
    ]
    if args.organisation_name is not None:
        fields.append((args.organisation_name, 160))
    if any(not value.strip() or len(value) > limit for value, limit in fields):
        parser.error("Employee number, name, and operator must be non-empty and fit their limits")
    settings = Settings()
    if not settings.database_url:
        parser.error("Set DATABASE_URL to a PostgreSQL migration connection")
    password = getpass("New Admin password: ")
    if password != getpass("Repeat Admin password: "):
        parser.error("Passwords do not match")
    if not 12 <= len(password) <= 256:
        parser.error("Password must be 12–256 characters")
    try:
        with psycopg.connect(settings.database_url, connect_timeout=5) as conn:
            if conn.execute("SELECT current_user").fetchone()[0] != "acuity_migrate":
                parser.error("Use the acuity_migrate connection for first Admin bootstrap")
            user_id = bootstrap_admin(
                conn,
                email=args.email,
                employee_no=args.employee_no.strip(),
                display_name=args.name.strip(),
                password_hash=hash_password(password),
                operator=args.operator.strip(),
                organisation_slug=args.organisation_slug.strip().lower(),
                organisation_name=args.organisation_name.strip()
                if args.organisation_name
                else None,
            )
    except (HTTPException, ValueError) as exc:
        parser.error(str(exc.detail if isinstance(exc, HTTPException) else exc))
    print(f"First Admin created in {args.organisation_slug} ({user_id})")


if __name__ == "__main__":
    main()
