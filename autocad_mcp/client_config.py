"""Claude Desktop's configuration file, as setup_claude.ps1 leaves it (CEMENGAL/CEM_Workspace#72): this server's three
entries in, and out the ones the same script registered under its former names, which would not start any more.

    python -m autocad_mcp.client_config <file> <python>           says what would change
    python -m autocad_mcp.client_config <file> <python> --write   does it, with a copy of the file beside it
"""
import json
import os
import sys
import tempfile
from pathlib import Path

from .profile import AUTOCAD

FORMER = "autocad_mcp.server"  # the module every entry of the former script ran
FORMER_NAMES = ("autocad-mcp", "cem-autocadmcp-local")


def entries(python):
    start = ["-P", "-m", "autocad_mcp"]  # -P: never the code of the folder it starts in (CWE-427)
    bridge = [*start, "--transport", "bridge"]
    local = f"http://localhost:{AUTOCAD.default_port}{AUTOCAD.mcp_path}"
    return {
        "cem-autocadmcp-default": {"command": python, "args": start},
        "cem-autocadmcp-local": {"command": python, "args": bridge, "env": {AUTOCAD.url_env: local}},
        "cem-autocadmcp": {"command": python, "args": bridge},
    }


def is_former(name, entry):
    """Registered by the former script: by its name and by what it runs, both."""
    return name in FORMER_NAMES and isinstance(entry, dict) and FORMER in (entry.get("args") or [])


def changed(config, python):
    """The configuration with our entries, and one line for each change; everything else as it was."""
    servers = dict(config.get("mcpServers") or {})
    lines = []
    for name in [name for name, entry in servers.items() if is_former(name, entry)]:
        del servers[name]
        lines.append(f"- {name}: se quita (arrancaba {FORMER}, que ya no es un servidor)")
    for name, entry in entries(python).items():
        if servers.get(name) != entry:
            lines.append(f"{'~' if name in servers else '+'} {name}: {' '.join(entry['args'])}")
            servers[name] = entry
    return {**config, "mcpServers": servers}, lines


def replace(path, data):
    """All of it or nothing: whatever fails, the file is as it was."""
    path = path.resolve()  # the file itself, if this is a link to it
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f"{path.name}.", suffix=".new", delete=False) as file:
        new = file.name
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            os.replace(new, path)
        except BaseException:
            file.close()
            os.unlink(new)
            raise


def main(arguments):
    path, python = Path(arguments[0]), arguments[1]
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    config, lines = changed(json.loads(text) if text.strip() else {}, python)
    print(path)
    print("\n".join(f"  {line}" for line in lines) or "  (nada que cambiar)")
    if "--write" in arguments and lines:
        data = json.dumps(config, indent=2, ensure_ascii=False).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if text:
            path.with_name(path.name + ".bak-autocad").write_bytes(path.read_bytes())
        replace(path, data)
        print("  hecho")


if __name__ == "__main__":
    main(sys.argv[1:])
