"""Export just the 039 registration contract, without running app.main."""

import json

from fastapi import FastAPI

from app.routers.tracking_registration import router


def contract():
    app = FastAPI(title="Honoua Tracking – Inscription partenaire", version="039.1")
    app.include_router(router, prefix="/tracking")
    doc = app.openapi()
    components = doc["components"]
    components["securitySchemes"] = {
        "TrackingSession": {
            "type": "http",
            "scheme": "bearer",
            "description": "Session obtenue par POST /tracking/phase4/sessions.",
        }
    }
    for name in ("HTTPValidationError", "ValidationError"):
        components["schemas"].pop(name, None)
    components["schemas"]["Failure"] = {
        "type": "object",
        "required": ["detail"],
        "properties": {"detail": {"type": "string"}},
    }
    for path, methods in doc["paths"].items():
        for op in methods.values():
            errors = {403: "Accès refusé", 503: "Service indisponible"}
            if "/profile" in path:
                op["security"] = [{"TrackingSession": []}]
                errors[401] = "Session absente, expirée ou révoquée"
            if "/profile" in path or "/public/" in path:
                errors[404] = "Profil absent ou non visible"
            if "requestBody" in op:
                errors[409] = "Conflit de données, de version ou invitation consommée"
            if "422" in op["responses"]:
                errors[422] = "Données invalides"
            for code, description in errors.items():
                op["responses"][str(code)] = {
                    "description": description,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/Failure"}
                        }
                    },
                }
    return doc


if __name__ == "__main__":
    print(json.dumps(contract(), ensure_ascii=False, indent=2, sort_keys=True))
