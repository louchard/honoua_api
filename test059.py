"""059 — isolated Chromium → Uvicorn → PostgreSQL, no intercepted responses."""
import csv
import hashlib
import hmac
import io
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from pathlib import Path
from zipfile import ZipFile

import httpx
import pgserver
import uvicorn
from playwright.sync_api import sync_playwright
from sqlalchemy import URL, create_engine, text
from starlette.staticfiles import StaticFiles

from build059 import build, PATH, ROOT

A07 = "562f5e3814b028b8cd482423983598f7dd77b61b"
BASE = PATH.removesuffix("/events")
EAN = "2000000000008"
DB = "honoua_tracking_mvp_postgres"
HOST = "127.0.0.1"
APP = "https://app.honoua.com"
M9 = "https://honoua-m9-frontend.onrender.com"
M015 = "https://honoua-m015-frontend.onrender.com"
REAL_EVENTS = "tracking_analytics_043.events"


def check(title):
    print("PASS |", title, flush=True)


def bind():
    sock = socket.socket()
    sock.bind((HOST, 0))
    return sock


@contextmanager
def database(root):
    binary = Path(pgserver.__file__).parent / "pginstall/bin"
    with bind() as sock:
        port = sock.getsockname()[1]
    pw = secrets.token_hex(24)
    subprocess.run([binary/"initdb", "-D", root/"db", "-U", "qa", "-A", "scram-sha-256",
                    "--pwfile=/dev/stdin", "--locale=C", "-E", "UTF8"],
                   input=(pw+"\n").encode(), check=True, stdout=subprocess.DEVNULL)
    ctl = [binary/"pg_ctl", "-D", root/"db"]
    subprocess.run(ctl+["-l", root/"log", "-o",
                        f"-h {HOST} -p {port} -c unix_socket_directories=''", "start"],
                   check=True, stdout=subprocess.DEVNULL)
    try:
        url = URL.create("postgresql+psycopg2", "qa", pw, HOST, port, "postgres")
        start = create_engine(url, hide_parameters=True, isolation_level="AUTOCOMMIT")
        with start.connect() as conn:
            conn.exec_driver_sql("CREATE DATABASE " + DB)
        start.dispose()
        local = url.set(database=DB).render_as_string(hide_password=False)
        os.environ.update(DATABASE_URL=local, HONOUA_DB_URL=local,
                          HONOUA_JWT_SECRET=secrets.token_urlsafe(48),
                          TRACKING_ANALYTICS_PEPPER=secrets.token_urlsafe(48),
                          TRACKING_JN_BRIDGE_SECRET=secrets.token_urlsafe(48),
                          TRACKING_JN_BRIDGE_ISSUER="qa-059")
        from app.main import app, engine, ProductDB, SessionLocal
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            assert conn.scalar(text("select current_database()")) == DB
            check("PostgreSQL " + conn.exec_driver_sql("show server_version").scalar().split()[0] + " sur boucle locale")
            for name in ("db/migrations/A01_anonymous_cart_identity_up.sql", "migration043.sql"):
                conn.exec_driver_sql((ROOT/name).read_text(encoding="utf-8-sig"))
            # One old row before 056. Exclude it from current dashboard results by date.
            conn.exec_driver_sql(f"""INSERT INTO {REAL_EVENTS}
                (dedupe_key, fingerprint, session_key, visitor_key, event_type, page, device,
                 browser, role, journey, occurred_at) VALUES (repeat('1',64),repeat('2',64),repeat('3',64),
                 repeat('4',64),'page_view','home','desktop','Firefox','anonymous','shopping','2000-01-01')""")
            sql = (ROOT/"migration056.sql").read_text()
            conn.exec_driver_sql(sql)
            conn.exec_driver_sql(sql)
            conn.exec_driver_sql((ROOT/"verify059.sql").read_text(), execution_options={"no_parameters": True})
            assert conn.exec_driver_sql(f"select surface from {REAL_EVENTS}").scalar_one() == "unknown"
            assert conn.exec_driver_sql("select to_regclass('tracking_analytics_043.events_surface_056_idx')").scalar()
        check("Migration 056 appliquée deux fois, ligne 043 conservée, surface et index vérifiés")
        from app.routers import tracking_accounts as accounts
        with SessionLocal.begin() as s:
            s.add(ProductDB(ean13_clean=EAN, product_name="Fruit QA 059", category="QA",
                            carbon_product_kgco2e=0.25, carbon_pack_kgco2e=0.01,
                            net_weight_kg=0.5, origin_country="FR"))
            partner, p_pw = accounts.provision(s, "store", "QA 059")
            director, d_pw = accounts.provision(s, "director_jn", "Direction QA", store=partner)
            login_data = [(a.id, pw) for a, pw in [(partner, p_pw), (director, d_pw)]]
        yield app, engine, login_data
        engine.dispose()
    finally:
        subprocess.run(ctl+["stop", "-m", "fast"], check=True, stdout=subprocess.DEVNULL)


