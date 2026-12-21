"""setup_claude.ps1 writes its transcript to %TEMP%\\Cemengal\\AutocadMCP before the .venv (and so the Python
helper) exists, so it carries its own prune with the TempFolder contract (root decision 0031 §4). This runs
that function, cut out of the script, against a scratch folder."""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "setup_claude.ps1"
DAY = 24 * 3600
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")


def prune_function():
    text = SCRIPT.read_text(encoding="utf-8-sig")
    match = re.search(r"# >>> prune\r?\n(.*?)# <<< prune", text, re.DOTALL)
    assert match, "setup_claude.ps1 has no '# >>> prune' ... '# <<< prune' block"
    return match.group(1)


def write(path, size, age_days):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    stamp = time.time() - age_days * DAY
    os.utime(path, (stamp, stamp))
    return path


def run_prune(folder, max_bytes):
    script = prune_function() + f"\nInvoke-CemTempPrune -Dir '{folder}' -MaxBytes {max_bytes}\n"
    subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script], check=True, timeout=60)


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_prune_follows_the_temp_folder_contract(tmp_path):
    old = write(tmp_path / "setup-20261001.log", 10, age_days=8)
    old_kind = write(tmp_path / "Kind" / "a.png", 10, age_days=20)
    oldest_recent = write(tmp_path / "a.log", 100, age_days=3)
    newer = write(tmp_path / "b.log", 100, age_days=2)
    newest = write(tmp_path / "c.log", 100, age_days=1)
    locked = write(tmp_path / "locked.log", 10, age_days=9)
    with open(locked, "rb"):
        run_prune(tmp_path, max_bytes=250)
    assert not old.exists() and not old_kind.exists()
    assert not oldest_recent.exists()
    assert newer.exists() and newest.exists()
    assert locked.exists()


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_prune_never_throws_on_a_missing_folder(tmp_path):
    run_prune(tmp_path / "missing", max_bytes=1)


def claude_configs(local, roaming):
    text = SCRIPT.read_text(encoding="utf-8-sig")
    match = re.search(r"# >>> configs\r?\n(.*?)# <<< configs", text, re.DOTALL)
    assert match, "setup_claude.ps1 has no '# >>> configs' ... '# <<< configs' block"
    script = match.group(1) + f"\nGet-ClaudeConfigs -LocalAppData '{local}' -AppData '{roaming}' | % {{ $_ }}\n"
    run = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
                         check=True, timeout=60, capture_output=True, text=True)
    return [Path(line) for line in run.stdout.splitlines() if line.strip()]


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_finds_the_claude_data_config_of_the_current_msix_app(tmp_path):
    r"""Since 2026-10-20 Claude Desktop keeps its config in %LOCALAPPDATA%\Claude-Data\claude_<id>\; the old
    Packages\Claude_<id>\LocalCache\Roaming\Claude folder only holds a .user-data-left marker."""
    local, roaming = tmp_path / "Local", tmp_path / "Roaming"
    current = write(local / "Claude-Data" / "claude_abc" / "claude_desktop_config.json", 2, 0)
    (local / "Packages" / "Claude_abc" / "LocalCache" / "Roaming" / "Claude").mkdir(parents=True)
    assert claude_configs(local, roaming) == [current]


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_still_finds_the_older_installs(tmp_path):
    local, roaming = tmp_path / "Local", tmp_path / "Roaming"
    msix = write(local / "Packages" / "Claude_abc" / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json", 2, 0)
    classic = write(roaming / "Claude" / "claude_desktop_config.json", 2, 0)
    assert sorted(claude_configs(local, roaming)) == sorted([msix, classic])


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_creates_the_classic_config_when_there_is_none(tmp_path):
    local, roaming = tmp_path / "Local", tmp_path / "Roaming"
    assert claude_configs(local, roaming) == [roaming / "Claude" / "claude_desktop_config.json"]


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_prune_follows_the_exports_rule(tmp_path):
    """The twin keeps exports\\ as TempFolder does (known gap 16): the last 3, 7 days, never the newest."""
    from test_temp_files import exports_scenario
    kept, deleted = exports_scenario(tmp_path)
    run_prune(tmp_path, max_bytes=250)
    assert [p.name for p in kept if not p.exists()] == []
    assert [p.name for p in deleted if p.exists()] == []
    e = tmp_path / "exports"
    for p in list(e.iterdir()):
        p.unlink()
    newest, complete, older = write(e / "r.failed.json", 10, 9), write(e / "g.json", 10, 10), write(e / "o.json", 10, 12)
    run_prune(tmp_path, max_bytes=250)
    assert newest.exists() and complete.exists() and not older.exists()


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_prune_agrees_with_tempfolder_on_an_old_second_complete_export(tmp_path):
    from test_temp_files import qa1_scenario
    keep, drop = qa1_scenario(tmp_path / "exports")
    run_prune(tmp_path, max_bytes=250)
    assert all(p.exists() for p in keep) and not any(p.exists() for p in drop)


def run_blocks(code, *names):
    text = SCRIPT.read_text(encoding="utf-8-sig")
    blocks = [re.search(rf"# >>> {name}\r?\n(.*?)# <<< {name}", text, re.DOTALL).group(1) for name in names]
    done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", "\n".join([*blocks, code])],
                          timeout=60, capture_output=True, text=True)
    return done


