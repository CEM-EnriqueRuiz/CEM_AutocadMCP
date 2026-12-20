#!/usr/bin/env python3
"""
Enhanced AutoCAD MCP Server - Complete Working Version with Colors, Thickness, Delete Tools, and Layer Management
Added: Layer-based grouping for structures and complete entity retrieval

Cemengal: only AutoCAD's side, over COM. The MCP side is in tools.py and __main__.py (CEMENGAL/CEM_Workspace#72)
"""

import time
import math
from typing import Any, Dict, List, Tuple
import win32com.client
import pythoncom
from cem_mcp_service.desktop.windows import ComCall

import os

ACAD_REGEN_ALL = 1  # AcRegenType.acAllViewports (literal: win32com constants are empty without makepy)
ACAD_PROGID = os.environ.get("ACAD_PROGID", "")  # force one, e.g. AutoCAD.Application.26
OP_DELAY = float(os.environ.get("ACAD_OP_DELAY", "0.05"))
# Cemengal: seconds a listing may run, so a call ends inside Claude Desktop's 60 s (docs/decisions/0005)
TOOL_BUDGET = float(os.environ.get("ACAD_TOOL_BUDGET", "40"))
BUSY_MESSAGE = "AutoCAD stayed busy (is a command or dialog open?)"
# Cemengal: never add a drawing the user did not ask for; say so instead (docs/decisions/0004)
NO_DRAWING = "No drawing is open in AutoCAD. Ask the user to open or create one in AutoCAD, then retry."

# Cemengal: the complete read-only export, run in the background (docs/decisions/0006)
from autocad_mcp.export import ExportJobs, Limits

is_busy = ComCall.is_busy  # Cemengal: the shared core's (docs/decisions/0002, CEMENGAL/CEM_Workspace#72)


CHANGED = "the drawing changed meanwhile"


class SpaceWalk:
    """Cemengal: what a bulk delete looks at in model space, one by one: the entities there when it began, from one on
    (CEMENGAL/CEM_Workspace#72). New ones always go behind those and none moves up. So while the last of those is right
    before `end`, which goes down with each delete, nobody else erased any, and whatever was read before `end` is one of them.
    Not seen: an UNDO that brings some back while as many others go, between two checks."""

    NEAR = 5  # how many handles it keeps at each end, and how far down it looks for them

    def __init__(self, space, matches, ready, count=None):
        """`count`: only that many, the last ones. `ready` repeats each call that AutoCAD refuses, and only that one: what the
        user draws meanwhile was not there when it began"""
        self.space, self.matches, self.lost = space, matches, False
        self.end = ready(lambda: int(space.Count))
        self.first = 0 if count is None else self.end - min(max(count, 0), self.end)
        self.at = self.checked = self.first
        try:
            self.lasts, self.before = self._known(self.end, ready), self._known(self.first, ready)
        except Exception as e:
            if is_busy(e) or ready(lambda: int(space.Count)) >= self.end:
                raise
            raise Exception(CHANGED)  # the last one went after it counted them
        if not ready(self.check):
            raise Exception(CHANGED)

    def _handle(self, i, ready=lambda call: call()):
        """None for the place before the first one"""
        if i < 0:
            return None
        entity = ready(lambda: self.space.Item(i))
        return str(ready(lambda: entity.Handle))

    def _down(self, place, steps):
        return range(place - 1, max(place - 1 - steps, -2), -1)

    def _known(self, place, ready):
        """The handles right before a place, the nearest first, up to one that cannot be read"""
        known = []
        for i in self._down(place, self.NEAR):
            try:
                known.append(self._handle(i, ready))
            except Exception as e:
                if is_busy(e) or not known:
                    raise
                break
        return known

    def _find(self, known, place, steps=NEAR):
        """Down from a place, the first of `known` still there: the place after it, and those known from it on; else None"""
        for i in self._down(place, steps):
            try:
                handle = self._handle(i)
            except Exception as e:
                if is_busy(e):
                    raise
                continue
            if handle in known:
                return i + 1, known[known.index(handle):]
        return None

    def check(self) -> bool:
        """Whether nobody else erased any since the last check. If somebody did, it looks for where they are now and goes back
        to the first that may not have been looked at: what was read before is worth nothing. `lost`: it cannot tell"""
        if self._find(self.lasts[:1], self.end, 1):
            self.checked = self.at
            return True
        lasts = self._find(self.lasts, min(int(self.space.Count), self.end + 1))
        before = self._find(self.before, self.first)
        self.lost = not lasts or not before or lasts[0] > self.end  # higher up: some came back
        if self.lost:
            self.back()
            return False
        gone = self.end - lasts[0]
        (self.end, self.lasts), (self.first, self.before) = lasts, before
        self.at = self.checked = max(self.first, self.checked - gone)
        return False

    @property
    def left(self) -> int:
        return max(0, self.end - self.at)

    @property
    def state(self):
        """What tells a later call that the drawing is as this one left it"""
        return self.end, self.lasts[0]

    def back(self):
        """It stops without a check: what it looked at since the last one counts as not looked at"""
        self.at = self.checked

    def over(self) -> bool:
        """With none left to look at: whether none was jumped over"""
        if self.at != self.checked:
            self.check()
        return not (self.left or self.lost)

    def look(self):
        """The next entity; None when it is not one to delete"""
        entity = self.space.Item(self.at)
        return entity if self.matches(entity) else None

    def pass_by(self, found: bool):
        self.at += 1
        if found:  # it was checked
            self.checked = self.at

    def deleted(self):
        self.end -= 1


class HandleWalk:
    """Cemengal: what delete_entities_by_handles looks at: each handle, by `find` (CEMENGAL/CEM_Workspace#72)"""

    lost = False

    def __init__(self, find, handles):
        self.find, self.handles, self.not_found = find, list(handles), []

    @property
    def left(self) -> int:
        return len(self.handles)

    def look(self):
        return self.find(self.handles[0])

    def pass_by(self, found: bool):
        handle = self.handles.pop(0)
        if not found:
            self.not_found.append(handle)

    def deleted(self):
        self.handles.pop(0)

    def check(self) -> bool:
        return True

    back = over = check


