"""CEMENGAL/CEM_Workspace#55 phase 2: this agent's flow source (flujo.fuente.json) is coherent by CEM_RAG's own
checks. CEM_RAG is a sibling repo; when its builder is missing the test fails, never skips."""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FLUJO = REPO.parent / "CEM_RAG" / "src" / "cem_rag" / "flujo.py"


def _flujo():
    assert FLUJO.is_file(), f"Falta el constructor del flujo de CEM_RAG: {FLUJO}"
    spec = importlib.util.spec_from_file_location("cem_rag_flujo", FLUJO)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_flow_source_is_coherent():
    assert _flujo().comprobar_repo(REPO) == []
