---
title: "CEMENGAL/CEM_Workspace#12: the MCP entry follows the repo's name (cem-autocadmcp-local)"
type: source
updated: 2026-11-28
sources: [https://github.com/CEMENGAL/CEM_Workspace/issues/12, "the coordinator's brief of 2026-11-28 (task_864677fab79c)", "the coordinator's answers of 2026-11-28", .mcp.json, .claude/settings.local.json, autocad_mcp/server.py, setup_claude.ps1, live_test.py, tests/test_mcp_names.py]
related: [../../index.md, ../../modules/server.md, ../../modules/scripts.md, ../../workflows/connect-an-agent.md, ../../workflows/live-test.md, ../commits/2026-11.md]
tags: [issue, mcp, naming, cross-repo]
---

# CEMENGAL/CEM_Workspace#12

**Issue:** https://github.com/CEMENGAL/CEM_Workspace/issues/12. This page is this repo's part of the workspace-wide
rename of the Cemengal MCP entries. Root [0050](../../../../../docs/decisions/0050-skills-and-wikis-live-on-the-platform.md)
point 8 records the rule.

## The rule

The user, 2026-11-28: «MCPs are named as repos and agents and only include -local where point to localhost instead
of production...but no "cem" oonly», and on renaming them all: «All of them, perhaps even that helps to ease automatic
generation of mcp tool in root». Each Cemengal MCP entry is `cem-<its repo, lowercase>`, with `-local` while it runs
on the user's computer; the plain name is kept for a production version. The server names itself `cem-<repo>`, with
no `-local`, because it is the same program wherever it runs.

## What changed

| Where | Before | After |
|---|---|---|
| `.mcp.json` key | `autocad-mcp` | `cem-autocadmcp-local` |
| `.claude/settings.local.json` (tracked here), `enabledMcpjsonServers` | `autocad-mcp` | `cem-autocadmcp-local` |
| `autocad_mcp/server.py`: `Server(...)` and `InitializationOptions(server_name=...)`, now one `SERVER_NAME` | `autocad-com-mcp` | `cem-autocadmcp` |
| `setup_claude.ps1`: the Claude Desktop entry it writes | `autocad-mcp` | `cem-autocadmcp-local`; it removes an existing `autocad-mcp` entry so a re-run does not leave two |
| `live_test.py`: the Claude Desktop entry it reads | `autocad-mcp` | `cem-autocadmcp-local` (without it, it falls back to this repo's `.venv`, the same program) |
| Claude Code tool names | `mcp__autocad-mcp__<tool>` | `mcp__cem-autocadmcp-local__<tool>` |
| The skill's trigger | `autocad-mcp` | `cem-autocadmcp-local` |

`tests/test_mcp_names.py` (new) pins the `.mcp.json` key, the tracked settings, `SERVER_NAME` and the handshake's
use of it, and the names in `setup_claude.ps1` and `live_test.py`. No test pinned either name before.

## Decisions and what was rejected

- **The tracked `.claude/settings.local.json` changes in this commit** (the coordinator, 2026-11-28). Rejected:
  leaving it to the root's readiness `--fix`, which would have left the tracked file naming an entry that no longer
  exists.
- **Upstream's README keeps `autocad-mcp`** (the coordinator, 2026-11-28): its lines document upstream's own entry;
  the wiki carries the Cemengal name ([0001](../../decisions/0001-minimal-marked-divergence-from-upstream.md)).
  Rejected: renaming them, a divergence in upstream text with no gain.
- **Not renamed:** the `pyproject.toml` distribution and console-script name `autocad-com-mcp` (a package name, not
  an MCP name), the `.bak-autocad` backup suffix, and past log and source entries.
- **The setup drops the old Claude Desktop entry.** Rejected: keeping both, which would start the same server twice
  in Claude Desktop.

**Tests:** 202 passed, 1 skipped (a file symlink needs a privilege on this machine). No live run: nothing in a tool's
behaviour changed, and the brief forbids touching AutoCAD for the rename. Claude Desktop picks up the new name at the
next `setup_claude.bat`; Claude Code at its next start. Pushed to `main`; the coordinator regenerates the client
copies with the root's readiness `--fix`.
