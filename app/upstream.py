from collections.abc import Iterator
from contextlib import contextmanager
from typing import NoReturn

import httpx
from fastapi import HTTPException

from app.json_values import JsonNumber


@contextmanager
def upstream_errors() -> Iterator[None]:
    try:
        yield
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Upstream request timed out") from exc
    except (httpx.RequestError, httpx.InvalidURL) as exc:
        raise HTTPException(502, "Upstream request failed") from exc


def require_success(response: httpx.Response) -> None:
    if not response.is_success:
        raise HTTPException(502, "Upstream returned a non-success status")


def reject_json_constant(value: str) -> NoReturn:
    raise ValueError(f"Invalid JSON constant: {value}")


def json_object(response: httpx.Response) -> dict[str, object]:
    try:
        data = response.json(
            parse_constant=reject_json_constant, parse_int=JsonNumber, parse_float=JsonNumber
        )
    except (ValueError, RecursionError) as exc:
        raise HTTPException(502, "Upstream returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise HTTPException(502, "Upstream JSON must be an object")
    return data
