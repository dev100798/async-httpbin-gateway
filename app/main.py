from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.config import Settings
from app.routes import router


def create_app(
    settings: Settings | None = None, *, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        config = settings or Settings.from_environment()
        async with httpx.AsyncClient(
            base_url=str(config.upstream_url),
            timeout=httpx.Timeout(connect=3.0, read=10.0, write=10.0, pool=3.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
            trust_env=False,
            transport=transport,
        ) as upstream:
            application.state.upstream = upstream
            yield

    application = FastAPI(title="Async httpbin gateway", lifespan=lifespan)
    application.include_router(router)
    return application


app = create_app()
