"""Small admin commands, run inside the backend container.

    python -m app.manage admin someone@example.com           # make an admin
    python -m app.manage admin someone@example.com --revoke  # take it away
    python -m app.manage import-notion tracker.csv --party <party id> --as you@example.com
        [--dry-run]                                          # import a Notion tracker

ADMIN_EMAILS grants the admin role on sign-in too; revoking only sticks once the email is
out of ADMIN_EMAILS. The import runs as the given account, which must lead the party.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

from app.core.errors import CoterieError
from app.db import AsyncSessionLocal, engine
from app.services import notion_import, party_service, user_service


async def _set_admin(email: str, is_admin: bool) -> None:
    async with AsyncSessionLocal() as db:
        user = await user_service.set_admin(db, email, is_admin)
    await engine.dispose()
    print(f"{user.email} is {'now' if user.is_admin else 'no longer'} an admin")


async def _import(path: Path, party_id: uuid.UUID, email: str, dry_run: bool) -> None:
    async with AsyncSessionLocal() as db:
        user = await user_service.get_by_email(db, email)
        if user is None:
            raise CoterieError(f"No account with email {email}")
        party, me = await party_service.membership(db, party_id, party_service.Actor(user=user))
        party_service.require_leader(me)
        rows = notion_import.parse_file(path.read_bytes(), path.name)
        summary = await notion_import.run_import(db, party, me, rows, dry_run=dry_run)
    await engine.dispose()
    print(summary.model_dump_json(indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.manage", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("admin", help="Grant or revoke the admin role")
    admin.add_argument("email")
    admin.add_argument("--revoke", action="store_true")
    imp = sub.add_parser("import-notion", help="Import a Notion tracker export (CSV or JSON)")
    imp.add_argument("file", type=Path)
    imp.add_argument("--party", required=True, type=uuid.UUID)
    imp.add_argument("--as", dest="email", required=True, help="A leader of the party")
    imp.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "admin":
            asyncio.run(_set_admin(args.email.strip().lower(), not args.revoke))
        else:
            asyncio.run(_import(args.file, args.party, args.email.strip().lower(), args.dry_run))
    except CoterieError as exc:
        print(exc.detail, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
