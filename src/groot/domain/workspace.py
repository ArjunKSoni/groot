"""Opaque notebook references shared by local tools."""

from typing import Annotated

from pydantic import Field

WorkspaceRef = Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]
