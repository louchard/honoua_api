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
def fails(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("unexpected success")
def create():
    return g.apply(engine,"create",batch,req,"all",pw)
fails(create)
with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
    c.execute(text("CREATE DATABASE honoua_tracking_mvp_postgres"))
engine=create_engine(engine.url.set(database=g.DB))
a.Base.metadata.create_all(engine)
with patch.dict(os.environ,{},clear=True):
    assert g.startup()=="off"
    os.environ[g.PREFIX+"ACTION"]="create"
    fails(g.startup)
    assert not os.environ
fails(lambda:g.apply(engine,"create",batch,req,"all",{}))
with patch.object(a,"derive",side_effect=ValueError):
    fails(create)
with engine.connect() as c:
    assert not c.execute(select(a.TrackingAccount)).first()
with ThreadPoolExecutor(2) as pool:
    assert sorted(pool.map(lambda _:create(),range(2)))==["completed","consumed"]
config={"RENDER_SERVICE_ID":g.SERVICE,"DATABASE_URL":"postgresql://"+g.HOST+"/"+g.DB}
config.update({g.PREFIX+k:v for k,v in dict(ACTION="create",BATCH=batch,REQUEST=req,ROLE="all").items()})
config.update({g.PREFIX+"PW_"+r.upper():v for r,v in pw.items()})
with patch.dict(os.environ,config,clear=True),patch.object(g,"create_engine",return_value=engine):
    assert g.startup()=="consumed"
    assert not any(k.startswith(g.PREFIX) for k in os.environ)
    assert g.startup()=="off"
    os.environ.update(config)
    os.environ["DATABASE_URL"]="postgresql://localhost/"+g.DB
    fails(g.startup)
print("PASS variables privées, rejeu consommé, retrait du processus, hôte incorrect refusé")
assert create()=="consumed"
fails(lambda:g.apply(engine,"create",fresh(),fresh(),"all",pw))
ids={r:g.identity(batch,r) for r in g.ROLES}
print("PASS cible, arrêt par défaut, secrets incomplets, rollback, concurrence, redémarrage, second lot refusé")
import tracking008w as w
import private008w as local
from cryptography.fernet import Fernet,InvalidToken
import json
wr=fresh()
wk=secrets.token_hex(32)
def rotate():
    return w.run(engine,"recover",wr,wk)
def snap():
    with Session(engine) as db:
        return {r:db.get(a.Credential,i).digest for r,i in ids.items()}
before=snap()
with engine.begin() as c:
    c.execute(text("UPDATE tracking_phase1_accounts SET active=false WHERE role='store'"))
fails(rotate)
with engine.begin() as c:
    c.execute(text("UPDATE tracking_phase1_accounts SET active=true WHERE role='store'"))
    c.execute(text("UPDATE tracking_phase1_accounts SET display_name='other' WHERE role='store'"))
fails(rotate)
with engine.begin() as c:
    c.execute(text("UPDATE tracking_phase1_accounts SET display_name='DEMO-008Q-store' WHERE role='store'"))
assert snap()==before
with patch.object(a,"derive",side_effect=ValueError):
    fails(rotate)
assert snap()==before
print("PASS refus compte inactif, ensemble incomplet et échec transactionnel")
with ThreadPoolExecutor(2) as pool:
    results=sorted(pool.map(lambda _:rotate(),range(2)))
assert [v.split()[0] for v in results]==["completed","consumed"]
vk=Fernet.generate_key()
bundle=local.export(wr,wk,results[0].split()[1],vk)
items=json.loads(Fernet(vk).decrypt(bundle))
assert {r:v[0] for r,v in items.items()}==ids
after=snap()
assert all(after[r]!=before[r] for r in g.ROLES)
try:
    w.run(engine,"rollback",wr,secrets.token_hex(32))
except InvalidToken:
    pass
else:
    raise AssertionError()
assert w.run(engine,"rollback",wr,wk)=="rolled-back"
assert w.run(engine,"rollback",wr,wk)=="already-rolled-back"
fails(rotate)
assert snap()==before
print("PASS concurrence, bordereau chiffré, mauvaise clé, rollback et anti-rejeu")
for r in g.ROLES:
    t=call(None,"POST","/phase1/sessions",201,account_id=ids[r],password=pw[r])["token"]
    headers[r]={"Authorization":"Bearer "+t}
wr=fresh()
wk=secrets.token_hex(32)
with patch.dict(os.environ,{},clear=True):
    assert w.startup()=="off"
    os.environ.update(config)
    fails(w.startup)
with patch.dict(os.environ,{"RENDER_SERVICE_ID":g.SERVICE,"DATABASE_URL":"postgresql://"+g.HOST+"/"+g.DB,
    w.PREFIX+"KEY":wk,w.PREFIX+"REQUEST":wr,w.PREFIX+"ACTION":"recover"},clear=True),patch.object(w,"create_engine",return_value=engine):
    assert w.startup().startswith("completed ")
    assert w.startup()=="off"
for r in g.ROLES:
    call(r,"GET","/phase1/me",401)
    call(None,"POST","/phase1/sessions",401,account_id=ids[r],password=pw[r])
pw=w.passwords(wk,wr)
assert len(set(pw.values()))==6
after=snap()
assert rotate().startswith("consumed ") and snap()==after
print("PASS sans UUID initial, six anciens secrets et six sessions refusés, redémarrage sans rotation")
for role in g.ROLES:
    tok=call(None,"POST","/phase1/sessions",201,account_id=ids[role],password=pw[role])["token"]
    headers[role]={"Authorization":"Bearer "+tok}
    assert call(role,"GET","/phase1/me")["role"]==role
    call(role,"POST","/phase1/permissions/check",action="tracking.read")
    call(role,"POST","/phase1/permissions/check",403,action="origin.edit")
    call(role,"POST","/phase1/permissions/check",200 if role=="producer" else 403,action="family.create")
    print("PASS login et permissions",role)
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
for role in ["store","director_jn","transformer","wholesaler","restaurateur","restaurateur"]:
    post(base+"/families",403,role,name="Test")
f=post(base+"/families",name="Fruits")["id"]
post(base+"/families",409,name="Autre")
prod=post("/families/"+f+"/products",name="Pommes")["id"]
post("/partners/"+ids["restaurateur"]+"/qr-units",403,"restaurateur",qr_type="cagette",product_id=prod)
qr=post(base+"/qr-units",qr_type="cagette",product_id=prod)["codes"]
shipment=post(base+"/shipments",product_id=prod,destination_id=ids[s],qr_codes=qr)["id"]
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
print("PASS 6 déconnexions, 6 durées 1h et 6 expirations forcées (401)")
reconnect()
new=secrets.token_urlsafe(32)
rr=fresh()
assert g.apply(engine,"reset",batch,rr,p, {p:new})=="completed"
call(p,"GET","/phase1/me",401)
call(None,"POST","/phase1/sessions",401,account_id=ids[p],password=pw[p])
pw[p]=new
fails(lambda:w.run(engine,"rollback",wr,wk))
print("PASS rollback obsolète refusé")
call(s,"GET","/phase1/me")
reconnect()
assert g.apply(engine,"reset",batch,rr,p,{p:new})=="consumed"
call(p,"GET","/phase1/me")
print("PASS reset ciblé, session et ancien secret refusés, autre rôle préservé")
assert g.apply(engine,"revoke",batch,fresh(),"all",{})=="completed"
assert create()=="consumed"
fails(lambda:g.apply(engine,"reset",batch,fresh(),p,{p:new}))
for role in g.ROLES:
    call(role,"GET","/phase1/me",401)
    call(None,"POST","/phase1/sessions",401,account_id=ids[role],password=pw[role])
with engine.connect() as c:
    assert not c.execute(select(a.Credential)).first()
    assert not c.execute(select(a.TrackingAccount).where(a.TrackingAccount.active)).first()
print("PASS révocation, accès refusés, réactivation interdite")
with engine.connect() as c:
    assert c.scalar(select(m.TrackingStockItem)) is not None
    assert len(c.execute(select(m.TrackingEvent).where(m.TrackingEvent.aggregate_id==shipment)).all())==2
print("PASS stock et historique conservés après révocation")
engine.dispose()
