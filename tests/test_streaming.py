import asyncio
import gzip
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import httpx
import pytest
from starlette.types import Message, Scope

from app.main import create_app
from tests.conftest import UPSTREAM, Gateway

pytestmark = pytest.mark.asyncio


class ControlledStream(httpx.AsyncByteStream):
    def __init__(self, *, wait: bool = False, fail: bool = False) -> None:
        self.wait = wait
        self.fail = fail
        self.started = asyncio.Event()
        self.finish = asyncio.Event()
        self.exhausted = asyncio.Event()
        self.close_count = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        self.started.set()
        yield b"\x00\xfffirst"
        if self.wait:
            await self.finish.wait()
        if self.fail:
            raise httpx.ReadError("upstream interrupted")
        yield b"second\x80"
        self.exhausted.set()

    async def aclose(self) -> None:
        await asyncio.sleep(0)
        self.close_count += 1


@asynccontextmanager
async def stream_exchange(
    stream: ControlledStream,
    *,
    block_headers: bool = False,
    pending_headers: asyncio.Event | None = None,
):
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/prefix/stream-bytes/13"
        assert request.headers["accept-encoding"] == "identity"
        if pending_headers is not None:
            pending_headers.set()
            await asyncio.Future()
        return httpx.Response(
            200,
            stream=stream,
            headers={"Connection": "X-Hop", "X-Hop": "discard", "Content-Length": "14"},
        )

    app = create_app(UPSTREAM, transport=httpx.MockTransport(handler))
    incoming: asyncio.Queue[Message] = asyncio.Queue()
    outgoing: asyncio.Queue[Message] = asyncio.Queue()
    incoming.put_nowait({"type": "http.request", "body": b"", "more_body": False})
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/stream/13",
        "query_string": b"",
        "headers": [],
    }

    async def send(message: Message) -> None:
        outgoing.put_nowait(message)
        if block_headers and message["type"] == "http.response.start":
            await asyncio.Future()

    async with asyncio.timeout(3), app.router.lifespan_context(app):
        task = asyncio.create_task(app(scope, incoming.get, send))
        try:
            yield incoming, outgoing, task
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task


async def test_stream_delivers_first_chunk_before_upstream_finishes() -> None:
    stream = ControlledStream(wait=True)
    async with stream_exchange(stream) as (_, outgoing, task):
        start = await outgoing.get()
        assert start["type"] == "http.response.start"
        assert start["status"] == 200
        headers = dict(start["headers"])
        assert headers[b"content-type"] == b"application/octet-stream"
        assert b"connection" not in headers
        assert b"x-hop" not in headers
        assert b"content-length" not in headers

        first = await outgoing.get()
        assert first == {"type": "http.response.body", "body": b"\x00\xfffirst", "more_body": True}
        assert not stream.exhausted.is_set()
        assert stream.close_count == 0
        assert outgoing.empty()

        stream.finish.set()
        second = await outgoing.get()
        assert second == {"type": "http.response.body", "body": b"second\x80", "more_body": True}
        assert await outgoing.get() == {
            "type": "http.response.body",
            "body": b"",
            "more_body": False,
        }
        await task

    assert stream.exhausted.is_set()
    assert stream.close_count == 1


async def test_disconnect_cancels_request_while_upstream_headers_are_pending() -> None:
    stream = ControlledStream()
    pending_headers = asyncio.Event()
    async with stream_exchange(stream, pending_headers=pending_headers) as (
        incoming,
        outgoing,
        task,
    ):
        await pending_headers.wait()
        incoming.put_nowait({"type": "http.disconnect"})
        await task

    assert outgoing.empty()
    assert not stream.started.is_set()


@pytest.mark.parametrize("before_iteration", [True, False])
async def test_disconnect_releases_upstream(before_iteration: bool) -> None:
    stream = ControlledStream(wait=True)
    async with stream_exchange(stream, block_headers=before_iteration) as (
        incoming,
        outgoing,
        task,
    ):
        assert (await outgoing.get())["status"] == 200
        if not before_iteration:
            assert (await outgoing.get())["body"] == b"\x00\xfffirst"
        incoming.put_nowait({"type": "http.disconnect"})
        await task

    assert stream.started.is_set() is not before_iteration
    assert not stream.exhausted.is_set()
    assert stream.close_count == 1
    assert outgoing.empty()


async def test_external_cancellation_releases_upstream_and_propagates() -> None:
    stream = ControlledStream(wait=True)
    async with stream_exchange(stream) as (_, outgoing, task):
        assert (await outgoing.get())["status"] == 200
        assert (await outgoing.get())["more_body"]
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert stream.close_count == 1


async def test_stream_failure_after_headers_aborts_without_final_body() -> None:
    stream = ControlledStream(fail=True)
    async with stream_exchange(stream) as (_, outgoing, task):
        with pytest.RaisesGroup(httpx.ReadError):
            await task
        assert (await outgoing.get())["status"] == 200
        assert (await outgoing.get())["more_body"]
        assert outgoing.empty()

    assert stream.close_count == 1


async def test_stream_failure_before_headers_returns_502_and_closes(gateway: Gateway) -> None:
    stream = ControlledStream()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, stream=stream)

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get("/stream/13")

    assert response.status_code == 502
    assert response.json() == {"detail": "Upstream returned a non-success status"}
    assert not stream.started.is_set()
    assert stream.close_count == 1


async def test_stream_rejects_connection_nominated_encoding_and_closes(gateway: Gateway) -> None:
    stream = ControlledStream()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=stream,
            headers=[
                ("Connection", "keep-alive"),
                ("Connection", "X-Hop, CoNtEnT-EnCoDiNg"),
                ("Content-Encoding", "gzip"),
            ],
        )

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get("/stream/13")

    assert response.status_code == 502
    assert response.json() == {"detail": "Upstream Connection header nominates Content-Encoding"}
    assert "content-encoding" not in response.headers
    assert not stream.started.is_set()
    assert stream.close_count == 1


async def test_stream_preserves_valid_content_encoding(gateway: Gateway) -> None:
    payload = b"\x00\xfffirstsecond\x80"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=httpx.ByteStream(gzip.compress(payload)),
            headers={"Content-Encoding": "gzip", "Connection": "X-Hop", "X-Hop": "discard"},
        )

    async with gateway(httpx.MockTransport(handler)) as client:
        response = await client.get("/stream/14")

    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    assert "x-hop" not in response.headers
    assert response.content == payload
