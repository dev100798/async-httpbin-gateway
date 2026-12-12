from __future__ import annotations

import os

from pydantic import AnyHttpUrl, BaseModel


class Settings(BaseModel):
    upstream_url: AnyHttpUrl

    @classmethod
    def from_environment(cls) -> Settings:
        return cls.model_validate(
            {"upstream_url": os.getenv("UPSTREAM_URL", "http://httpbin:8080")}
        )
