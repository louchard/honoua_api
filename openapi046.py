"""Export the versioned Auth Bridge 046 contract."""
import json

from fastapi import FastAPI

from app.routers.tracking_analytics043 import router


def contract():
    app = FastAPI(title="Honoua JN Administration – Pont d’authentification", version="046.1")
    app.include_router(router, prefix="/tracking")
    document = app.openapi()
    document["components"]["securitySchemes"] = {
        "JNExistingSession": {
            "type": "http",
            "scheme": "bearer",
            "description": "Authorization issuée par le login JN existant, relayée au Backend Tracking.",
        }
    }
    for path, methods in document["paths"].items():
        for operation in methods.values():
            if not isinstance(operation, dict):
                continue
            operation.setdefault("responses", {})["401"] = {"description": "Session ou assertion absente, expirée ou invalide"}
            operation["responses"]["403"] = {"description": "Rôle Directeur JN requis"}
            if "/events" not in path:
                operation["security"] = [{"JNExistingSession": []}]
    return document


if __name__ == "__main__":
    print(json.dumps(contract(), ensure_ascii=False, indent=2, sort_keys=True))
