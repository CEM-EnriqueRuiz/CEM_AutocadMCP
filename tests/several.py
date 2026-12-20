"""Several AutoCADs open at once, for the tests: Windows and COM invented (the core's testing.py), each AutoCAD a FakeApp.
The names are fixed here, so no test depends on which AutoCADs this computer has."""
from dataclasses import replace

from cem_mcp_service.desktop.program import ComClass
from cem_mcp_service.desktop.testing import FakeDesktop, FakeProcess

from autocad_mcp.program import PROGRAM, release_of_progid
from fake_acad import FakeApp, FakeDocument

NAMES = ("AutoCAD.Application", "AutoCAD.Application.26", "AutoCAD.Application.24.3", "AutoCAD.Application.24.2",
         "AutoCAD.Application.24.1", "AutoCAD.Application.24")
R26 = ComClass("{26}", 26, NAMES[:2])  # the generic name is the newest one's, as Windows had it on 2026-12-19
CLASSES = [R26, *(ComClass(f"{{{name}}}", release_of_progid(name), (name,)) for name in NAMES[2:])]
SEVERAL = replace(PROGRAM, progids=NAMES)


def autocad(pid, release, document="Drawing1.dwg", registers=None):
    """One open AutoCAD: release 24 is 2021 to 2024, 26 is 2027; `registers` is the names it goes by, if not all."""
    title = f"Autodesk Civil 3D - [{document}]"
    return FakeProcess(pid, FakeApp(FakeDocument(name=document)), title, release, registers)


def desktop(*open_ones):
    return FakeDesktop(SEVERAL, *open_ones, classes=CLASSES)


def drawn(process):
    return process.application.ActiveDocument.ModelSpace.Count
