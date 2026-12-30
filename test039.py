"""Isolated PostgreSQL + HTTP qualification. No external URL or credentials used."""

import atexit
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pgserver
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session

import invite033
from app import tracking_invitations as inv
from app.routers import tracking_accounts as a
from app.routers import tracking_mvp as m
from openapi039 import contract

HERE = Path(__file__).resolve().parent
if not __debug__ or os.geteuid() == 0:
    raise RuntimeError("Run as a non-root user with assertions enabled")
for var in list(os.environ):
    if var.startswith("PG") or var in ("DATABASE_URL", "TRACKING_DATABASE_URL"):
        os.environ.pop(var)
os.environ["TRACKING_INVITATION_PEPPER"] = secrets.token_urlsafe(48)


def postgres():
    binpath = Path(pgserver.__file__).parent / "pginstall/bin"
    root = Path(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, root)
    pw = secrets.token_hex(24)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    subprocess.run(
        [
            binpath / "initdb",
            "-D",
            root / "db",
            "-U",
            "qa",
            "-A",
            "scram-sha-256",
            "--pwfile=/dev/stdin",
            "--locale=C",
            "-E",
            "UTF8",
        ],
        input=(pw + "\n").encode(),
        check=True,
        stdout=subprocess.DEVNULL,
    )
    ctl = [binpath / "pg_ctl", "-D", root / "db"]
    subprocess.run(
        ctl
        + [
            "-l",
            root / "log",
            "-o",
            f"-h 127.0.0.1 -p {port} -c unix_socket_directories='' -c log_min_error_statement=panic -c log_parameter_max_length_on_error=0",
            "start",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    atexit.register(
        subprocess.run, ctl + ["stop", "-m", "fast"], stdout=subprocess.DEVNULL
    )
    setup = create_engine(
        URL.create("postgresql+psycopg2", "qa", pw, "127.0.0.1", port, "postgres"),
        hide_parameters=True,
    )
    with setup.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("CREATE DATABASE honoua_tracking_mvp_postgres"))
    setup.dispose()
    return create_engine(setup.url.set(database=inv.DATABASE), hide_parameters=True)


engine = postgres()
atexit.register(engine.dispose)
a.Base.metadata.create_all(engine)
invite033.execute(engine, "init")


def sql(statement, **args):
    with engine.begin() as c:
        result = c.execute(text(statement), args)
        if result.returns_rows:
            return result.scalar()


def script(filename):
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql((HERE / filename).read_text())


def db():
    with Session(engine, autoflush=False) as session:
        yield session


api = FastAPI()
api.include_router(a.router)
api.include_router(m.router)
api.dependency_overrides[a.get_accounts_db] = db
api.dependency_overrides[m.get_tracking_db] = db
client = TestClient(api)
codes = Counter()
tests = []
P = "/tracking/phase5"
L = "/tracking/phase4"
A = "/tracking/phase1"


def passed(label):
    tests.append(label)
    print(f"PASS {len(tests):02}  {label}")


def call(method, path, body=None, auth=None, status=200, extra=None):
    r = client.request(
        method, path, headers={**(auth or {}), **(extra or {})}, json=body
    )
    assert r.status_code == status, (method, path.split("?")[0], status, r.status_code)
    codes[status] += 1
    if status >= 400:
        assert set(r.json()) == {"detail"} and isinstance(r.json()["detail"], str)
        for k in ("password", "invitation"):
            if body and body.get(k):
                assert body[k] not in r.text
    elif path.startswith(P) or path == L + "/sessions":
        assert r.headers["cache-control"] == "no-store"
    return r.json() if r.content else None


def issue(role, tag, bid=None, email=None):
    proof = dict(
        email=email or f"qa-{tag}@example.org", business_id=bid or f"TEST-{tag}01"
    )
    batch = str(uuid4())
    with Session(engine) as session, session.begin():
        proof["invitation"] = inv.issue(
            session, batch, role, proof["email"], proof["business_id"]
        )
    return proof, inv.invitation_id(batch, role)


def login(data):
    session = call(
        "POST",
        L + "/sessions",
        dict(email=data["email"], password=data["password"]),
        status=201,
    )
    return {"Authorization": "Bearer " + session["token"]}


def form(role):
    result = dict(
        identity=dict(
            display_name="Atelier test " + role,
            legal_name="Entité privée " + role,
            first_name="Prénom privé",
            last_name="Responsable fictif",
            phone="+33000000000",
        ),
        address=dict(
            street="11 rue Fictive",
            complement="Quai privé",
            postal_code="01234",
            locality="Commune fictive",
            country="FR",
        ),
        activity=dict(
            position="Responsable logistique",
            activity="Activité test " + role,
            service_type="Spécialité déclarée",
        ),
        logistics=dict(
            containers=[dict(kind="crate", reusable=True), dict(kind="pallet")],
            transport=[
                dict(mode="own_vehicle", vehicle="Fourgon privé", energy="électricité"),
                dict(mode="carrier"),
            ],
        ),
        visibility=dict(visible=False),
        catalog=[],
    )
    if role == "producer":
        result.update(
            catalog=[
                dict(
                    category="Fruits",
                    family="Pommes",
                    product="Pommes Gala",
                    variety="Gala",
                    months=[9, 10, 11],
                    show_product=True,
                    show_variety=True,
                    show_months=True,
                ),
                dict(
                    category="fruits",
                    family="Pommes",
                    product="Pommes Fuji",
                    variety="Fuji",
                    months=[12],
                ),
                dict(
                    category="Fruits",
                    family="Poires",
                    product="Poires test",
                    variety="Secrète",
                    months=[8],
                    show_product=True,
                ),
            ],
            visibility=dict(
                visible=True,
                public_area="Zone test",
                public_contact="public@example.org",
            ),
        )
    return result


def payload(proof, role, revision=None):
    return dict(
        proof,
        profile=form(role),
        reviewed=True,
        password=secrets.token_urlsafe(24),
        revision=revision,
    )


print(
    "PostgreSQL",
    sql("SHOW server_version"),
    "| loopback | SCRAM | FastAPI TestClient | autoflush=False",
)
doc = contract()
assert {k: set(v) for k, v in doc["paths"].items()} == {
    k: set(v) for k, v in api.openapi()["paths"].items() if k.startswith(P + "/")
}
assert sum(len(v) for v in doc["paths"].values()) == 8
passed("Contrat OpenAPI 039.1 conforme aux chemins et méthodes montés")
legacy, _ = issue("store", "legacy")
old = dict(
    legacy,
    display_name="Établissement ancien",
    legal_name="Ancien test",
    password=secrets.token_urlsafe(20),
    activity="Vente",
    locality="Localité test",
    specifics={"store_format": "test"},
)
old_id = call("POST", L + "/accounts", old, status=201)["id"]
old_auth = login(old)
before = call("GET", L + "/profile", auth=old_auth)
script("migration039.sql")
assert before == call("GET", L + "/profile", auth=old_auth)
assert call("GET", P + "/profile", auth=old_auth) == dict(
    complete=False, revision=None, legacy=before
)
passed("Migration additive et profil 030 antérieur intact")
proofs = {r: issue(r, r)[0] for r in inv.DB_ROLES}
producer = proofs["producer"]
call("GET", P + "/profile", status=401)
call(
    "GET",
    P + "/profile",
    auth={"Authorization": "Bearer " + secrets.token_urlsafe()},
    status=401,
)
call(
    "POST",
    P + "/draft/open",
    dict(producer, invitation=proofs["store"]["invitation"]),
    status=403,
)
call("POST", P + "/draft/open", dict(producer, business_id="AUTRE123"), status=403)
call("POST", P + "/draft/open", dict(producer, email="other@example.org"), status=403)
call("POST", P + "/draft/open", producer, status=403, extra={"X-Role": "director_jn"})
call("POST", P + "/draft/open", dict(producer, role="director_jn"), status=422)
passed("401 sans session valide, 403 invitation non liée et rôle imposé")
draft_url = P + "/draft"
part = {"identity": form("producer")["identity"]}
d = dict(producer, revision=None, blocks=part)
first = call("PUT", draft_url, d)
assert first["revision"] and first["role"] == "producer"
assert first == call("PUT", draft_url, d) == call("POST", draft_url + "/open", producer)
assert not call("POST", draft_url + "/open", proofs["store"])["blocks"]
call(
    "PUT",
    draft_url,
    dict(d, blocks={"address": form("producer")["address"]}),
    status=409,
)
call(
    "PUT", draft_url, dict(d, blocks={"password": secrets.token_urlsafe()}), status=422
)
assert sql("SELECT count(*) FROM tracking_professional_030") == 1
call(
    "POST",
    draft_url + "/abandon",
    dict(producer, revision=first["revision"]),
    status=204,
)
assert not call("POST", draft_url + "/open", producer)["blocks"]
assert sql("SELECT count(*) FROM tracking_039.drafts") == 0
passed("Brouillon privé, reprise, rejeu, version obsolète, abandon sans compte")
for state in ["revoked", "expired"]:
    proof, iid = issue("store", state)
    call("PUT", draft_url, dict(proof, blocks=part, revision=None))
    if state == "revoked":
        invite033.execute(engine, "revoke", iid=iid)
        assert not sql(
            "SELECT count(*) FROM tracking_039.drafts WHERE invitation_id=:i", i=iid
        )
    else:
        sql(
            "UPDATE tracking_invitation_033 SET issued_at=now()-interval '25 h',expires_at=now()-interval '1 h' WHERE invitation_id=:i",
            i=iid,
        )
    call("POST", draft_url + "/open", proof, status=403)
    call("POST", P + "/accounts", payload(proof, "store"), status=403)
passed("Révocation 035, expiration de 24 h et refus de reprise")
revision = call("PUT", draft_url, d)["revision"]
original = payload(producer, "producer", revision)
for path in [
    "identity.legal_name",
    "identity.display_name",
    "identity.first_name",
    "identity.last_name",
    "activity.position",
    "activity.activity",
    "address.street",
    "address.postal_code",
    "address.locality",
    "address.country",
    "logistics.containers",
    "logistics.transport",
    "catalog",
]:
    case = deepcopy(original)
    here = case["profile"]
    for field in path.split(".")[:-1]:
        here = here[field]
    del here[path.split(".")[-1]]
    call("POST", P + "/accounts", case, status=422)
for field, value in [
    ("street", "sans numéro"),
    ("country", "France"),
    ("postal_code", "123"),
    ("locality", "  "),
]:
    case = deepcopy(original)
    case["profile"]["address"][field] = value
    call("POST", P + "/accounts", case, status=422)
for bad in [
    dict(reviewed=False),
    dict(role="director_jn"),
    dict(organization_id=old_id),
    dict(store_id=old_id),
    dict(password=secrets.token_hex(2)),
    dict(email="invalid"),
]:
    call("POST", P + "/accounts", dict(original, **bad), status=422)
case = deepcopy(original)
case["profile"]["visibility"]["public_contact"] = producer["email"]
call("POST", P + "/accounts", case, status=422)
case = deepcopy(original)
case["profile"]["catalog"][0]["months"] = [13]
call("POST", P + "/accounts", case, status=422)
case = deepcopy(original)
case["profile"]["catalog"].append(
    dict(case["profile"]["catalog"][0], product=" pommes   GALA ")
)
call("POST", P + "/accounts", case, status=409)
call("POST", P + "/accounts", dict(original, revision=None), status=409)
assert call("POST", draft_url + "/open", producer)["revision"] == revision
assert sql("SELECT count(*) FROM tracking_professional_030") == 1
passed(
    "Identité, activité, adresse, consentement, logistique, saison, catalogue, doublon normalisé"
)
auth = {}
ids = {}
for role, proof in proofs.items():
    data = original if role == "producer" else payload(proof, role)
    if role != "producer":
        case = deepcopy(data)
        case["profile"]["catalog"] = form("producer")["catalog"]
        call("POST", P + "/accounts", case, status=403)
    res = call("POST", P + "/accounts", data, status=201)
    assert res["role"] == role and set(res) == {"role", "id", "display_name"}
    ids[role] = res["id"]
    call("POST", P + "/accounts", data, status=409)
    auth[role] = h = login(data)
    who = call("GET", A + "/me", auth=h)
    assert who["id"] == res["id"] and who["permissions"] == sorted(a.ROLE_ACTIONS[role])
    private = call("GET", P + "/profile", auth=h)
    assert (
        private["complete"] and private["role"] == role and private["id"] == res["id"]
    )
    assert (
        private["profile"]["address"] == form(role)["address"]
        and not private["coordinates"]
    )
    assert private["profile"]["identity"] == form(role)["identity"]
    assert private["profile"]["logistics"]["transport"][0]["energy"] == "électricité"
    core = call("GET", L + "/profile", auth=h)
    assert core["specifics"] and core["email"] == proof["email"]
    if role != "producer":
        call("GET", L + "/catalog", auth=h, status=403)
        call("GET", P + "/public/" + ids[role], status=404)
        call(
            "PUT",
            P + "/profile",
            dict(revision=private["revision"], profile=form("producer")),
            h,
            403,
        )
    passed(role + " / création, session, permissions, profil privé, rejeu 409")
assert sql("SELECT count(DISTINCT organization_id) FROM tracking_phase1_accounts") == 6
assert (
    sql("SELECT count(*) FROM tracking_phase1_accounts WHERE role='director_jn'") == 0
)
assert (
    sql(
        "SELECT count(*) FROM tracking_039.drafts WHERE invitation_id IN (SELECT invitation_id FROM tracking_professional_030)"
    )
    == 0
)
catalog = call("GET", L + "/catalog", auth=auth["producer"])
assert (
    len(catalog["categories"]) == 1
    and len(catalog["families"]) == 2
    and len(catalog["products"]) == 3
)
f = next(row for row in catalog["families"] if row["name"] == "Pommes")
assert f["category"] == "Fruits" and any(
    p["family_id"] == f["id"] and p["name"] == "Pommes Gala"
    for p in catalog["products"]
)
assert sql("SELECT count(*) FROM tracking_events") == 5
passed("Fruits → Pommes → Pommes Gala et réutilisation du catalogue 030")
view_url = P + "/public/" + ids["producer"]
projected = call("GET", view_url)
assert projected == dict(
    display_name="Atelier test producer",
    role="producer",
    activity="Activité test producer",
    source="declared",
    public_area="Zone test",
    public_contact="public@example.org",
    items=[
        dict(product="Pommes Gala", variety="Gala", months=[9, 10, 11]),
        dict(product="Poires test"),
    ],
)
assert call("GET", L + "/public/" + ids["producer"]) == dict(
    display_name=projected["display_name"],
    role="producer",
    activity=projected["activity"],
    source="declared",
    products=["Pommes Gala", "Poires test"],
)
passed("Listes publiques exactes 030 et 039, aucune donnée privée")
h = auth["producer"]


def get():
    return call("GET", P + "/profile", auth=h)


private = get()
coords = dict(
    revision=private["revision"], latitude=45.01, longitude=3.12, confirmed=True
)
geo = P + "/profile/coordinates"
for bad in [
    dict(latitude=91),
    dict(longitude=-181),
    dict(confirmed=False),
    dict(latitude=True),
    dict(source="verified"),
    dict(latitude="45"),
]:
    call("PUT", geo, dict(coords, **bad), h, 422)
call("PUT", geo, coords, auth["store"], 409)
updated = call("PUT", geo, coords, h)
assert updated == get() and updated["coordinates"] == dict(
    latitude=45.01, longitude=3.12, source="partner_confirmed"
)
assert call("GET", view_url) == projected
call("PUT", geo, coords, h, 409)
modified = updated["profile"]
modified["address"]["street"] = "21 voie Exemple"
modified["visibility"] = dict(visible=False)
call("PUT", P + "/profile", dict(profile=modified, revision=updated["revision"]), h)
assert get()["coordinates"] is None
call("GET", view_url, status=404)
call("GET", L + "/public/" + ids["producer"], status=404)
assert (
    call("GET", L + "/catalog", auth=h) == catalog
    and sql("SELECT count(*) FROM tracking_events") == 5
)
passed(
    "Coordonnées confirmées, bornes, version, invalidation après correction et retrait public"
)
for field in ["actor_id", "organization_id", "store_id", "account_id", "role"]:
    call("GET", P + "/profile?" + field + "=" + old_id, auth=h, status=403)
    call(
        "GET",
        P + "/profile",
        auth=h,
        status=403,
        extra={"X-" + field.replace("_", "-"): old_id},
    )
call("GET", P + "/profile", auth=h, status=403, extra={"X-Role": "store"})
call(
    "PUT",
    P + "/profile",
    dict(profile=modified, revision=get()["revision"], role="store"),
    h,
    422,
)
assert call("GET", L + "/profile", auth=old_auth) == before
call("PUT", P + "/profile", dict(profile=form("store"), revision=None), old_auth)
assert call("GET", P + "/profile", auth=old_auth)["id"] == old_id
assert call("GET", P + "/profile", auth=auth["store"])["id"] != old_id
passed(
    "Cloisonnement des organisations et sites, tentative de surclassement, reprise compte 030"
)
for kind in ["email", "bid"]:
    proof, _ = issue(
        "producer",
        "dupe" + kind,
        **(
            {"email": producer["email"].upper()}
            if kind == "email"
            else {"bid": producer["business_id"].replace("-", ".").lower()}
        ),
    )
    saved = call("PUT", draft_url, dict(proof, revision=None, blocks=part))
    call(
        "POST",
        P + "/accounts",
        payload(proof, "producer", saved["revision"]),
        status=409,
    )
    assert call("POST", draft_url + "/open", proof) == saved
assert sql("SELECT count(*) FROM tracking_phase1_organizations") == 6
passed(
    "Conflits email et établissement, transaction annulée, invitation et brouillon conservés"
)
other, _ = issue("producer", "concurrent")
data = payload(other, "producer")


def race(_):
    return client.post(P + "/accounts", json=data).status_code


with ThreadPoolExecutor(2) as pool:
    statuses = sorted(pool.map(race, range(2)))
assert statuses == [201, 409]
codes.update(statuses)
other_auth = login(data)
other_catalog = call("GET", L + "/catalog", auth=other_auth)
assert {p["id"] for p in catalog["products"]}.isdisjoint(
    p["id"] for p in other_catalog["products"]
)
call(
    "PUT",
    L + "/products/" + catalog["products"][0]["id"],
    {"name": "Refus"},
    other_auth,
    403,
)
assert call("GET", L + "/catalog", auth=h) == catalog
passed("Deux inscriptions simultanées 201/409, deux producteurs sans produit partagé")
previous = call("GET", P + "/profile", auth=other_auth)
geo_result = call("PUT", geo, dict(coords, revision=previous["revision"]), other_auth)
core = call("GET", L + "/profile", auth=other_auth)
legacy_update = {
    k: core[k] for k in ("display_name", "legal_name", "specifics", "activity")
}
call("PUT", L + "/profile", dict(legacy_update, locality="Autre commune"), other_auth)
now = call("GET", P + "/profile", auth=other_auth)
assert now["coordinates"] is None and now["revision"] != geo_result["revision"]
assert not now["profile"]["visibility"]["visible"] and not any(
    item["show_product"] for item in now["profile"]["catalog"]
)
call(
    "PUT",
    P + "/profile",
    dict(profile=previous["profile"], revision=previous["revision"]),
    other_auth,
    409,
)
fam = other_catalog["families"][0]
call("PUT", L + "/families/" + fam["id"], dict(name=fam["name"]), other_auth)
pending = call("GET", P + "/profile", auth=other_auth)
assert (
    not pending["complete"]
    and pending["incomplete_profile"]["identity"] == previous["profile"]["identity"]
)
call("PUT", geo, dict(coords, revision=pending["revision"]), other_auth, 409)
call(
    "PUT",
    L + "/families/" + fam["id"],
    dict(name=fam["name"], category=fam["category"]),
    other_auth,
)
assert call("GET", P + "/profile", auth=other_auth)["complete"]
passed("Édition 030, changement de commune et reprise d’une famille sans catégorie")
call("DELETE", A + "/sessions/current", auth=other_auth, status=204)
call("GET", P + "/profile", auth=other_auth, status=401)
sql(
    "UPDATE tracking_phase1_sessions SET expires_at=now()-interval '1 h' WHERE account_id=:i",
    i=ids["store"],
)
call("GET", P + "/profile", auth=auth["store"], status=401)
passed("Sessions révoquée et expirée")
before = get()
script("rollback039.sql")
assert sql("SELECT to_regnamespace('tracking_039')") is None
assert sql("SELECT count(*) FROM tracking_039_archive.details") == 7
assert call("GET", L + "/profile", auth=h)["id"] == ids["producer"]
assert call("GET", L + "/catalog", auth=h) == catalog
assert sql("SELECT count(*) FROM tracking_phase1_accounts") == 7
script("migration039.sql")
assert get() == before and sql("SELECT to_regnamespace('tracking_039_archive')") is None
passed(
    "Retour à 035, conservation des comptes et du catalogue, réactivation 039 sans perte"
)
print("HTTP", sum(codes.values()), dict(sorted(codes.items())))
print("PASS", len(tests), "groupes | données synthétiques uniquement")
