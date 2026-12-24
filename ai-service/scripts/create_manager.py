"""
Bootstrap CLI for creating or promoting a real manager/admin account per tenant.

Usage:
    python scripts/create_manager.py --username alice@acme --tenant acme --role manager
    echo "<password>" | python scripts/create_manager.py --username alice@acme --tenant acme --password-stdin

Never prints passwords or password hashes.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eka.auth import ADMIN, MANAGER, hash_password
from eka.db import SessionLocal, User, append_audit


def _read_password(use_stdin: bool) -> str:
    if use_stdin:
        pw = sys.stdin.readline().rstrip("\r\n")
    else:
        pw = getpass.getpass("Password (min 10 chars): ")
        confirm = getpass.getpass("Confirm password: ")
        if pw != confirm:
            raise SystemExit("Error: passwords do not match.")
    if len(pw) < 10:
        raise SystemExit("Error: password must be at least 10 characters.")
    return pw


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or promote an AEGIS manager/admin user.")
    parser.add_argument("--username", required=True, help="Unique username (e.g. lead@acme)")
    parser.add_argument("--tenant", required=True, help="Tenant slug (e.g. acme)")
    parser.add_argument("--role", choices=[MANAGER, ADMIN], default=MANAGER)
    parser.add_argument("--display-name", default=None)
    parser.add_argument("--email", default=None)
    parser.add_argument("--password-stdin", action="store_true", help="Read password from stdin")
    args = parser.parse_args()

    username = args.username.strip()
    tenant = args.tenant.strip().lower()
    if not username or not tenant:
        raise SystemExit("Error: username and tenant must be non-empty.")

    with SessionLocal() as db:
        user = db.query(User).filter(User.username == username).first()
        if user is not None:
            old_role = user.role
            user.role = args.role
            user.tenant = tenant
            if args.display_name is not None:
                user.display_name = args.display_name.strip() or None
            if args.email is not None:
                user.email = args.email.strip() or None
            db.commit()
            append_audit(
                db,
                tenant=tenant,
                actor="bootstrap-cli",
                action="USER_ROLE_UPDATED",
                detail=f"User '{username}' role promoted {old_role} -> {args.role} (tenant={tenant})",
            )
            print(f"Updated user '{username}' (tenant={tenant}, role={old_role} -> {args.role}).")
            return

        password = _read_password(args.password_stdin)
        user = User(
            username=username,
            pw_hash=hash_password(password),
            tenant=tenant,
            role=args.role,
            display_name=(args.display_name.strip() or None) if args.display_name else None,
            email=(args.email.strip() or None) if args.email else None,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        append_audit(
            db,
            tenant=tenant,
            actor="bootstrap-cli",
            action="USER_CREATED",
            detail=f"Bootstrapped user '{username}' with role '{args.role}' (tenant={tenant})",
        )
        print(f"Created user id={user.id} username='{username}' tenant='{tenant}' role='{args.role}'.")


if __name__ == "__main__":
    main()
