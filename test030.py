"""Run regression 020, then exercise the additive migration on the same isolated cluster."""

from test011 import (
    engine,
    client,
    headers,
    call,
    ids,
    Session,
    select,
    a,
    Path,
    text,
    secrets,
    reconnect,
)
import os, uuid
from concurrent.futures import ThreadPoolExecutor
from app.routers import tracking_professional as b
from app import tracking_invitations as inv
import invite033

with Session(engine) as staging:
    invite033.prepare(staging)
    invite033.verify(staging)
    staging.rollback()
    assert (
        staging.scalar(text("SELECT to_regclass('public.tracking_professional_030')"))
        is None
    )
print("PASS 035 initialisation 030 + 033 sur 020 et annulation transactionnelle")

with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    conn.exec_driver_sql(Path(__file__).with_name("migration030.sql").read_text())
print("PASS migration on populated 020")
reconnect()
call("director_jn", "GET", "/phase4/profile", 403)
call("director_jn", "GET", "/phase4/catalog", 403)
call(None, "GET", "/phase4/profile", 401)
call(None, "GET", "/phase4/catalog", 401)
os.environ["TRACKING_INVITATION_PEPPER"] = secrets.token_hex(32)
invite033.execute(engine, "init")


def issue(role, email, bid):
    with Session(engine) as db, db.begin():
        return inv.issue(db, str(uuid.uuid4()), role, email, bid)


def data(r, i):
    email = f"user{i}@example.org"
    bid = f"DEMO-{i:06}"
    return dict(
        display_name=f"Demo {i}",
        legal_name="Private legal",
        email=email,
        business_id=bid,
        activity="Orchard",
        locality="Private site",
        specifics={b.FIELDS[r]: "Private activity"},
        password=secrets.token_urlsafe(27),
        invitation=issue(r, email, bid),
    )


def signup(body):
    return client.post("/tracking/phase4/accounts", json=body)


def reject(body, status):
    resp = signup(body)
    assert (
        resp.status_code == status
        and body["password"] not in resp.text
        and body["invitation"] not in resp.text
    )


sample = data("producer", 100)
for k in ["role", "store_id", "organization_id", "actor_id"]:
    reject(dict(sample, **{k: "director_jn"}), 422)
reject(dict(sample, invitation="invalid"), 403)
reject(dict(sample, password=secrets.token_hex(3)), 422)
reject(dict(sample, email="other@example.org"), 403)
reject(dict(sample, specifics={"cuisine_type": "test"}), 422)
reject(dict(sample, display_name="   "), 422)
expired = data("producer", 101)
with engine.begin() as conn:
    conn.execute(
        text("""UPDATE tracking_invitation_033
        SET issued_at=issued_at-interval '25 hours',expires_at=expires_at-interval '25 hours'
        WHERE token_hash=:h"""),
        dict(h=inv.mac(inv.pepper(), "035/token", expired["invitation"])),
    )
reject(expired, 403)
try:
    issue("director_jn", sample["email"], sample["business_id"])
except ValueError:
    pass
else:
    raise AssertionError()
print(
    "PASS forged role, director, invalid or expired invitation, weak password, wrong email, wrong specifics, validation redaction"
)

users = {}
for i, r in enumerate(b.FIELDS):
    body = data(r, i)
    out = signup(body)
    assert out.status_code == 201, (r, out.status_code)
    assert set(out.json()) == {"id", "display_name", "role"} and out.json()["role"] == r
    aid = out.json()["id"]
    users[r] = aid
    reject(body, 409)
    auth = call(
        None,
        "POST",
        "/phase4/sessions",
        201,
        email=body["email"].upper(),
        password=body["password"],
    )
    assert auth["role"] == r
    headers[r] = {"Authorization": "Bearer " + auth["token"]}
    me = call(r, "GET", "/phase1/me")
    assert (
        me["id"] == aid
        and me["role"] == r
        and set(me["permissions"]) == a.ROLE_ACTIONS[r]
    )
    assert call(r, "GET", "/phase4/profile")["email"] == body["email"]
    fields = {
        k: body[k]
        for k in ("display_name", "legal_name", "activity", "locality", "specifics")
    }
    assert (
        client.put(
            "/tracking/phase4/profile",
            headers=headers[r],
            json=dict(fields, role="producer"),
        ).status_code
        == 422
    )
    call(r, "PUT", "/phase4/profile", **fields)
    call(None, "GET", "/phase4/public/" + aid, 404)
    call(r, "PUT", "/phase4/publication", visible=True)
    public = call(None, "GET", "/phase4/public/" + aid)
    assert public == dict(
        display_name=body["display_name"], role=r, products=[], source="declared"
    )
    call(r, "PUT", "/phase4/publication", visible=False)
    call(None, "GET", "/phase4/public/" + aid, 404)
    if r != "producer":
        call(r, "POST", "/phase4/categories", 403, name="X")
        call(r, "GET", "/phase4/catalog", 403)
    print("PASS registration, session, profile, publication, role", r)
