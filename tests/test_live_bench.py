"""live_test.py, the bench run by hand: while it runs, the service answers on loopback to whoever has one of its sessions,
so they are made up anew each time (CWE-798, CEMENGAL/CEM_Workspace#72)."""
import importlib.util
import re
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1] / "live_test.py"


def sessions_of_a_run(folder, monkeypatch):
    """The sessions one run leaves for its three people, without starting anything."""
    spec = importlib.util.spec_from_file_location("live_test_of_a_run", BENCH)
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    monkeypatch.setattr(bench.tempfile, "mkdtemp", lambda prefix: str(folder))
    stage = bench.Stage()
    roles = ("lector", "editor", "admin")
    left = [next(stage.sign_in(role).rglob("session-token")).read_text(encoding="ascii") for role in roles]
    assert {bench.WhoIsIt.ROLES[f"Bearer {token}"]: token for token in left} == dict(zip(roles, left))
    assert len(bench.WhoIsIt.ROLES) == 3
    return left


def test_its_sessions_are_made_up_anew_in_each_run(tmp_path, monkeypatch):
    one, other = sessions_of_a_run(tmp_path / "a", monkeypatch), sessions_of_a_run(tmp_path / "b", monkeypatch)
    assert len({*one, *other}) == 6
    assert all(re.fullmatch(r"[0-9a-f]{32,}", token) for token in [*one, *other])


def test_it_starts_what_it_tries_as_the_entries_do():
    text = BENCH.read_text(encoding="utf-8")
    assert text.count('"-m", "autocad_mcp"') == text.count('"-P", "-m", "autocad_mcp"') == 2
