"""Private startup command for the isolated Tracking service only."""
import os
import sys
import uuid
from sqlalchemy import create_engine, select, text, update, delete
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from app.routers import tracking_accounts as a

SERVICE = "srv-dcla8nd9el5s73e3qfgg"
HOST = "dpg-dcla5d2fngtc73am94r0-a"
DB = "honoua_tracking_mvp_postgres"
ROLES = ("producer", "transformer", "wholesaler", "store", "restaurateur", "director_jn")
PREFIX = "TRACKING_008Q_"


def check(ok):
    if not ok:
        raise ValueError("008Q refused")


def identity(batch, role):
    return str(uuid.uuid5(uuid.UUID(batch), "008Q/" + role))


def valid_id(value):
    parsed = uuid.UUID(value)
    check(parsed.version == 4 and str(parsed) == value)


def apply(engine, action, batch, request, role, passwords):
    valid_id(batch)
    valid_id(request)
    check(action in ("create", "reset", "revoke"))
    check(role == "all" if action == "create" else
          role in ROLES or (role == "all" and action == "revoke"))
    scope = ROLES if role == "all" else (role,)
    A, C, S = a.TrackingAccount, a.Credential, a.TrackingSession
    with Session(engine) as db, db.begin():
        db.execute(text("SET LOCAL search_path TO pg_catalog, public"))
        check(db.scalar(text("SELECT current_database()")) == DB)
        db.execute(text("SET LOCAL lock_timeout='15s'"))
        db.execute(text("SELECT pg_advisory_xact_lock(80080017)"))
        db.execute(text("""CREATE TABLE IF NOT EXISTS public.tracking_008q_log(
          request_id uuid PRIMARY KEY, batch uuid NOT NULL, operation text NOT NULL,
          scope text NOT NULL, created boolean UNIQUE CHECK(created IS TRUE OR created IS NULL),
          done_at timestamptz NOT NULL DEFAULT now())"""))
        prior = db.execute(text("""SELECT batch::text,operation,scope FROM public.tracking_008q_log
            WHERE request_id=cast(:r as uuid)"""),dict(r=request)).first()
        if prior:
            check(tuple(prior) == (batch,action,role))
            return "consumed"
        seed = db.scalar(text("SELECT batch::text FROM public.tracking_008q_log WHERE created"))
        check(seed is None if action == "create" else seed == batch)
        check(set(passwords) == (set() if action == "revoke" else set(scope)))
        check(len(set(passwords.values())) == len(passwords))
        for value in passwords.values():
            check(32 <= len(value) <= 128 and value.isascii() and value.isprintable()
                  and not any(ch.isspace() for ch in value))
        if action == "create":
            check(db.scalar(select(A.id).limit(1)) is None)
        for r in scope:
            aid = identity(batch,r)
            name = "DEMO-008Q-" + r
            if action == "create":
                org = identity(batch,"org-"+("store" if r=="director_jn" else r))
                site = identity(batch,"store") if r in ("store","director_jn") else None
                if r != "director_jn":
                    db.add(a.TrackingOrganization(id=org,name=name,organization_type=r))
                    db.add(a.TrackingPartner(id=aid,name=name,role=r,store_id=site))
                    db.flush()
                db.add(A(id=aid,organization_id=org,role=r,display_name=name,store_id=site))
                db.flush()
            else:
                acc = db.get(A,aid,with_for_update=True)
                check(acc and acc.role == r and acc.display_name == name and
                      acc.organization_id == identity(batch,"org-"+("store" if r=="director_jn" else r)))
                db.execute(update(S).where(S.account_id==aid,S.revoked_at.is_(None)).values(revoked_at=a.utc_now()))
                if action == "revoke":
                    acc.active = False
                    db.execute(delete(C).where(C.account_id==aid))
                    continue
                check(acc.active)
            salt = os.urandom(16)
            db.merge(C(account_id=aid,digest=(salt+a.derive(passwords[r],salt)).hex()))
        db.execute(text("""INSERT INTO public.tracking_008q_log(request_id,batch,operation,scope,created)
            VALUES (cast(:r as uuid),cast(:b as uuid),:op,:s,:flag)"""),
            dict(r=request,b=batch,op=action,s=role,flag=True if action=="create" else None))
    return "completed"


def startup():
    cfg = {k[len(PREFIX):]:os.environ.pop(k) for k in list(os.environ) if k.startswith(PREFIX)}
    if not cfg:
        return "off"
    check(os.environ.get("RENDER_SERVICE_ID")==SERVICE)
    url = make_url(os.environ["DATABASE_URL"].replace("postgres://","postgresql://",1))
    check(url.drivername in ("postgresql","postgresql+psycopg2") and url.database==DB
          and url.host==HOST and url.port in (None,5432) and not url.query)
    action,batch,request,role = (cfg.pop(k) for k in ("ACTION","BATCH","REQUEST","ROLE"))
    passwords = {r:cfg.pop("PW_"+r.upper()) for r in ROLES if "PW_"+r.upper() in cfg}
    check(not cfg)
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout":10})
    try:
        return apply(engine,action,batch,request,role,passwords)
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        result = startup()
    except Exception:
        sys.exit("008Q refused or unavailable. Check configuration privately.")
    print("008Q", result, flush=True)
    os.execvp("uvicorn", ["uvicorn","app.main:app","--host","0.0.0.0","--port",os.environ["PORT"]])
