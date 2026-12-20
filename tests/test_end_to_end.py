"""The whole way with AutoCAD's 24 tools: an MCP client -> the bridge, a process of its own -> the service on loopback ->
the connector's links -> AutoCAD, and back (CEMENGAL/CEM_Workspace#72). Only AutoCAD, the people and their sessions are
invented. The links themselves, a cut, a call in flight, a missing session, are tested in the core."""
import asyncio
import io
import json
import sys
import threading
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from cem_mcp_service.cem_api_identity import CemUser
from cem_mcp_service.desktop.connector import Connector, Screen
from cem_mcp_service.desktop.words import DesktopWords
from cem_mcp_service.service import McpService
from cem_mcp_service.sign_in_files import SignInFiles
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from autocad_mcp import __version__, server as server_module
from autocad_mcp.profile import AUTOCAD
from autocad_mcp.tools import ALL_TOOLS
from several import SEVERAL, autocad, desktop, drawn
from test_roles import ROLES

PEOPLE = {f"made-up-{role}": CemUser(n, f"{role}@example.com", role, role) for n, role in enumerate(ROLES, 1)}
LINE = {"start": [0, 0], "end": [1, 1]}


class Identity:
    async def whoami(self, token):
        return PEOPLE.get(token)


class World:
    def __init__(self, folder):
        self.folder = folder
        self.service = McpService(AUTOCAD, Identity(), ALL_TOOLS, __version__)
        listener = McpService.bind(0)
        self.url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        self.server = self.service.uvicorn_server(port=listener.getsockname()[1])
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [listener]}, daemon=True)
        self.thread.start()

    def sign_in(self, role):
        """What the sign-in window leaves, for somebody of this role."""
        local = self.folder / role
        folder = AUTOCAD.user_dir({"LOCALAPPDATA": str(local)})
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "session-token").write_text(f"made-up-{role}", encoding="ascii")
        (folder / "service.json").write_text('{"service": "local"}', encoding="ascii")
        return local, folder

    @asynccontextmanager
    async def connector(self, role, *autocads):
        _, folder = self.sign_in(role)
        made = Connector(SEVERAL, Screen(DesktopWords(SEVERAL), io.StringIO()), desktop(*autocads), SimpleNamespace(open=lambda why: None),
                         service_url=self.url, files=SignInFiles(AUTOCAD, folder / "session-token"))
        made.supervisor.SCAN_SECONDS = made.supervisor.SIGN_IN_SECONDS = 0.05
        async with made.supervisor:
            yield made

    @asynccontextmanager
    async def client(self, role, **env):
        local, _ = self.sign_in(role)
        started = StdioServerParameters(
            command=sys.executable, args=["-P", "-m", "autocad_mcp", "--transport", "bridge"], cwd=str(self.folder),
            env={"LOCALAPPDATA": str(local), "CEM_AUTOCADMCP_HUB_URL": f"{self.url}/autocad/mcp", **env},
        )
        with (self.folder / "bridge.log").open("a", encoding="utf-8") as log:
            async with stdio_client(started, errlog=log) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                yield session


    @asynccontextmanager
    async def straight_to_the_service(self, role):
        """A client with no bridge: what the service itself shows and refuses."""
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer made-up-{role}"}, timeout=20) as http:
            async with streamable_http_client(f"{self.url}/autocad/mcp", http_client=http) as (read, write, _), ClientSession(read, write) as session:
                await session.initialize()
                yield session


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(server_module, "OP_DELAY", 0)
    made = World(tmp_path)
    yield made
    made.server.should_exit = True
    made.thread.join(5)


async def until(check):
    for _ in range(1000):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not happen in time")


def attached(connector):
    return {state.pid: state.session_id for state in connector.supervisor.states() if state.attached}


async def said(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    return [block.text for block in result.content], result.isError


def test_each_role_sees_its_tools_and_no_more(world):
    async def go():
        async with world.connector("lector", autocad(1, 26)) as connector:
            await until(lambda: attached(connector))
            for n, role in enumerate(ROLES, 1):
                async with world.straight_to_the_service(role) as client:
                    listed = {tool.name for tool in (await client.list_tools()).tools}
                assert listed == set().union(*list(ROLES.values())[:n]) | {"autocad_sessions"}
            async with world.client("lector") as client:
                listed = {tool.name for tool in (await client.list_tools()).tools}
                assert listed == ROLES["lector"] | {"autocad_sessions", "autocad_use_session"}
                for name in ROLES["editor"] | ROLES["admin"]:
                    texts, failed = await said(client, name, **LINE)
                    assert failed and f"{name} needs the CEM role" in texts[0]
                assert json.loads((await said(client, "get_drawing_info"))[0][0])["entity_count"] == 0

    asyncio.run(go())


def test_two_autocads_at_once_and_one_that_closes(world):
    async def go():
        async with world.connector("editor", autocad(1, 24, "a.dwg"), autocad(2, 26, "b.dwg")) as connector:
            await until(lambda: len(attached(connector)) == 2)
            sessions = attached(connector)
            async with world.client("editor") as client:
                texts, failed = await said(client, "create_line", **LINE)
                assert failed and "2 AutoCADs are connected" in texts[0] and "autocad_use_session" in texts[0]
                listed = json.loads((await said(client, "autocad_sessions"))[0][0])["sessions"]
                assert {each["id"]: (each["pid"], each["document"]) for each in listed} == {sessions[1]: (1, "a.dwg"), sessions[2]: (2, "b.dwg")}
                await said(client, "autocad_use_session", session=sessions[1])
                texts, _ = await said(client, "create_line", **LINE)
                assert json.loads(texts[0])["success"] and len(texts) == 1
                first, second = connector.desktop.open
                assert [drawn(each) for each in (first, second)] == [1, 0]
                connector.desktop.close(1)
                await until(lambda: list(attached(connector)) == [2])
                texts, failed = await said(client, "create_line", **LINE)
                assert failed and "is not connected any more" in texts[0]  # never the other one
                assert drawn(second) == 0

    asyncio.run(go())


def test_an_answer_as_large_as_a_large_drawing_arrives_whole(world):
    async def go():
        opened = autocad(1, 26)
        space = opened.application.ActiveDocument.ModelSpace
        for i in range(3000):
            space.add("AcDbText", "TUBERÍA", InsertionPoint=(i + 0.1, 0.2, 0.3), TextString=f"Eje «{i}»", Height=2.5)
        async with world.connector("lector", opened) as connector:
            await until(lambda: attached(connector))
            async with world.client("lector") as client:
                started = time.monotonic()
                (text,), failed = await said(client, "get_entities")
                result = json.loads(text)
                assert not failed and result["returned_count"] == 3000 and result["entities"][-1]["text_string"] == "Eje «2999»"
                assert text == json.dumps(result, indent=2) and time.monotonic() - started < 30

    asyncio.run(go())
