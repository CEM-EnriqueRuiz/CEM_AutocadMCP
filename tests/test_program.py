"""What is AutoCAD's own in the shared connector (program.py). The rest, a call that never jumps, the sign-in window, one
that hangs or is closing, is the core's, and its tests are there (CEM_PythonExtended/software_mcp/tests/desktop)."""
import io
import json
import sys

import pytest
from cem_mcp_service.desktop.connector import Connector, Screen
from cem_mcp_service.desktop.testing import settle
from cem_mcp_service.desktop.words import DesktopWords

from autocad_mcp import server as server_module
from autocad_mcp.program import PROGRAM, AutoCadSession, drawing_of, release_of_exe, release_of_progid
from direct import texts_of
from several import SEVERAL, autocad, desktop, drawn

LINE = {"start": [0, 0], "end": [1, 1]}


@pytest.fixture
def connect(monkeypatch):
    """A connector on these AutoCADs, never started: what it offers, by process id."""
    monkeypatch.setattr(server_module, "OP_DELAY", 0)
    monkeypatch.setattr(server_module.win32com.client, "GetActiveObject", None)  # only through `find`

    def made(*open_ones):
        windows = desktop(*open_ones)
        connector = Connector(SEVERAL, Screen(DesktopWords(SEVERAL), io.StringIO()), windows)

        def offered():
            settle(connector.running)
            return {each.pid: each for each in connector.discover() if each.offered}

        return windows, offered

    return made


def test_the_drawing_is_read_from_the_title():
    for title, document in {
        "Autodesk Civil 3D 2027 - [Dibujo1.dwg]": "Dibujo1.dwg",
        " - [Drawing1.dwg]": "Drawing1.dwg",  # Civil 3D 2024, seen on 2026-12-19
        "Autodesk AutoCAD 2024 - [Planta [rev 2].dwg]": "Planta [rev 2].dwg",
        "Autodesk AutoCAD 2024 - [a - [b].DXF]": "a - [b].DXF",
        "Autodesk Civil 3D 2027 - [Inicio]": None,
        "Autodesk Civil 3D 2027 - [Start]": None,
        "Autodesk Civil 3D 2027": None,
        "": None,
    }.items():
        assert drawing_of(title) == document


def test_the_release_is_read_from_the_name_and_from_the_executable():
    assert [release_of_progid(name) for name in ("AutoCAD.Application.24.3", "AutoCAD.Application.26", "AutoCAD.Application")] == [24, 26, None]
    assert release_of_exe(sys.base_prefix + "\\python.exe") == sys.version_info.major
    assert release_of_exe("C:\\no such folder\\acad.exe") is None


def test_each_call_goes_to_its_own_autocad_by_the_name_that_gives_it(connect):
    windows, offered = connect(autocad(1, 24, "a.dwg"), autocad(2, 26, "b.dwg"))
    found = offered()
    assert {pid: each.document for pid, each in found.items()} == {1: "a.dwg", 2: "b.dwg"}
    assert len(texts_of(found[2].execute, "create_line", LINE)) == 1
    assert [drawn(each) for each in windows.open] == [0, 1]
    infos = [json.loads(texts_of(found[pid].execute, "get_drawing_info", {})[0]) for pid in (1, 2)]
    assert [(info["filename"], info["com_progid"]) for info in infos] == [("a.dwg", "AutoCAD.Application.24.3"), ("b.dwg", "AutoCAD.Application")]


def test_2022_and_2024_share_names_and_the_one_opened_first_takes_them(connect):
    older = autocad(1, 24, "2022.dwg", registers=("AutoCAD.Application.24", "AutoCAD.Application.24.1"))
    newer = autocad(2, 24, "2024.dwg")
    assert list(connect(older, newer)[1]()) == [1, 2]  # 2024 keeps two names of its own
    assert list(connect(newer, older)[1]()) == [2]


def test_a_second_one_of_the_release_is_told_in_autocads_words(connect):
    windows, offered = connect(autocad(1, 24, "a.dwg"), autocad(2, 24, "b.dwg"))
    (first,) = offered().values()
    assert first.document == "a.dwg (another AutoCAD is open and cannot be reached: pid 2)"
    for tool, arguments in (("create_line", LINE), ("delete_all_entities", {"confirm": True}), ("zoom_extents", {})):
        answer, note = texts_of(first.execute, tool, arguments)
        assert json.loads(answer)["success"]
        assert note.startswith("This call went to the drawing a.dwg (AutoCAD pid 1). Another AutoCAD is open") and "pid 2, b.dwg" in note
    assert len(texts_of(first.execute, "get_drawing_info", {})) == 1  # a read adds nothing
    assert drawn(windows.of(2)) == 0


def test_a_call_to_one_that_closed_is_an_error_and_touches_no_other(connect):
    windows, offered = connect(autocad(1, 24, "a.dwg"), autocad(2, 24, "b.dwg"))
    (first,) = offered().values()
    assert json.loads(texts_of(first.execute, "create_line", LINE)[0])["success"]
    windows.close(1)
    answer = json.loads(texts_of(first.execute, "create_line", LINE)[0])
    assert "the AutoCAD of process 1 cannot be reached any more" in answer["error"]
    assert list(offered()) == [2] and drawn(windows.of(2)) == 0


def test_a_session_says_why_its_autocad_cannot_be_had():
    def find():
        raise OSError("the AutoCAD of process 1 cannot be reached any more")

    answer = json.loads(AutoCadSession(find).run("get_drawing_info", {})["json"])
    assert "Not connected to AutoCAD" in answer["error"] and "process 1 cannot be reached any more" in answer["error"]


def test_a_session_lets_go_of_everything_it_holds(acad, app):
    session = AutoCadSession()
    session.server = acad
    session.run("get_drawing_info", {})
    assert session.document() == "X-C3D.dwg"
    session.release()
    assert acad.acad_app is None and acad.doc is None and session.document() is None


def test_the_names_are_the_ones_server_py_tries(monkeypatch):
    monkeypatch.setattr(server_module, "ACAD_PROGID", "AutoCAD.Application.26")  # as the variable fixes one
    assert PROGRAM.names() == ("AutoCAD.Application.26",)
