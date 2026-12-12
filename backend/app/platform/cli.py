"""Platform admin commands.

make create-staff
python -m app.platform.cli reset-staff-password <email>   (on the server: docker compose exec)
python -m app.platform.cli apply-pack <company address> <pack>   e.g. siddhirealtors real_estate
"""

import argparse
import asyncio
import getpass
import secrets
import sys

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select

from app.core.security import hash_password
from app.core.tenancy import platform_session
from app.platform import audit
from app.platform.staff.models import PlatformStaff
from app.platform.staff.service import revoke_all_sessions

MIN_PASSWORD = 12


async def _create_staff(email: str, name: str, password: str) -> None:
    async with platform_session() as s:
        s.add(PlatformStaff(email=email, name=name, password_hash=hash_password(password)))


async def reset_staff_password(email: str) -> str | None:
    """A forgotten staff password (Dec 10): a random temporary password that must be changed at
    the next sign-in; open sessions end. The authenticator app is left as it is. None = no such
    staff account."""
    async with platform_session() as s:
        staff = await s.scalar(
            select(PlatformStaff).where(func.lower(PlatformStaff.email) == email.strip().lower())
        )
        if staff is None:
            return None
        temporary = secrets.token_urlsafe(12)
        staff.password_hash = hash_password(temporary)
        staff.must_change_password = True
        await revoke_all_sessions(s, staff.id)
        await audit.record(
            s,
            staff_id=None,
            action="staff.password_reset",
            target_type="staff",
            target_id=staff.id,
            after={"by": "server command"},
        )
        return temporary


async def _reset_command(email: str) -> str | None:
    """One event loop for the whole command (the database pool belongs to it)."""
    temporary = await reset_staff_password(email)
    if temporary is None:
        async with platform_session() as s:
            emails = await s.scalars(select(PlatformStaff.email).order_by(PlatformStaff.email))
            return "No staff account with that email. Staff accounts: " + ", ".join(emails)
    print(f"Temporary password for {email}: {temporary}")
    print("It must be changed at the next sign-in. The authenticator app is unchanged.")
    return None


async def apply_pack_to(slug: str, pack_key: str) -> list[str] | str:
    """A used company gets an industry pack's setup, adding only what is missing (Dec 12)."""
    from app.core.tenancy import set_tenant_context
    from app.modules.crm.setup import apply_pack
    from app.platform.models import Tenant
    from app.platform.packs import UnknownPackError, load_pack

    try:
        pack = load_pack(pack_key)
    except UnknownPackError as exc:
        return str(exc)
    async with platform_session() as s:
        tenant = await s.scalar(select(Tenant).where(Tenant.slug == slug))
        if tenant is None:
            return f"No company at {slug!r}"
        await audit.record(
            s,
            staff_id=None,
            action="tenant.pack_applied",
            target_type="tenant",
            target_id=tenant.id,
            tenant_slug=tenant.slug,
            before={"industry_pack": tenant.industry_pack},
            after={"industry_pack": pack.key, "by": "server command"},
        )
        await set_tenant_context(s, tenant.id)
        return await apply_pack(s, tenant.id, pack)


async def _apply_command(slug: str, pack_key: str) -> str | None:
    out = await apply_pack_to(slug, pack_key)
    if isinstance(out, str):
        return out
    print(f"{slug}: {len(out)} change(s)" + ("" if out else " (already up to date)"))
    for line in out:
        print(f"  + {line}")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(prog="platform")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create-staff", help="Create a Versync staff account")
    reset = sub.add_parser("reset-staff-password", help="Give a staff account a temporary password")
    reset.add_argument("email")
    apply = sub.add_parser("apply-pack", help="Add an industry pack's setup to a company")
    apply.add_argument("slug")
    apply.add_argument("pack")
    args = parser.parse_args()

    if args.command == "reset-staff-password":
        sys.exit(asyncio.run(_reset_command(args.email)))
    if args.command == "apply-pack":
        sys.exit(asyncio.run(_apply_command(args.slug, args.pack)))

    try:
        email = validate_email(input("Email: ").strip(), check_deliverability=False).normalized
    except EmailNotValidError as exc:
        sys.exit(f"Invalid email: {exc}")
    name = input("Name: ").strip() or sys.exit("Name is required")
    password = getpass.getpass(f"Password (min {MIN_PASSWORD} chars): ")
    if len(password) < MIN_PASSWORD:
        sys.exit("Password too short")
    if getpass.getpass("Repeat password: ") != password:
        sys.exit("Passwords do not match")
    asyncio.run(_create_staff(email, name, password))
    print(f"Created staff account {email}")


if __name__ == "__main__":
    main()
