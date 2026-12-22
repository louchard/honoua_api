from fastapi.testclient import TestClient

from app.main import app


TRACKING_ORIGIN = "https://honoua-tracking-mvp-004.onrender.com"


def test_tracking_cors_preflight_allows_only_isolated_frontend():
    client = TestClient(app)
    headers = {
        "Origin": TRACKING_ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-partner-id",
    }
    response = client.options("/tracking/partners", headers=headers)

    assert response.status_code in (200, 204)
    assert response.headers["access-control-allow-origin"] == TRACKING_ORIGIN
    assert "*" not in response.headers.get("access-control-allow-origin", "")
    assert "POST" in response.headers.get("access-control-allow-methods", "")


def test_tracking_cors_preflight_rejects_other_origin():
    client = TestClient(app)
    response = client.options(
        "/tracking/partners",
        headers={
            "Origin": "https://example.invalid",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-partner-id",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_tracking_cors_actual_response_is_strict():
    client = TestClient(app)
    allowed = client.get("/tracking/partners", headers={"Origin": TRACKING_ORIGIN})
    rejected = client.get("/tracking/partners", headers={"Origin": "https://example.invalid"})

    assert allowed.status_code in (200, 404, 405, 503)
    assert allowed.headers.get("access-control-allow-origin") == TRACKING_ORIGIN
    assert "*" not in allowed.headers.get("access-control-allow-origin", "")
    assert rejected.status_code in (200, 404, 405, 503)
    assert "access-control-allow-origin" not in rejected.headers