call(
    None,
    "POST",
    "/phase4/sessions",
    401,
    email=sample["email"],
    password=sample["password"],
)
same = data("producer", 22)
same["business_id"] = "demo 000000"
same["invitation"] = issue("producer", same["email"], same["business_id"])
reject(same, 409)
with engine.connect() as conn:
    assert conn.scalar(
        text(
            "SELECT consumed_at IS NULL FROM tracking_invitation_033 WHERE token_hash=:h"
        ),
        dict(h=inv.mac(inv.pepper(), "035/token", same["invitation"])),
    )
print("PASS 035 conflit établissement en SQL, consommation annulée")
with ThreadPoolExecutor(2) as pool:
    responses = list(pool.map(signup, [sample, sample]))
assert sorted(x.status_code for x in responses) == [201, 409]
with engine.connect() as c:
    assert c.scalar(text("select count(*) from tracking_professional_030")) == 6
    assert (
        c.scalar(
            text(
                "select count(*) from tracking_phase1_accounts where email like '%@example.org'"
            )
        )
        == 6
    )
print("PASS duplicate business ID, concurrent 201/409, six persisted new profiles")
auth = call(
    None,
    "POST",
    "/phase4/sessions",
    201,
    email=sample["email"],
    password=sample["password"],
)
headers["other"] = {"Authorization": "Bearer " + auth["token"]}
p = "producer"
cat = call(p, "POST", "/phase4/categories", 201, name="Fruit")
call(p, "POST", "/phase4/categories", 409, name=" fruit ")
fp = "/partners/" + users[p] + "/families"
f = call(
    p, "POST", fp, 201, name="Pomme", category=cat["name"], idempotency_key="family-030"
)["id"]
assert (
    call(
        p,
        "POST",
        fp,
        201,
        name="Pomme",
        category=cat["name"],
        idempotency_key="family-030",
    )["id"]
    == f
)
call(p, "POST", fp, 409, name="pomme", idempotency_key="duplicate-f")
pp = "/families/" + f + "/products"
prod = call(
    p, "POST", pp, 201, name="Gala", sku="private", idempotency_key="product-030"
)["id"]
call(p, "POST", pp, 409, name="GALA", idempotency_key="duplicate-p")
for path in ("categories/" + cat["id"], "families/" + f, "products/" + prod):
    call("other", "PUT", "/phase4/" + path, 403, name="wrong")
call("other", "PUT", "/phase4/publication", 403, visible=True, product_ids=[prod])
assert not any(call("other", "GET", "/phase4/catalog").values())
call(p, "PUT", "/phase4/categories/" + cat["id"], name="Fruits")
assert call(p, "GET", "/phase4/catalog")["families"][0]["category"] == "Fruits"
call(p, "PUT", "/phase4/families/" + f, name="Pommes", category="Fruits")
call(p, "PUT", "/phase4/products/" + prod, name="Royal Gala", sku="private")
assert call(p, "GET", "/phase4/catalog?q=gala")["products"][0]["id"] == prod
call(
    p,
    "PUT",
    "/phase4/publication",
    visible=True,
    show_activity=True,
    product_ids=[prod],
)
assert call(None, "GET", "/phase4/public/" + users[p]) == dict(
    display_name="Demo 0",
    role=p,
    activity="Orchard",
    products=["Royal Gala"],
    source="declared",
)
qr = call(
    p,
    "POST",
    "/partners/" + users[p] + "/qr-units",
    201,
    qr_type="cagette",
    product_id=prod,
    idempotency_key="qr-new-030",
)["codes"]
assert users["store"] in [v["id"] for v in call(p, "GET", "/phase1/destinations")]
ship = call(
    p,
    "POST",
    "/partners/" + users[p] + "/shipments",
    201,
    product_id=prod,
    destination_id=users["store"],
    qr_codes=qr,
    idempotency_key="ship-new-030",
)
assert (
    call(
        "store",
        "POST",
        "/stores/" + users["store"] + "/receive",
        qr_code=qr[0],
        idempotency_key="receive-030",
    )["status"]
    == "Ajouté"
)
call("other", "GET", "/shipments/" + ship["id"] + "/events", 403)
print(
    "PASS catalogue création, lecture et modification, recherche, doublons, isolation, publication, QR, expédition et réception"
)
call(p, "DELETE", "/phase1/sessions/current", 204)
call(p, "GET", "/phase4/profile", 401)
print("PASS session révoquée 401")
engine.dispose()
from sqlalchemy.exc import DBAPIError

with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    try:
        conn.exec_driver_sql(Path(__file__).with_name("rollback030.sql").read_text())
    except DBAPIError as e:
        assert "030 contains data" in str(e.orig)
        conn.exec_driver_sql("ROLLBACK")
    else:
        raise AssertionError()
    assert conn.scalar(text("select count(*) from tracking_professional_030")) == 6
print("PASS rollback destructif refusé sur tables peuplées")
engine.dispose()
