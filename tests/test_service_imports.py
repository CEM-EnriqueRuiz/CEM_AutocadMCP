"""The service and the bridge load nothing of AutoCAD: no COM, and none of the modules that drive it, so they run on the
server (CEMENGAL/CEM_Workspace#72). On Windows the MCP SDK itself imports four pywin32 modules, and brings pywin32: those
are its own business, and the only ones these tests let through."""
import ast
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OF_THE_SDK = {"pywintypes", "win32api", "win32con", "win32job"}

WITHOUT_COM = '''
import sys
BLOCKED = {"win32com", "pythoncom", "win32gui", "win32process", "win32event", "win32ts", "winerror"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] in BLOCKED:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
sys.meta_path.insert(0, Block())
'''


def run(code):
    return subprocess.run([sys.executable, "-c", WITHOUT_COM + code], capture_output=True, text=True, timeout=60)


def test_the_block_of_this_test_works():
    assert "No module named" in run("import autocad_mcp.server").stderr


def test_the_service_and_the_bridge_load_without_com():
    done = run('''
import asyncio, autocad_mcp.__main__ as main
from cem_mcp_service.hub_bridge import HubBridge
from cem_mcp_service.service import McpService
from autocad_mcp.profile import AUTOCAD
from autocad_mcp.tools import ALL_TOOLS
McpService(AUTOCAD, None, ALL_TOOLS, main.__version__).app()
HubBridge.of(AUTOCAD).from_env({})
code = main.main(["--transport", "service"])  # stops at the certificate it was not given, with everything loaded
assert not BLOCKED & set(sys.modules) and not {"autocad_mcp.server", "autocad_mcp.program"} & set(sys.modules)
sys.exit(code)
''')
    assert done.returncode == 2 and "certificate is missing" in done.stderr, done.stderr


def test_what_the_service_loads_of_ours_imports_no_pywin32():
    ours = ("__init__", "__main__", "profile", "tools")
    for name in ours:
        tree = ast.parse((REPO / "autocad_mcp" / f"{name}.py").read_text(encoding="utf-8"))
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        roots = {module.partition(".")[0] for module in imported}
        assert not roots & (OF_THE_SDK | {"win32com", "pythoncom", "win32gui", "win32process", "ctypes"}), name


def test_pywin32_is_asked_for_on_windows_only():
    source = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'"pywin32>=310; sys_platform == \'win32\'"', source)


def test_the_core_is_checked_and_never_declared():
    """It is not on PyPI: declared, pip could bring a stranger's package of that name."""
    source = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert not re.search(r'^\s*"cem-mcp-service', source, re.MULTILINE)
    code = "import sys; sys.modules['cem_mcp_service'] = None\nimport importlib.util as u; u.find_spec = lambda n: None\nimport autocad_mcp"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1
    assert "autocad_mcp needs cem-mcp-service" in done.stderr and "software_mcp -e ." in done.stderr
    assert len(done.stderr.strip().splitlines()) == 1
