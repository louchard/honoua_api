"""CORS strict for the anonymous consumer history only."""
from starlette.middleware.cors import CORSMiddleware
from app.analytics_origins059 import COLLECT, collection_cors

CONSUMER_ORIGIN = "https://honoua-front.onrender.com"
CONSUMER_PATHS = {
    "/api/cart/history",
    "/api/anonymous-sessions",
    "/api/anonymous-sessions/current",
}


def configured_origin(value: str) -> list[str]:
    return [CONSUMER_ORIGIN] if value.strip() == CONSUMER_ORIGIN else []


class ConsumerScopedCORS:
    def __init__(self, app, *, legacy_origins, consumer_origins):
        self.app = app
        self.consumer = CORSMiddleware(
            app, allow_origins=consumer_origins, allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Accept", "Authorization", "Content-Type", "Idempotency-Key"],
        )
        self.product = CORSMiddleware(
            app, allow_origins=consumer_origins, allow_credentials=False,
            allow_methods=["GET"], allow_headers=["Accept"],
        )
        self.legacy = CORSMiddleware(
            app, allow_origins=legacy_origins, allow_credentials=True,
            allow_methods=["*"], allow_headers=["*"],
        )

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").rstrip("/")
        if scope["type"] == "http" and path == COLLECT:
            await collection_cors(self.app, scope, receive, send)
        elif scope["type"] == "http" and path in CONSUMER_PATHS:
            await self.consumer(scope, receive, send)
        elif (scope["type"] == "http" and path.startswith("/api/v1/co2/product/")
              and "/" not in path.removeprefix("/api/v1/co2/product/")
              and (b"origin", CONSUMER_ORIGIN.encode()) in scope["headers"]):
            # Allow the exact consumer frontend to read product CO2, while
            # leaving all previously configured origins/other routes intact.
            await self.product(scope, receive, send)
        else:
            await self.legacy(scope, receive, send)
