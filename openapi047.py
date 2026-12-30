"""Export the versioned JN assertion 047 contract."""
import json

from fastapi import FastAPI

from app.routers.tracking_analytics043 import router


def contract():
    app = FastAPI(title="Honoua JN Administration – Assertion Directeur JN", version="047.1")
    app.include_router(router, prefix="/tracking")
    document = app.openapi()
    document["components"]["securitySchemes"] = {
        "JNExistingAuthorization": {
            "type": "http",
            "scheme": "bearer",
            "description": "Authorization du login JN existant, assertion HMAC-SHA256 relayée au Backend Tracking.",
        }
    }
    for path, methods in document["paths"].items():
        for operation in methods.values():
            if not isinstance(operation, dict):
                continue
            operation.setdefault("responses", {})["401"] = {"description": "Authorization absente, expirée, falsifiée ou assertion incomplète"}
            operation["responses"]["403"] = {"description": "Rôle Directeur JN requis"}
            if "/events" not in path:
                operation["security"] = [{"JNExistingAuthorization": []}]
    document["info"]["description"] = "Pont isolé 047 : issuer JN explicite, audience honoua-tracking-admin, aucune création de compte."
    return document


if __name__ == "__main__":
    print(json.dumps(contract(), ensure_ascii=False, indent=2, sort_keys=True))

