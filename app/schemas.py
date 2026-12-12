from typing import Annotated

from pydantic import BaseModel, ConfigDict, InstanceOf, StrictBool, StrictStr, WithJsonSchema

from app.json_values import JsonNumber

Number = Annotated[InstanceOf[JsonNumber], WithJsonSchema({"type": "number"})]
type UpstreamJson = (
    dict[str, UpstreamJson] | list[UpstreamJson] | StrictStr | StrictBool | Number | None
)


class GetResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    __pydantic_extra__: dict[str, UpstreamJson]
    patched: bool


class PostResponse(BaseModel):
    form: dict[str, UpstreamJson]
    origin: StrictStr
