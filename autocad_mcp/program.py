"""AutoCAD, as the shared connector sees it (cem_mcp_service.desktop): how its processes and drawings are told apart, and
its session, which is server.py's AutoCADCOMServer (CEMENGAL/CEM_Workspace#72)."""
import json
import re

import pywintypes
import win32api
from cem_mcp_service.desktop.program import DesktopProgram, Find

from autocad_mcp.profile import AUTOCAD
from autocad_mcp.server import AutoCADCOMServer


class AutoCadSession:
    """The tools on one AutoCAD, always on the same thread. `find` gives that one only; without it, the first running."""

    def __init__(self, find: Find | None = None):
        self.server = AutoCADCOMServer(find)

    def run(self, name: str, arguments: dict) -> dict:
        """The result goes as compact JSON text, so that tools.py writes exactly what AutoCAD gave (a NaN or half a
        character included)."""
        return {"json": json.dumps(self.server.run_tool(name, arguments), separators=(",", ":"))}

    def document(self) -> str | None:
        return str(self.server.doc.Name) if self.server.doc is not None else None

    def release(self) -> None:
        self.server.release()


_DRAWING = re.compile(r"\.(dwg|dxf|dws|dwt)\b", re.I)
_VERSION = re.compile(r"\.(\d+)(?:\.\d+)?$")


def drawing_of(title: str) -> str | None:
    """«Autodesk Civil 3D 2027 - [Dibujo1.dwg]» is Dibujo1.dwg; the Start tab, whatever its language, is none."""
    name = title.partition(" - [")[2].removesuffix("]")
    return name if _DRAWING.search(name) else None


def release_of_exe(path: str) -> int | None:
    """24 is AutoCAD 2021 to 2024, 26 is 2027: the releases that share COM classes share this number."""
    try:
        return win32api.GetFileVersionInfo(path, "\\")["ProductVersionMS"] >> 16
    except pywintypes.error:
        return None


def release_of_progid(progid: str) -> int | None:
    """AutoCAD.Application.24.3 is 24; AutoCAD.Application, which any release may own, is none."""
    version = _VERSION.search(progid)
    return int(version.group(1)) if version else None


PROGRAM = DesktopProgram(
    profile=AUTOCAD,
    exe="acad.exe",  # AutoCAD's, Civil 3D's and the other products' built on it
    progids=AutoCADCOMServer.candidate_progids,
    window_property="HWND",
    open_session=AutoCadSession,
    # What runs without a CEM account: exactly the lector's tools of tools.py (tests/test_roles.py keeps both equal).
    read_only_tools=frozenset({"get_drawing_info", "get_entities", "export_drawing", "get_export_status", "cancel_export"}),
    window_class="AfxMDIFrame",
    document_of_title=drawing_of,
    family_of_exe=release_of_exe,
    family_of_progid=release_of_progid,
    document_words=("drawing", "dibujo"),
    lost_on_close="Una exportación en segundo plano (export_drawing) se pierde.",
)
