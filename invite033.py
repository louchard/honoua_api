"""Private CLI for isolated Tracking. Never pass a secret on the command line."""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import tracking_invitations as inv

HOST = "dpg-dcla5d2fngtc73am94r0-a"
SERVICE = "srv-dcla8nd9el5s73e3qfgg"
DEFAULT_BATCH = str(uuid.uuid5(uuid.NAMESPACE_URL, "honoua/tracking/phase4/035"))


def target(value, *, cli):
    url = make_url(value.replace("postgres://", "postgresql://", 1))
    if (
        url.drivername
        not in ("postgresql", "postgresql+psycopg2", "postgresql+psycopg")
        or url.database != inv.DATABASE
        or url.port not in (None, 5432)
        or not re.fullmatch(
            re.escape(HOST) + r"(?:\.[a-z0-9-]+-postgres\.render\.com)?", url.host or ""
        )
        or set(url.query) - {"sslmode"}
        or (cli and url.query.get("sslmode", "verify-full") != "verify-full")
    ):
        raise inv.Unavailable()
    return url.set(drivername="postgresql+psycopg2")


def operator_engine():
    if os.getenv("RENDER_SERVICE_ID", SERVICE) != SERVICE:
        raise inv.Unavailable()
    if os.getenv("DATABASE_URL"):
        target(os.environ["DATABASE_URL"], cli=False)
    url = target(os.environ["TRACKING_DATABASE_URL"], cli=True)
    if any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS")):
        raise inv.Unavailable()
    return create_engine(
        url,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 10,
            "sslmode": "verify-full",
            "sslrootcert": os.getenv("PGSSLROOTCERT") or "system",
        },
    )


def prepare(db):
    # 030 has its own BEGIN/COMMIT. Execute the body in this guarded transaction.
    db.execute(text("SET LOCAL search_path TO public"))
    present = db.execute(
        text("""
        SELECT to_regclass('public.tracking_professional_030') IS NOT NULL,
               to_regclass('public.tracking_categories_030') IS NOT NULL
    """)
    ).one()
    if not any(present):
        sql = Path(__file__).with_name("migration030.sql").read_text().strip()
        if not sql.startswith("BEGIN;") or not sql.endswith("COMMIT;"):
            raise inv.Unavailable()
        db.connection().exec_driver_sql(sql[6:-7])
    elif not all(present):
        raise inv.Unavailable()
    db.connection().exec_driver_sql(
        Path(__file__).with_name("migration033.sql").read_text()
    )


def verify(db):
    db.execute(
        text("""
        SELECT i.invitation_id,i.role,i.token_hash,i.issued_at,i.expires_at,
               i.revoked_at,i.consumed_at,i.metadata,p.invitation_id,p.business_id,
               p.email,c.owner_id,a.email
        FROM public.tracking_invitation_033 i, public.tracking_professional_030 p,
             public.tracking_categories_030 c, public.tracking_phase1_accounts a
        LIMIT 0
    """)
    )


def identity(batch, role):
    tag = uuid.UUID(batch).hex
    return {
        "email": f"demo-{role}-{tag}@example.org",
        "business_id": f"DEMO035-{role}-{tag}".upper(),
    }


def issue_all(db, batch):
    kit = {}
    for role in inv.DB_ROLES:
        recipient = identity(batch, role)
        token = inv.issue(db, batch, role, recipient["email"], recipient["business_id"])
        if token:
            kit[role] = dict(recipient, invitation=token)
    if kit and len(kit) != len(inv.DB_ROLES):
        raise inv.Refused()
    return kit


def save_private(kit):
    # Before COMMIT, so storage failure cannot leave new invitations without tokens.
    if os.name != "posix":
        raise inv.Unavailable()
    folder = Path(tempfile.mkdtemp(prefix="honoua-035-"))
    try:
        for role, item in kit.items():
            fd = os.open(
                folder / (role + ".json"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
            with os.fdopen(fd, "w") as stream:
                json.dump(item, stream)
                stream.flush()
                os.fsync(stream.fileno())
    except OSError:
        shutil.rmtree(folder)
        raise
    return folder


def report(db, batch, iid=None):
    rows = db.execute(
        text("""
        SELECT invitation_id::text AS id,role,expires_at,
          CASE WHEN consumed_at IS NOT NULL THEN 'consumed'
               WHEN revoked_at IS NOT NULL THEN 'revoked'
               WHEN expires_at<=clock_timestamp() THEN 'expired'
               WHEN metadata->>'source'='035' THEN 'pending'
               ELSE 'legacy' END AS status
        FROM public.tracking_invitation_033
        WHERE (metadata->>'source'='035' AND metadata->>'batch'=:batch)
           OR invitation_id=CAST(:iid AS uuid)
        ORDER BY role
    """),
        {"batch": None if iid else batch, "iid": iid},
    ).mappings()
    return [dict(r, expires_at=r.expires_at.isoformat()) for r in rows]


def execute(engine, action, batch=DEFAULT_BATCH, iid=None):
    batch = str(uuid.UUID(batch))
    if action not in {"init", "status", "issue-all", "revoke", "rollback"}:
        raise inv.Refused()
    if (action == "revoke") != bool(iid):
        raise inv.Refused()
    folder = None
    with Session(engine) as db, db.begin():
        db.execute(text("SET LOCAL search_path TO pg_catalog, public"))
        db.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        db.execute(text("SET LOCAL lock_timeout='10s'"))
        inv.check_database(db)
        db.execute(text("SELECT pg_advisory_xact_lock(350033)"))
        if action == "init":
            prepare(db)
        verify(db)
        if action == "issue-all":
            kit = issue_all(db, batch)
            if kit:
                folder = save_private(kit)
        elif action in {"revoke", "rollback"}:
            db.execute(
                text("""
                UPDATE public.tracking_invitation_033 SET revoked_at=clock_timestamp()
                WHERE consumed_at IS NULL AND revoked_at IS NULL
                AND expires_at>clock_timestamp() AND (
                    invitation_id=CAST(:iid AS uuid) OR
                    (metadata->>'source'='035' AND metadata->>'batch'=:batch))
            """),
                {"iid": iid, "batch": None if iid else batch},
            )
        rows = report(db, batch, iid)
        if (iid and not rows) or (
            action == "issue-all" and len(rows) != len(inv.DB_ROLES)
        ):
            raise inv.Refused()
    summary = {"action": action, "invitations": rows}
    if not iid:
        summary["batch"] = batch
    if folder:
        summary["private_directory"] = str(folder)
    return summary


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid command. Use --help.\n")


def main(argv=None, engine_factory=operator_engine):
    parser = PrivateParser()
    sub = parser.add_subparsers(dest="action", required=True)
    for command in ("issue-all", "status", "rollback"):
        sub.add_parser(command).add_argument("--batch", type=uuid.UUID)
    sub.add_parser("init")
    sub.add_parser("revoke").add_argument("invitation_id", type=uuid.UUID)
    args = parser.parse_args(argv)
    try:
        engine = engine_factory()
        try:
            iid = getattr(args, "invitation_id", None)
            result = execute(
                engine,
                args.action,
                str(getattr(args, "batch", None) or DEFAULT_BATCH),
                str(iid) if iid else None,
            )
        finally:
            engine.dispose()
        print(json.dumps(result))
        return 0
    except Exception:  # noqa: BLE001 - never echo credentials or driver errors
        print(
            "035 refused. Check target, TLS, permissions, schema and private settings.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
