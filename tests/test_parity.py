"""The 24 tools as a model has always seen them (CEMENGAL/CEM_Workspace#72): the catalogue and the answers recorded
from the server of commit a580ca4 (tests/fixtures), byte for byte. What #72 changes on purpose is not in these cases:
it has tests of its own (test_delete_budget.py, test_delete_one.py)."""
import json
from pathlib import Path

import pytest

import parity_cases as cases
from autocad_mcp import export as export_module, server as server_module
from autocad_mcp.server import AutoCADCOMServer
from autocad_mcp.tools import ALL_TOOLS
from direct import texts

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RESULTS = json.loads((FIXTURES / "results.json").read_text(encoding="utf-8"))


def test_the_catalogue_is_the_one_of_before():
    recorded = json.loads((FIXTURES / "tools_list.json").read_text(encoding="utf-8"))
    now = [tool.definition().model_dump(mode="json", exclude_none=True, by_alias=True) for tool in ALL_TOOLS]
    assert json.dumps(now, ensure_ascii=False) == json.dumps(recorded, ensure_ascii=False)


def test_every_tool_has_a_recorded_answer():
    assert {case["tool"] for scenario in RESULTS.values() for case in scenario} == {tool.name for tool in ALL_TOOLS}
    assert list(RESULTS) == list(cases.SCENARIOS)


@pytest.mark.parametrize("scenario", cases.SCENARIOS)
def test_every_answer_is_the_one_of_before(scenario, monkeypatch, tmp_path):
    make, calls = cases.SCENARIOS[scenario]
    app = make()

    def lookup(progid):
        if app is None:
            raise Exception("Operation unavailable")
        return app

    monkeypatch.setattr(server_module, "ACAD_PROGID", "AutoCAD.Application.26")
    monkeypatch.setattr(server_module, "OP_DELAY", 0)
    monkeypatch.setattr(server_module.win32com.client, "GetActiveObject", lookup)
    acad = AutoCADCOMServer()
    cases.fixed(monkeypatch, acad, export_module, tmp_path)
    assert [(c["tool"], c["arguments"]) for c in RESULTS[scenario]] == calls
    for recorded in RESULTS[scenario]:
        (text,) = texts(acad, recorded["tool"], recorded["arguments"])
        assert cases.plain(text, tmp_path) == recorded["text"], (recorded["tool"], recorded["arguments"])
        assert text.startswith("Input validation error") == recorded["isError"]
        cases.settled(acad)
