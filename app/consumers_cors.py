"""CORS strict for the anonymous consumer history only."""
from starlette.middleware.cors import CORSMiddleware

CONSUMER_ORIGIN = "https://honoua-front.onrender.com"
TRACKING_ORIGIN = "https://honoua-tracking-mvp-004.onrender.com"
CONSUMER_PATHS = {
    "/api/cart/history",
    "/api/anonymous-sessions",
    "/api/anonymous-sessions/current",
}


def configured_origin(value: str) -> list[str]:
    return [CONSUMER_ORIGIN] if value.strip() == CONSUMER_ORIGIN else []


class ConsumerScopedCORS:
    def __init__(self, app, *, legacy_origins, consumer_origins):
        self.consumer = CORSMiddleware(
            app, allow_origins=consumer_origins, allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Accept", "Authorization", "Content-Type", "Idempotency-Key"],
        )
        self.product = CORSMiddleware(
            app, allow_origins=consumer_origins, allow_credentials=False,
            allow_methods=["GET"], allow_headers=["Accept"],
        )
        self.tracking = CORSMiddleware(
            app, allow_origins=[TRACKING_ORIGIN], allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=[
                "Accept",
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "X-Partner-Id",
            ],
        )
        self.legacy = CORSMiddleware(
            app, allow_origins=legacy_origins, allow_credentials=True,
            allow_methods=["*"], allow_headers=["*"],
        )

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").rstrip("/")
        if scope["type"] == "http" and (
            path == "/tracking" or path.startswith("/tracking/")
        ):
            await self.tracking(scope, receive, send)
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
