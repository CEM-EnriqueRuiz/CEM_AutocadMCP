"""The 24 tools as an MCP client sees them: name, description, input schema and the role that reaches each.

No pywin32 here: the service runs on the server, with no AutoCAD (CEMENGAL/CEM_Workspace#72). What each tool does is
AutoCADCOMServer.run_tool (server.py), on the user's computer.

Cemengal: the definitions are the ones server.py published until #72, word for word (tests/fixtures/tools_list.json).
"""
import json

import jsonschema
import mcp.types as types
from cem_mcp_service.roles import Connection, Role


class AutoCadTool:
    """One tool: the lowest CEM role that may see and call it, and its definition. A lector reads, an editor also
    changes the drawing or the view, an admin also deletes everything or undoes what anybody did."""

    def __init__(self, role: str, definition: types.Tool):
        if role not in Role.NAMES:
            raise ValueError(f"Tool {definition.name}: unknown role {role!r}; one of {', '.join(Role.NAMES)}")
        self.role, self.name, self._definition = role, definition.name, definition

    def definition(self) -> types.Tool:
        return self._definition

    async def run(self, connection: Connection, arguments: dict | None) -> list[types.TextContent]:
        """The result as the text server.py gave until #72. A ValueError is input the schema refuses: the core answers
        it as an error, and nothing reaches AutoCAD."""
        arguments = arguments or {}
        try:
            jsonschema.validate(instance=arguments, schema=self._definition.inputSchema)
        except jsonschema.ValidationError as error:
            raise ValueError(f"Input validation error: {error.message}") from None
        try:
            answer = await connection.call(self.name, arguments)
            texts = [json.dumps(json.loads(answer["json"]), indent=2)]
            if answer.get("note"):  # what the connector adds while another AutoCAD is out of its reach
                texts.append(str(answer["note"]))
        except Exception as error:
            texts = [json.dumps({"error": f"Error calling tool {self.name}: {error}"})]
        return [types.TextContent(type="text", text=text) for text in texts]


