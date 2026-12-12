from contextlib import contextmanager
from typing import Any

import httpx
from fastapi import HTTPException


@contextmanager
def upstream_errors():
    try:
        yield
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Upstream request timed out") from exc
    except (httpx.RequestError, httpx.InvalidURL) as exc:
        raise HTTPException(502, "Upstream request failed") from exc


def require_success(response: httpx.Response) -> None:
    if not response.is_success:
        raise HTTPException(502, "Upstream returned a non-success status")


def json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(502, "Upstream returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise HTTPException(502, "Upstream JSON must be an object")
    return data