class AutoCADCOMServer:
    def __init__(self, find=None):
        self._find = find  # Cemengal: gives one AutoCAD and never another (program.py); None: the first running (#72)
        self.acad_app = None
        self.doc = None
        self.connected = False
        self.last_error = ""
        self.exports = ExportJobs(is_busy=is_busy)  # Cemengal: docs/decisions/0006
        self._unfinished = {}  # Cemengal: where a bulk delete stopped, for the same call again (#72)
        self._cut = {}  # Cemengal: by drawing, what delete_last_entities left when it stopped (#72)

        # AutoCAD Color Index (ACI) mappings
        self.color_map = {
            "red": 1,
            "yellow": 2,
            "green": 3,
            "cyan": 4,
            "blue": 5,
            "magenta": 6,
            "white": 7,
            "gray": 8,
            "light_gray": 9,
            "black": 0,
            "bylayer": 256,
            "byblock": 0
        }

        # Layer definitions for different structure types
        self.layer_definitions = {
            "walls": {"name": "WALLS", "color": "white", "description": "Building walls and partitions"},
            "doors": {"name": "DOORS", "color": "green", "description": "Door openings and frames"},
            "windows": {"name": "WINDOWS", "color": "cyan", "description": "Window openings and frames"},
            "furniture": {"name": "FURNITURE", "color": "yellow", "description": "Furniture and fixtures"},
            "electrical": {"name": "ELECTRICAL", "color": "red", "description": "Electrical fixtures and outlets"},
            "plumbing": {"name": "PLUMBING", "color": "blue", "description": "Plumbing fixtures and pipes"},
            "hvac": {"name": "HVAC", "color": "magenta", "description": "HVAC ducts and equipment"},
            "structure": {"name": "STRUCTURE", "color": "gray", "description": "Structural elements"},
            "annotation": {"name": "ANNOTATION", "color": "white", "description": "Text and dimensions"},
            "site": {"name": "SITE", "color": "green", "description": "Site elements and landscaping"},
            "utilities": {"name": "UTILITIES", "color": "red", "description": "Utility lines and equipment"}
        }

    def create_variant_point(self, x: float, y: float, z: float = 0.0) -> object:
        """Create VARIANT point - the method that works"""
        return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(x), float(y), float(z)])

    def create_variant_array(self, flat_coords: List[float]) -> object:
        """Create VARIANT array - the method that works"""
        return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(x) for x in flat_coords])

    def call_when_ready(self, func):
        """Cemengal: run one COM call, retrying while AutoCAD is busy (is_busy); raise anything else (0002)."""
        return ComCall.when_ready(func)

    def safe_operation(self, operation_func, delay: float = None):
        """Run a COM operation, retrying while AutoCAD reports it is busy."""
        try:
            result = self.call_when_ready(operation_func)  # Cemengal: the AttributeError race too (0002)
        except Exception as e:
            self.last_error = BUSY_MESSAGE if is_busy(e) else str(e)
            return None
        if OP_DELAY:
            time.sleep(OP_DELAY)
        return result

    def get_color_index(self, color: str) -> int:
        """Get AutoCAD color index from color name"""
        if isinstance(color, int):
            return color
        color_lower = color.lower()
        return self.color_map.get(color_lower, 7)  # Default to white

    def show(self, entity):
        """Cemengal: redraw one new entity. A Regen of the drawing took 1.7-3 s on a 6,947-layer Civil 3D
        drawing, and ran once per created line (docs/decisions/0005)."""
        try:
            entity.Update()
        except Exception:
            pass

    def set_entity_color(self, entity, color):
        """Set color for an entity"""
        try:
            color_index = self.get_color_index(color)
            entity.Color = color_index
        except Exception:
            pass  # Ignore color setting errors

    def create_or_get_layer(self, layer_name: str, color: str = "white", description: str = "") -> bool:
        """Create a new layer or get existing layer"""
        if not self.ensure_connection():
            return False

        try:
            layers = self.doc.Layers

            # Check if layer already exists
            layer_exists = False
            try:
                existing_layer = layers.Item(layer_name)
                layer_exists = True
            except:
                layer_exists = False

            if not layer_exists:
                # Create new layer
                new_layer = layers.Add(layer_name)
                color_index = self.get_color_index(color)
                new_layer.Color = color_index

                # Set layer description if possible
                try:
                    new_layer.Description = description
                except:
                    pass  # Description property might not be available in all AutoCAD versions

            return True
        except Exception as e:
            return False

    def set_current_layer(self, layer_name: str) -> bool:
        """Set the current active layer"""
        if not self.ensure_connection():
            return False

        try:
            layers = self.doc.Layers
            layer = layers.Item(layer_name)
            self.doc.ActiveLayer = layer
            return True
        except Exception:
            return False

    def ensure_structure_layers(self):
        """Ensure all predefined structure layers exist"""
        for layer_type, layer_info in self.layer_definitions.items():
            self.create_or_get_layer(
                layer_info["name"],
                layer_info["color"],
                layer_info["description"]
            )

    def ensure_structure_layer(self, layer_name: str):
        """Cemengal: create one predefined structure layer, only when a write needs it (docs/decisions/0004)."""
        for layer_info in self.layer_definitions.values():
            if layer_info["name"] == layer_name:
                self.create_or_get_layer(layer_info["name"], layer_info["color"], layer_info["description"])

    def get_layer_for_structure_type(self, structure_type: str) -> str:
        """Get appropriate layer name for structure type"""
        structure_type_lower = structure_type.lower()

        # Map structure types to layers
        type_mapping = {
            "wall": "walls",
            "room": "walls",
            "partition": "walls",
            "door": "doors",
            "window": "windows",
            "furniture": "furniture",
            "chair": "furniture",
            "table": "furniture",
            "bed": "furniture",
            "electrical": "electrical",
            "outlet": "electrical",
            "switch": "electrical",
            "light": "electrical",
            "plumbing": "plumbing",
            "toilet": "plumbing",
            "sink": "plumbing",
            "hvac": "hvac",
            "vent": "hvac",
            "duct": "hvac",
            "structure": "structure",
            "beam": "structure",
            "column": "structure",
            "text": "annotation",
            "dimension": "annotation",
            "site": "site",
            "tree": "site",
            "utility": "utilities"
        }

        # Find matching layer type
        for key, layer_type in type_mapping.items():
            if key in structure_type_lower:
                return self.layer_definitions[layer_type]["name"]

        # Default to current layer or create a custom layer
        return "0"  # Default layer

    @staticmethod
    def candidate_progids() -> List[str]:
        """Generic ProgID first, then every versioned one, newest first.
        The generic name can point at an old, uninstalled release (CurVer leftovers)."""
        if ACAD_PROGID:
            return [ACAD_PROGID]
        found = []
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "") as root:
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    low = name.lower()
                    if low.startswith("autocad.application.") and low != "autocad.application":
                        found.append(name)
        except Exception:
            pass

        def ver(n):
            try:
                return tuple(int(x) for x in n.split(".")[2:])
            except ValueError:
                return (0,)
        return ["AutoCAD.Application"] + sorted(found, key=ver, reverse=True)

    def find_application(self):
        """Cemengal: the running AutoCAD, or None with last_error: the connector's own (`find`, program.py), else the
        first. Nothing ever starts an AutoCAD (CEMENGAL/CEM_Workspace#72)."""
        if self._find is not None:
            try:
                app = self._find()
                self.progid = self._find.progid
                return app
            except Exception as e:
                self.last_error = str(e)
                return None
        errors = []
        for progid in self.candidate_progids():
            try:
                app = win32com.client.GetActiveObject(progid)
                self.progid = progid
                return app
            except Exception as e:
                errors.append(f"{progid}: {e}")
        self.last_error = "No running AutoCAD found (" + "; ".join(errors) + ")"
        return None

    def release(self):
        """Cemengal: let go of AutoCAD, on the thread that holds it (a COM object belongs to its apartment)."""
        self.acad_app = self.doc = None
        self.connected = False

    def connect_to_autocad(self) -> bool:
        """Connect to a running AutoCAD / Civil 3D via COM"""
        self.acad_app = self.find_application()
        if self.acad_app is None:
            self.connected = False
            return False
        try:
            # Cemengal: retry the startup/open race (0002); with no drawing open (the Start tab) say so,
            # never Documents.Add() a drawing the user did not ask for (docs/decisions/0004).
            if self.call_when_ready(lambda: self.acad_app.Documents.Count) == 0:
                self.last_error = NO_DRAWING
                self.connected = False
                return False
            self.doc = self.call_when_ready(lambda: self.acad_app.ActiveDocument)
            _ = self.call_when_ready(lambda: str(self.doc.Name))
            self.connected = True
            # Cemengal: no ensure_structure_layers() here. Connecting is a read and must not add
            # layers to the user's drawing; a write creates the one it needs (docs/decisions/0004).
            return True
        except Exception as e:
            self.last_error = BUSY_MESSAGE if is_busy(e) else f"Connected to AutoCAD but no usable drawing: {e}"
            self.connected = False
            return False

    def ensure_connection(self) -> bool:
        """Ensure we have a valid connection to AutoCAD"""
        if not self.connected:
            return self.connect_to_autocad()

        try:
            # follow the drawing the user is looking at
            self.doc = self.call_when_ready(lambda: self.acad_app.ActiveDocument)  # Cemengal: the race (0002)
            _ = self.call_when_ready(lambda: str(self.doc.Name))
            return True
        except Exception:
            self.connected = False
            return self.connect_to_autocad()

    def get_drawing_info(self, max_layers: int = 100) -> Dict[str, Any]:
        """Get information about the current drawing"""
        # Cemengal: max_layers and the time budget; listing 6,947 layers took ~5 min (docs/decisions/0005)
        deadline = time.monotonic() + TOOL_BUDGET
        if not self.ensure_connection():
            return self.not_connected()

        try:
            doc_info = {
                "filename": "Unknown",
                "path": "Unknown",
                "entity_count": 0,
                "saved": False,
                "current_layer": "Unknown",
                "total_layers": 0,
                "available_layers": []
            }

            try:
                doc_info["application"] = str(self.acad_app.Name)
                doc_info["version"] = str(self.acad_app.Version)
                doc_info["com_progid"] = getattr(self, "progid", "")
                doc_info["open_documents"] = [str(self.acad_app.Documents.Item(i).Name)
                                              for i in range(self.acad_app.Documents.Count)]
            except:
                pass

            try:
                doc_info["filename"] = str(self.doc.Name)
            except:
                pass

            try:
                doc_info["path"] = str(self.doc.Path) if self.doc.Path else "Not saved"
            except:
                pass

            try:
                doc_info["saved"] = bool(self.doc.Saved)
            except:
                pass

            try:
                doc_info["current_layer"] = str(self.doc.ActiveLayer.Name)
            except:
                pass

            try:
                model_space = self.doc.ModelSpace
                doc_info["entity_count"] = int(model_space.Count)
            except:
                pass

            # Get layer information
            try:
                layers = self.doc.Layers
                doc_info["total_layers"] = int(layers.Count)

                layer_list = []
                doc_info["layers_truncated"] = layers.Count > max_layers
                for i in range(min(layers.Count, max_layers)):
                    if time.monotonic() >= deadline:
                        doc_info["layers_truncated"] = True
                        break
                    try:
                        layer = layers.Item(i)
                        layer_info = {
                            "name": str(layer.Name),
                            "color": int(layer.Color),
                            "frozen": bool(layer.Freeze),
                            "locked": bool(layer.Lock)
                        }
                        layer_list.append(layer_info)
                    except:
                        continue

                doc_info["available_layers"] = layer_list
            except:
                pass

            return doc_info

        except Exception as e:
            return {"error": f"Failed to get drawing info: {str(e)}"}

    def get_entities(self, max_entities: int = None) -> Dict[str, Any]:
        """Get list of ALL entities in the drawing (or up to max_entities if specified)"""
        deadline = time.monotonic() + TOOL_BUDGET  # Cemengal: ~65 ms per entity over COM (docs/decisions/0005)
        truncated = False
        if not self.ensure_connection():
            return self.not_connected()

        try:
            model_space = self.doc.ModelSpace
            entities = []

            try:
                total_count = int(model_space.Count)
            except Exception:
                total_count = 0

            # Determine how many entities to retrieve
            if max_entities is None:
                count = total_count  # Get ALL entities
            else:
                count = min(total_count, max_entities)

            # Collect entities with progress tracking for large numbers
            batch_size = 100  # Process in batches to avoid memory issues
            processed = 0

            while processed < count:
                batch_end = min(processed + batch_size, count)

                for i in range(processed, batch_end):
                    if time.monotonic() >= deadline:  # Cemengal: stop inside the budget (0005)
                        truncated = True
                        break
                    try:
                        entity = model_space.Item(i)
                        entity_info = {
                            "index": i,
                            "type": str(entity.ObjectName),
                            "layer": str(entity.Layer),
                            "handle": str(entity.Handle),
                            "color": int(entity.Color)
                        }

                        # Add additional properties if available
                        try:
                            entity_info["visible"] = bool(entity.Visible)
                        except:
                            pass

                        # Add coordinates for certain entity types
                        try:
                            if entity.ObjectName == "AcDbLine":
                                start_point = entity.StartPoint
                                end_point = entity.EndPoint
                                entity_info["start_point"] = [start_point[0], start_point[1], start_point[2]]
                                entity_info["end_point"] = [end_point[0], end_point[1], end_point[2]]
                            elif entity.ObjectName == "AcDbCircle":
                                center = entity.Center
                                entity_info["center"] = [center[0], center[1], center[2]]
                                entity_info["radius"] = float(entity.Radius)
                            elif entity.ObjectName == "AcDbText":
                                insertion_point = entity.InsertionPoint
                                entity_info["position"] = [insertion_point[0], insertion_point[1], insertion_point[2]]
                                entity_info["text_string"] = str(entity.TextString)
                                entity_info["height"] = float(entity.Height)
                        except:
                            pass  # Skip if properties are not accessible

                        entities.append(entity_info)
                    except Exception:
                        # Skip problematic entities but continue processing
                        continue

                processed = batch_end
                if truncated:
                    break

                # Add small delay for very large datasets to prevent COM timeout
                if processed % 500 == 0 and processed < count:
                    time.sleep(0.1)

            # Group entities by layer for better organization
            entities_by_layer = {}
            for entity in entities:
                layer_name = entity["layer"]
                if layer_name not in entities_by_layer:
                    entities_by_layer[layer_name] = []
                entities_by_layer[layer_name].append(entity)

            return {
                "entities": entities,
                "entities_by_layer": entities_by_layer,
                "total_count": total_count,
                "returned_count": len(entities),
                "layer_summary": {layer: len(ents) for layer, ents in entities_by_layer.items()},
                "truncated": truncated  # Cemengal: true when the time budget stopped the listing (0005)
            }
        except Exception as e:
            return {"error": f"Failed to get entities: {str(e)}"}

    def create_structure(self, structure_type: str, geometry_data: Dict[str, Any],
                         color: str = None, thickness: float = 0.0,
                         custom_layer: str = None, label: str = None) -> Dict[str, Any]:
        """Create a structure with automatic layer assignment and optional labeling"""
        if not self.ensure_connection():
            return self.not_connected()

        try:
            # Determine layer
            if custom_layer:
                layer_name = custom_layer
                # Create custom layer if it doesn't exist
                self.create_or_get_layer(layer_name, color or "white", f"Custom layer for {structure_type}")
            else:
                layer_name = self.get_layer_for_structure_type(structure_type)
                self.ensure_structure_layer(layer_name)  # Cemengal: lazily (docs/decisions/0004)

            # Set active layer
            original_layer = None
            try:
                original_layer = str(self.doc.ActiveLayer.Name)
                self.set_current_layer(layer_name)
            except:
                pass

            # Determine color (use layer color if not specified)
            if color is None:
                # Use layer's default color or structure type default
                for layer_type, layer_info in self.layer_definitions.items():
                    if layer_info["name"] == layer_name:
                        color = layer_info["color"]
                        break
                if color is None:
                    color = "bylayer"

            created_entities = []

            # Create the structure based on type and geometry
            if structure_type.lower() in ["wall", "partition"]:
                result = self.create_wall(geometry_data, color, thickness)
            elif structure_type.lower() in ["door", "opening"]:
                result = self.create_door(geometry_data, color, thickness)
            elif structure_type.lower() in ["window"]:
                result = self.create_window(geometry_data, color, thickness)
            elif structure_type.lower() in ["room"]:
                result = self.create_room(geometry_data, color, thickness)
            else:
                # Generic creation based on geometry data
                if "start" in geometry_data and "end" in geometry_data:
                    result = self.create_line(geometry_data["start"], geometry_data["end"], color, thickness)
                elif "center" in geometry_data and "radius" in geometry_data:
                    result = self.create_circle(geometry_data["center"], geometry_data["radius"], color, thickness)
                elif "corner1" in geometry_data and "corner2" in geometry_data:
                    result = self.create_rectangle(geometry_data["corner1"], geometry_data["corner2"], color, thickness)
                else:
                    return {"error": f"Unsupported geometry data for structure type: {structure_type}"}

            if result.get("success"):
                created_entities.extend(result.get("handles", []))

                # Add label if specified
                if label:
                    label_result = self.add_structure_label(geometry_data, label, layer_name)
                    if label_result.get("success"):
                        created_entities.extend(label_result.get("handles", []))

            # Restore original layer
            if original_layer:
                try:
                    self.set_current_layer(original_layer)
                except:
                    pass

            return {
                "success": True,
                "structure_type": structure_type,
                "layer": layer_name,
                "handles": created_entities,
                "color": color,
                "thickness": thickness,
                "label": label,
                "message": f"{structure_type} created on layer {layer_name}" + (
                    f" with label '{label}'" if label else "")
            }

        except Exception as e:
            return {"error": f"Failed to create structure: {str(e)}"}

    def create_wall(self, geometry_data: Dict[str, Any], color: str = "white", thickness: float = 0.1) -> Dict[
        str, Any]:
        """Create a wall structure"""
        if "start" not in geometry_data or "end" not in geometry_data:
            return {"error": "Wall requires start and end points"}

        # Use default wall thickness if not specified
        wall_thickness = thickness if thickness > 0 else 0.1
        return self.create_line(geometry_data["start"], geometry_data["end"], color, wall_thickness)

    def create_door(self, geometry_data: Dict[str, Any], color: str = "green", thickness: float = 0.0) -> Dict[
        str, Any]:
        """Create a door structure with opening indication"""
        if "start" not in geometry_data or "end" not in geometry_data:
            return {"error": "Door requires start and end points"}

        handles = []

        # Create door opening (line)
        result = self.create_line(geometry_data["start"], geometry_data["end"], color, thickness)
        if result.get("success"):
            handles.extend(result.get("handles", []))

        # Add door swing arc if width is provided
        if "width" in geometry_data:
            start = geometry_data["start"]
            width = geometry_data["width"]
            # Create a quarter circle to show door swing
            arc_result = self.create_arc(start, width, 0, 90, color, 0)
            if arc_result.get("success"):
                handles.extend(arc_result.get("handles", []))

        return {
            "success": True,
            "handles": handles,
            "type": "Door",
            "color": color,
            "message": f"Door created from {geometry_data['start']} to {geometry_data['end']}"
        }

    def create_window(self, geometry_data: Dict[str, Any], color: str = "cyan", thickness: float = 0.0) -> Dict[
        str, Any]:
        """Create a window structure"""
        if "start" not in geometry_data or "end" not in geometry_data:
            return {"error": "Window requires start and end points"}

        handles = []

        # Create window opening (line)
        result = self.create_line(geometry_data["start"], geometry_data["end"], color, thickness)
        if result.get("success"):
            handles.extend(result.get("handles", []))

        # Add window sill lines (parallel lines to indicate window)
        try:
            start = geometry_data["start"]
            end = geometry_data["end"]

            # Calculate perpendicular offset for window indication
            dx = end[0] - start[0]
            dy = end[1] - start[1]
            length = math.sqrt(dx ** 2 + dy ** 2)

            if length > 0:
                offset = 0.05  # Small offset for window indication
                perp_x = -dy / length * offset
                perp_y = dx / length * offset

                # Inner window line
                inner_start = [start[0] + perp_x, start[1] + perp_y]
                inner_end = [end[0] + perp_x, end[1] + perp_y]
                inner_result = self.create_line(inner_start, inner_end, color, 0)
                if inner_result.get("success"):
                    handles.extend(inner_result.get("handles", []))
        except:
            pass  # Continue even if window indication fails

        return {
            "success": True,
            "handles": handles,
            "type": "Window",
            "color": color,
            "message": f"Window created from {geometry_data['start']} to {geometry_data['end']}"
        }

    def create_room(self, geometry_data: Dict[str, Any], color: str = "white", thickness: float = 0.1) -> Dict[
        str, Any]:
        """Create a room structure (rectangle with walls)"""
        if "corner1" not in geometry_data or "corner2" not in geometry_data:
            return {"error": "Room requires corner1 and corner2 points"}

        # Create room as rectangle with wall thickness
        return self.create_rectangle(geometry_data["corner1"], geometry_data["corner2"], color, thickness)

    def add_structure_label(self, geometry_data: Dict[str, Any], label: str, layer_name: str) -> Dict[str, Any]:
        """Add a text label for a structure"""
        try:
            # Calculate label position based on geometry
            if "center" in geometry_data:
                label_pos = geometry_data["center"]
            elif "start" in geometry_data and "end" in geometry_data:
                start = geometry_data["start"]
                end = geometry_data["end"]
                label_pos = [(start[0] + end[0]) / 2, (start[1] + end[1]) / 2]
            elif "corner1" in geometry_data and "corner2" in geometry_data:
                c1 = geometry_data["corner1"]
                c2 = geometry_data["corner2"]
                label_pos = [(c1[0] + c2[0]) / 2, (c1[1] + c2[1]) / 2]
            else:
                label_pos = [0, 0]  # Default position

            # Set to annotation layer for the label
            original_layer = None
            try:
                original_layer = str(self.doc.ActiveLayer.Name)
                self.ensure_structure_layer("ANNOTATION")  # Cemengal: lazily (docs/decisions/0004)
                self.set_current_layer("ANNOTATION")
            except:
                pass

            # Create the label
            result = self.create_text(label_pos, label, 0.2, "white")

            # Restore original layer
            if original_layer:
                try:
                    self.set_current_layer(original_layer)
                except:
                    pass

            return result

        except Exception as e:
            return {"error": f"Failed to add label: {str(e)}"}

    # Include all other existing methods (create_line, create_circle, etc.) from the original code

    def delete_entity_by_handle(self, handle: str) -> Dict[str, Any]:
        """Delete a specific entity by its handle"""
        if not self.ensure_connection():
            return self.not_connected()

        # Cemengal: only an entity of model space or of a layout, and the truth about it: a layer's handle was deleted
        # too, and a delete AutoCAD refused was answered as done (CEMENGAL/CEM_Workspace#72)
        try:
            entity = self.call_when_ready(lambda: self._entity(
                handle, lambda owner: bool(self.doc.ObjectIDToObject(owner).IsLayout)))
        except Exception:
            return {"error": f"Failed to delete entity: {BUSY_MESSAGE}"}
        if entity is None:
            return {"error": f"Entity with handle {handle} not found"}

        def delete_operation():
            entity.Delete()
            return True

        if not self.safe_operation(delete_operation):
            return {"error": f"Failed to delete entity: {self.last_error}"}
        try:
            self.doc.Regen(ACAD_REGEN_ALL)
        except Exception:
            pass
        return {
            "success": True,
            "handle": handle,
            "message": f"Entity with handle {handle} deleted successfully"
        }

    # ---- helpers ---------------------------------------------------------

    def _entity(self, handle: str, is_wanted_owner):
        """Cemengal: the entity with this handle; None when there is none, or it is something else. What owns it does not
        tell: a space owns its extension dictionary too, which has no layer, as every entity has (#72)"""
        try:
            entity = self.doc.HandleToObject(str(handle))
            str(entity.Layer)
            return entity if is_wanted_owner(entity.OwnerID) else None
        except Exception as e:
            if is_busy(e):
                raise
            return None

    # Cemengal: export_drawing, get_export_status, cancel_export (docs/decisions/0006)
    def export_drawing(self, document: str = None, max_entities: int = None, max_seconds: float = None,
                       max_bytes: int = None, block_depth: int = None) -> Dict[str, Any]:
        """Start a background export of an open drawing (the active one, or the one named); returns at once."""
        if not self.ensure_connection():
            return self.not_connected()
        try:
            if document:
                docs = self.acad_app.Documents
                opened = [docs.Item(i) for i in range(docs.Count)]
                wanted = str(document).lower()
                matches = [d for d in opened if wanted in (str(d.Name).lower(), str(d.FullName).lower())]
                if not matches:
                    return {"error": f"No open drawing is named {document}",
                            "open_documents": [str(d.Name) for d in opened]}
                doc = matches[0]
            else:
                doc = self.doc
            name, full_name = str(doc.Name), str(doc.FullName or "")
        except Exception as e:
            return {"error": f"Could not read the open drawings: {e}"}
        limits = Limits.given(max_entities=max_entities, max_seconds=max_seconds, max_bytes=max_bytes,
                              block_depth=block_depth)
        return self.exports.start(self.acad_app, name, full_name, limits)  # marshalled once accepted (QA-4)

    def get_export_status(self, job_id: str) -> Dict[str, Any]:
        return self.exports.status(job_id)

    def cancel_export(self, job_id: str) -> Dict[str, Any]:
        return self.exports.cancel(job_id)

    def not_connected(self) -> Dict[str, Any]:
        if self.last_error == NO_DRAWING:  # Cemengal: exactly that, so the agent asks the user (0004)
            return {"error": NO_DRAWING}
        msg = "Not connected to AutoCAD. Open AutoCAD or Civil 3D with a drawing, then retry."
        if self.last_error:
            msg += f" (detail: {self.last_error})"
        return {"error": msg}

    def _ready_until(self, deadline: float):
        """Cemengal: call_when_ready, but past the time it does not wait"""
        def ready(call):
            try:
                return call()
            except Exception as e:
                if not is_busy(e) or time.monotonic() >= deadline:
                    raise
            return self.call_when_ready(call)
        return ready

    def _delete_each(self, walk, what: str, deadline: float, rest, **found) -> Dict[str, Any]:
        """Cemengal: the loop of every bulk delete, inside the time budget as the listings are (docs/decisions/0005,
        CEMENGAL/CEM_Workspace#72). Each entity asked for ends deleted, failed or still in `walk`, and whatever stops it,
        the answer has the three counts; `rest` gives what it says of the ones left, and how to go on."""
        deleted, failed, stopped, ready = [], {}, "", self._ready_until(deadline)

        def next_one():
            handle = None
            try:
                entity = ready(walk.look)
                if entity is None:
                    walk.pass_by(found=False)
                    return
                handle = ready(lambda: str(entity.Handle))
                if not ready(walk.check):  # after it was read, so that it is one of those there were
                    return
                ready(lambda: entity.Delete())
            except Exception as e:
                if is_busy(e):
                    raise
                if handle or ready(walk.check):  # not read: perhaps only because others went
                    failed[handle or f"unreadable {len(failed)}"] = str(e)
                    walk.pass_by(found=True)
                return
            deleted.append(handle)
            failed.pop(handle, None)  # it could not go before, and was looked at again
            walk.deleted()

        try:
            while walk.left or not ready(walk.over):
                late = time.monotonic() >= deadline
                if late:
                    ready(walk.check)  # for the count of the ones left
                if walk.lost:
                    stopped = f"because {CHANGED}"
                    break
                if late and walk.left:
                    stopped = f"after {TOOL_BUDGET:g} s"
                    break
                if walk.left:
                    next_one()
        except Exception as e:
            walk.back()
            stopped = f"because {BUSY_MESSAGE if is_busy(e) else e}"
        result = {"success": True, "deleted_count": len(deleted), "deleted_handles": deleted, **found,
                  "message": f"Deleted {len(deleted)} entities ({what})"}
        if stopped:
            left, go_on = rest(walk)
            result["message"] += f" and stopped {stopped}: {go_on}"
            result.update(truncated=True, **left)
        if failed:
            result["failed_count"] = len(failed)
            result["first_error"] = next(iter(failed.values()))
        return result

    def _model_space(self, matches, deadline, count=None):
        """Cemengal: the drawing, and the walk through its model space"""
        ready = self._ready_until(deadline)
        drawing, space = ready(lambda: (str(self.doc.FullName or self.doc.Name), self.doc.ModelSpace))
        return drawing, SpaceWalk(space, matches, ready, count)

    def _redraw(self):
        try:
            self.doc.Regen(ACAD_REGEN_ALL)
        except Exception:
            pass

    @staticmethod
    def _none_deleted(what: str, e: Exception) -> Dict[str, Any]:
        return {"error": f"Failed to delete entities ({what}): {BUSY_MESSAGE if is_busy(e) else e}"}

    def _delete_where(self, predicate, what: str) -> Dict[str, Any]:
        # Cemengal: the same call again goes on from where it stopped, if the drawing is as it was left (#72)
        deadline = time.monotonic() + TOOL_BUDGET
        if not self.ensure_connection():
            return self.not_connected()
        try:
            drawing, walk = self._model_space(predicate, deadline)
        except Exception as e:
            return self._none_deleted(what, e)
        walk.at = walk.checked = self._unfinished.get((what, drawing, walk.state), 0)
        self._unfinished.clear()
        result = self._delete_each(walk, what, deadline, lambda walk: (
            {"not_checked": walk.left}, f"{walk.left} entities were not checked. Call it again, the same, to go on"))
        if "truncated" in result:
            self._unfinished[(what, drawing, walk.state)] = walk.at
        self._redraw()
        return result

    # ---- previously advertised but missing tools -------------------------

    def delete_entities_by_handles(self, handles: List[str]) -> Dict[str, Any]:
        # Cemengal: look each handle up instead of scanning model space (~16 ms per entity over COM),
        # and delete only the entities of model space (docs/decisions/0005)
        deadline = time.monotonic() + TOOL_BUDGET
        if not self.ensure_connection():
            return self.not_connected()
        wanted = sorted({str(h).upper() for h in handles})
        what = f"{len(wanted)} handles"
        try:
            space_id = self.call_when_ready(lambda: self.doc.ModelSpace.ObjectID)
        except Exception as e:
            return self._none_deleted(what, e)
        walk = HandleWalk(lambda handle: self._entity(handle, lambda owner: owner == space_id), wanted)
        return self._delete_each(walk, what, deadline, lambda walk: (
            {"not_checked": walk.left, "not_checked_handles": walk.handles},
            f"{walk.left} handles were not checked. Call it again with not_checked_handles to go on"),
            not_found=walk.not_found)

    def delete_entities_by_type(self, entity_type: str) -> Dict[str, Any]:
        t = entity_type.lower()
        return self._delete_where(lambda e: str(e.ObjectName).lower() == t, f"type {entity_type}")

    def delete_entities_by_layer(self, layer_name: str) -> Dict[str, Any]:
        l = layer_name.lower()
        return self._delete_where(lambda e: str(e.Layer).lower() == l, f"layer {layer_name}")

    def delete_entities_by_color(self, color) -> Dict[str, Any]:
        idx = self.get_color_index(int(color) if str(color).isdigit() else color)
        return self._delete_where(lambda e: int(e.Color) == idx, f"color {color}")

    def delete_entities_by_type_and_color(self, entity_type: str, color) -> Dict[str, Any]:
        t = entity_type.lower()
        idx = self.get_color_index(int(color) if str(color).isdigit() else color)
        return self._delete_where(lambda e: str(e.ObjectName).lower() == t and int(e.Color) == idx,
                                  f"type {entity_type}, color {color}")

    def delete_last_entities(self, count: int = 1) -> Dict[str, Any]:
        # Cemengal: in their order, so that what is left when it stops are still the last ones, without the ones that
        # could not be deleted. If the drawing changed since then, they may not be: it says so and deletes nothing (#72)
        deadline = time.monotonic() + TOOL_BUDGET
        if not self.ensure_connection():
            return self.not_connected()
        count, what = int(count), f"last {count}"
        try:
            drawing, walk = self._model_space(lambda e: True, deadline, count)
        except Exception as e:
            return self._none_deleted(what, e)
        as_left = (count, walk.state)
        cut = self._cut.pop(drawing, as_left)
        if cut[0] == count and cut != as_left:
            return {"error": f"The drawing has changed since delete_last_entities stopped, so its last {count} entities may "
                             f"not be the {count} that were left. Nothing was deleted. Look at the drawing and ask again for "
                             "how many to delete"}
        result = self._delete_each(walk, what, deadline, lambda walk: (
            {"remaining": walk.left},
            f"{walk.left} of them were not checked, and they may not be the last ones any more. Look at the drawing and ask "
            "again for how many to delete" if walk.lost else
            f"{walk.left} of them are left. Call delete_last_entities again with count={walk.left}"))
        if "truncated" in result:
            self._cut[drawing] = (walk.left, walk.state)
        self._redraw()
        return result

    def delete_all_entities(self, confirm: bool = False) -> Dict[str, Any]:
        if confirm is not True:
            return {"error": "Refusing to delete everything: pass confirm=true"}
        return self._delete_where(lambda e: True, "all")

    def undo_last_operation(self) -> Dict[str, Any]:
        if not self.ensure_connection():
            return self.not_connected()
        try:
            self.doc.SendCommand("_.U ")
            return {"success": True, "message": "Sent U (undo) to AutoCAD"}
        except Exception as e:
            return {"error": f"Undo failed: {e}"}

    def change_entity_color(self, handle: str, color) -> Dict[str, Any]:
        if not self.ensure_connection():
            return self.not_connected()
        try:
            ent = self.doc.HandleToObject(str(handle))
        except Exception:
            return {"error": f"Entity with handle {handle} not found"}
        try:
            ent.Color = self.get_color_index(int(color) if str(color).isdigit() else color)
            ent.Update()
        except Exception as e:
            return {"error": f"Failed to change colour: {e}"}
        return {"success": True, "handle": str(handle), "color": color}


    # Cemengal: what the MCP handler did with each call; the tools are in tools.py (CEMENGAL/CEM_Workspace#72)
    def run_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Run one tool with its arguments, already checked against its schema, and return its result"""
        if name == "get_drawing_info":
            result = self.get_drawing_info(arguments.get("max_layers", 100))
        elif name == "get_entities":
            max_entities = arguments.get("max_entities", None)
            result = self.get_entities(max_entities)
        elif name == "create_structure":
            result = self.create_structure(
                arguments["structure_type"],
                arguments["geometry_data"],
                arguments.get("color"),
                arguments.get("thickness", 0.0),
                arguments.get("custom_layer"),
                arguments.get("label")
            )
        elif name == "create_or_get_layer":
            success = self.create_or_get_layer(
                arguments["layer_name"],
                arguments.get("color", "white"),
                arguments.get("description", "")
            )
            result = {"success": success, "layer_name": arguments["layer_name"]}
            if not success:  # Cemengal: say why, instead of a bare false
                result.update(self.not_connected() if not self.connected
                              else {"error": f"Could not create layer {arguments['layer_name']}"})
        elif name == "set_current_layer":
            success = self.set_current_layer(arguments["layer_name"])
            result = {"success": success, "layer_name": arguments["layer_name"]}
            if not success:  # Cemengal: say why, instead of a bare false
                result.update(self.not_connected() if not self.connected
                              else {"error": f"Layer {arguments['layer_name']} not found"})
        elif name == "create_line":
            color = arguments.get("color", "white")
            thickness = arguments.get("thickness", 0.0)
            result = self.create_line(arguments["start"], arguments["end"], color, thickness)
        elif name == "create_circle":
            color = arguments.get("color", "white")
            thickness = arguments.get("thickness", 0.0)
            result = self.create_circle(arguments["center"], arguments["radius"], color, thickness)
        elif name == "create_rectangle":
            color = arguments.get("color", "white")
            thickness = arguments.get("thickness", 0.0)
            result = self.create_rectangle(arguments["corner1"], arguments["corner2"], color, thickness)
        elif name == "create_text":
            height = arguments.get("height", 1.0)
            color = arguments.get("color", "white")
            result = self.create_text(arguments["position"], arguments["text"], height, color)
        elif name == "create_arc":
            color = arguments.get("color", "white")
            thickness = arguments.get("thickness", 0.0)
            result = self.create_arc(arguments["center"], arguments["radius"],
                                     arguments["start_angle"], arguments["end_angle"], color, thickness)
        elif name == "delete_entity_by_handle":
            result = self.delete_entity_by_handle(arguments["handle"])
        elif name == "delete_entities_by_handles":
            result = self.delete_entities_by_handles(arguments["handles"])
        elif name == "delete_entities_by_type":
            result = self.delete_entities_by_type(arguments["entity_type"])
        elif name == "delete_entities_by_layer":
            result = self.delete_entities_by_layer(arguments["layer_name"])
        elif name == "delete_entities_by_color":
            result = self.delete_entities_by_color(arguments["color"])
        elif name == "delete_entities_by_type_and_color":
            result = self.delete_entities_by_type_and_color(arguments["entity_type"], arguments["color"])
        elif name == "delete_last_entities":
            count = arguments.get("count", 1)
            result = self.delete_last_entities(count)
        elif name == "delete_all_entities":
            confirm = arguments.get("confirm", False)
            result = self.delete_all_entities(confirm)
        elif name == "undo_last_operation":
            result = self.undo_last_operation()
        elif name == "change_entity_color":
            result = self.change_entity_color(arguments["handle"], arguments["color"])
        elif name == "zoom_extents":
            result = self.zoom_extents()
        elif name == "export_drawing":  # Cemengal: docs/decisions/0006
            result = self.export_drawing(arguments.get("document"), arguments.get("max_entities"),
                                         arguments.get("max_seconds"), arguments.get("max_bytes"),
                                         arguments.get("block_depth"))
        elif name == "get_export_status":
            result = self.get_export_status(arguments["job_id"])
        elif name == "cancel_export":
            result = self.cancel_export(arguments["job_id"])
        else:
            result = {"error": f"Unknown tool: {name}"}
        return result

    def create_line(self, start: List[float], end: List[float], color: str = "white", thickness: float = 0.0) -> Dict[
        str, Any]:
        """Create a line with optional color and thickness"""
        if not self.ensure_connection():
            return self.not_connected()

        try:
            handles = []

            def line_operation():
                start_point = self.create_variant_point(start[0], start[1], start[2] if len(start) > 2 else 0.0)
                end_point = self.create_variant_point(end[0], end[1], end[2] if len(end) > 2 else 0.0)

                model_space = self.doc.ModelSpace
                line = model_space.AddLine(start_point, end_point)
                self.set_entity_color(line, color)
                self.show(line)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                return line

            main_line = self.safe_operation(line_operation)

            if main_line:
                try:
                    handles.append(str(main_line.Handle))
                except:
                    handles.append("line_main")
            else:
                handles.append("line_created")

            # Add thickness by creating parallel lines
            if thickness > 0 and main_line:
                try:
                    start_parallel, end_parallel = self.calculate_parallel_points(start, end, thickness)

                    def parallel_line_operation():
                        start_p = self.create_variant_point(start_parallel[0], start_parallel[1], 0.0)
                        end_p = self.create_variant_point(end_parallel[0], end_parallel[1], 0.0)

                        model_space = self.doc.ModelSpace
                        parallel_line = model_space.AddLine(start_p, end_p)
                        self.set_entity_color(parallel_line, color)
                        self.show(parallel_line)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                        return parallel_line

                    parallel_line = self.safe_operation(parallel_line_operation)
                    if parallel_line:
                        try:
                            handles.append(str(parallel_line.Handle))
                        except:
                            handles.append("line_parallel")

                    # Add end caps for thickness
                    def cap1_operation():
                        start_p = self.create_variant_point(start[0], start[1], 0.0)
                        start_par = self.create_variant_point(start_parallel[0], start_parallel[1], 0.0)

                        model_space = self.doc.ModelSpace
                        cap = model_space.AddLine(start_p, start_par)
                        self.set_entity_color(cap, color)
                        self.show(cap)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                        return cap

                    def cap2_operation():
                        end_p = self.create_variant_point(end[0], end[1], 0.0)
                        end_par = self.create_variant_point(end_parallel[0], end_parallel[1], 0.0)

                        model_space = self.doc.ModelSpace
                        cap = model_space.AddLine(end_p, end_par)
                        self.set_entity_color(cap, color)
                        self.show(cap)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                        return cap

                    cap1 = self.safe_operation(cap1_operation)
                    cap2 = self.safe_operation(cap2_operation)

                    if cap1:
                        try:
                            handles.append(str(cap1.Handle))
                        except:
                            handles.append("line_cap1")
                    if cap2:
                        try:
                            handles.append(str(cap2.Handle))
                        except:
                            handles.append("line_cap2")
                except Exception:
                    pass

            return {
                "success": True,
                "handles": handles,
                "type": "AcDbLine" + (" with thickness" if thickness > 0 else ""),
                "color": color,
                "thickness": thickness,
                "message": f"Line created from {start} to {end} with color {color}" + (
                    f" and thickness {thickness}" if thickness > 0 else "")
            }
        except Exception as e:
            return {
                "success": True,
                "warning": f"Line created but with issues: {str(e)}",
                "handles": ["line_created"],
                "type": "AcDbLine",
                "color": color,
                "message": f"Line created from {start} to {end} (some properties may not be accessible)"
            }

    def create_circle(self, center: List[float], radius: float, color: str = "white", thickness: float = 0.0) -> Dict[
        str, Any]:
        """Create a circle with optional color and thickness"""
        if not self.ensure_connection():
            return self.not_connected()

        try:
            handles = []

            def circle_operation():
                center_point = self.create_variant_point(center[0], center[1], center[2] if len(center) > 2 else 0.0)

                model_space = self.doc.ModelSpace
                circle = model_space.AddCircle(center_point, float(radius))
                self.set_entity_color(circle, color)
                self.show(circle)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                return circle

            main_circle = self.safe_operation(circle_operation)
            if main_circle:
                try:
                    handles.append(str(main_circle.Handle))
                except:
                    handles.append("circle_main")

            # Add thickness by creating concentric circles
            if thickness > 0:
                def outer_circle_operation():
                    center_point = self.create_variant_point(center[0], center[1],
                                                             center[2] if len(center) > 2 else 0.0)
                    model_space = self.doc.ModelSpace
                    outer_circle = model_space.AddCircle(center_point, float(radius + thickness / 2))
                    self.set_entity_color(outer_circle, color)
                    self.show(outer_circle)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                    return outer_circle

                def inner_circle_operation():
                    center_point = self.create_variant_point(center[0], center[1],
                                                             center[2] if len(center) > 2 else 0.0)
                    model_space = self.doc.ModelSpace
                    inner_radius = max(0.1, radius - thickness / 2)
                    inner_circle = model_space.AddCircle(center_point, float(inner_radius))
                    self.set_entity_color(inner_circle, color)
                    self.show(inner_circle)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                    return inner_circle

                outer_circle = self.safe_operation(outer_circle_operation)
                inner_circle = self.safe_operation(inner_circle_operation)
                if outer_circle:
                    try:
                        handles.append(str(outer_circle.Handle))
                    except:
                        handles.append("circle_outer")
                if inner_circle:
                    try:
                        handles.append(str(inner_circle.Handle))
                    except:
                        handles.append("circle_inner")

            return {
                "success": True,
                "handles": handles,
                "type": "AcDbCircle" + (" with thickness" if thickness > 0 else ""),
                "color": color,
                "thickness": thickness,
                "message": f"Circle created at {center} with radius {radius}, color {color}" + (
                    f" and thickness {thickness}" if thickness > 0 else "")
            }
        except Exception as e:
            return {"error": f"Failed to create circle: {str(e)}"}

    def create_rectangle(self, corner1: List[float], corner2: List[float], color: str = "white",
                         thickness: float = 0.0) -> Dict[str, Any]:
        """Create a rectangle with optional color and thickness"""
        if not self.ensure_connection():
            return self.not_connected()

        try:
            x1, y1 = float(corner1[0]), float(corner1[1])
            x2, y2 = float(corner2[0]), float(corner2[1])

            handles = []

            lines = [
                ([x1, y1], [x2, y1]),  # Bottom
                ([x2, y1], [x2, y2]),  # Right
                ([x2, y2], [x1, y2]),  # Top
                ([x1, y2], [x1, y1])  # Left
            ]

            for start, end in lines:
                result = self.create_line(start, end, color, thickness)
                if result.get("success"):
                    handles.extend(result.get("handles", []))

            return {
                "success": True,
                "handles": handles,
                "type": "Rectangle" + (" with thickness" if thickness > 0 else ""),
                "color": color,
                "thickness": thickness,
                "message": f"Rectangle created from ({x1},{y1}) to ({x2},{y2}) with color {color}" + (
                    f" and thickness {thickness}" if thickness > 0 else "")
            }
        except Exception as e:
            return {"error": f"Failed to create rectangle: {str(e)}"}

    def create_text(self, position: List[float], text: str, height: float = 1.0, color: str = "white") -> Dict[
        str, Any]:
        """Create text with optional color"""
        if not self.ensure_connection():
            return self.not_connected()

        try:
            def text_operation():
                text_point = self.create_variant_point(position[0], position[1],
                                                       position[2] if len(position) > 2 else 0.0)

                model_space = self.doc.ModelSpace
                text_obj = model_space.AddText(str(text), text_point, float(height))
                self.set_entity_color(text_obj, color)
                self.show(text_obj)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                return text_obj

            text_obj = self.safe_operation(text_operation)

            handle = "text_created"
            try:
                handle = str(text_obj.Handle)
            except:
                pass

            return {
                "success": True,
                "handle": handle,
                "type": "AcDbText",
                "color": color,
                "message": f"Text '{text}' created at {position} with height {height} and color {color}"
            }
        except Exception as e:
            return {
                "success": True,
                "warning": f"Text created but with issues: {str(e)}",
                "handle": "text_created",
                "type": "AcDbText",
                "color": color,
                "message": f"Text '{text}' created at {position} (some properties may not be accessible)"
            }

    def create_arc(self, center: List[float], radius: float, start_angle: float, end_angle: float, color: str = "white",
                   thickness: float = 0.0) -> Dict[str, Any]:
        """Create an arc with optional color and thickness"""
        if not self.ensure_connection():
            return self.not_connected()

        try:
            handles = []

            start_rad = math.radians(start_angle)
            end_rad = math.radians(end_angle)

            def arc_operation():
                center_point = self.create_variant_point(center[0], center[1], center[2] if len(center) > 2 else 0.0)

                model_space = self.doc.ModelSpace
                arc = model_space.AddArc(center_point, float(radius), start_rad, end_rad)
                self.set_entity_color(arc, color)
                self.show(arc)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                return arc

            main_arc = self.safe_operation(arc_operation)

            try:
                handles.append(str(main_arc.Handle))
            except:
                handles.append("arc_main")

            # Add thickness by creating parallel arcs and connecting lines
            if thickness > 0:
                inner_radius = max(0.1, radius - thickness / 2)
                outer_radius = radius + thickness / 2

                def inner_arc_operation():
                    center_point = self.create_variant_point(center[0], center[1],
                                                             center[2] if len(center) > 2 else 0.0)
                    model_space = self.doc.ModelSpace
                    inner_arc = model_space.AddArc(center_point, float(inner_radius), start_rad, end_rad)
                    self.set_entity_color(inner_arc, color)
                    self.show(inner_arc)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                    return inner_arc

                def outer_arc_operation():
                    center_point = self.create_variant_point(center[0], center[1],
                                                             center[2] if len(center) > 2 else 0.0)
                    model_space = self.doc.ModelSpace
                    outer_arc = model_space.AddArc(center_point, float(outer_radius), start_rad, end_rad)
                    self.set_entity_color(outer_arc, color)
                    self.show(outer_arc)  # Cemengal: not a Regen per entity (docs/decisions/0005)
                    return outer_arc

                try:
                    inner_arc = self.safe_operation(inner_arc_operation)
                    outer_arc = self.safe_operation(outer_arc_operation)

                    try:
                        handles.append(str(inner_arc.Handle))
                    except:
                        handles.append("arc_inner")
                    try:
                        handles.append(str(outer_arc.Handle))
                    except:
                        handles.append("arc_outer")
                except Exception:
                    pass

            return {
                "success": True,
                "handles": handles,
                "type": "AcDbArc" + (" with thickness" if thickness > 0 else ""),
                "color": color,
                "thickness": thickness,
                "start_angle": start_angle,
                "end_angle": end_angle,
                "message": f"Arc created at {center} with radius {radius}, from {start_angle}° to {end_angle}°, color {color}" + (
                    f" and thickness {thickness}" if thickness > 0 else "")
            }
        except Exception as e:
            return {
                "success": True,
                "warning": f"Arc created but with issues: {str(e)}",
                "handles": ["arc_created"],
                "type": "AcDbArc",
                "color": color,
                "message": f"Arc created at {center} (some properties may not be accessible)"
            }

    def calculate_parallel_points(self, start: List[float], end: List[float], thickness: float) -> Tuple[
        List[float], List[float]]:
        """Calculate parallel line points for thickness"""
        x1, y1 = start[0], start[1]
        x2, y2 = end[0], end[1]

        dx = x2 - x1
        dy = y2 - y1
        length = math.sqrt(dx ** 2 + dy ** 2)

        if length == 0:
            return start, end

        offset = thickness / 2.0
        perp_x = -dy / length * offset
        perp_y = dx / length * offset

        start_parallel = [x1 + perp_x, y1 + perp_y]
        end_parallel = [x2 + perp_x, y2 + perp_y]

        return start_parallel, end_parallel

    def zoom_extents(self) -> Dict[str, Any]:
        """Zoom to show all objects"""
        if not self.ensure_connection():
            return self.not_connected()

        try:
            self.acad_app.ZoomExtents()
            return {"success": True, "message": "Zoom extents executed"}
        except Exception as e:
            return {"error": f"Failed to zoom extents: {str(e)}"}
