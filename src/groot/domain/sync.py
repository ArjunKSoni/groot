"""What the user's devices send each other to keep one set of data: rows, and who changed
which part of them when.

A version is a stamp and the device that gave it. Stamps are times that never run backwards
(milliseconds, and a count for what shares one), so of two versions the greater is the later,
and every device comes to the same end whatever reaches it first.
"""

from typing import Annotated, TypeAlias

from pydantic import BaseModel, ConfigDict, Field

Value: TypeAlias = str | int | float | None
Stamp: TypeAlias = Annotated[int, Field(ge=0, lt=2**62)]
Site: TypeAlias = Annotated[str, Field(min_length=1, max_length=64)]
Name: TypeAlias = Annotated[str, Field(max_length=100)]
# Which copy a device has of a database, and up to where another has read it.
Cursor: TypeAlias = tuple[str, int]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Part(_Frozen):
    """What changes together: one column, or all of a row that is written once."""

    stamp: Stamp
    site: Site
    values: dict[Name, Value] = Field(max_length=100)


class Row(_Frozen):
    table: Name
    # Its key, as the JSON SQLite makes of it.
    key: Annotated[str, Field(max_length=2000)]
    # When it was added, or deleted.
    stamp: Stamp
    site: Site
    gone: bool = False
    # Whether every part is here, or only those that changed.
    whole: bool = False
    parts: dict[Name, Part] = Field(default_factory=dict, max_length=100)


class Page(_Frozen):
    """Everything that changed in one database after some point, or as much as fits."""

    epoch: Annotated[str, Field(max_length=32)]
    upto: int = Field(ge=0)
    more: bool = False
    rows: list[Row] = Field(default_factory=list)
