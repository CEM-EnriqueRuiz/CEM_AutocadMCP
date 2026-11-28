"""The MCP names follow the repo (root decision 0050 point 8, CEMENGAL/CEM_Workspace#12): the client entry is
`cem-autocadmcp-local` (it runs on the user's computer), the server's own name is `cem-autocadmcp`."""
import json
import re
from pathlib import Path

from autocad_mcp import server as server_module
from autocad_mcp.server import AutoCADCOMServer

REPO = Path(__file__).resolve().parents[1]
ENTRY = "cem-autocadmcp-local"
SERVER = "cem-autocadmcp"
OLD_NAMES = ("autocad-com-mcp", "'autocad-mcp'", '"autocad-mcp"')


def test_mcp_json_declares_the_local_entry():
    servers = json.loads((REPO / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert ENTRY in servers
    assert "autocad-mcp" not in servers
    assert servers[ENTRY]["args"] == ["-m", "autocad_mcp.server"]


def test_tracked_claude_settings_enable_the_local_entry():
    enabled = json.loads((REPO / ".claude" / "settings.local.json").read_text(encoding="utf-8"))["enabledMcpjsonServers"]
    assert ENTRY in enabled
    assert "autocad-mcp" not in enabled


def test_server_declares_its_own_name():
    assert server_module.SERVER_NAME == SERVER
    assert AutoCADCOMServer().server.name == SERVER


def test_server_name_reaches_the_handshake():
    source = (REPO / "autocad_mcp" / "server.py").read_text(encoding="utf-8")
    assert re.search(r"server_name=SERVER_NAME\b", source)
    assert "autocad-com-mcp" not in source


def test_setup_registers_the_local_entry_and_drops_the_old_one():
    source = (REPO / "setup_claude.ps1").read_text(encoding="utf-8")
    assert f"['{ENTRY}'] = {{" in source
    assert "pop('autocad-mcp', None)" in source
    assert f"Registered {ENTRY} in" in source


def test_live_test_reads_the_local_entry():
    source = (REPO / "live_test.py").read_text(encoding="utf-8")
    assert f'["mcpServers"]["{ENTRY}"]' in source
    for old in OLD_NAMES:
        assert old not in source
