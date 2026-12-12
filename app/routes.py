import json
import re
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import ValidationError

from app.schemas import GetResponse, PostResponse
from app.streaming import UpstreamStream, close_upstream
from app.upstream import json_object, reject_json_constant, require_success, upstream_errors

router = APIRouter()


async def upstream_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.upstream


Upstream = Annotated[httpx.AsyncClient, Depends(upstream_client)]


@router.get("/get")
async def get_json(request: Request, client: Upstream) -> GetResponse:
    # Preserve duplicate keys, their order, and percent-encoded values as received.
    url = client.base_url.join("get").copy_with(query=request.scope["query_string"])
    with upstream_errors():
        response = await client.get(url)
    require_success(response)
    data = json_object(response)
    data["patched"] = True
    try:
        return GetResponse.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(502, "Upstream JSON has an unexpected structure") from exc


@router.post(
    "/post",
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}}
    },
)
async def post_json(request: Request, client: Upstream) -> PostResponse:
    body = await request.body()
    try:
        json.loads(body, parse_constant=reject_json_constant)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400, "Request body must be valid JSON") from exc

    with upstream_errors():
        response = await client.post(
            "post", content=body, headers={"Content-Type": "application/json"}
        )
    require_success(response)
    try:
        return PostResponse.model_validate(json_object(response))
    except ValidationError as exc:
        raise HTTPException(502, "Upstream JSON has an unexpected structure") from exc


@router.get("/html", response_class=HTMLResponse)
async def get_html(client: Upstream) -> HTMLResponse:
    with upstream_errors():
        response = await client.get("html")
    require_success(response)
    return HTMLResponse(re.sub(r"\bso\b", "#so#", response.text))


@router.get(
    "/stream/{n}",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def stream_bytes(n: Annotated[int, Path(ge=0)], client: Upstream) -> StreamingResponse:
    request = client.build_request(
        "GET", f"stream-bytes/{n}", headers={"Accept-Encoding": "identity"}
    )
    with upstream_errors():
        response = await client.send(request, stream=True)
    try:
        require_success(response)
        return UpstreamStream(response)
    except BaseException:
        await close_upstream(response)
        raise
