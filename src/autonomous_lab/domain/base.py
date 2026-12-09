"""Common configuration for immutable, strict domain values."""

from typing import Any, cast

from pydantic import BaseModel, ConfigDict


class DomainModel(BaseModel):
    """Base for persisted domain artifacts.

    Strict input handling and forbidden extra keys make schema mistakes visible.
    Frozen models prevent an artifact from changing after its provenance hash was
    calculated (nested dictionaries should still be treated as immutable values).
    """

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        validate_default=True,
        validate_assignment=True,
    )


def omit_fields(data: object, *names: str) -> Any:
    """Drop ``names`` from a serialised model (for fields still at a default).

    For use in a ``model_serializer(mode="wrap")``: a field added to a persisted
    artifact after release is left out while it holds its default, so artifacts
    written before it existed keep their canonical hash.
    """

    if isinstance(data, dict):
        fields = cast(dict[str, Any], data)
        for name in names:
            fields.pop(name, None)
        return fields
    return data
