import json
import re
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, ValidationError

from app.json_values import json_chunks
from app.schemas import GetResponse, PostResponse
from app.streaming import UpstreamStream
from app.upstream import json_object, reject_json_constant, require_success, upstream_errors

router = APIRouter()


async def upstream_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.upstream


Upstream = Annotated[httpx.AsyncClient, Depends(upstream_client)]


def validated_json(data: dict[str, object], model: type[BaseModel]) -> Response:
    try:
        validated = model.model_validate(data)
        content = "".join(json_chunks(dict(validated))).encode()
    except (ValidationError, UnicodeError, RecursionError) as exc:
        raise HTTPException(502, "Upstream JSON has an unexpected structure") from exc
    return Response(content, media_type="application/json")


@router.get("/get", response_model=GetResponse)
async def get_json(request: Request, client: Upstream) -> Response:
    # Preserve duplicate keys, their order, and percent-encoded values as received.
    url = client.base_url.join("get").copy_with(query=request.scope["query_string"])
    with upstream_errors():
        response = await client.get(url)
    require_success(response)
    data = json_object(response)
    data["patched"] = True
    return validated_json(data, GetResponse)


@router.post(
    "/post",
    response_model=PostResponse,
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": {}}}}
    },
)
async def post_json(request: Request, client: Upstream) -> Response:
    body = await request.body()
    try:
        json.loads(body, parse_constant=reject_json_constant, parse_int=str, parse_float=str)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400, "Request body must be valid JSON") from exc

    with upstream_errors():
        response = await client.post(
            "post", content=body, headers={"Content-Type": "application/json"}
        )
    require_success(response)
    return validated_json(json_object(response), PostResponse)


@router.get("/html", response_class=HTMLResponse)
async def get_html(client: Upstream) -> HTMLResponse:
    with upstream_errors():
        response = await client.get("html")
    require_success(response)
    media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "text/html":
        raise HTTPException(502, "Upstream response must be text/html")
    return HTMLResponse(re.sub(r"\bso\b", "#so#", response.text))


@router.get(
    "/stream/{n}",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def stream_bytes(n: Annotated[int, Path(ge=0)], client: Upstream) -> UpstreamStream:
    request = client.build_request(
        "GET", f"stream-bytes/{n}", headers={"Accept-Encoding": "identity"}
    )
    return UpstreamStream(client, request)
