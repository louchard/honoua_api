"""Private 008Q recovery. No API route or implicit account creation."""
import base64
import hashlib
import hmac
import json
import os
import sys
import re
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
import tracking008q as q
from tracking008q import a, check, ROLES

PREFIX = "TRACKING_008W_"


def material(key, request, label):
    check(re.fullmatch("[0-9a-f]{64}",key) and len(set(key)) >= 10)
    q.valid_id(request)
    raw = hmac.digest(bytes.fromhex(key), ("008W/"+request+"/"+label).encode(), "sha256")
    return base64.urlsafe_b64encode(raw)


def passwords(key, request):
    result = {r:material(key,request,"access/"+r).decode() for r in ROLES}
    check(len(set(result.values())) == 6)
    return result


def box(key, request, name):
    return Fernet(material(key,request,name))


def targets(db):
    batch = db.execute(text("""SELECT batch::text FROM public.tracking_008q_log
        WHERE created AND operation='create' AND scope='all' FOR UPDATE""")).scalar_one()
    q.valid_id(batch)
    rows = db.scalars(select(a.TrackingAccount).where(
        a.TrackingAccount.display_name.startswith("DEMO-008Q-")
    ).order_by(a.TrackingAccount.id).with_for_update()).all()
    check(len(rows)==6 and {x.role for x in rows}==set(ROLES))
    creds = {}
    for x in rows:
        role = x.role
        owner = "store" if role=="director_jn" else role
        site = q.identity(batch,"store") if owner=="store" else None
        check(x.active and x.email is None and x.display_name=="DEMO-008Q-"+role
              and x.id==q.identity(batch,role) and x.store_id==site
              and x.organization_id==q.identity(batch,"org-"+owner))
        org = db.get(a.TrackingOrganization,x.organization_id,with_for_update=True)
        partner = db.get(a.TrackingPartner,q.identity(batch,owner),with_for_update=True)
        check(org and partner and org.organization_type==partner.role==owner
              and org.name==partner.name=="DEMO-008Q-"+owner and partner.store_id==site)
        c = db.get(a.Credential,x.id,with_for_update=True)
        check(c and re.fullmatch("[0-9a-f]{96}",c.digest))
        creds[role]=c
    return batch,creds


def run(engine, action, request, key):
    check(action in ("recover","rollback"))
    backup = box(key,request,"backup")
    delivery = box(key,request,"ids")
    with Session(engine) as db, db.begin():
        db.execute(text("SET LOCAL search_path TO pg_catalog, public"))
        check(db.scalar(text("SELECT current_database()"))==q.DB)
        db.execute(text("SET LOCAL lock_timeout='20s'"))
        db.execute(text("SELECT pg_advisory_xact_lock(80080017)"))
        batch,creds=targets(db)
        ids={r:creds[r].account_id for r in ROLES}
        current={r:creds[r].digest for r in ROLES}
        def fingerprint(values):
            return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()
        db.execute(text("""CREATE TABLE IF NOT EXISTS public.tracking_008w_log(
            request_id uuid PRIMARY KEY, sealed text, done_at timestamptz NOT NULL DEFAULT now(),
            reverted boolean NOT NULL DEFAULT false)"""))
        rec=db.execute(text("""SELECT sealed,reverted,done_at>now()-interval '24 hours'
            FROM public.tracking_008w_log WHERE request_id=cast(:r as uuid) FOR UPDATE"""),
            dict(r=request)).first()
        if rec and rec.reverted:
            check(action=="rollback")
            return "already-rolled-back"
        if rec:
            check(rec.sealed)
            data=json.loads(backup.decrypt(rec.sealed.encode()))
            check(data["ids"]==ids and data["after"]==fingerprint(current))
            if action=="recover":
                return "consumed "+delivery.encrypt(json.dumps(ids).encode()).decode()
            check(rec[2])
            values=data["before"]
            db.execute(text("""UPDATE public.tracking_008w_log SET sealed=NULL,reverted=true
                WHERE request_id=cast(:r as uuid)"""),dict(r=request))
        else:
            check(action=="recover")
            values={}
            for r,pw in passwords(key,request).items():
                salt=os.urandom(16)
                values[r]=(salt+a.derive(pw,salt)).hex()
            payload=dict(ids=ids,before=current,after=fingerprint(values))
            db.execute(text("UPDATE public.tracking_008w_log SET sealed=NULL WHERE sealed IS NOT NULL"))
            db.execute(text("""INSERT INTO public.tracking_008w_log(request_id,sealed)
                VALUES(cast(:r as uuid),:s)"""),dict(r=request,s=backup.encrypt(json.dumps(payload).encode()).decode()))
        for r in ROLES:
            creds[r].digest=values[r]
        db.execute(update(a.TrackingSession).where(a.TrackingSession.account_id.in_(ids.values()),
                   a.TrackingSession.revoked_at.is_(None)).values(revoked_at=a.utc_now()))
        return "rolled-back" if rec else "completed "+delivery.encrypt(json.dumps(ids).encode()).decode()


def startup():
    cfg={k[len(PREFIX):]:os.environ.pop(k) for k in list(os.environ) if k.startswith(PREFIX)}
    check(not any(k.startswith(q.PREFIX) for k in os.environ))
    if not cfg:
        return "off"
    check(set(cfg)=={"ACTION","REQUEST","KEY"} and os.environ.get("RENDER_SERVICE_ID")==q.SERVICE)
    url=make_url(os.environ["DATABASE_URL"].replace("postgres://","postgresql://",1))
    check(url.drivername in ("postgresql","postgresql+psycopg2") and url.database==q.DB
          and url.host==q.HOST and url.port in (None,5432) and not url.query)
    engine=create_engine(url,hide_parameters=True,connect_args={"connect_timeout":10})
    try:
        return run(engine,cfg["ACTION"],cfg["REQUEST"],cfg["KEY"])
    finally:
        engine.dispose()


if __name__=="__main__":
    try:
        status=startup()
    except Exception:
        sys.exit("008W refused or unavailable")
    print("008W",status,flush=True)
    os.execvp("uvicorn",["uvicorn","app.main:app","--host","0.0.0.0","--port",os.environ["PORT"]])
