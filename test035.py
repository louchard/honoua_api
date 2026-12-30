"""End-to-end CLI + HTTP on the disposable 030 PostgreSQL cluster."""

import contextlib
import io
import json
import os
import secrets
import stat
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, text

import invite033 as cli
from app import tracking_invitations as inv
from test030 import b, call, client, engine, headers, reject, signup


def new_engine():
    return create_engine(engine.url, hide_parameters=True)


def run(*args, fail=False):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        result = cli.main(list(args), engine_factory=new_engine)
    if fail:
        assert (
            result == 1
            and not out.getvalue()
            and err.getvalue().startswith("035 refused")
        )
        return
    assert result == 0 and not err.getvalue()
    data = json.loads(out.getvalue())
    assert set(data) <= {"batch", "action", "invitations", "private_directory"}
    for row in data["invitations"]:
        assert set(row) == {"id", "role", "expires_at", "status"}
    return data


def read_kit(report):
    folder = Path(report["private_directory"])
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert len(list(folder.iterdir())) == 5
    result = {}
    for role, key in b.FIELDS.items():
        file = folder / (role + ".json")
        assert stat.S_IMODE(file.stat().st_mode) == 0o600
        data = json.loads(file.read_text())
        assert data["invitation"] not in json.dumps(report)
        result[role] = dict(
            data,
            display_name="Test 035",
            legal_name="Demo",
            activity="Test",
            locality="Test",
            specifics={key: "Test"},
            password=secrets.token_urlsafe(27),
        )
    return result


def scalar(sql, **params):
    with engine.connect() as conn:
        return conn.scalar(text(sql), params)


def snapshot():
    return scalar(
        "SELECT jsonb_agg(to_jsonb(i) ORDER BY invitation_id) FROM tracking_invitation_033 i"
    )


def test_target():
    good = f"postgresql://{cli.HOST}.frankfurt-postgres.render.com/{inv.DATABASE}"
    assert cli.target(good, cli=True).database == inv.DATABASE
    with patch.dict(
        os.environ,
        {
            "TRACKING_DATABASE_URL": good,
            "DATABASE_URL": good,
            "RENDER_SERVICE_ID": cli.SERVICE,
        },
        clear=True,
    ):
        # Inspect the engine configuration without opening any remote connection.
        configured = cli.operator_engine()
        assert configured.url.host == cli.HOST + ".frankfurt-postgres.render.com"
        configured.dispose()
        os.environ["DATABASE_URL"] = good.replace(cli.HOST, "other")
        try:
            cli.operator_engine()
        except inv.Unavailable:
            pass
        else:
            raise AssertionError()
    for bad in (
        good.replace(cli.HOST, "other"),
        good.replace(inv.DATABASE, "other"),
        good + "?host=example.org",
        good + "?sslmode=disable",
        good.replace(".com", ".com.example.org"),
    ):
        try:
            cli.target(bad, cli=True)
        except inv.Unavailable:
            continue
        raise AssertionError()
    wrong = create_engine(engine.url.set(database="postgres"))
    try:
        cli.execute(wrong, "init")
    except inv.Unavailable:
        pass
    else:
        raise AssertionError()
    finally:
        wrong.dispose()
    print("PASS 035 cible, base, redirection et TLS dégradé refusés")