@contextmanager
def serve(app):
    with bind() as sock:
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False,
                                               log_level="error", log_config=None, proxy_headers=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(500):
                if server.started:
                    break
                time.sleep(.01)
            assert server.started
            yield f"http://{HOST}:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def site(path, app):
    static = StaticFiles(directory=path, html=True)

    async def dispatch(scope, receive, send):
        # Same-origin business routes, real app.main. Telemetry is cross-origin.
        target = app if scope["path"].startswith("/api/") else static
        await target(scope, receive, send)
    return dispatch


def baseline(tmp):
    source = tmp/"reference"
    shutil.copytree(ROOT/"app/static", source)
    core = "app/static/js/honoua-core.js"
    original = (Path(sys.argv[1]).read_bytes() if len(sys.argv) > 1 else
                subprocess.check_output(["git", "show", A07 + ":" + core]))
    assert hashlib.sha1(f"blob {len(original)}\0".encode()+original).hexdigest() == "aa026893fdc2e6a6e3c13fb95d970a30086520a3"
    (source/"js/honoua-core.js").write_bytes(original)
    build(tmp/"a07", "", static=source)


def qr_frame(path):
    # Optical decoder input only. No replacement of scanner, API, or event transport.
    from reportlab.graphics.barcode import qrencoder
    from PIL import Image, ImageDraw
    qr = qrencoder.QRCode(1, qrencoder.QRErrorCorrectLevel.M)
    qr.addData(EAN)
    qr.make()
    image = Image.new("L", (640,480), 235)
    pen = ImageDraw.Draw(image)
    for y, row in enumerate(qr.modules):
        for x, black in enumerate(row):
            if black:
                a, b = 194 + x*12, 114 + y*12
                pen.rectangle((a,b,a+11,b+11), fill=16)
    frame = b"FRAME\n" + image.tobytes() + bytes([128])*(640*480//2)
    path.write_bytes(b"YUV4MPEG2 W640 H480 F10:1 Ip A1:1 C420jpeg\n" + frame*10)


def until(page, condition):
    deadline = time.monotonic()+6
    while not condition():
        assert time.monotonic()<deadline, "Expected browser response missing"
        page.wait_for_timeout(40)


def run_journey(browser, origin, endpoint, enabled):
    context = browser.new_context(service_workers="block")
    page = context.new_page()
    page.set_default_timeout(15000)
    received, remote, errors, history = [], [], [], []

    def record(response):
        req = response.request
        if req.url == endpoint and req.method == "POST":
            assert req.headers.get("content-type") == "application/json"
            if any(req.headers.get(k) for k in ("referer","authorization","cookie")):
                errors.append("sensitive_headers")
            received.append((req.post_data_json, response.status))
        if "/api/cart/history" in req.url:
            history.append((req.method, response.status))
        if not req.url.startswith("http://127.0.0.1:"):
            remote.append(req.resource_type)
    page.on("response", record)
    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
    page.on("dialog", lambda dialog: dialog.dismiss())
    page.goto(origin+"/?utm_source=LinkedIn&utm_campaign=exclude059#private059")
    if enabled:
        until(page,lambda: len(received)>=2)
        assert len(received)==2 and all(r[1]==201 for r in received), [r[1] for r in received]
        assert {r[0]["event_type"] for r in received}=={"session_start","page_view"}
        check("Profil Chromium vierge, session_start et page_view reçus en HTTP 201")
    page.locator('[data-target="scan"]').click()
    page.wait_for_url("**/scan-impact.html")
    if enabled:
        until(page,lambda: len(received)>=4)

    def lookup(code, expected):
        page.fill("#eanInput",code)
        with page.expect_response(lambda r: "/co2/product/" in r.url) as reply:
            page.click("#btnTestEan")
        assert reply.value.status==expected
        page.wait_for_timeout(300)
    lookup("2000000000015",404)
    lookup(EAN,200)
    page.wait_for_selector("#co2Content:not(.hidden)")
    assert "Fruit QA" in page.inner_text("#co2ProductLabel")
    lookup(EAN,200)  # Dismiss the actual duplicate confirmation.
    assert page.evaluate("window.co2Cart.map(i=>i.quantity)")==[1]
    page.click("#co2SummaryInfoBtn")
    page.wait_for_selector("#co2Details:not(.hidden)")
    page.click("#co2-cart-validate-btn")
    page.locator("#sync-status").filter(has_text="Panier enregistré").wait_for()
    page.locator('button[data-page="suivi"]').click()
    page.wait_for_url("**/suivi-co2.html")
    page.wait_for_selector(".co2-cart-history-item")
    assert page.locator(".co2-cart-history-item").count()==1
    page.click("#evo-period-week")
    page.click("#evo-metric-distance")
    page.fill("#household-size-input","2")
    page.click("#household-size-save")
    assert "4000" in "".join(page.inner_text("#budget-total").split())
    values = tuple(page.inner_text("#"+key) for key in
                   ("budget-total","co2-consomme","evo-current-distance","evo-current-co2"))
    assert history.count(("POST",200))==1 and ("GET",200) in history, history
    page.locator('button[data-page="eco"]').click()
    page.wait_for_url("**/eco-select.html")
    lookup(EAN,200)
    assert "Fruit QA" in page.locator("body").inner_text()
    assert not errors and not remote, (errors,remote)
    if not enabled:
        assert not received
    context.close()
    return values, received


def second_visit(browser, origin, endpoint):
    context = browser.new_context(service_workers="block",permissions=["camera"])
    page = context.new_page()
    page.set_default_timeout(7000)
    rows = []
    def collect(response):
        if response.url==endpoint and response.request.method=="POST":
            rows.append((response.request.post_data_json, response.status))
    page.on("response",collect)
    for path in ("/?view=admin", "/index.html#/administration"):
        page.goto(origin+path)
        assert not page.evaluate("!!window.HonouaTelemetry")
    assert not rows
    check("Entrées administration par vue et fragment, zéro requête de collecte")
    page.goto(origin+"/scan-impact.html")
    until(page,lambda: len(rows)>=2)
    assert len(rows)==2 and all(r[1]==201 for r in rows)
    with page.expect_response(lambda r: "/co2/product/" in r.url) as reply:
        page.click("#btnStart")
    assert reply.value.status==200
    page.wait_for_selector("#co2Content:not(.hidden)")
    page.click("#btnReset")
    until(page,lambda: len(rows)>=5)
    assert sum(e["event_type"]=="qr_scan" for e,_ in rows)==1
    check("Lecture ZXing du QR de test sur flux vidéo de laboratoire, détection unique")
    page.fill("#eanInput","123")
    page.goto("about:blank")
    page.wait_for_timeout(500)
    context.close()
    return rows


def snapshot(engine):
    with engine.connect() as conn:
        return list(conn.exec_driver_sql(
            f"SELECT to_jsonb(e) FROM {REAL_EVENTS} e ORDER BY occurred_at,event_id").scalars())


def verify_storage(engine, first, second):
    rows = snapshot(engine)
    assert len(rows)==24 and rows[0]["surface"]=="unknown"
    events = rows[1:]
    key = os.environ["TRACKING_ANALYTICS_PEPPER"].encode()
    def digest(kind,value):
        return hmac.new(key, f"043/{kind}/{value}".encode(), hashlib.sha256).hexdigest()
    assert len({r["session_key"] for r in events})==len({r["visitor_key"] for r in events})==2
    assert len({r["dedupe_key"] for r in events})==23
    assert all(r["surface"]=="app_honoua" and r["browser"]=="Chrome" and r["device"]=="desktop"
               and r["journey"]=="shopping" and r["role"]=="anonymous" for r in events)
    expected = {
        "linkedin": dict(session_start=1,page_view=4,navigation=3,product_search=4,
                         product_view=3,cart_add=1,error=1),
        "direct": dict(session_start=1,page_view=1,qr_scan=1,product_view=1,cart_add=1,abandonment=1),
    }
    dump = json.dumps(events)
    assert not any(t in dump for t in (EAN,"exclude059","private059","@","http:","Mozilla/","127.0.0.1"))
    seen = set()
    for source, captured in [("linkedin",first),("direct",second)]:
        subset = [e for e in events if e["source"]==source]
        counts = Counter(e["event_type"] for e in subset)
        assert counts==expected[source], counts
        assert len(captured)>=len(subset) - (source=="direct")  # pagehide response may outlive the page
        for payload, status in captured:
            assert status==201 and payload["source"]==source
            event_id = payload["client_event_id"]
            assert event_id not in seen
            seen.add(event_id)
            session = digest("session",payload["client_session"])
            visitor = digest("visitor",payload["client_visitor"])
            assert all(e["session_key"]==session and e["visitor_key"]==visitor for e in subset)
            assert any(r["dedupe_key"]==digest("dedupe",session+"/"+event_id) for r in subset)
            assert all(payload[k] not in dump for k in ("client_event_id","client_visitor","client_session"))
            assert not any(t in json.dumps(payload) for t in (EAN,"exclude059","private059","@","http:","Mozilla/"))
            assert not set(payload["data"])-{"error_code"}
        check(source + " | " + ", ".join(f"{k}={v}" for k,v in sorted(counts.items())))
    assert {(e["from_screen"],e["to_screen"]) for e in events if e["event_type"]=="navigation"} == {
        ("home","scan_impact"),("scan_impact","suivi_co2"),("suivi_co2","eco_select")}
    assert [r["data"] for r in events if r["event_type"]=="error"]==[{"error_code":"product_not_found"}]
    if os.getenv("PROOF_DIR_059"):
        # Export only controlled labels and receipt times from the isolated database.
        fields = ("occurred_at","source","surface","event_type","page","from_screen","to_screen","browser","device")
        dest = Path(os.environ["PROOF_DIR_059"])/"Evenements-059.csv"
        with dest.open("w",encoding="utf-8-sig",newline="") as out:
            writer = csv.DictWriter(out,fieldnames=fields,extrasaction="ignore")
            writer.writeheader()
            writer.writerows(events)
    check("Deux sessions et visiteurs distincts, HMAC session, visiteur et déduplication recalculés")
    print("N/A | guidance_start, aucun contrôle de guidage dans les pages publiques A07")


def credentials(client, logins):
    from app.main import SessionLocal
    from app.routers import tracking_accounts as accounts
    from app.jn_auth_issuer050 import JNDirectorContext, issue_assertion
    result = []
    for (account_id,pw),role in zip(logins,("store","director_jn")):
        r = client.post("/tracking/phase1/sessions",json={"account_id":account_id,"password":pw})
        assert r.status_code==201 and r.json()["role"]==role, r.status_code
        auth = {"Authorization":"Bearer "+r.json()["token"]}
        me = client.get("/tracking/phase1/me", headers=auth)
        assert me.status_code==200 and me.json()["role"]==role
        result.append(auth)
    with SessionLocal() as db:
        actor = accounts.current_account(result[1]["Authorization"],db)
        ctx = JNDirectorContext(subject=actor.id,organization_id=actor.organization_id,
            role=actor.role,permissions=tuple(accounts.ROLE_ACTIONS[actor.role]),authenticated=True)
        result.append({"Authorization":"Bearer "+issue_assertion(ctx)})
    return result


def verify_http(client, origin, logins, captured):
    from xml.etree import ElementTree
    partner, local, bridge = credentials(client,logins)
    entry = next(p for p,_ in captured if p["event_type"]=="page_view" and p["page"]=="home")
    def send(status, body=entry, host=origin, auth=None):
        headers = {"Origin":host} if host else {}
        r = client.post(PATH,json=body,headers={**headers,**(auth or {})})
        assert r.status_code==status, (status,r.status_code)
        if status==403 and not auth:
            assert "access-control-allow-origin" not in r.headers
        elif status!=503:
            assert r.headers.get("access-control-allow-origin")==host
        return r
    def preflight(host):
        return client.options(PATH,headers={"Origin":host,"Access-Control-Request-Method":"POST",
                                            "Access-Control-Request-Headers":"content-type"})
    for host in (origin,APP,M9,M015):
        r = preflight(host)
        assert r.status_code==200 and r.headers["access-control-allow-origin"]==host, r.status_code
        assert r.headers["access-control-allow-methods"]=="POST"
        assert "access-control-allow-credentials" not in r.headers
        send(422,dict(entry,surface="jn_m9" if host!=M9 else "jn_m015"),host)
    for denied in ("https://app.honoua.com.invalid","null","https://unlisted.invalid"):
        r = preflight(denied)
        assert r.status_code==403 and "access-control-allow-origin" not in r.headers
        send(403,host=denied)
    send(403,host=None)
    check("OPTIONS sur les quatre origines 200, origine interdite 403, incohérence de surface 422")
    cors_key = "TRACKING_ANALYTICS_ALLOWED_ORIGINS"
    qa_key = "TRACKING_ANALYTICS_APP_RECIPE_ORIGIN"
    previous = os.environ[cors_key]
    qa = "https://recette-059.example.invalid"
    os.environ[qa_key] = os.environ[cors_key] = qa
    try:
        assert preflight(qa).status_code==200
        send(200,host=qa)
        send(403,host=APP)
        send(422,dict(entry,surface="jn_m9"),host=qa)
    finally:
        os.environ[cors_key], os.environ[qa_key] = previous, origin
    check("Recette HTTPS seule, origine autorisée 200 sur rejeu, app publique écartée, autre surface 422")
    for changes in ({"page":"admin"},{"source":"identity"},{"browser":"Mozilla/5.0"},
                    {"data":{"destination":"home"}},{"data":{"email":"fictif@example.invalid"}},
                    {"actor_id":"test"},{"role":"director_jn"},{"surface":"unknown"}):
        send(422,dict(entry,**changes))
    send(422,{"session_id":"obsolete","event":"page_view","page":"home","t":0,"data":{}})
    send(403,auth=local)
    check("Format 057C obsolète, champs privés, rôle injecté et admin rejetés")
    replay = send(200).json()
    assert replay["status"]=="duplicate"
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(r.json()==replay for r in pool.map(lambda _:send(200),range(4)))
    send(409,dict(entry,page="cart"))
    send(409,dict(entry,client_visitor=secrets.token_hex(18)))
    check("Rejeu identique 200 puis quatre rejeux concurrents 200, contenu ou visiteur contradictoire 409")
    def get(path, auth=bridge, **params):
        r = client.get(BASE+path,headers=auth,params=params)
        assert r.status_code==200, (path,r.status_code)
        return r
    assert get("/auth-bridge/me",local).json()["source"]=="tracking_session"
    assert get("/auth-bridge/me").json()=={"source":"jn_existing","role":"director_jn","authenticated":True}
    sid = replay["session_id"]
    for path in ("/auth-bridge/me","/summary","/sessions","/sessions/"+sid,"/errors-abandons",
                 "/export?format=csv","/export?format=xlsx"):
        assert client.get(BASE+path).status_code==401, path
        assert client.get(BASE+path,headers=partner).status_code==403, path
    check("Sessions HTTP réelles locales, assertion signée 050 admise, anonyme 401 et magasin 403 sur 7 lectures")
    for period in ("day","week","month"):
        report = get("/summary",period=period).json()
        values = report["data"]
        assert report["total"]==23 and values["sessions"]==values["visitors_unique"]==2
        assert values["visits"]==sum(p["visits"] for p in values["series"])==5
        assert values["scans_qr"]==1
        assert {o["source"]:o["events"] for o in values["origins"]}=={"linkedin":17,"direct":6}
    for params, count in [({"source":"linkedin"},17),({"surface":"app_honoua"},23),({"device":"desktop"},23),
                          ({"journey":"shopping"},23),({"page":"home"},2),({"source":"direct"},6),
                          ({"device":"mobile"},0),({"journey":"discovery"},0),({"surface":"jn_m9"},0)]:
        report = get("/summary",**params).json()
        assert report["total"]==count and report["state"]==("data" if count else "empty"),params
    sessions = get("/sessions").json()["data"]["sessions"]
    assert sorted(s["events"] for s in sessions)==[6,17]
    for s in sessions:
        detail = get("/sessions/"+s["session_id"]).json()
        assert len(detail["events"])==s["events"]
        assert all(row["source"]==s["source"] for row in detail["events"])
    assert get("/errors-abandons").json()["total"]==2
    check("Directeur, 23 événements, 5 pages vues, 2 sessions, 2 visiteurs, 1 scan, 1 erreur, 1 abandon")
    check("Agrégations jour/semaine/mois, filtres, état vide et deux détails de session conformes")
    csv_body = get("/export",format="csv").content.decode("utf-8-sig")
    csv_rows = list(csv.DictReader(io.StringIO(csv_body)))
    assert len(csv_rows)==23 and {r["session_id"] for r in csv_rows}=={s["session_id"] for s in sessions}
    with ZipFile(io.BytesIO(get("/export",format="xlsx").content)) as book:
        assert book.testzip() is None
        xml = book.read("xl/worksheets/sheet1.xml")
        cells = [[c.text or "" for c in r.iterfind(".//{*}t")] for r in
                 ElementTree.fromstring(xml).iterfind(".//{*}row")]
        assert cells[0]==list(csv_rows[0])
        assert cells[1:]==[list(r.values()) for r in csv_rows]
    assert not any(entry[k] in csv_body for k in ("client_session","client_event_id","client_visitor"))
    check("CSV et XLSX relus, mêmes 23 lignes et colonnes, identifiants client absents")
    return bridge


def panel044(browser,origin,api,web,auth):
    """Mount the unmodified 044 React component with a real, short-lived 050 assertion."""
    root = Path(os.environ["FRONTEND_044"]).resolve()
    modules = Path(os.getenv("NODE_PATH",root/"node_modules")).resolve()
    # Read only the pinned sources. Build to a private, disposable directory.
    expected = {
        "src/TrackingAnalyticsPanel.tsx": "7c6e89c13bbdfadb1547520fbe80311515403bc3",
        "src/api/client.ts": "9569a254bafd5d70e98ddf644ed303282d323970",
        "src/clientPreferences.ts": "d48530435d83be2ca151d66600e77891291d14cc",
        "src/clientMenu.ts": "7ada17c8d5aa57ec9a54bf335c063fe5e48d7255",
        "src/discovery.ts": "e3c012abd0fcd02624c030e3cac703165d012f6e",
        "src/admin.css": "3ceaaeb442484e2c90c713886ee5d65f47b28f1e",
        "src/admin-mobile.css": "8312eca931944b8487467d53afdbae0d29dd0a99",
    }
    for path,sha in expected.items():
        data = (root/path).read_bytes()
        assert hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()==sha, path
    entry = """
      import {createRoot} from 'react-dom/client'
      import {TrackingAnalyticsPanel} from './src/TrackingAnalyticsPanel'
      import './src/admin.css'
      import './src/admin-mobile.css'
      const root = createRoot(document.querySelector('main'))
      window.mount = token => root.render(<TrackingAnalyticsPanel token={token} allowed={true}/>)
    """
    subprocess.run([modules/".bin/esbuild","--loader=tsx","--jsx=automatic","--bundle",
                    "--log-level=error","--define:import.meta.env.VITE_API_BASE_URL="+json.dumps(api),
                    "--outfile="+str(web/"panel.js")],input=entry.encode(),cwd=root,check=True)
    (web/"index.html").write_text('<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="panel.css">'
                                  '<main class="workspace"></main><script src="panel.js"></script>')
    context = browser.new_context(viewport={"width":1350,"height":920},locale="fr-FR",timezone_id="Europe/Paris")
    page = context.new_page()
    page.set_default_timeout(9000)
    calls,failures = [],[]
    def response(r):
        if r.url.endswith(PATH):
            calls.append(r.status)
        if r.status>=400:
            failures.append(r.status)
    page.on("response",response)
    page.goto(origin+"/")
    page.evaluate("token => window.mount(token)",auth["Authorization"].removeprefix("Bearer "))
    metrics = page.locator(".tracking-metrics strong")
    page.locator(".link-button").nth(1).wait_for()
    assert metrics.all_text_contents()==["5","2","2","1"]
    if os.getenv("PROOF_DIR_059"):
        page.screenshot(path=Path(os.environ["PROOF_DIR_059"])/"Tableau-044.png",full_page=True)
    page.get_by_label("Source").fill("linkedin")
    until(page,lambda: metrics.all_text_contents()==["4","1","1","0"])
    assert page.locator(".link-button").count()==1
    page.locator(".link-button").click()
    page.get_by_role("dialog").wait_for()
    assert page.locator('[role="dialog"] tbody tr').count()==17
    page.get_by_text("Fermer",exact=True).click()
    for name in ("CSV","Excel"):
        with page.expect_download() as grab:
            page.get_by_text(name,exact=True).click()
        path = grab.value.path()
        if name=="CSV":
            assert len(list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig")))))==17
        else:
            with ZipFile(path) as book:
                assert book.testzip() is None and book.read("xl/worksheets/sheet1.xml").count(b"<row>")==18
    assert not calls and not failures, (calls,failures)
    context.close()
    check("Panneau React 044 réel via CORS, 5/2/2/1, filtre LinkedIn, détail et deux téléchargements de 17 lignes")



def rollback(client,browser,tmp,app,origin,engine,entry):
    before = snapshot(engine)
    assert len(before)==24
    build(tmp/"off","")
    with serve(site(tmp/"off",app)) as disabled:
        context = browser.new_context()
        calls = []
        context.on("request", lambda r: calls.append(1) if r.url.endswith(PATH) else None)
        page = context.new_page()
        page.goto(disabled)
        page.locator('[data-target="scan"]').click()
        page.wait_for_url("**/scan-impact.html")
        assert not calls and not page.evaluate("!!window.HonouaTelemetry")
        context.close()
    key = "TRACKING_ANALYTICS_ALLOWED_ORIGINS"
    for invalid in ("*",APP,origin+"/","http://example.invalid",origin+"?private=1"):
        os.environ["TRACKING_ANALYTICS_APP_RECIPE_ORIGIN"]=invalid
        os.environ[key]=",".join([APP,M9,M015,invalid])
        assert client.post(PATH,json=entry,headers={"Origin":origin}).status_code==503
    os.environ.pop("TRACKING_ANALYTICS_APP_RECIPE_ORIGIN")
    os.environ[key]=",".join([APP,M9,M015])
    assert client.post(PATH,json=entry,headers={"Origin":origin}).status_code==403
    assert snapshot(engine)==before
    check("Collecte désactivée, mauvaise configuration refusée, origine retirée 403, 24 lignes inchangées")


def main():
    logging.disable(logging.CRITICAL)
    if not __debug__ or Path.cwd()!=ROOT:
        raise SystemExit("Exécuter sans -O depuis la racine du dépôt")
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="honoua059-")))
        web = tmp/"admin"
        web.mkdir()
        admin = stack.enter_context(serve(StaticFiles(directory=web,html=True)))
        os.environ["HONOUA_ALLOWED_ORIGINS"] = admin
        app, engine, logins = stack.enter_context(database(tmp))
        wire, statuses = [], []
        async def observed(scope, receive, send):
            if scope["path"] == PATH:
                headers = dict(scope["headers"])
                wire.append((scope["method"], any(headers.get(k) for k in (b"referer",b"authorization",b"cookie"))))
            async def monitor(message):
                if scope["path"] == PATH and message["type"]=="http.response.start":
                    statuses.append((scope["method"], message["status"]))
                await send(message)
            await app(scope,receive,monitor)
        api = stack.enter_context(serve(observed))
        endpoint = api + PATH
        # Offline build check only. Never serve a page with the external endpoint during tests.
        from build059 import TRACKING, PAGES
        static = tmp/"check-only"
        build(static, TRACKING+PATH)
        assert TRACKING+PATH in (static/"js/recipe059.js").read_text()
        for name in PAGES:
            html = (static/name).read_text()
            assert html.index("recipe059.js") < html.index("honoua-core.js")
            assert "connect-src 'self' "+TRACKING+PATH+";" in html
        assert "https://api.honoua.com" not in (static/"js/cart-sync.js").read_text()
        check("Build de recette contrôlé hors ligne, configuration préalable sur les quatre écrans")
        baseline(tmp)
        build(tmp/"dist",endpoint)
        ref = stack.enter_context(serve(site(tmp/"a07",app)))
        front = stack.enter_context(serve(site(tmp/"dist",app)))
        os.environ.update(TRACKING_ANALYTICS_ALLOWED_ORIGINS=",".join([APP,M9,M015,front]),
                          TRACKING_ANALYTICS_APP_RECIPE_ORIGIN=front)
        qr_frame(tmp/"code.y4m")
        playwright = stack.enter_context(sync_playwright())
        def launch(video=False):
            args = ["--disable-background-networking","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]
            if video:
                args += ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                         "--use-file-for-fake-video-capture="+str(tmp/"code.y4m")]
            process = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE"), args=args)
            stack.callback(process.close)
            return process
        browser = launch()
        print("Chromium",browser.version, flush=True)
        candidate, captured = run_journey(browser,front,endpoint,True)
        second = second_visit(launch(video=True),front,endpoint)
        reference, _ = run_journey(browser,ref,endpoint,False)
        check("Témoin A07, ScanImpact, panier, historique, préférences et EcoSelect")
        assert reference==candidate
        assert ("OPTIONS",False) in wire and all(not sensitive for _,sensitive in wire), Counter(wire)
        check("Non-régression A07, mêmes données affichées, refus du second ajout, un reçu par visite")
        assert Counter(s for m,s in statuses if m=="POST")=={201:23}, Counter(statuses)
        check("23 POST navigateur en HTTP 201, aucun en-tête Cookie, Authorization ou Referer de collecte")
        verify_storage(engine,captured,second)
        with httpx.Client(base_url=api,trust_env=False) as client:
            bridge = verify_http(client,front,logins,captured)
            if os.getenv("FRONTEND_044"):
                before_panel = len(wire)
                panel044(browser,admin,api,web,bridge)
                assert len(wire)==before_panel
                check("Aucun appel Analytics events depuis le panneau Directeur")
            else:
                print("NON EXÉCUTÉ | Panneau React 044, fournir FRONTEND_044")
            rollback(client,browser,tmp,app,front,engine,captured[0][0])


if __name__ == "__main__":
    main()
