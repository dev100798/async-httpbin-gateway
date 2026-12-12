from pydantic import BaseModel, ConfigDict, JsonValue, StrictStr


class GetResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    __pydantic_extra__: dict[str, JsonValue]
    patched: bool


class PostResponse(BaseModel):
    form: dict[str, JsonValue]
    origin: StrictStr
