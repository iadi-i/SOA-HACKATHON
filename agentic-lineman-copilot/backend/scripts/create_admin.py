"""Create or update an admin login. Run this on a trusted machine; it is the ONLY way to make an admin.

It talks to the same database as the app (DATABASE_URL in backend/.env or the environment) and,
when ADMIN_AUTH_PROVIDER is "supabase", to Supabase Auth with the service key (server-side only).

Usage (from backend/):
    python scripts/create_admin.py admin@example.org                 # create / promote an admin (asks for a password)
    python scripts/create_admin.py user@example.org --role user      # a non-admin account (cannot use the admin area)
    python scripts/create_admin.py admin@example.org --reset-password
    python scripts/create_admin.py admin@example.org --deactivate     # block the account and end its sessions
    python scripts/create_admin.py --list

The password is read with a hidden prompt (or from the ADMIN_PASSWORD environment variable for
non-interactive use). It is never printed, logged or stored in plain text.
"""
import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402

from app import admin_auth, database as db  # noqa: E402
from app.config import ADMIN_AUTH_PROVIDER, SUPABASE_URL  # noqa: E402


def ask_password() -> str:
    pw = os.environ.get("ADMIN_PASSWORD")
    if pw is None:
        pw = getpass.getpass("New password (min 12 characters): ")
        if getpass.getpass("Repeat password: ") != pw:
            sys.exit("Passwords do not match.")
    if len(pw) < admin_auth.MIN_PASSWORD_LEN:
        sys.exit(f"Password must be at least {admin_auth.MIN_PASSWORD_LEN} characters.")
    return pw


def supabase_user(email: str, password: str | None) -> str:
    """Create the Supabase Auth user (email already confirmed), or find it; returns its id."""
    h = admin_auth.supabase_headers()
    if password:
        r = requests.post(f"{SUPABASE_URL}/auth/v1/admin/users", headers=h, timeout=15,
                          json={"email": email, "password": password, "email_confirm": True})
        if r.status_code in (200, 201):
            return r.json()["id"]
        if r.status_code not in (409, 422):
            sys.exit(f"Supabase Auth refused to create the user ({r.status_code}): {r.text[:200]}")
    page = 1
    while True:   # the admin API has no lookup by email; page through the users
        r = requests.get(f"{SUPABASE_URL}/auth/v1/admin/users", headers=h, params={"page": page, "per_page": 200}, timeout=15)
        r.raise_for_status()
        users = r.json().get("users", [])
        for u in users:
            if (u.get("email") or "").lower() == email:
                if password:   # existing user: set the new password
                    p = requests.put(f"{SUPABASE_URL}/auth/v1/admin/users/{u['id']}", headers=h, timeout=15,
                                     json={"password": password, "email_confirm": True})
                    if p.status_code not in (200, 201):
                        sys.exit(f"Could not set the password ({p.status_code}): {p.text[:200]}")
                return u["id"]
        if len(users) < 200:
            sys.exit(f"No Supabase Auth user with email {email}. Run without --deactivate first.")
        page += 1


def main() -> None:
    ap = argparse.ArgumentParser(description="Create or update a Bidyut Rakshak admin login.")
    ap.add_argument("email", nargs="?")
    ap.add_argument("--role", choices=("admin", "user"), default="admin")
    ap.add_argument("--reset-password", action="store_true", help="set a new password for an existing account")
    ap.add_argument("--deactivate", action="store_true", help="block the account and end its sessions")
    ap.add_argument("--list", action="store_true", help="list accounts")
    a = ap.parse_args()

    db.init_db()
    if a.list:
        for u in db.query_all("SELECT id, email, role, active, created_at, last_login_at FROM portal_users ORDER BY id"):
            print(f"{u['id']:>3}  {u['email']:<40} {u['role']:<6} {'active' if u['active'] else 'BLOCKED':<8} last login {u['last_login_at'] or '-'}")
        return
    if not a.email:
        ap.error("email is required")
    email = admin_auth.normalize_email(a.email)
    if "@" not in email:
        sys.exit("That does not look like an email address.")
    existing = db.query_one("SELECT * FROM portal_users WHERE email = ?", (email,))

    if a.deactivate:
        if not existing:
            sys.exit("No such account.")
        db.execute("UPDATE portal_users SET active = 0 WHERE id = ?", (existing["id"],))
        db.execute("DELETE FROM admin_sessions WHERE user_id = ?", (existing["id"],))
        admin_auth.audit("account_deactivated", None, email, "scripts/create_admin.py")
        print(f"{email} is blocked and signed out everywhere.")
        return

    need_pw = not existing or a.reset_password or (ADMIN_AUTH_PROVIDER == "local" and not existing.get("password_hash"))
    password = ask_password() if need_pw else None
    print(f"Auth provider: {ADMIN_AUTH_PROVIDER}")

    auth_id, pw_hash = None, None
    if ADMIN_AUTH_PROVIDER == "supabase":
        auth_id = supabase_user(email, password)
    elif password:
        pw_hash = admin_auth.hash_password(password)

    if existing:
        values = {"role": a.role, "active": 1}
        if auth_id:
            values["auth_user_id"] = auth_id
        if pw_hash:
            values["password_hash"] = pw_hash
        db.update_row("portal_users", "id", existing["id"], values)
        if a.reset_password or existing["role"] != a.role:   # old sessions must not outlive the change
            db.execute("DELETE FROM admin_sessions WHERE user_id = ?", (existing["id"],))
        action = "updated"
    else:
        db.execute("INSERT INTO portal_users (email, auth_user_id, password_hash, role, active, created_at) VALUES (?,?,?,?,1,?)",
                   (email, auth_id, pw_hash, a.role, db.now_iso()))
        action = "created"
    admin_auth.audit(f"account_{action}", None, email, f"role={a.role} via scripts/create_admin.py")
    print(f"Account {action}: {email} (role: {a.role}).")


if __name__ == "__main__":
    main()
