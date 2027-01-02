"""Build the isolated public app. No fallback to a production business API."""
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PAGES = ("index.html", "eco-select.html", "scan-impact.html", "suivi-co2.html")
PATH = "/tracking/admin/analytics/events"
TRACKING = "https://honoua-tracking-mvp-api.onrender.com"


def build(dest: Path, endpoint: str, static=ROOT / "app/static"):
    origin = endpoint.removesuffix(PATH)
    if endpoint and (not endpoint.endswith(PATH) or not (
        origin == TRACKING or re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", origin)
    )):
        raise ValueError("Cible Analytics de recette invalide")
    if endpoint:
        urlsplit(origin).port  # reject out-of-range ports
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise FileExistsError("Un répertoire de sortie vide est requis")
    for folder in ("css", "vendor", "js"):
        shutil.copytree(static / folder, dest / folder)
    for name in ("favicon.ico", "favicon.svg"):
        shutil.copyfile(static / name, dest / name)
    # Only the published copy uses same-origin /api (isolated reverse proxy).
    cart = dest / "js/cart-sync.js"
    original = cart.read_text()
    if original.count("https://api.honoua.com/api/") != 1:
        raise ValueError("Vérifier la cible du panier")
    cart.write_text(original.replace("https://api.honoua.com/api/", "/api/"))
    (dest / "js/recipe059.js").write_text(
        "window.HONOUA_API_BASE_OVERRIDE = location.origin;\n"
        "window.HONOUA_TELEMETRY_URL = " + json.dumps(endpoint) + ";\n"
    )
    policy = ("default-src 'self'; connect-src 'self' " + (endpoint or "") +
              "; img-src 'self' data: blob:; media-src 'self' blob:; "
              "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
              "base-uri 'none'; form-action 'self'; object-src 'none'")
    for page in PAGES:
        html = (static / page).read_text()
        if html.count("<head>") != 1 or html.count("js/honoua-core.js") != 1:
            raise ValueError("Point de chargement manquant")
        html = html.replace('<head>', '<head>\n<meta name="referrer" content="no-referrer">\n'
                            '<meta http-equiv="Content-Security-Policy" content="' + policy + '">\n'
                            '<script src="/js/recipe059.js"></script>', 1)
        html = html.replace('content="https://api.honoua.com"', 'content=""')
        (dest / page).write_text(html)


if __name__ == "__main__":
    build(ROOT / "dist059", os.environ.get("HONOUA_TELEMETRY_URL", "").strip())
