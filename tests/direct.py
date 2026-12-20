"""A tool run as the service runs it, with nothing in between but the JSON both ends exchange."""
import asyncio
import json
from dataclasses import replace

from cem_mcp_service.desktop.execution import Execution
from cem_mcp_service.errors import SoftwareError

from autocad_mcp.program import PROGRAM, AutoCadSession
from autocad_mcp.tools import ALL_TOOLS

TOOLS = {tool.name: tool for tool in ALL_TOOLS}


class Direct:
    """The service's connection to this execution, as the WebSocket would carry it."""

    def __init__(self, execute):
        self.execute, self.sent = execute, []

    async def call(self, command, params=None):
        request = json.loads(json.dumps({"id": "1", "method": command, "params": params or {}}))
        self.sent.append(request)
        answer = json.loads(json.dumps(self.execute(request), ensure_ascii=False, allow_nan=False))
        if "error" in answer:
            raise SoftwareError(answer["error"]["message"])
        return answer["result"]


def texts_of(execute, tool, arguments):
    """What the model reads, one text per block; (text,) with the refusal for input the schema does not take."""
    connection = Direct(execute)
    try:
        return tuple(block.text for block in asyncio.run(TOOLS[tool].run(connection, arguments)))
    except ValueError as refused:
        assert connection.sent == []
        return (str(refused),)


def on(acad):
    """AutoCAD's program, with this AutoCADCOMServer in its sessions."""
    def session(find):
        made = AutoCadSession(find)
        made.server = acad
        return made

    return replace(PROGRAM, open_session=session)


def texts(acad, tool, arguments, **options):
    return texts_of(Execution(on(acad), **options), tool, arguments)
