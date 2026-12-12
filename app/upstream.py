from collections.abc import Iterator
from contextlib import contextmanager
from math import isfinite
from typing import NoReturn

import httpx
from fastapi import HTTPException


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


def parse_finite_float(value: str) -> float:
    number = float(value)
    if not isfinite(number):
        raise ValueError("JSON number outside the supported floating-point range")
    return number


def json_object(response: httpx.Response) -> dict[str, object]:
    try:
        data = response.json(parse_constant=reject_json_constant, parse_float=parse_finite_float)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(502, "Upstream returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise HTTPException(502, "Upstream JSON must be an object")
    return data
