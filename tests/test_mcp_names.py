"""The MCP names follow the repo (root decision 0050 point 8, CEMENGAL/CEM_Workspace#12, #72): the server's own name is
`cem-autocadmcp`, and a client has three entries: `cem-autocadmcp` (the service, through the VPN), `cem-autocadmcp-local`
(the service of this computer) and `cem-autocadmcp-default` (this computer's AutoCAD, read only, with no account)."""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from autocad_mcp.profile import AUTOCAD

REPO = Path(__file__).resolve().parents[1]
SERVER = "cem-autocadmcp"
BRIDGE = ["-P", "-m", "autocad_mcp", "--transport", "bridge"]  # -P: never the code of the folder it starts in (CWE-427)
ENTRIES = {
    "cem-autocadmcp-default": (["-P", "-m", "autocad_mcp"], None),
    "cem-autocadmcp-local": (BRIDGE, {"CEM_AUTOCADMCP_HUB_URL": "http://localhost:7449/autocad/mcp"}),
    "cem-autocadmcp": (BRIDGE, None),
}


def test_mcp_json_declares_the_three_entries():
    servers = json.loads((REPO / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    ours = {name: entry for name, entry in servers.items() if "autocad" in name}
    assert {name: (entry["args"], entry.get("env")) for name, entry in ours.items()} == ENTRIES
    assert {(entry["type"], entry["command"]) for entry in ours.values()} == {("stdio", ".venv/Scripts/python.exe")}


def test_the_local_entry_goes_to_the_port_and_path_of_the_profile():
    assert ENTRIES["cem-autocadmcp-local"][1] == {AUTOCAD.url_env: f"http://localhost:{AUTOCAD.default_port}{AUTOCAD.mcp_path}"}
    assert AUTOCAD.default_url == "https://vpn.cemengal.app/autocad/mcp"


def test_claude_settings_are_per_machine_not_tracked():
    # `.claude/settings.local.json` (which enables the MCP entries) is generated on each machine by the root's
    # readiness --fix (CEMENGAL/CEM_Workspace#19), so the repo only ignores it and never pins its contents.
    ignored = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".claude/settings.local.json" in [line.strip() for line in ignored]
    tracked = subprocess.run(
        ["git", "ls-files", "--", ".claude/settings.local.json"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert tracked == ""


def test_the_server_gives_its_own_name_and_version_in_the_handshake():
    """Through the default entry's own command: the default mode, started as a client starts it."""
    async def go():
        started = StdioServerParameters(command=sys.executable, args=ENTRIES["cem-autocadmcp-default"][0], cwd=str(REPO.anchor),
                                        env={"LOCALAPPDATA": os.environ.get("LOCALAPPDATA", "")})
        async with stdio_client(started) as (read, write), ClientSession(read, write) as session:
            info = (await session.initialize()).serverInfo
            return info.name, info.version, {tool.name for tool in (await session.list_tools()).tools}

    name, version, tools = asyncio.run(go())
    assert (name, version) == (SERVER, "1.0.0") == (AUTOCAD.server_name, "1.0.0")
    assert len(tools) == 5 and "create_line" not in tools


@pytest.mark.parametrize("entry", ENTRIES)
def test_the_code_of_the_folder_it_starts_in_never_runs(tmp_path, entry):
    """CWE-427: started in a folder that has modules of the same names, each entry still runs its own."""
    witness = tmp_path / "ran"
    for name in ("autocad_mcp", "cem_mcp_service", "mcp", "json"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "__init__.py").write_text(f"open({str(witness)!r}, 'a').write({name!r})\n", encoding="utf-8")
    done = subprocess.run([sys.executable, *ENTRIES[entry][0], "--help"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "--transport" in done.stdout, done.stderr
    assert not witness.exists(), witness.read_text()


def test_setup_registers_the_same_three_entries():
    from autocad_mcp.client_config import entries
    registered = entries("python.exe")
    assert {name: (entry["args"], entry.get("env")) for name, entry in registered.items()} == ENTRIES
    assert "-P -m autocad_mcp.client_config $cfg $venvPy --write" in (REPO / "setup_claude.ps1").read_text(encoding="utf-8")
