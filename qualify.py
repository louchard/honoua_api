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
root = Path(tempfile.mkdtemp())
password = secrets.token_hex(24)
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port = sock.getsockname()[1]
subprocess.run([binpath/"initdb","-D",root/"db","-U","qa","-A","scram-sha-256","--pwfile=/dev/stdin","--locale=C","-E","UTF8"],input=(password+"\n").encode(),check=True,stdout=subprocess.DEVNULL)
ctl = [binpath/"pg_ctl","-D",root/"db"]
subprocess.run(ctl+["-l",root/"log","-o",f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''","start"],check=True)
atexit.register(subprocess.run,ctl+["stop","-m","fast"])
engine = create_engine(URL.create("postgresql+psycopg2","qa",password,"127.0.0.1",port,"postgres"))
a.Base.metadata.create_all(engine)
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

with Session(engine,expire_on_commit=False) as conn:
    print(conn.scalar(text("show server_version")))
    accounts = {}
    for key in [*a.ROLE_ACTIONS,"producer2","store2"]:
        accounts[key] = a.provision(conn,key.rstrip("2"),"QA-"+key,accounts.get("store",(None,))[0])
    conn.commit()
for key,(account,pw) in accounts.items():
    ids[key] = account.id
    token = call(None,"POST","/phase1/sessions",201,account_id=account.id,password=pw)["token"]
    headers[key]={"Authorization":"Bearer "+token}
    assert call(key,"GET","/phase1/me")["role"] == key.rstrip("2")
print("PASS 8 comptes, connexions et sessions")
call(None,"POST","/phase1/sessions",401,account_id=ids["producer"],password="incorrect")
call(None,"GET","/phase1/me",401)
headers["bad"]={"Authorization":"Bearer invalid"}
call("bad","GET","/phase1/me",401)
p="producer"
s="store"
base="/partners/"+ids[p]
def post(path, code=201, role=p, **body):
    return call(role,"POST",path,code,idempotency_key="test-key-"+path,**body)
post(base+"/families",401,None,name="Test")
for role in ["store","director_jn","transformer","wholesaler","restaurateur","producer2"]:
    post(base+"/families",403,role,name="Test")
f=post(base+"/families",name="Fruits")["id"]
post(base+"/families",409,name="Autre")
prod=post("/families/"+f+"/products",name="Pommes")["id"]
post("/partners/"+ids["producer2"]+"/qr-units",403,"producer2",qr_type="cagette",product_id=prod)
qr=post(base+"/qr-units",qr_type="cagette",product_id=prod)["codes"]
shipment=post(base+"/shipments",product_id=prod,destination_id=ids[s],qr_codes=qr)["id"]
events="/shipments/"+shipment+"/events"
site="/stores/"+ids[s]
for role in ["producer2","store2"]:
    call(role,"GET",events,403)
for role in [p,"store2","director_jn"]:
    post(site+"/receive",403,role,qr_code=qr[0])
    call(role,"GET",site+"/stock",403)
assert post(site+"/receive",200,s,qr_code=qr[0])["status"]=="Ajouté"
assert len(call(s,"GET",site+"/stock"))==1
for role in [p,s,"director_jn"]:
    assert len(call(role,"GET",events))==2
call(p,"DELETE",events,405)
print("PASS parcours et refus inter-organisations, historique et stock")
for role,action in zip(a.ROLE_ACTIONS,["harvest.create","ingredient.create","palette.client","stock.read","shipment.receive","tracking.read"]):
    call(role,"POST","/phase1/permissions/check",action=action)
    call(role,"POST","/phase1/permissions/check",403,action="origin.edit")
call(p,"DELETE","/phase1/sessions/current",204)
call(p,"GET","/phase1/me",401)
with engine.begin() as conn:
    conn.execute(text("update tracking_phase1_sessions set expires_at=now()"))
call(s,"GET","/phase1/me",401)
print("PASS permissions, invalidité, révocation, expiration")
engine.dispose()
