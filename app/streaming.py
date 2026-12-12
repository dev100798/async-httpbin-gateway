from typing import cast

import httpx
from anyio import CancelScope, create_task_group
from fastapi import HTTPException
from fastapi.responses import Response, StreamingResponse
from starlette.types import Receive, Scope, Send

from app.upstream import require_success, upstream_errors


def stream_response(upstream: httpx.Response) -> StreamingResponse:
    headers = {}
    if "content-encoding" in upstream.headers:
        connection_tokens = {
            token.strip().lower() for token in upstream.headers.get("connection", "").split(",")
        }
        if "content-encoding" in connection_tokens:
            raise HTTPException(502, "Upstream Connection header nominates Content-Encoding")
        headers["Content-Encoding"] = upstream.headers["content-encoding"]

    # Own closure outside iteration so cancellation cannot interrupt HTTPX's automatic close.
    return StreamingResponse(
        cast(httpx.AsyncByteStream, upstream.stream),
        headers=headers,
        media_type="application/octet-stream",
    )


class UpstreamStream(Response):
    def __init__(self, client: httpx.AsyncClient, request: httpx.Request) -> None:
        super().__init__(media_type="application/octet-stream")
        self.client = client
        self.request = request

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        upstream = None
        upstream_failure = None
        try:
            async with create_task_group() as group:

                async def watch_disconnect() -> None:
                    while (await receive())["type"] != "http.disconnect":
                        pass
                    group.cancel_scope.cancel()

                group.start_soon(watch_disconnect)
                try:
                    with upstream_errors():
                        upstream = await self.client.send(self.request, stream=True)
                    require_success(upstream)
                    response = stream_response(upstream)
                except HTTPException as exc:
                    # Raise outside the task group so FastAPI receives a plain HTTPException.
                    upstream_failure = exc
                else:
                    await response.stream_response(send)
                finally:
                    group.cancel_scope.cancel()
        finally:
            if upstream is not None:
                with CancelScope(shield=True):
                    await upstream.aclose()
        if upstream_failure is not None:
            raise upstream_failure
