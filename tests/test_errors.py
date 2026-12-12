import httpx
import pytest

from tests.conftest import Gateway

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (httpx.ConnectError, 502),
        (httpx.RemoteProtocolError, 502),
        (httpx.ConnectTimeout, 504),
        (httpx.ReadTimeout, 504),
        (httpx.PoolTimeout, 504),
    ],
)
@pytest.mark.parametrize("path", ["/get", "/html", "/stream/20"])
async def test_upstream_transport_errors(
    gateway: Gateway, failure: type[httpx.RequestError], expected: int, path: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure("internal network details", request=request)

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get(path)

    assert response.status_code == expected
    assert response.headers["content-type"] == "application/json"
    assert "internal network details" not in response.text


@pytest.mark.parametrize("status", [302, 404, 503])
async def test_non_success_upstream_status(gateway: Gateway, status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status, headers={"Location": "/redirect"}, text="private upstream body"
        )

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get("/get")

    assert response.status_code == 502
    assert response.json() == {"detail": "Upstream returned a non-success status"}


@pytest.mark.parametrize(
    "body",
    [
        b"{broken}",
        b"[]",
        b"null",
        b'{"number": NaN}',
        b'{"nested": [{"value": "\\ud800"}]}',
        b'{"nested": {"\\ud800": "value"}}',
    ],
)
async def test_get_invalid_upstream_json(gateway: Gateway, body: bytes) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get("/get")

    assert response.status_code == 502


async def test_post_upstream_json_with_unpaired_surrogate(gateway: Gateway) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b'{"form":{"key":"\\ud800"},"origin":"upstream"}')

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.post("/post", content=b"null")

    assert response.status_code == 502


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"json": {"sent": True}, "origin": "upstream"},
        {"form": {}, "origin": 42},
        {"form": [], "origin": "upstream"},
        [],
    ],
)
async def test_post_unexpected_upstream_response(gateway: Gateway, payload: object) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.post("/post", json={"ok": True})

    assert response.status_code == 502
    assert response.json()["detail"].startswith("Upstream")


@pytest.mark.parametrize("media_type", [None, "text/plain", "application/json"])
async def test_html_rejects_missing_or_incompatible_media_type(
    gateway: Gateway, media_type: str | None
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        headers = {"Content-Type": media_type} if media_type else {}
        return httpx.Response(200, content=b"<p>so</p>", headers=headers)

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get("/html")

    assert response.status_code == 502
    assert response.json() == {"detail": "Upstream response must be text/html"}


@pytest.mark.parametrize("count", ["-1", "abc", "1.5"])
async def test_stream_invalid_count(gateway: Gateway, count: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid input reached the upstream")

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get(f"/stream/{count}")

    assert response.status_code == 422
