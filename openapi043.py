"""Export the versioned Backend contract for JN administration tracking."""
import json

from fastapi import FastAPI

from app.routers.tracking_analytics043 import router


def contract():
    app = FastAPI(title="Honoua JN Administration – Suivi utilisateurs", version="043.1")
    app.include_router(router, prefix="/tracking")
    document = app.openapi()
    document["components"]["securitySchemes"] = {
        "JNDirectorSession": {
            "type": "http",
            "scheme": "bearer",
            "description": "Session JN existante, role serveur director_jn.",
        }
    }
    for path, methods in document["paths"].items():
        for operation in methods.values():
            if not isinstance(operation, dict):
                continue
            operation["responses"].setdefault("401", {"description": "Session Directeur JN absente ou expirée"})
            operation["responses"].setdefault("403", {"description": "Rôle Directeur JN requis"})
            if "/events" not in path:
                operation["security"] = [{"JNDirectorSession": []}]
            else:
                operation["description"] = (operation.get("description", "") + " "
                    + "Événement accepté sans compte, session client opaque obligatoire. Le rôle éventuel est déduit de la session serveur.").strip()
    return document


if __name__ == "__main__":
    print(json.dumps(contract(), ensure_ascii=False, indent=2, sort_keys=True))
