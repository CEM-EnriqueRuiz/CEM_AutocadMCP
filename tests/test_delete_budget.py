"""A bulk delete ends inside the call's time, as the listings do, and says what it left (CEMENGAL/CEM_Workspace#72).

Called from the network, a delete that outlived the 60 s went on alone in AutoCAD and nobody knew what it had deleted."""
import pytest

from autocad_mcp import server as server_module


class Clock:
    """A clock the deletes move: each one costs a second."""

    def __init__(self, monkeypatch, app, budget):
        self.now = 0.0
        monkeypatch.setattr(server_module.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(server_module, "TOOL_BUDGET", budget)
        for entity in app.ActiveDocument.ModelSpace.items:
            entity.Delete = self.slow(entity)

    def slow(self, entity):
        def delete():
            self.now += 1
            entity.space.items.remove(entity)
        return delete


def fill(app, count, object_name="AcDbLine", **props):
    space = app.ActiveDocument.ModelSpace
    return [space.add(object_name, "0", **props).Handle for _ in range(count)]


def left(app):
    return [entity.Handle for entity in app.ActiveDocument.ModelSpace.items]


@pytest.mark.parametrize("delete", [
    lambda a: a.delete_all_entities(confirm=True),
    lambda a: a.delete_entities_by_type("AcDbLine"),
    lambda a: a.delete_entities_by_layer("0"),
    lambda a: a.delete_entities_by_color("256"),
    lambda a: a.delete_entities_by_type_and_color("AcDbLine", "256"),
])
def test_it_stops_at_the_budget_and_says_so(acad, app, monkeypatch, delete):
    handles = fill(app, 7)
    Clock(monkeypatch, app, budget=3)
    result = delete(acad)
    assert result["success"] is True and result["truncated"] is True
    assert result["deleted_handles"] == handles[:3] and result["deleted_count"] == 3
    assert result["not_checked"] == 4
    assert "4" in result["message"] and "again" in result["message"]
    assert left(app) == handles[3:]


def test_the_same_call_again_goes_on_until_it_ends(acad, app, monkeypatch):
    fill(app, 7)
    Clock(monkeypatch, app, budget=3)
    results = [acad.delete_all_entities(confirm=True) for _ in range(3)]
    assert [r["deleted_count"] for r in results] == [3, 3, 1]
    assert "truncated" not in results[-1] and results[-1]["message"] == "Deleted 1 entities (all)"
    assert left(app) == []


def test_a_delete_that_ends_in_time_answers_as_before(acad, app):
    handles = fill(app, 450) + fill(app, 1, "AcDbCircle")
    result = acad.delete_entities_by_type("AcDbLine")
    assert result == {"success": True, "deleted_count": 450, "deleted_handles": handles[:450],
                      "message": "Deleted 450 entities (type AcDbLine)"}
    assert left(app) == handles[450:]


def test_entities_that_do_not_match_are_never_skipped_past(acad, app):
    """The space shrinks while it is read: nothing is left unread for it."""
    space = app.ActiveDocument.ModelSpace
    keep, gone = [], []
    for i in range(1000):
        (gone if i % 3 else keep).append(space.add("AcDbLine" if i % 3 else "AcDbCircle").Handle)
    result = acad.delete_entities_by_type("AcDbLine")
    assert result["deleted_handles"] == gone and left(app) == keep


def test_one_that_takes_others_with_it_leaves_none_unread(acad, app):
    """Deleting one entity can erase another (a dimension's, a leader's): the ones after it move too."""
    space = app.ActiveDocument.ModelSpace
    entities = [space.add("AcDbCircle" if i in (0, 1) else "AcDbLine") for i in range(600)]
    first_line = entities[2]

    def with_the_circles():
        for entity in (first_line, entities[0], entities[1]):
            space.items.remove(entity)

    first_line.Delete = with_the_circles
    result = acad.delete_entities_by_type("AcDbLine")
    assert result["deleted_count"] == 598 and left(app) == []


def test_one_that_fails_is_counted_once_and_does_not_stop_the_rest(acad, app):
    handles = fill(app, 300)

    def locked():
        raise Exception("On locked layer")

    app.ActiveDocument.ModelSpace.items[1].Delete = locked
    result = acad.delete_all_entities(confirm=True)
    assert result["deleted_count"] == 299 and result["failed_count"] == 1 and result["first_error"] == "On locked layer"
    assert left(app) == [handles[1]]


def test_the_last_ones_are_deleted_in_their_order_so_the_rest_are_still_the_last(acad, app, monkeypatch):
    handles = fill(app, 10)
    Clock(monkeypatch, app, budget=2)
    result = acad.delete_last_entities(5)
    assert result["deleted_handles"] == handles[5:7] and result["truncated"] is True
    assert result["remaining"] == 3 and "count=3" in result["message"]
    result = acad.delete_last_entities(result["remaining"])
    assert result["deleted_handles"] == handles[7:9] and result["remaining"] == 1
    result = acad.delete_last_entities(result["remaining"])
    assert "truncated" not in result and left(app) == handles[:5]


def test_the_last_ones_are_not_looked_for_in_the_whole_drawing(acad, app):
    handles = fill(app, 1000)
    space = app.ActiveDocument.ModelSpace
    space.item_calls = 0
    assert acad.delete_last_entities(3)["deleted_handles"] == handles[-3:]
    assert space.item_calls <= 2 * 3 + 2 * 5 + 1  # each one and its check, and the few that tell where they begin and end


def test_no_time_at_all_deletes_nothing_and_says_so(acad, app, monkeypatch):
    fill(app, 2)
    monkeypatch.setattr(server_module, "TOOL_BUDGET", 0)
    assert acad.delete_all_entities(confirm=True)["truncated"] is True
    assert acad.delete_last_entities(2)["remaining"] == 2
    assert len(left(app)) == 2


def slow_to_read(acad, app, monkeypatch, budget):
    """A large drawing: every entity read costs a second, the last five, which each call reads first, and their check included."""
    clock = Clock(monkeypatch, app, budget + 5 + 1)
    space = app.ActiveDocument.ModelSpace
    item = space.Item

    def read(i):
        clock.now += 1
        return item(i)

    monkeypatch.setattr(space, "Item", read)
    return clock


def test_matches_far_into_a_large_drawing_are_reached_by_calling_again(acad, app, monkeypatch):
    fill(app, 10, "AcDbCircle")
    far = fill(app, 2)
    slow_to_read(acad, app, monkeypatch, budget=4)
    results = [acad.delete_entities_by_type("AcDbLine") for _ in range(4)]
    assert [r["deleted_count"] for r in results] == [0, 0, 1, 1]
    assert [r.get("not_checked") for r in results] == [8, 4, 1, None]
    assert sum((r["deleted_handles"] for r in results), []) == far


def test_another_call_or_a_drawing_that_changed_starts_from_the_beginning(acad, app, monkeypatch):
    fill(app, 10, "AcDbCircle")
    slow_to_read(acad, app, monkeypatch, budget=4)
    assert acad.delete_entities_by_type("AcDbLine")["not_checked"] == 6
    assert acad.delete_entities_by_layer("NONE")["not_checked"] == 6  # another call
    assert acad.delete_entities_by_type("AcDbLine")["not_checked"] == 6  # forgotten by then
    first = fill(app, 1)
    app.ActiveDocument.ModelSpace.items.insert(0, app.ActiveDocument.ModelSpace.items.pop())  # the user draws
    assert acad.delete_entities_by_type("AcDbLine")["deleted_handles"] == first
