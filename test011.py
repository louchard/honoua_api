import tempfile, secrets
from pathlib import Path
import pgserver
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from app.routers import tracking_accounts as a, tracking_mvp as m

import socket, subprocess, atexit
from sqlalchemy import URL
binpath = Path(pgserver.__file__).parent/"pginstall/bin"
import shutil
root = Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, root)
password = secrets.token_hex(24)
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port = sock.getsockname()[1]
subprocess.run([binpath/"initdb","-D",root/"db","-U","qa","-A","scram-sha-256","--pwfile=/dev/stdin","--locale=C","-E","UTF8"],input=(password+"\n").encode(),check=True,stdout=subprocess.DEVNULL)
ctl = [binpath/"pg_ctl","-D",root/"db"]
subprocess.run(ctl+["-l",root/"log","-o",f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''","start"],check=True)
atexit.register(subprocess.run,ctl+["stop","-m","fast"])
engine = create_engine(URL.create("postgresql+psycopg2","qa",password,"127.0.0.1",port,"postgres"))

def db():
    with Session(engine) as conn:
        yield conn

api = FastAPI()
api.include_router(a.router)
api.include_router(m.router)
api.dependency_overrides[a.get_accounts_db] = db
api.dependency_overrides[m.get_tracking_db] = db
client = TestClient(api)
headers = {}
ids = {}
prefix = "/tracking/phase1"
def call(role, method, path, status=200, **body):
    r = client.request(method, "/tracking"+path, headers=headers.get(role, {}), json=body or None)
    if r.status_code != status:
        raise AssertionError((role,method,path,r.status_code,status))
    return r.json() if r.content else None

import tracking008q as g
from sqlalchemy import select
from psycopg2.extensions import encrypt_password
import uuid
if not __debug__:
    raise RuntimeError()
from concurrent.futures import ThreadPoolExecutor
import os
from unittest.mock import patch
def fresh():
    return str(uuid.uuid4())
batch,req=fresh(),fresh()
pw={r:secrets.token_urlsafe(27) for r in g.ROLES}
with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
    c.execute(text("CREATE DATABASE honoua_tracking_mvp_postgres"))
engine=create_engine(engine.url.set(database=g.DB))
a.Base.metadata.create_all(engine)

g.apply(engine,"create",batch,req,"all",pw)
ids={r:g.identity(batch,r) for r in g.ROLES}
for role in g.ROLES:
    other="store" if role=="producer" else "producer"
    payload=dict(account_id=ids[role],password=pw[role])
    url=prefix+"/sessions"
    assert client.post(url,json=dict(payload,role=other)).status_code==422
    for extra in (dict(headers={"X-Role":other}),dict(params={"role":other})):
        assert client.post(url,json=payload,**extra).status_code==403
    resp=client.post(url,json=payload)
    assert resp.status_code==201 and resp.headers["cache-control"]=="no-store"
    data=resp.json()
    assert data["role"]==role and data["expires_in"]==3600
    headers[role]={"Authorization":"Bearer "+data["token"]}
    me=client.get(prefix+"/me",headers=headers[role])
    assert me.status_code==200 and me.headers["cache-control"]=="no-store"
    assert me.json()["id"]==ids[role] and me.json()["role"]==role
    assert me.json()["permissions"]==sorted(a.ROLE_ACTIONS[role])
    for key in ("X-Role","X-Partner-Id","X-Honoua-Role","X-User-Role","Role"):
        assert client.get(prefix+"/me",headers={**headers[role],key:other}).status_code==403
    assert client.get(prefix+"/me",headers=headers[role],params={"role":other}).status_code==403
    assert call(role,"GET","/phase1/me")["role"]==role
    print("PASS 201 + /me, rôle, permissions et falsifications",role)
with engine.begin() as c:
    assert c.scalar(text("select count(*) from tracking_phase1_sessions"))==6
    c.execute(text("update tracking_phase1_accounts set role='store' where id=:id"),dict(id=ids["producer"]))
call("producer","GET","/phase1/me",403)
call(None,"POST","/phase1/sessions",403,account_id=ids["producer"],password=pw["producer"])
with engine.begin() as c:
    c.execute(text("update tracking_phase1_accounts set role='producer' where id=:id"),dict(id=ids["producer"]))
    assert c.scalar(text("select count(*) from tracking_phase1_sessions"))==6
print("PASS incohérence en base refusée avant émission et sur session existante")
call(None,"GET","/phase1/me",401)

with Session(engine) as c:
    print("PostgreSQL",c.scalar(text("show server_version")))
    rows={r:c.get(a.TrackingAccount,k) for r,k in ids.items()}
    assert len({v.organization_id for v in rows.values()})==5
    assert rows["director_jn"].organization_id==rows["store"].organization_id
    assert rows["director_jn"].store_id==ids["store"]
    print("PASS 6 comptes, 5 organisations, direction liée au magasin")
expected=[
"family.create product.create lot.create harvest.create qr.create shipment.create tracking.read",
"shipment.receive stock.read ingredient.create transformation.receive transformation.create qr.create_after_reconditioning tracking.read",
"shipment.create palette.client shipment.receive stock.read tracking.read",
"shipment.receive stock.read tracking.read",
"shipment.receive stock.read tracking.read",
"tracking.read"]
actions=set(" ".join(expected).split())|{"origin.edit"}
for r,allowed in zip(g.ROLES,expected):
    assert set(allowed.split())==a.ROLE_ACTIONS[r]
    for action in sorted(actions):
        call(r,"POST","/phase1/permissions/check",200 if action in allowed.split() else 403,action=action)
print("PASS",6*len(actions),"contrôles HTTP de droits")
call(None,"POST","/phase1/sessions",401,account_id=ids["store"],password=pw["producer"])
p="producer"
s="store"
base="/partners/"+ids[p]
def post(path, code=201, role=p, **body):
    return call(role,"POST",path,code,idempotency_key="test-key-"+path,**body)
post(base+"/families",401,None,name="Test")
for role in ["store","director_jn","transformer","wholesaler","restaurateur"]:
    post(base+"/families",403,role,name="Test")
f=post(base+"/families",name="Fruits")["id"]
post(base+"/families",409,name="Autre")
prod=post("/families/"+f+"/products",name="Pommes")["id"]
post("/partners/"+ids["restaurateur"]+"/qr-units",403,"restaurateur",qr_type="cagette",product_id=prod)
qr=post(base+"/qr-units",qr_type="cagette",product_id=prod)["codes"]
dest="/phase1/destinations"
call(None,"GET",dest,401)
assert client.get("/tracking"+dest,headers={"Authorization":"Bearer invalid"}).status_code==401
for r in g.ROLES:
    if r != p:
        call(r,"GET",dest,403)
assert client.get("/tracking"+dest,headers={**headers[s],"X-Role":p}).status_code==403
call(s,"GET",dest+"?role=producer",403)
print("PASS destinations 401 absent/invalide, 403 cinq rôles et usurpation")
resp=client.get("/tracking"+dest,headers=headers[p])
assert resp.status_code==200 and resp.headers["cache-control"]=="no-store"
stores=resp.json()
assert stores==[dict(id=ids[s],display_name="DEMO-008Q-store",role="store")]
chosen=stores[0]["id"]
with Session(engine) as c, c.begin():
    outlet=c.get(a.TrackingAccount,chosen)
    outlet.active=False
assert call(p,"GET",dest)==[]
post(base+"/shipments",403,product_id=prod,destination_id=chosen,qr_codes=qr)
with Session(engine) as c, c.begin():
    c.get(a.TrackingAccount,chosen).active=True
    extra,_=a.provision(c,"store","A test")
    extra_id=extra.id
    extra.email="private@example.invalid"
    inactive,_=a.provision(c,"store","Inactive")
    inactive.active=False
    mismatch,_=a.provision(c,"store","Mismatched")
    mismatch.store_id=chosen
    orphan,_=a.provision(c,"store","Orphan")
    c.delete(c.get(a.TrackingPartner,orphan.id))
assert call(p,"GET",dest)==[dict(id=extra_id,display_name="A test",role="store")]+stores
print("PASS liste vide, deux magasins actifs triés, trois champs stricts, exclusions et destination désactivée")
shipment=post(base+"/shipments",product_id=prod,destination_id=chosen,qr_codes=qr)["id"]
with Session(engine) as c:
    assert c.get(m.TrackingShipment,shipment).store_id==chosen
print("PASS expédition 201, destination issue du GET confirmée en PostgreSQL")
events="/shipments/"+shipment+"/events"
site="/stores/"+ids[s]
for role in ["restaurateur","wholesaler","transformer"]:
    call(role,"GET",events,403)
for role in [p,"wholesaler","director_jn","transformer","restaurateur"]:
    post(site+"/receive",403,role,qr_code=qr[0])
    call(role,"GET",site+"/stock",403)
assert post(site+"/receive",200,s,qr_code=qr[0])["status"]=="Ajouté"
assert len(call(s,"GET",site+"/stock"))==1
for role in [p,s,"director_jn"]:
    assert len(call(role,"GET",events))==2
call(p,"DELETE",events,405)
print("PASS parcours et refus inter-organisations, historique et stock")

for r in g.ROLES:
    call(r,"DELETE","/phase1/sessions/current",204)
    call(r,"GET","/phase1/me",401)
    call(r,"GET",dest,401)
def reconnect():
    for r in g.ROLES:
        t=call(None,"POST","/phase1/sessions",201,account_id=ids[r],password=pw[r])["token"]
        headers[r]={"Authorization":"Bearer "+t}
        call(r,"GET","/phase1/me")
reconnect()
with engine.begin() as c:
    assert c.scalar(text("select count(*) from tracking_phase1_sessions where revoked_at is null and expires_at-created_at between interval '3599 seconds' and interval '3601 seconds'"))==6
    c.execute(text("update tracking_phase1_sessions set expires_at=now()-interval '1 second' where revoked_at is null"))
for r in g.ROLES:
    call(r,"GET","/phase1/me",401)
    call(r,"GET",dest,401)
print("PASS 6 déconnexions, 6 durées 1h et 6 expirations forcées (401)")

engine.dispose()