class Workspace:
    """A folder with a list of repos, as the Cemengal workspace's, and what Find-CemCore says from a clone of this repo."""

    def __init__(self, folder, own="CEM_IA/CEM_AutocadMCP", core="shared/python", made=True):
        self.folder, self.core = folder, folder / "shared" / "python" / "software_mcp"
        if made:
            write(self.core / "pyproject.toml", 1, 0)
        listed = folder / "tools" / "workspace" / "repos.json"
        listed.parent.mkdir(parents=True)
        repos = [{"name": name, "path": path} for name, path in (("CEM_AutocadMCP", own), ("CEM_PythonExtended", core)) if path]
        listed.write_text(json.dumps({"repos": repos}), encoding="utf-8")


def found_from(repo):
    repo.mkdir(parents=True, exist_ok=True)
    done = run_blocks(f"try {{ Find-CemCore -From '{repo}' }} catch {{ \"REFUSED $_\" }}", "core")
    return done.stdout.replace("\r\n", "").strip() or done.stderr


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_finds_the_core_where_the_workspaces_list_of_repos_says(tmp_path):
    space = Workspace(tmp_path)
    assert found_from(tmp_path / "CEM_IA" / "CEM_AutocadMCP") == str(space.core)


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
@pytest.mark.parametrize("core, said", [("", "is not in the workspace's list"), ("../elsewhere", "outside the workspace"),
                                        ("C:/elsewhere", "outside the workspace"), ("shared/python", "clone it at")])
def test_setup_refuses_a_core_that_is_not_in_its_place(tmp_path, core, said):
    Workspace(tmp_path, core=core, made=False)
    answer = found_from(tmp_path / "CEM_IA" / "CEM_AutocadMCP")
    assert answer.startswith("REFUSED") and said in answer


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
@pytest.mark.parametrize("own", ["", "elsewhere", "../CEM_AutocadMCP", "C:/CEM_AutocadMCP"])
def test_setup_passes_over_a_list_that_is_not_this_clones(tmp_path, own):
    """CWE-427: whoever writes a list in some folder above would choose what is installed. Nearer or not, it is not taken."""
    repo = tmp_path / "CEM_IA" / "CEM_AutocadMCP"
    theirs = Workspace(tmp_path / "CEM_IA", own=own)
    answer = found_from(repo)
    assert answer.startswith("REFUSED no tools\\workspace\\repos.json above") and "CEM_AutocadMCP" in answer
    assert str(theirs.folder / "tools" / "workspace" / "repos.json") in answer and "Nothing was installed" in answer
    assert found_from(repo) != str(theirs.core)
    assert found_from(repo) == answer
    ours = Workspace(tmp_path)  # further up, and the right one
    assert found_from(repo) == str(ours.core)


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_with_no_list_at_all_says_so(tmp_path):
    answer = found_from(tmp_path / "alone")
    assert answer.startswith("REFUSED no tools\\workspace\\repos.json above") and "Not this clone's" not in answer


def test_setup_looks_for_the_core_before_it_makes_or_installs_anything():
    text = SCRIPT.read_text(encoding="utf-8-sig")
    looked = text.index("$core = Find-CemCore")
    assert looked < text.index('"venv"') and looked < text.index("pip install")


def test_setup_starts_python_without_the_code_of_the_folder_it_runs_in():
    """CWE-427: with -m or -c, Python looks for its modules in that folder first, unless it is told -P."""
    lines = [line.strip() for line in SCRIPT.read_text(encoding="utf-8-sig").splitlines()]
    starts = [line for line in lines if re.search(r'(& \$venvPy|& \$py\[0\]|\.Arguments =)', line)]
    assert len(starts) >= 7
    assert [line for line in starts if "-P" not in line] == []


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
@pytest.mark.parametrize("code", [0, 1])
def test_setup_runs_the_cores_sign_in_installer_and_goes_on_without_the_window(tmp_path, code):
    """CEMENGAL/CEM_Workspace#72: the installer itself is the core's, and is tested there."""
    core = tmp_path / "a folder"
    core.mkdir()
    (core / "install_sign_in.ps1").write_text(f"Write-Output 'the core ran'\nexit {code}\n", encoding="ascii")
    done = run_blocks(f"$ErrorActionPreference = 'Stop'\nInstall-CemSignIn -Core '{core}'\nWrite-Host 'and goes on'", "sign-in")
    assert "the core ran" in done.stdout and "and goes on" in done.stdout, done.stderr
    assert ("cannot sign in" in done.stdout) == bool(code)


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_leaves_a_shortcut_that_starts_the_connector(tmp_path):
    python = tmp_path / "a folder" / "python.exe"
    write(python, 1, 0)
    read = (f"$l = (New-Object -ComObject WScript.Shell).CreateShortcut('{tmp_path / 'CEM_AutocadMCP.lnk'}'); "
            "$l.TargetPath; $l.Arguments; $l.WindowStyle")
    done = run_blocks(f"New-CemConnectorShortcut -Folder '{tmp_path}' -Python '{python}'; {read}", "shortcut")
    # 7, minimized: what the person must see comes up in a dialog (CEMENGAL/CEM_Workspace#76)
    assert done.stdout.splitlines()[-3:] == [str(python), "-P -m autocad_mcp --transport connector", "7"], done.stderr
