"""The calls whose answers were recorded from the server of commit a580ca4 (tests/fixtures/results.json), before its MCP
part moved to the service (CEMENGAL/CEM_Workspace#72). test_parity.py replays them, so the text a model reads
stays the same byte for byte.

Each scenario is a fresh fake AutoCAD and a list of (tool, arguments). What differs between two runs (a job's id, the
temporary folder, the clock) is fixed here.
"""
import uuid
from datetime import datetime

from export_drawing_fake import drawing_with_everything
from fake_acad import FakeApp, FakeDocument

JOB_ID = "0123456789ab"
NOW = datetime(2026, 12, 19, 12, 0, 0)


def empty_drawing():
    return FakeApp()


def start_tab():
    return FakeApp(empty=True)


def no_autocad():
    return None


def several_layers():
    return FakeApp(FakeDocument(layers=["0"] + [f"L{i}" for i in range(4)]))


def never_saved():
    doc = FakeDocument(name="Drawing1.dwg")
    doc.Path, doc.Saved = "", False
    return FakeApp(doc)


def accents():
    doc = FakeDocument(name="Plano ñ «1».dwg", layers=("0", "TUBERÍA"))
    return FakeApp(doc)


def everything():
    return drawing_with_everything()[0]


def drawn():
    """Lines, circles and texts on two layers and in three colours, as get_entities and the deletes meet them."""
    app = FakeApp()
    space = app.ActiveDocument.ModelSpace
    space.add("AcDbLine", "0", StartPoint=(0.0, 0.0, 0.0), EndPoint=(1.0, 0.5, 0.0), Color=1)
    space.add("AcDbCircle", "C-ROAD", Center=(1.0, 1.0, 0.0), Radius=2.5, Color=3)
    space.add("AcDbText", "C-ROAD", InsertionPoint=(0.0, 1.0, 0.0), TextString="Eje ñ", Height=2.5, Color=3)
    space.add("AcDbLine", "C-ROAD", StartPoint=(0.0, 0.0, 0.0), EndPoint=(2.0, 0.0, 0.0), Color=256)
    space.add("AcDbText", "0", InsertionPoint=(0.0, 2.0, 0.0), TextString="B", Height=1.0, Color=1)
    return app


WALL = {"start": [0, 0], "end": [10, 0]}
ROOM = {"corner1": [0, 0], "corner2": [4, 3]}

