"""What setup_claude.ps1 changes in Claude Desktop's configuration (CEMENGAL/CEM_Workspace#72)."""
import json
import os
import tempfile
from pathlib import Path

import pytest

from autocad_mcp import client_config
from autocad_mcp.client_config import changed, entries, main

PYTHON = r"C:\repo\.venv\Scripts\python.exe"
FORMER = {"command": PYTHON, "args": ["-m", "autocad_mcp.server"]}
OTHERS = {"cem-api": {"url": "https://example.invalid"}, "another": {"command": "x", "args": ["-m", "autocad_mcp.server"]}}


def test_the_former_entries_leave_and_the_rest_stays_as_it_was():
    before = {"theme": "dark", "mcpServers": {"autocad-mcp": FORMER, "cem-autocadmcp-local": FORMER, **OTHERS}}
    after, lines = changed(before, PYTHON)
    assert after == {"theme": "dark", "mcpServers": {**OTHERS, **entries(PYTHON)}}
    assert [line.split(":")[0] for line in lines] == [
        "- autocad-mcp", "- cem-autocadmcp-local", "+ cem-autocadmcp-default", "+ cem-autocadmcp-local", "+ cem-autocadmcp"]
    assert before["mcpServers"]["autocad-mcp"] is FORMER  # the one it was given is not touched


def test_an_entry_of_the_same_name_that_runs_something_else_is_not_ours_to_remove():
    theirs = {"autocad-mcp": {"command": "other.exe"}}
    assert changed({"mcpServers": theirs}, PYTHON)[0]["mcpServers"]["autocad-mcp"] == theirs["autocad-mcp"]


def test_it_is_shown_first_and_written_with_a_copy(tmp_path, capsys):
    path = tmp_path / "claude_desktop_config.json"
    original = json.dumps({"mcpServers": {"autocad-mcp": FORMER, "ñ": {"command": "y"}}}).encode("utf-8")
    path.write_bytes(original)
    main([str(path), PYTHON])
    assert "- autocad-mcp" in capsys.readouterr().out and path.read_bytes() == original
    main([str(path), PYTHON, "--write"])
    copy = tmp_path / "claude_desktop_config.json.bak-autocad"
    assert copy.read_bytes() == original
    assert json.loads(path.read_text(encoding="utf-8"))["mcpServers"] == {"ñ": {"command": "y"}, **entries(PYTHON)}
    written = path.read_bytes()
    main([str(path), PYTHON, "--write"])  # again: nothing to change, so neither the file nor its copy is touched
    assert path.read_bytes() == written and copy.read_bytes() == original


def test_text_that_cannot_be_written_leaves_the_file_as_it_was(tmp_path):
    """Half a character is valid JSON, and no UTF-8: the file was opened, emptied, and left so."""
    path = tmp_path / "claude_desktop_config.json"
    original = b'{"name": "\\ud83d", "mcpServers": {}}'
    path.write_bytes(original)
    with pytest.raises(UnicodeEncodeError):
        main([str(path), PYTHON, "--write"])
    assert path.read_bytes() == original


@pytest.mark.parametrize("step", ["write", "fsync", "replace"])
def test_a_disk_that_fails_at_any_step_leaves_the_file_as_it_was(tmp_path, monkeypatch, step):
    path = tmp_path / "claude_desktop_config.json"
    original = json.dumps({"mcpServers": OTHERS}).encode("utf-8")
    path.write_bytes(original)

    def full(*arguments, **options):
        raise OSError(28, "No space left on device")

    if step == "write":
        real = tempfile.NamedTemporaryFile

        def half_written(*arguments, **options):
            file = real(*arguments, **options)
            write = file.write
            file.write = lambda data: (write(data[: len(data) // 2]), full())
            return file

        monkeypatch.setattr(client_config.tempfile, "NamedTemporaryFile", half_written)
    else:
        monkeypatch.setattr(os, step, full)
    with pytest.raises(OSError, match="No space left"):
        main([str(path), PYTHON, "--write"])
    assert path.read_bytes() == original
    assert {each.name for each in tmp_path.iterdir()} <= {path.name, path.name + ".bak-autocad"}


def test_the_file_is_never_half_written_for_whoever_reads_it(tmp_path, monkeypatch):
    path = tmp_path / "claude_desktop_config.json"
    path.write_text(json.dumps({"mcpServers": OTHERS}), encoding="utf-8")
    real, seen = os.replace, []

    def replace(source, target):
        seen.append((Path(source).parent, json.loads(path.read_bytes()), json.loads(Path(source).read_bytes())))
        real(source, target)

    monkeypatch.setattr(os, "replace", replace)
    main([str(path), PYTHON, "--write"])
    (folder, before, after), = seen
    assert folder == tmp_path and before == {"mcpServers": OTHERS}
    assert json.loads(path.read_bytes()) == after == {"mcpServers": {**OTHERS, **entries(PYTHON)}}


def test_a_first_configuration_is_made(tmp_path):
    path = tmp_path / "Claude" / "claude_desktop_config.json"
    main([str(path), PYTHON, "--write"])
    assert json.loads(path.read_text(encoding="utf-8")) == {"mcpServers": entries(PYTHON)}
    assert list(path.parent.iterdir()) == [path]
