import pytest


@pytest.mark.asyncio
async def test_cors_allows_frontend_on_loopback_ip(test_client):
    origin = "http://127.0.0.1:8080"
    response = await test_client.options(
        "/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
