from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx
import pytest

from app.config import Settings
from app.main import create_app

UPSTREAM = Settings(upstream_url="http://httpbin.test/prefix/")
Gateway = Callable[[httpx.MockTransport], AbstractAsyncContextManager[httpx.AsyncClient]]


@pytest.fixture
def gateway() -> Gateway:
    @asynccontextmanager
    async def start(transport: httpx.MockTransport):
        app = create_app(UPSTREAM, transport=transport)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://gateway.test"
            ) as client,
        ):
            yield client

    return start
