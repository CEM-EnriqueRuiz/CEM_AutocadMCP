"""delete_entity_by_handle deletes entities only, and answers the truth (CEMENGAL/CEM_Workspace#72).

Until #72 any handle of the drawing was deleted if AutoCAD let it (a layer, a style), and a delete that AutoCAD refused
was answered as done."""
import pythoncom
import pytest

from autocad_mcp import server as server_module
from fake_acad import RPC_E_CALL_REJECTED


def not_found(handle):
    return {"error": f"Entity with handle {handle} not found"}


def test_a_layer_is_not_an_entity(acad, app):
    layer = app.ActiveDocument.Layers.Item("C-ROAD")  # the fake fails the test if it is deleted
    assert acad.delete_entity_by_handle(layer.Handle) == not_found(layer.Handle)


@pytest.mark.parametrize("space", ["model", "layout"])
def test_the_extension_dictionary_of_a_space_is_not_an_entity(acad, app, space):
    """The space owns it, as it does its entities, and AutoCAD lets it be deleted: the draw order goes with it."""
    doc = app.ActiveDocument
    dictionary = doc.add_dictionary(doc.ModelSpace if space == "model" else doc.add_layout("Vista A", 1))
    assert acad.delete_entity_by_handle(dictionary.Handle) == not_found(dictionary.Handle)
    result = acad.delete_entities_by_handles([dictionary.Handle])
    assert result["not_found"] == [dictionary.Handle] and result["deleted_count"] == 0
    assert not dictionary.erased


def test_what_is_inside_a_block_definition_is_left_alone(acad, app):
    inside = app.ActiveDocument.add_block("PUMP").add("AcDbCircle")
    assert acad.delete_entity_by_handle(inside.Handle) == not_found(inside.Handle)
    assert app.ActiveDocument.Blocks.Item("PUMP").Count == 1


def test_an_entity_of_a_layout_is_deleted(acad, app):
    sheet = app.ActiveDocument.add_layout("Vista A", 1)
    entity = sheet.add("AcDbText", TextString="x")
    result = acad.delete_entity_by_handle(entity.Handle)
    assert result == {"success": True, "handle": entity.Handle,
                      "message": f"Entity with handle {entity.Handle} deleted successfully"}
    assert sheet.Count == 0


def test_a_delete_that_autocad_refuses_is_told(acad, app):
    entity = app.ActiveDocument.ModelSpace.add("AcDbLine")

    def locked():
        raise Exception("On locked layer")

    entity.Delete = locked
    assert acad.delete_entity_by_handle(entity.Handle) == {"error": "Failed to delete entity: On locked layer"}
    assert app.ActiveDocument.ModelSpace.Count == 1


def test_a_regen_that_fails_does_not_undo_the_truth(acad, app):
    entity = app.ActiveDocument.ModelSpace.add("AcDbLine")
    deletes = []
    real = entity.Delete
    entity.Delete = lambda: (deletes.append(1), real())

    def busy(which):
        raise pythoncom.com_error(RPC_E_CALL_REJECTED, "Call was rejected by callee.", None, None)

    app.ActiveDocument.Regen = busy
    assert acad.delete_entity_by_handle(entity.Handle)["success"] is True
    assert deletes == [1]


def test_a_busy_autocad_is_not_an_entity_not_found(acad, app, monkeypatch):
    monkeypatch.setattr(server_module.time, "sleep", lambda s: None)
    entity = app.ActiveDocument.ModelSpace.add("AcDbLine")

    def busy(handle):
        raise pythoncom.com_error(RPC_E_CALL_REJECTED, "Call was rejected by callee.", None, None)

    app.ActiveDocument.HandleToObject = busy
    assert acad.delete_entity_by_handle(entity.Handle) == {"error": f"Failed to delete entity: {server_module.BUSY_MESSAGE}"}


def test_an_unknown_handle_does_not_read_the_whole_drawing(acad, app):
    space = app.ActiveDocument.ModelSpace
    for _ in range(5):
        space.add("AcDbLine")
    space.item_calls = 0
    assert acad.delete_entity_by_handle("FFFF") == not_found("FFFF")
    assert space.item_calls == 0


def test_an_entity_of_model_space_is_deleted_as_before(acad, app):
    entity = app.ActiveDocument.ModelSpace.add("AcDbLine")
    assert acad.delete_entity_by_handle(entity.Handle.lower())["success"] is True
    assert app.ActiveDocument.ModelSpace.Count == 0
