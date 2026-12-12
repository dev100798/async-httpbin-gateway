import json
from typing import Annotated, NoReturn

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from app.schemas import GetResponse, PostResponse
from app.upstream import json_object, require_success, upstream_errors

router = APIRouter()


def upstream_client(request: Request) -> httpx.AsyncClient:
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


def reject_json_constant(value: str) -> NoReturn:
    raise ValueError(f"Invalid JSON constant: {value}")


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
