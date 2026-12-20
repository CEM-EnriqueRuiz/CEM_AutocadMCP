"""server/run_service.sh: a few lines that give the core's start script this service's names (CEMENGAL/CEM_Workspace#72).
The core tests its own script; here an invented one in its place says what it was called with."""
import re
import shutil
import subprocess
from pathlib import Path

from autocad_mcp.profile import AUTOCAD

REPO = Path(__file__).resolve().parents[1]
WRAPPER = REPO / "server" / "run_service.sh"


def git_bash():
    """Git's own bash, beside the git every checkout needs; the `bash` on PATH may be WSL's."""
    core = subprocess.run(["git", "--exec-path"], capture_output=True, text=True, check=True).stdout.strip()
    bash = Path(core).parents[2] / "bin" / "bash.exe"
    assert bash.is_file(), f"no bash at {bash}"
    return str(bash)


def test_it_calls_the_core_with_this_services_names(tmp_path):
    repo = tmp_path / "CEM_IA" / "CEM_AutocadMCP"
    core = tmp_path / "CEM_PythonExtended" / "software_mcp"
    (repo / "server").mkdir(parents=True)
    core.mkdir(parents=True)
    shutil.copyfile(WRAPPER, repo / "server" / "run_service.sh")
    (core / "run_service.sh").write_bytes(b'#!/usr/bin/env bash\nprintf "%s\\n" "$@"\n(cd "${12}" && pwd -W)\n')
    ran = subprocess.run([git_bash(), (repo / "server" / "run_service.sh").as_posix(), "--stop"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    *given, folder = ran.stdout.splitlines()
    assert given[:11] == ["--module", "autocad_mcp", "--label", AUTOCAD.service_label,"--path", "/autocad",
                          "--port", str(AUTOCAD.default_port), "--env", AUTOCAD.url_env.removesuffix("_HUB_URL"), "--server-dir"]
    assert given[12:] == ["--stop"]
    assert Path(folder) == repo.resolve()  # where this repo's .venv is, not server/
    assert AUTOCAD.mcp_path.startswith("/autocad/")


def test_the_script_keeps_unix_line_endings_in_every_checkout():
    """With core.autocrlf, git would write it with CRLF, and bash does not run that."""
    assert b"\r" not in WRAPPER.read_bytes()
    said = subprocess.run(["git", "check-attr", "eol", "--", "server/run_service.sh"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    assert re.search(r"eol: lf$", said.strip())