def suite():
    assert engine.url.host == "127.0.0.1"
    test_target()
    assert set(inv.DB_ROLES) == set(b.FIELDS)
    legacy = secrets.token_urlsafe(32)
    with engine.begin() as conn:
        import hashlib

        conn.execute(
            text("""INSERT INTO tracking_invitation_033(role,token_hash,expires_at)
            VALUES ('magasin',:digest,now()+interval '24 hours')"""),
            {"digest": hashlib.sha256(inv.pepper() + legacy.encode()).hexdigest()},
        )
    before = snapshot()
    from sqlalchemy.exc import DBAPIError

    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                Path(__file__).with_name("rollback033.sql").read_text()
            )
    except DBAPIError as e:
        assert "035: registry not empty" in str(e.orig)
    else:
        raise AssertionError()
    print("PASS 035 suppression du registre peuplé refusée")
    run("init")
    assert before == snapshot()
    assert not run("status")["invitations"]
    key = os.environ.pop("TRACKING_INVITATION_PEPPER")
    run("issue-all", fail=True)
    assert snapshot() == before
    os.environ["TRACKING_INVITATION_PEPPER"] = key
    # Force failure after all INSERTs, before commit.
    invalid_dir = Path(tempfile.gettempdir()) / "absent"
    old_dir = tempfile.tempdir
    try:
        tempfile.tempdir = str(invalid_dir)
        run("issue-all", fail=True)
    finally:
        tempfile.tempdir = old_dir
    assert snapshot() == before
    print(
        "PASS 035 init rejouable, secret absent et erreur de remise sans écriture partielle"
    )
    issued = run("issue-all")
    kit = read_kit(issued)
    assert len({v["invitation"] for v in kit.values()}) == 5
    rows = issued["invitations"]
    assert {r["role"] for r in rows} == set(inv.API_ROLES)
    assert all(r["status"] == "pending" for r in rows)
    assert run("issue-all") == {
        "action": "issue-all",
        "batch": cli.DEFAULT_BATCH,
        "invitations": rows,
    }
    assert len(snapshot()) == len(before) + 5
    assert (
        scalar(
            """SELECT count(*) FROM tracking_invitation_033
        WHERE metadata->>'batch'=:batch AND expires_at-issued_at=interval '24 hours'""",
            batch=cli.DEFAULT_BATCH,
        )
        == 5
    )
    for role, item in kit.items():
        raw = item["invitation"]
        row = scalar(
            "SELECT to_jsonb(i) FROM tracking_invitation_033 i WHERE invitation_id=CAST(:iid AS uuid)",
            iid=inv.invitation_id(cli.DEFAULT_BATCH, role),
        )
        assert row["token_hash"] == inv.mac(inv.pepper(), "035/token", raw)
        assert row["role"] == inv.DB_ROLES[role]
        assert all(
            item[k] not in json.dumps(row)
            for k in ("email", "business_id", "invitation")
        )
        print("PASS 035 issued", row["role"], row["invitation_id"], row["expires_at"])
    print(
        "PASS 035 5 empreintes, validité exacte 24 h, sortie filtrée et remise privée 0700/0600"
    )

    p = kit["producer"]
    reject(dict(p, invitation=legacy), 403)
    reject(dict(p, invitation=kit["store"]["invitation"]), 403)
    reject(dict(p, business_id="OTHER001"), 403)
    reject(dict(p, email="someone@example.org"), 403)
    reject(dict(p, role="store"), 422)
    reject(dict(p, specifics=kit["store"]["specifics"]), 422)
    assert (
        client.post(
            "/tracking/phase4/accounts", json=p, headers={"X-Role": "store"}
        ).status_code
        == 403
    )
    os.environ["TRACKING_INVITATION_PEPPER"] = secrets.token_hex(32)
    reject(p, 403)
    run("issue-all", fail=True)
    del os.environ["TRACKING_INVITATION_PEPPER"]
    reject(p, 503)
    os.environ["TRACKING_INVITATION_PEPPER"] = key
    assert run("status")["invitations"] == rows
    print(
        "PASS 035 refus identité, ancien jeton non lié, substitution de rôle, mauvais pepper et indisponibilité"
    )

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(signup, [p, p]))
    assert sorted(x.status_code for x in responses) == [201, 409]
    ids = []
    for role, item in kit.items():
        reply = (
            next(x for x in responses if x.status_code == 201)
            if role == "producer"
            else signup(item)
        )
        assert reply.status_code == 201 and reply.json()["role"] == role
        aid = reply.json()["id"]
        ids.append(aid)
        assert (
            item["invitation"] not in reply.text and item["password"] not in reply.text
        )
        reject(item, 409)
        session = call(
            None,
            "POST",
            "/phase4/sessions",
            201,
            email=item["email"],
            password=item["password"],
        )
        headers[role] = {"Authorization": "Bearer " + session["token"]}
        assert call(role, "GET", "/phase1/me")["id"] == aid
        assert call(role, "GET", "/phase4/profile")["email"] == item["email"]
        assert (
            scalar(
                """SELECT p.account_id FROM tracking_professional_030 p
              JOIN tracking_invitation_033 i ON p.invitation_id=i.invitation_id
              WHERE i.consumed_at IS NOT NULL AND i.revoked_at IS NULL
              AND i.invitation_id=CAST(:iid AS uuid)""",
                iid=inv.invitation_id(cli.DEFAULT_BATCH, role),
            )
            == aid
        )
    assert (
        scalar(
            "SELECT count(DISTINCT organization_id) FROM tracking_phase1_accounts WHERE id=ANY(:ids)",
            ids=ids,
        )
        == 5
    )
    assert all(r["status"] == "consumed" for r in run("rollback")["invitations"])
    assert run("revoke", rows[0]["id"])["invitations"][0]["status"] == "consumed"
    assert "private_directory" not in run("issue-all")
    print(
        "PASS 035 cinq inscriptions + sessions, cinq organisations, concurrence HTTP 201/409, consommées préservées"
    )

    batch = str(uuid.uuid4())
    with ThreadPoolExecutor(2) as pool:
        concurrent = list(
            pool.map(lambda _: cli.execute(engine, "issue-all", batch), range(2))
        )
    assert concurrent[0]["invitations"] == concurrent[1]["invitations"]
    assert sum("private_directory" in x for x in concurrent) == 1
    second = read_kit(next(x for x in concurrent if "private_directory" in x))
    store = inv.invitation_id(batch, "store")
    revoked = run("revoke", store)
    assert revoked == run("revoke", store)
    assert revoked["invitations"][0]["status"] == "revoked"
    reject(second["store"], 403)
    with engine.begin() as conn:
        conn.execute(
            text("""UPDATE tracking_invitation_033
            SET issued_at=now()-interval '24 hours',expires_at=now()
            WHERE invitation_id=CAST(:iid AS uuid)"""),
            {"iid": inv.invitation_id(batch, "producer")},
        )
    reject(second["producer"], 403)
    assert signup(second["wholesaler"]).status_code == 201
    stop = run("rollback", "--batch", batch)
    assert stop == run("rollback", "--batch", batch)
    assert sorted(r["status"] for r in stop["invitations"]) == [
        "consumed",
        "expired",
        "revoked",
        "revoked",
        "revoked",
    ]
    reject(second["transformer"], 403)
    reject(second["restaurateur"], 403)
    assert run("issue-all", "--batch", batch)["invitations"] == stop["invitations"]
    assert all(row in snapshot() for row in before)
    for r in kit:
        call(r, "GET", "/phase1/me")
    print(
        "PASS 035 émission concurrente unique, révocation, expiration, rollback ciblé rejouable, anciennes lignes intactes"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as private:
        previous = tempfile.tempdir
        try:
            tempfile.tempdir = private
            suite()
        finally:
            tempfile.tempdir = previous
            engine.dispose()
