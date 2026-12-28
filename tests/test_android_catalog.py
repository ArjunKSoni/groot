"""The packaged list may save a connection, never change a tool or its permissions."""

import json
from contextlib import ExitStack

import pytest

from groot.config import Settings
from groot.domain.permissions import PermissionLevel
from groot.servers.in_process import bundled_tools, describe_builtin, in_process
from groot.tools.hub import ToolHub
from groot.tools.known import KnownTool
from groot.tools.registry import load_servers


@pytest.fixture
async def catalog(settings: Settings) -> dict[str, tuple[KnownTool, ...]]:
    build = settings.model_copy(update={"data_dir": settings.data_dir / "build"})
    tools = await describe_builtin(build)
    asset = settings.data_dir / "android-tools.json"
    asset.write_text(
        json.dumps({name: [t.model_dump() for t in values] for name, values in tools.items()})
    )
    return bundled_tools(asset)


@pytest.mark.anyio
async def test_packaged_tools_open_only_on_first_use(
    settings: Settings, catalog: dict[str, tuple[KnownTool, ...]]
) -> None:
    # Arrange
    specs = [spec for spec in load_servers(settings.servers_file) if spec.name == "todos"]
    with ExitStack() as stack:
        # Act
        async with ToolHub.from_specs(
            specs, local=in_process(settings, stack), catalog=catalog
        ) as hub:
            opened_at_start = settings.todos_path.exists()
            first = await hub.read_json("todos__list_todos", {})
            second = await hub.read_json("todos__list_todos", {})

        # Assert
        assert not opened_at_start
        assert settings.todos_path.exists()
        assert first == second == {"todos": []}
        assert hub.get("todos__due_todos") is None
        write = hub.get("todos__add_todo")
        assert write is not None and write.permission is PermissionLevel.PRIVATE_WRITE


@pytest.mark.anyio
async def test_bundled_schemas_and_tool_order_match_the_servers(
    settings: Settings, catalog: dict[str, tuple[KnownTool, ...]]
) -> None:
    # Arrange
    specs = [spec for spec in load_servers(settings.servers_file) if spec.module in catalog]
    with ExitStack() as stack:
        local = in_process(settings, stack)
        async with ToolHub.from_specs(specs, local=local) as usual:
            expected = usual.registered()

        # Act
        async with ToolHub.from_specs(specs, local=local, catalog=catalog) as bundled:
            tools = bundled.registered()

        # Assert
        assert len(tools) > 0
        assert tools == expected


@pytest.mark.anyio
async def test_bundled_tool_definitions_never_override_current_registry(
    settings: Settings, catalog: dict[str, tuple[KnownTool, ...]]
) -> None:
    # Arrange
    todos = next(spec for spec in load_servers(settings.servers_file) if spec.name == "todos")
    changed = todos.model_copy(
        update={"tool_permissions": {"list_todos": PermissionLevel.IRREVERSIBLE_WRITE}}
    )

    # Act
    with ExitStack() as stack:
        async with ToolHub.from_specs(
            [changed], local=in_process(settings, stack), catalog=catalog
        ) as hub:
            registered = hub.get("todos__list_todos")

    # Assert
    assert registered is not None
    assert registered.permission is PermissionLevel.IRREVERSIBLE_WRITE
    assert not settings.todos_path.exists()
