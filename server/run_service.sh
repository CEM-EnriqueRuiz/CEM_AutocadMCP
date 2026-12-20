#!/usr/bin/env bash
# Start the AutocadMCP service on this server, or stop it with --stop (CEMENGAL/CEM_Workspace#72). Everything it does, and
# its overrides (CEM_AUTOCADMCP_PYTHON, _SERVICE_PORT, _CEM_API_CERT), is in the core's script, one for every software.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec bash "$REPO/../../CEM_PythonExtended/software_mcp/run_service.sh" \
  --module autocad_mcp --label AutocadMCP --path /autocad --port 7449 --env CEM_AUTOCADMCP --server-dir "$REPO" "$@"
