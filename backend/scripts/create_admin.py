"""Create (or promote) a NextPay Admin account.

This is the ONLY way to obtain the ADMIN role. It needs direct access to the database configured in
backend/.env, so it can only be run by someone who already controls the server.

Usage (from the backend folder, venv active):
    python scripts/create_admin.py --email admin@example.com --full-name "Admin"
        -> prompts twice for a password (min 12 characters, not echoed)
    python scripts/create_admin.py --email existing@example.com --promote-existing
        -> makes an existing account an Admin; its password is not changed
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.database import SessionLocal  # noqa: E402
from app.services.admin_service import MIN_PASSWORD, ProvisioningError, provision_admin  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Create or promote a NextPay Admin account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name")
    parser.add_argument("--promote-existing", action="store_true", help="Promote an existing account instead of creating one.")
    args = parser.parse_args(argv)

    password = None
    if not args.promote_existing:
        password = getpass.getpass(f"New Admin password (min {MIN_PASSWORD} characters): ")
        if password != getpass.getpass("Repeat password: "):
            print("Passwords do not match.", file=sys.stderr)
            return 1
    try:
        with SessionLocal() as db:
            user = provision_admin(db, args.email, password, args.full_name, args.promote_existing)
    except ProvisioningError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Admin ready: {user.email} (id {user.id}). The event was recorded in the audit log.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