SCENARIOS = {
    "drawing info": (several_layers, [
        ("get_drawing_info", {}),
        ("get_drawing_info", {"max_layers": 2}),
        ("get_drawing_info", {"max_layers": 0}),
        ("get_drawing_info", {"max_layers": "2"}),
        ("get_drawing_info", {"unknown": 1}),
    ]),
    "a drawing never saved": (never_saved, [("get_drawing_info", {})]),
    "accents": (accents, [
        ("get_drawing_info", {}),
        ("create_text", {"position": [0, 0], "text": "Cañería «Ø50» – 20 °C"}),
        ("get_entities", {}),
        ("create_or_get_layer", {"layer_name": "VÁLVULAS", "description": "Válvulas"}),
        ("set_current_layer", {"layer_name": "tubería"}),
    ]),
    "entities": (drawn, [
        ("get_entities", {}),
        ("get_entities", {"max_entities": 2}),
        ("get_entities", {"max_entities": 0}),
    ]),
    "no entities": (empty_drawing, [("get_entities", {})]),
    "every kind of entity": (everything, [("get_drawing_info", {}), ("get_entities", {})]),
    "create": (empty_drawing, [
        ("create_line", {"start": [0, 0], "end": [10, 5]}),
        ("create_line", {"start": [0, 0, 1], "end": [10, 5, 2], "color": "red", "thickness": 0.5}),
        ("create_line", {"start": [0], "end": [10, 5]}),
        ("create_line", {"start": [0, 0]}),
        ("create_line", {"start": ["a", 0], "end": [10, 5]}),
        ("create_circle", {"center": [5, 5], "radius": 2}),
        ("create_circle", {"center": [5, 5], "radius": 2, "color": "blue", "thickness": 0.2}),
        ("create_rectangle", {"corner1": [0, 0], "corner2": [4, 3]}),
        ("create_rectangle", {"corner1": [0, 0], "corner2": [4, 3], "color": "5", "thickness": 0.1}),
        ("create_rectangle", {"corner1": [0], "corner2": [4, 3]}),
        ("create_arc", {"center": [0, 0], "radius": 3, "start_angle": 0, "end_angle": 90}),
        ("create_arc", {"center": [0, 0], "radius": 3, "start_angle": 0, "end_angle": 90, "color": "green", "thickness": 0.2}),
        ("create_text", {"position": [0, -2], "text": "CEM"}),
        ("create_text", {"position": [0, -2, 3], "text": "CEM", "height": 0.5, "color": "yellow"}),
        ("create_text", {"position": [0, -2], "text": 7}),
        ("get_entities", {}),
    ]),
    "structures": (empty_drawing, [
        ("create_structure", {"structure_type": "wall", "geometry_data": WALL}),
        ("create_structure", {"structure_type": "wall", "geometry_data": WALL, "thickness": 0.3, "label": "Muro 1"}),
        ("create_structure", {"structure_type": "door", "geometry_data": {**WALL, "width": 0.9}}),
        ("create_structure", {"structure_type": "window", "geometry_data": WALL, "color": "red"}),
        ("create_structure", {"structure_type": "room", "geometry_data": ROOM, "label": "Sala"}),
        ("create_structure", {"structure_type": "furniture", "geometry_data": {"center": [1, 1], "radius": 2}, "label": "Mesa"}),
        ("create_structure", {"structure_type": "hvac", "geometry_data": WALL, "custom_layer": "M-DUCT"}),
        ("create_structure", {"structure_type": "plumbing", "geometry_data": {"x": 1}}),
        ("create_structure", {"structure_type": "wall", "geometry_data": ROOM}),
        ("create_structure", {"structure_type": "bridge", "geometry_data": WALL}),
        ("create_structure", {"structure_type": "wall"}),
        ("get_entities", {}),
    ]),
    "layers": (empty_drawing, [
        ("create_or_get_layer", {"layer_name": "PIPES"}),
        ("create_or_get_layer", {"layer_name": "PIPES", "color": "red", "description": "Pipes"}),
        ("set_current_layer", {"layer_name": "PIPES"}),
        ("set_current_layer", {"layer_name": "NONE"}),
        ("set_current_layer", {}),
        ("get_drawing_info", {}),
    ]),
    "colour and view": (drawn, [
        ("change_entity_color", {"handle": "7200", "color": "green"}),
        ("change_entity_color", {"handle": "7200", "color": "12"}),
        ("change_entity_color", {"handle": "FFFF", "color": "green"}),
        ("change_entity_color", {"handle": "7200"}),
        ("zoom_extents", {}),
        ("undo_last_operation", {}),
        ("get_entities", {}),
    ]),
    "delete one": (drawn, [
        ("delete_entity_by_handle", {"handle": "7201"}),
        ("delete_entity_by_handle", {"handle": "7201"}),
        ("delete_entity_by_handle", {"handle": 7202}),
        ("get_entities", {}),
    ]),
    "delete by handles": (drawn, [
        ("delete_entities_by_handles", {"handles": ["7200", "7202", "7202", "FFFF"]}),
        ("delete_entities_by_handles", {"handles": []}),
        ("delete_entities_by_handles", {"handles": "7200"}),
        ("get_entities", {}),
    ]),
    "delete by type": (drawn, [
        ("delete_entities_by_type", {"entity_type": "acdbline"}),
        ("delete_entities_by_type", {"entity_type": "AcDbArc"}),
        ("delete_entities_by_type_and_color", {"entity_type": "AcDbText", "color": "3"}),
        ("delete_entities_by_type_and_color", {"entity_type": "AcDbText", "color": "green"}),
        ("get_entities", {}),
    ]),
    "delete by layer": (drawn, [("delete_entities_by_layer", {"layer_name": "c-road"}), ("get_entities", {})]),
    "delete by colour": (drawn, [
        ("delete_entities_by_color", {"color": "red"}),
        ("delete_entities_by_color", {"color": "256"}),
        ("get_entities", {}),
    ]),
    "delete the last": (drawn, [
        ("delete_last_entities", {}),
        ("delete_last_entities", {"count": 2}),
        ("delete_last_entities", {"count": 0}),
        ("delete_last_entities", {"count": 50}),
        ("get_entities", {}),
    ]),
    "delete everything": (drawn, [
        ("delete_all_entities", {}),
        ("delete_all_entities", {"confirm": False}),
        ("delete_all_entities", {"confirm": "true"}),
        ("delete_all_entities", {"confirm": True}),
        ("get_entities", {}),
    ]),
    "export": (everything, [
        ("export_drawing", {"document": "none.dwg"}),
        ("export_drawing", {"max_entities": 0}),
        ("export_drawing", {}),
        ("get_export_status", {"job_id": JOB_ID}),
        ("cancel_export", {"job_id": JOB_ID}),
        ("get_export_status", {"job_id": "x"}),
        ("cancel_export", {"job_id": "x"}),
        ("get_export_status", {}),
    ]),
    "a failed export": (everything, [("export_drawing", {"max_entities": 3}), ("get_export_status", {"job_id": JOB_ID})]),
    "no drawing open": (start_tab, [
        ("get_drawing_info", {}),
        ("get_entities", {}),
        ("create_line", {"start": [0, 0], "end": [1, 1]}),
        ("create_or_get_layer", {"layer_name": "PIPES"}),
        ("set_current_layer", {"layer_name": "PIPES"}),
        ("delete_entity_by_handle", {"handle": "7200"}),
        ("delete_last_entities", {}),
        ("delete_all_entities", {"confirm": True}),
        ("undo_last_operation", {}),
        ("zoom_extents", {}),
        ("export_drawing", {}),
    ]),
    "no AutoCAD": (no_autocad, [
        ("get_drawing_info", {}),
        ("create_or_get_layer", {"layer_name": "PIPES"}),
        ("set_current_layer", {"layer_name": "PIPES"}),
        ("zoom_extents", {}),
        ("export_drawing", {}),
    ]),
}


def fixed(monkeypatch, acad, export_module, folder):
    """The same job id, the same clock and a folder of the test's own for every run."""
    monkeypatch.setattr(export_module.uuid, "uuid4", lambda: uuid.UUID(JOB_ID + "0" * 20))
    acad.exports = export_module.ExportJobs(temp=export_module.TempFolder(base=folder), is_busy=acad.exports.is_busy,
                                            clock=lambda: 100.0, now=lambda: NOW)


def settled(acad):
    """A call that started an export is over when its job is."""
    acad.exports.join(JOB_ID, 20)


def plain(text, folder):
    """The text with the test's own folder named <temp>, as it is written inside JSON."""
    return text.replace(str(folder).replace("\\", "\\\\"), "<temp>")
