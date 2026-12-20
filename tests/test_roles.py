"""Who may call each tool (CEMENGAL/CEM_Workspace#72), and that the mode without an account serves exactly a lector's,
on both of its sides."""
import asyncio

import mcp.types as types
import pytest
from cem_mcp_service.desktop.execution import Execution
from cem_mcp_service.desktop.local import LocalConnection, ReadOnlyServer
from cem_mcp_service.roles import Role
from mcp.server.fastmcp.exceptions import ToolError

from autocad_mcp.program import PROGRAM
from autocad_mcp.tools import ALL_TOOLS, AutoCadTool
from direct import on, texts

ROLES = {
    "lector": {"get_drawing_info", "get_entities", "export_drawing", "get_export_status", "cancel_export"},
    "editor": {
        "create_structure", "create_or_get_layer", "set_current_layer", "create_line", "create_circle", "create_rectangle",
        "create_text", "create_arc", "delete_entities_by_color", "delete_entity_by_handle", "delete_entities_by_handles",
        "delete_entities_by_type", "delete_entities_by_layer", "delete_entities_by_type_and_color", "delete_last_entities",
        "change_entity_color", "zoom_extents",
    },
    "admin": {"delete_all_entities", "undo_last_operation"},
}


def test_the_role_of_each_tool():
    assert {role: {tool.name for tool in ALL_TOOLS if Role.of(tool) == role} for role in Role.NAMES} == ROLES
    assert [len(ROLES[role]) for role in Role.NAMES] == [5, 17, 2]
    assert len({tool.name for tool in ALL_TOOLS}) == len(ALL_TOOLS) == 24


def test_a_tool_cannot_be_written_without_a_role_the_platform_knows():
    definition = types.Tool(name="x", inputSchema={"type": "object"})
    with pytest.raises(TypeError):
        AutoCadTool(definition)
    for role in (None, "", "owner"):
        with pytest.raises(ValueError):
            AutoCadTool(role, definition)


def test_the_autocad_side_reads_exactly_what_a_lector_may_call():
    assert PROGRAM.read_only_tools == {tool.name for tool in ALL_TOOLS if Role.of(tool) == "lector"}


def test_the_mode_without_an_account_lists_exactly_the_lectors():
    listed = asyncio.run(ReadOnlyServer(PROGRAM, "1", ALL_TOOLS).list_tools())
    assert {tool.name for tool in listed} == ROLES["lector"]


class Unreachable:
    def run_tool(self, name, arguments):
        raise AssertionError("AutoCAD was reached")


@pytest.mark.parametrize("name", sorted(ROLES["editor"] | ROLES["admin"]))
def test_the_mode_without_an_account_refuses_the_rest_on_both_sides(name):
    execution = Execution(on(Unreachable()), read_only=True)
    with pytest.raises(ToolError, match=f"^{name} is not read-only, and this computer's AutoCAD MCP is read-only"):
        server = ReadOnlyServer(PROGRAM, "1", ALL_TOOLS, LocalConnection(PROGRAM, execution))
        asyncio.run(server.call_tool(name, {"confirm": True, "handle": "1"}))
    refused = execution({"method": name, "params": {"confirm": True}})
    assert refused["error"]["message"] == f"{name} is not read-only"


def test_the_mode_without_an_account_reads(acad):
    server = ReadOnlyServer(PROGRAM, "1", ALL_TOOLS, LocalConnection(on(acad)))

    async def read():
        return [await server.call_tool("get_drawing_info", {}), await server.call_tool("get_entities", {"max_entities": 1})]

    info, entities = asyncio.run(read())
    assert '"filename": "X-C3D.dwg"' in info[0].text and '"total_count": 0' in entities[0].text


def test_a_call_that_fails_on_the_autocad_side_is_told_as_before():
    class Broken:
        def run_tool(self, name, arguments):
            raise RuntimeError("it broke")

    assert texts(Broken(), "get_drawing_info", {}) == ('{"error": "Error calling tool get_drawing_info: it broke"}',)
