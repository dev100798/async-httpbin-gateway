import gzip
import json

import httpx
import pytest
from pydantic import JsonValue

from tests.conftest import Gateway

pytestmark = pytest.mark.asyncio


async def test_get_preserves_fields_and_query(gateway: Gateway) -> None:
    query = "q=two+words&x=&q=%2B%26&flag&accent=%C3%A9"
    upstream = {"patched": False, "headers": {"X-Foo": ["bar", 2]}, "extra": None}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/prefix/get"
        assert request.url.query == query.encode()
        return httpx.Response(200, json=upstream)

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get(f"/get?{query}")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {**upstream, "patched": True}


@pytest.mark.parametrize("value", [{"nested": [42, None]}, [1, "x"], "hello", 42, 1.5, True, None])
async def test_post_forwards_every_json_type(gateway: Gateway, value: JsonValue) -> None:
    payload = json.dumps(value).encode()
    expected = {"form": {}, "origin": "172.20.0.3"}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/prefix/post"
        assert request.headers["content-type"] == "application/json"
        assert request.content == payload
        return httpx.Response(200, json={**expected, "json": value, "url": "upstream"})

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.post("/post", content=payload)

    assert response.status_code == 200
    assert response.json() == expected


async def test_post_preserves_actual_form(gateway: Gateway) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"form": {"key": ["value"]}, "origin": "upstream"})

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.post("/post", json={})

    assert response.status_code == 200
    assert response.json() == {"form": {"key": ["value"]}, "origin": "upstream"}


@pytest.mark.parametrize("body", [b"", b"{broken}", b"NaN", b"true false", b'"\xff"'])
async def test_post_rejects_invalid_json(gateway: Gateway, body: bytes) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid input reached the upstream")

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.post("/post", content=body)

    assert response.status_code == 400
    assert response.json() == {"detail": "Request body must be valid JSON"}


async def test_html_replaces_only_standalone_lowercase_word(gateway: Gateway) -> None:
    html = "<p>so, (so)! some also person so_so So éso soé café.</p>"
    expected = "<p>#so#, (#so#)! some also person so_so So éso soé café.</p>"
    compressed = gzip.compress(html.encode("iso-8859-1"))

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/prefix/html"
        return httpx.Response(
            200,
            content=compressed,
            headers={
                "Content-Type": "text/html; charset=iso-8859-1",
                "Content-Encoding": "gzip",
                "Connection": "X-Hop",
                "X-Hop": "discard",
            },
        )

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get("/html")

    assert response.status_code == 200
    assert response.text == expected
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["content-length"] == str(len(expected.encode()))
    assert "content-encoding" not in response.headers
    assert "x-hop" not in response.headers
