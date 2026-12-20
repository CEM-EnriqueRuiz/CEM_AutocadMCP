"""`python -m autocad_mcp [--transport stdio|bridge|connector|service]`: the four ways to run CEM_AutocadMCP, the shared
core's (cem_mcp_service.desktop.command). The service and the bridge load nothing that talks to AutoCAD, so they run on
a server with no AutoCAD (tests/test_service_imports.py)."""
import sys

from cem_mcp_service.desktop.command import DesktopCommand

from autocad_mcp import __version__
from autocad_mcp.profile import AUTOCAD


def _tools():
    from autocad_mcp.tools import ALL_TOOLS

    return ALL_TOOLS


def _program():
    from autocad_mcp.program import PROGRAM

    return PROGRAM


main = DesktopCommand(AUTOCAD, __version__, module="autocad_mcp", tools=_tools, program=_program).main

if __name__ == "__main__":
    sys.exit(main())
