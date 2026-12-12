from typing import cast

import httpx
from anyio import CancelScope, create_task_group
from fastapi.responses import StreamingResponse
from starlette.types import Receive, Scope, Send


async def close_upstream(response: httpx.Response) -> None:
    with CancelScope(shield=True):
        await response.aclose()


class UpstreamStream(StreamingResponse):
    def __init__(self, upstream: httpx.Response) -> None:
        self.upstream = upstream
        headers = {}
        connection_tokens = {
            token.strip().lower() for token in upstream.headers.get("connection", "").split(",")
        }
        if "content-encoding" in upstream.headers and "content-encoding" not in connection_tokens:
            headers["Content-Encoding"] = upstream.headers["content-encoding"]

        # Own closure outside iteration so cancellation cannot interrupt HTTPX's automatic close.
        super().__init__(
            cast(httpx.AsyncByteStream, upstream.stream),
            headers=headers,
            media_type="application/octet-stream",
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            # Watch ASGI disconnects even while a stalled upstream is producing no bytes.
            async with create_task_group() as group:

                async def watch_disconnect() -> None:
                    await self.listen_for_disconnect(receive)
                    group.cancel_scope.cancel()

                group.start_soon(watch_disconnect)
                try:
                    await self.stream_response(send)
                finally:
                    group.cancel_scope.cancel()
        finally:
            await close_upstream(self.upstream)