ALL_TOOLS = [
    AutoCadTool("lector", types.Tool(
        name="get_drawing_info",
        description="Get information about the current AutoCAD drawing including layers "
                    "(the first max_layers; layers_truncated says when there are more)",
        inputSchema={
            "type": "object",
            "properties": {
                "max_layers": {  # Cemengal: docs/decisions/0005
                    "type": "integer",
                    "description": "Maximum number of layers to list (default 100)",
                    "minimum": 1
                }
            },
            "required": []
        }
    )),
    AutoCadTool("lector", types.Tool(
        name="get_entities",
        description="Get list of ALL entities in the current drawing with their properties and layer information "
                    "(stops after about 40 s on a large drawing; truncated says so)",
        inputSchema={
            "type": "object",
            "properties": {
                "max_entities": {
                    "type": "integer",
                    "description": "Maximum number of entities to retrieve (default: all entities)",
                    "minimum": 1
                }
            },
            "required": []
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="create_structure",
        description="Create a structured building element (wall, door, window, room) with automatic layer assignment and labeling",
        inputSchema={
            "type": "object",
            "properties": {
                "structure_type": {
                    "type": "string",
                    "description": "Type of structure (wall, door, window, room, furniture, etc.)",
                    "enum": ["wall", "door", "window", "room", "furniture", "electrical", "plumbing",
                             "hvac"]
                },
                "geometry_data": {
                    "type": "object",
                    "description": "Geometry data - use start/end for lines, center/radius for circles, corner1/corner2 for rectangles"
                },
                "color": {
                    "type": "string",
                    "description": "Color name (uses layer default if not specified)",
                    "default": "null"
                },
                "thickness": {
                    "type": "number",
                    "description": "Structure thickness (0.1 default for walls)",
                    "default": 0.0
                },
                "custom_layer": {
                    "type": "string",
                    "description": "Custom layer name (uses automatic layer if not specified)",
                    "default": "null"
                },
                "label": {
                    "type": "string",
                    "description": "Optional text label for the structure",
                    "default": "null"
                }
            },
            "required": ["structure_type", "geometry_data"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="create_or_get_layer",
        description="Create a new layer or get existing layer with specified properties",
        inputSchema={
            "type": "object",
            "properties": {
                "layer_name": {
                    "type": "string",
                    "description": "Name of the layer"
                },
                "color": {
                    "type": "string",
                    "description": "Layer color",
                    "default": "white"
                },
                "description": {
                    "type": "string",
                    "description": "Layer description",
                    "default": ""
                }
            },
            "required": ["layer_name"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="set_current_layer",
        description="Set the current active layer",
        inputSchema={
            "type": "object",
            "properties": {
                "layer_name": {
                    "type": "string",
                    "description": "Name of the layer to make active"
                }
            },
            "required": ["layer_name"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="create_line",
        description="Create a line in AutoCAD with optional color and thickness",
        inputSchema={
            "type": "object",
            "properties": {
                "start": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Start point [x, y] or [x, y, z]"
                },
                "end": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "End point [x, y] or [x, y, z]"
                },
                "color": {
                    "type": "string",
                    "description": "Color name (red, blue, green, yellow, cyan, magenta, white, black, gray, light_gray) or ACI number",
                    "default": "white"
                },
                "thickness": {
                    "type": "number",
                    "description": "Line thickness (creates parallel lines)",
                    "default": 0.0
                }
            },
            "required": ["start", "end"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="create_circle",
        description="Create a circle in AutoCAD with optional color and thickness",
        inputSchema={
            "type": "object",
            "properties": {
                "center": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Center point [x, y] or [x, y, z]"
                },
                "radius": {
                    "type": "number",
                    "description": "Circle radius"
                },
                "color": {
                    "type": "string",
                    "description": "Color name or ACI number",
                    "default": "white"
                },
                "thickness": {
                    "type": "number",
                    "description": "Circle thickness (creates concentric circles)",
                    "default": 0.0
                }
            },
            "required": ["center", "radius"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="create_rectangle",
        description="Create a rectangle in AutoCAD with optional color and thickness",
        inputSchema={
            "type": "object",
            "properties": {
                "corner1": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "First corner [x, y]"
                },
                "corner2": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Opposite corner [x, y]"
                },
                "color": {
                    "type": "string",
                    "description": "Color name or ACI number",
                    "default": "white"
                },
                "thickness": {
                    "type": "number",
                    "description": "Rectangle thickness",
                    "default": 0.0
                }
            },
            "required": ["corner1", "corner2"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="create_text",
        description="Create text in AutoCAD with optional color",
        inputSchema={
            "type": "object",
            "properties": {
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Text position [x, y] or [x, y, z]"
                },
                "text": {
                    "type": "string",
                    "description": "Text content"
                },
                "height": {
                    "type": "number",
                    "description": "Text height",
                    "default": 1.0
                },
                "color": {
                    "type": "string",
                    "description": "Text color name or ACI number",
                    "default": "white"
                }
            },
            "required": ["position", "text"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="create_arc",
        description="Create an arc in AutoCAD with optional color and thickness",
        inputSchema={
            "type": "object",
            "properties": {
                "center": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Center point [x, y] or [x, y, z]"
                },
                "radius": {
                    "type": "number",
                    "description": "Arc radius"
                },
                "start_angle": {
                    "type": "number",
                    "description": "Start angle in degrees (0° = positive X axis)"
                },
                "end_angle": {
                    "type": "number",
                    "description": "End angle in degrees"
                },
                "color": {
                    "type": "string",
                    "description": "Color name or ACI number",
                    "default": "white"
                },
                "thickness": {
                    "type": "number",
                    "description": "Arc thickness (creates parallel arcs with connecting lines)",
                    "default": 0.0
                }
            },
            "required": ["center", "radius", "start_angle", "end_angle"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="delete_entities_by_color",
        description="Delete all entities with a specific color",
        inputSchema={
            "type": "object",
            "properties": {
                "color": {
                    "type": "string",
                    "description": "Color name (red, blue, green, etc.) or ACI number"
                }
            },
            "required": ["color"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="delete_entity_by_handle",
        description="Delete a specific entity by its handle (get handle from get_entities)",
        inputSchema={
            "type": "object",
            "properties": {
                "handle": {
                    "type": "string",
                    "description": "Entity handle to delete"
                }
            },
            "required": ["handle"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="delete_entities_by_handles",
        description="Delete multiple entities by their handles",
        inputSchema={
            "type": "object",
            "properties": {
                "handles": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of entity handles to delete"
                }
            },
            "required": ["handles"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="delete_entities_by_type",
        description="Delete all entities of a specific type (e.g., 'AcDbLine', 'AcDbCircle', 'AcDbText', 'AcDbArc')",
        inputSchema={
            "type": "object",
            "properties": {
                "entity_type": {
                    "type": "string",
                    "description": "AutoCAD entity type (e.g., AcDbLine, AcDbCircle, AcDbText, AcDbArc)"
                }
            },
            "required": ["entity_type"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="delete_entities_by_layer",
        description="Delete all entities on a specific layer",
        inputSchema={
            "type": "object",
            "properties": {
                "layer_name": {
                    "type": "string",
                    "description": "Layer name (e.g., '0' for default layer, 'WALLS', 'DOORS', etc.)"
                }
            },
            "required": ["layer_name"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="delete_entities_by_type_and_color",
        description="Delete entities of a specific type AND color (e.g., only green text, only red lines)",
        inputSchema={
            "type": "object",
            "properties": {
                "entity_type": {
                    "type": "string",
                    "description": "AutoCAD entity type (e.g., AcDbText, AcDbLine, AcDbCircle, AcDbArc)"
                },
                "color": {
                    "type": "string",
                    "description": "Color name (red, blue, green, etc.) or ACI number"
                }
            },
            "required": ["entity_type", "color"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="delete_last_entities",
        description="Delete the last N entities created (most recent entities)",
        inputSchema={
            "type": "object",
            "properties": {
                "count": {
                    "type": "integer",
                    "description": "Number of recent entities to delete",
                    "default": 1,
                    "minimum": 1
                }
            },
            "required": []
        }
    )),
    AutoCadTool("admin", types.Tool(
        name="delete_all_entities",
        description="Delete ALL entities in the drawing (requires confirmation)",
        inputSchema={
            "type": "object",
            "properties": {
                "confirm": {
                    "type": "boolean",
                    "description": "Must be set to true to confirm deletion of all entities",
                    "default": False
                }
            },
            "required": ["confirm"]
        }
    )),
    AutoCadTool("admin", types.Tool(
        name="undo_last_operation",
        description="Undo the last operation in AutoCAD (equivalent to Ctrl+Z)",
        inputSchema={
            "type": "object",
            "properties": {},
            "required": []
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="change_entity_color",
        description="Change the color of an existing entity by its handle",
        inputSchema={
            "type": "object",
            "properties": {
                "handle": {
                    "type": "string",
                    "description": "Entity handle (get from get_entities)"
                },
                "color": {
                    "type": "string",
                    "description": "New color name or ACI number"
                }
            },
            "required": ["handle", "color"]
        }
    )),
    AutoCadTool("editor", types.Tool(
        name="zoom_extents",
        description="Zoom to show all objects in the drawing",
        inputSchema={
            "type": "object",
            "properties": {},
            "required": []
        }
    )),
    # Cemengal: the complete read-only export, in the background (docs/decisions/0006)
    AutoCadTool("lector", types.Tool(
        name="export_drawing",
        description="Start a complete, read-only export of an open drawing to one JSON file: model "
                    "space and every layout with its viewports, all entities with their geometry, "
                    "TEXT/MTEXT, leaders, dimensions (measurement, override and displayed text), "
                    "block inserts with attributes and the referenced block definitions, and a count "
                    "by type of what was read or skipped and why. Returns at once with job_id and the "
                    "output path; follow it with get_export_status. A limit ends the job as failed, "
                    "never as a shorter file. Exports are temporary files under "
                    "%TEMP%\\Cemengal\\AutocadMCP\\exports, which keeps the last 3 exports for 7 days "
                    "at most, whatever their size; the newest export (and the newest complete one) "
                    "is never pruned.",
        inputSchema={
            "type": "object",
            "properties": {
                "document": {
                    "type": "string",
                    "description": "Name or full path of one of the open drawings (default: the active one)"
                },
                "max_entities": {"type": "integer", "minimum": 1,
                                 "description": "Fail beyond this many entities (default 200000)"},
                "max_seconds": {"type": "number", "minimum": 1,
                                "description": "Fail after this many seconds (default 3600)"},
                "max_bytes": {"type": "integer", "minimum": 1,
                              "description": "Fail when the file would exceed this size (default 100 MB)"},
                "block_depth": {"type": "integer", "minimum": 0,
                                "description": "How deep to follow nested block definitions (default 4)"}
            },
            "required": []
        }
    )),
    AutoCadTool("lector", types.Tool(
        name="get_export_status",
        description="State of an export_drawing job (running, done, failed or cancelled), entities "
                    "read and total per layout, elapsed time, speed, the output path and, on failure, "
                    "the reason",
        inputSchema={
            "type": "object",
            "properties": {"job_id": {"type": "string", "description": "From export_drawing"}},
            "required": ["job_id"]
        }
    )),
    AutoCadTool("lector", types.Tool(
        name="cancel_export",
        description="Ask a running export_drawing job to stop; it ends as cancelled and keeps a "
                    ".failed.json with the reason",
        inputSchema={
            "type": "object",
            "properties": {"job_id": {"type": "string", "description": "From export_drawing"}},
            "required": ["job_id"]
        }
    )),]
