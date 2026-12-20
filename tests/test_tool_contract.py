"""Every advertised tool reaches a method that exists (upstream advertised nine it never implemented),
and no name is advertised twice (upstream listed delete_entities_by_color twice)."""
import asyncio
import json

import pytest
from cem_mcp_service.desktop.local import LocalConnection, ReadOnlyServer
from mcp.server.fastmcp.exceptions import ToolError

from autocad_mcp import server as server_module
from autocad_mcp.program import PROGRAM
from autocad_mcp.server import AutoCADCOMServer
from autocad_mcp.tools import ALL_TOOLS
from direct import texts


def call(acad, name, arguments):
    return json.loads(texts(acad, name, arguments)[0])


def sample(schema):
    kind = schema.get("type")
    if "enum" in schema:
        return schema["enum"][0]
    if kind == "array":
        return [sample(schema.get("items", {"type": "number"}))] * 2
    return {"string": "x", "number": 1.0, "integer": 1, "boolean": True,
            "object": {"start": [0, 0], "end": [1, 0]}}[kind]


def required_arguments(tool):
    props = tool.inputSchema.get("properties", {})
    return {k: sample(props[k]) for k in tool.inputSchema.get("required", [])}


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(server_module, "ACAD_PROGID", "AutoCAD.Application.26")

    def no_autocad(progid):
        raise Exception("Operation unavailable")

    monkeypatch.setattr(server_module.win32com.client, "GetActiveObject", no_autocad)
    return AutoCADCOMServer()


def test_no_tool_is_listed_twice():
    names = [t.name for t in ALL_TOOLS]
    assert len(names) == len(set(names))


def test_every_listed_tool_reaches_a_method(offline):
    for tool in ALL_TOOLS:
        result = call(offline, tool.name, required_arguments(tool.definition()))
        if tool.name == "delete_all_entities":
            assert result == {"error": "Refusing to delete everything: pass confirm=true"} or "Not connected" in result["error"]
            continue
        if tool.name in ("get_export_status", "cancel_export"):  # the job lives in the server, not in AutoCAD
            assert result == {"error": "Unknown export job: x"}, (tool.name, result)
            continue
        assert "Not connected to AutoCAD" in result.get("error", ""), (tool.name, result)


def test_an_unknown_tool_is_reported(offline):
    with pytest.raises(ToolError, match="no_such_tool"):
        asyncio.run(ReadOnlyServer(PROGRAM, "1", ALL_TOOLS).call_tool("no_such_tool", {}))
    assert offline.run_tool("no_such_tool", {}) == {"error": "Unknown tool: no_such_tool"}


def test_the_handshake_does_not_connect(monkeypatch):
    def fail(progid):
        raise AssertionError("connected before the first tool call")

    monkeypatch.setattr(server_module.win32com.client, "GetActiveObject", fail)
    connection = LocalConnection(PROGRAM)
    assert len(asyncio.run(ReadOnlyServer(PROGRAM, "1", ALL_TOOLS, connection).list_tools())) == 5
    assert connection._thread is None  # not even the thread that would talk to AutoCAD
