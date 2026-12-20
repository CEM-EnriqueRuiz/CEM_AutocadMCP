"""Cemengal's AutoCAD MCP (cem-autocadmcp): the tools, the service, its bridge, the connector and the local mode."""
import sys
from importlib.util import find_spec

if find_spec("cem_mcp_service") is None:  # not on PyPI, so no project may declare it (CEM_PythonExtended/software_mcp)
    sys.exit("autocad_mcp needs cem-mcp-service, which is not on PyPI. Install it in this environment: "
             "python -m pip install -e <CEM_PythonExtended>/software_mcp -e .")

__version__ = "1.0.0"
