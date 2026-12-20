"""A bulk delete whose AutoCAD gets busy half way, or whose drawing the user changes meanwhile (CEMENGAL/CEM_Workspace#72).

Each entity asked for ends in one of three counts, deleted, failed or not looked at, whatever stops the call; and calling
again as the answer says leaves nothing behind that could be deleted."""
import pytest

from autocad_mcp import server as server_module
from autocad_mcp.profile import AUTOCAD
from interrupted import FOREVER, Interrupted

WALLS = 20
ROOMS = WALLS * 2  # a wall, something else, a wall...

WAYS = {
    "type": lambda a: a.delete_entities_by_type("AcDbLine"),
    "layer": lambda a: a.delete_entities_by_layer("WALLS"),
    "color": lambda a: a.delete_entities_by_color("red"),
    "type and color": lambda a: a.delete_entities_by_type_and_color("AcDbLine", "red"),
    "all": lambda a: a.delete_all_entities(confirm=True),
    "last": lambda a: a.delete_last_entities(30),
}


@pytest.fixture
def busy(monkeypatch, acad, app):
    return Interrupted(monkeypatch, app)


def space_of(app):
    return app.ActiveDocument.ModelSpace


def left(app):
    return [entity.Handle for entity in space_of(app).items]


def draw(app):
    """The drawing, and for each way of deleting, the handles it is asked for."""
    space = space_of(app)
    made = [space.add("AcDbCircle" if i % 2 else "AcDbLine", "0" if i % 2 else "WALLS", Color=5 if i % 2 else 1).Handle for i in range(ROOMS)]
    return {way: made if way == "all" else made[-30:] if way == "last" else made[::2] for way in WAYS}


def lock(entity):
    def locked():
        raise Exception("On locked layer")
    entity.Delete = locked
    return entity.Handle


def not_looked_at(result):
    return result.get("not_checked", result.get("remaining", 0))


def accounts(result):
    assert result["deleted_count"] == len(result["deleted_handles"])
    return result["deleted_count"] + result.get("failed_count", 0) + not_looked_at(result)


def again(acad, way, result):
    return acad.delete_last_entities(result["remaining"]) if way == "last" else WAYS[way](acad)


@pytest.mark.parametrize("way", WAYS)
def test_a_command_of_two_seconds_is_waited_for(acad, app, busy, way):
    wanted = draw(app)[way]
    busy.command(seconds=2, delete=12)
    result = WAYS[way](acad)
    assert result["deleted_handles"] == wanted and "truncated" not in result and "failed_count" not in result


@pytest.mark.parametrize("way", WAYS)
def test_a_command_that_goes_on_stops_it_with_its_counts(acad, app, busy, way):
    wanted = draw(app)[way]
    busy.command(delete=12)
    result = WAYS[way](acad)
    assert result["success"] is True and result["truncated"] is True and "failed_count" not in result
    assert result["deleted_handles"] == wanted[:12] and not (set(left(app)) & set(wanted[:12]))
    assert not_looked_at(result) >= len(wanted) - 12
    assert "stopped because AutoCAD stayed busy" in result["message"] and "again" in result["message"]
    assert busy.now < 10
    busy.ends()
    result = again(acad, way, result)
    assert "truncated" not in result and not set(left(app)) & set(wanted)


@pytest.mark.parametrize("seconds", [1, FOREVER])
@pytest.mark.parametrize("way", WAYS)
def test_no_call_that_autocad_refuses_loses_the_counts(acad, app, busy, way, seconds):
    """The user's command starts at any of the calls the delete makes, one after another."""
    calls, done = 0, False
    while not done:
        space_of(app).items.clear()
        wanted, others = draw(app)[way], set()
        others = set(left(app)) - set(wanted)
        calls += 1
        before = busy.calls
        busy.command(seconds, call=calls)
        result = WAYS[way](acad)
        done = busy.calls - before < calls  # the command started after all the calls it makes
        busy._at_call.clear()
        busy.ends()
        gone = [handle for handle in wanted if handle not in left(app)]
        assert others <= set(left(app))
        if "error" in result:
            assert not gone and "busy" in result["error"]
            continue
        assert result["deleted_handles"] == gone, calls
        assert "failed_count" not in result
        if way in ("all", "last"):
            assert accounts(result) == len(wanted), calls
        else:
            assert len(wanted) - len(gone) <= not_looked_at(result) <= ROOMS
        assert ("truncated" in result) == (not_looked_at(result) > 0)
        if "truncated" in result:
            result = again(acad, way, result)
            assert "truncated" not in result and not set(wanted) & set(left(app)), calls
    assert calls > 60


@pytest.mark.parametrize("way", ["layer", "all", "last"])
def test_one_that_cannot_be_read_is_counted_as_failed(acad, app, busy, way, monkeypatch):
    wanted = draw(app)[way]
    space, item = space_of(app), space_of(app).Item
    unreadable = space.items[ROOMS - 10]

    def read(i):
        if space.items[i] is unreadable:
            raise Exception("Not readable")
        return item(i)

    monkeypatch.setattr(space, "Item", read)
    result = WAYS[way](acad)
    assert result["failed_count"] == 1 and result["first_error"] == "Not readable"
    assert left(app) == [h for h in left(app) if h not in wanted or h == unreadable.Handle]
    assert result["deleted_count"] == len(wanted) - 1


@pytest.mark.parametrize("way", ["layer", "last"])
def test_an_autocad_that_dies_does_not_lose_what_was_deleted(acad, app, busy, way):
    wanted = draw(app)[way]

    def dies():
        if busy.deletes >= 5:
            raise Exception("The RPC server is unavailable")

    busy.person = dies
    result = WAYS[way](acad)
    assert result["deleted_handles"] == wanted[:5] and result["truncated"] is True
    assert "stopped because The RPC server is unavailable" in result["message"]


# What the user does to the drawing meanwhile

@pytest.mark.parametrize("way", ["layer", "all"])
def test_what_the_user_erases_while_it_waits_makes_it_skip_none(acad, app, busy, way):
    wanted = draw(app)[way]
    space = space_of(app)
    others = [entity for entity in space.items if entity.Handle not in wanted] or space.items[-1:]
    busy.command(seconds=2, call=60, does=others[0].Delete)
    results = [WAYS[way](acad)]
    while "truncated" in results[-1]:
        results.append(again(acad, way, results[-1]))
    assert not set(wanted) & set(left(app))
    if len(results) > 1:
        assert "stopped because the drawing changed meanwhile" in results[0]["message"]


def test_erased_while_it_looks_at_others_the_next_one_is_not_jumped_over(acad, app, busy):
    """A long stretch with nothing to delete: no count is read there, so only the wait tells that something may have moved."""
    space = space_of(app)
    others = [space.add("AcDbCircle") for _ in range(30)]
    wall = space.add("AcDbLine", "WALLS")
    space.add("AcDbCircle")
    for call in range(1, 90):
        busy.command(seconds=1, call=call, does=others.pop().Delete if others else None)
        result = WAYS["layer"](acad)
        while "truncated" in result or "changed meanwhile" in result.get("error", ""):  # or it could not begin
            result = WAYS["layer"](acad)
        busy._at_call.clear()
        assert wall.Handle not in left(app), call
        space.items.insert(len(space.items) - 1, wall)
        others.append(space.add("AcDbCircle"))


@pytest.mark.parametrize("act", ["erase the first", "erase one of the last", "draw", "erase the first and draw"])
def test_the_last_ones_never_reach_what_nobody_asked_for(acad, app, busy, act):
    """Whatever the user erases or draws while it waits, and at whatever call."""
    space = space_of(app)
    for call in range(1, 60):
        space.items.clear()
        draw(app)
        asked, began = [set(left(app)[-10:])], busy.deletes

        def does():
            if act.startswith("erase"):
                space.items.pop(-2 if act == "erase one of the last" else 0)
            if act.endswith("draw"):
                space.add("AcDbText", TextString="the user's")
            if busy.deletes == began:  # before it deleted any: these may be the last ones it found
                asked.append(set(left(app)[-10:]))

        busy.command(seconds=1, call=call, does=does)
        result = acad.delete_last_entities(10)
        busy._at_call.clear()
        acad._cut.clear()  # each one is the first
        if "error" in result:  # it changed as it began: it deletes nothing
            assert "changed meanwhile" in result["error"] and busy.deletes == began, call
            continue
        assert any(set(result["deleted_handles"]) <= each for each in asked), call


@pytest.mark.parametrize("taken, stuck", [(5, ()), (5, (20, 25)), (25, (20, 25)), (35, ()), (35, (20, 25))])
def test_one_of_the_last_that_takes_another_with_it_leaves_none_of_them_behind(acad, app, busy, taken, stuck):
    """Taken from before the last ones (5), from those already passed over because they failed (25), or still to come (35)."""
    draw(app)
    space = space_of(app)
    kept, gone, locked = left(app)[:20], space.items[taken], [lock(space.items[i]) for i in stuck]
    first, delete = space.items[28], space.items[28].Delete
    first.Delete = lambda: (delete(), space.items.remove(gone))
    result = acad.delete_last_entities(20)
    assert left(app) == [handle for handle in [*kept, *locked] if handle != gone.Handle]
    assert "truncated" not in result and result.get("failed_count", 0) == len(stuck)
    assert result["deleted_count"] == 20 - len(stuck) - (taken == 35)


def test_the_same_delete_again_starts_over_when_one_was_erased_and_another_drawn(acad, app, busy):
    """The same number of entities, and not the same ones: going on from where it stopped would jump over one."""
    space = space_of(app)
    others = [space.add("AcDbCircle") for _ in range(10)]
    walls = [space.add("AcDbLine", "WALLS").Handle for _ in range(5)]
    busy.command(call=3 + 1 + 2 * 12)
    result = WAYS["layer"](acad)
    assert result["truncated"] is True and result["deleted_count"] < 5
    busy.ends()
    others[0].Delete()
    space.add("AcDbCircle")
    assert "truncated" not in WAYS["layer"](acad)
    assert not set(walls) & set(left(app))


# The last ones, again

def cut(acad, app, busy, count=10, after=4):
    draw(app)
    busy.command(delete=after)
    result = acad.delete_last_entities(count)
    busy.ends()
    assert result["remaining"] == count - after and f"count={count - after}" in result["message"]
    return result["remaining"]


CHANGED = {"error": "The drawing has changed since delete_last_entities stopped, so its last 6 entities may not be the 6 that were left. "
                    "Nothing was deleted. Look at the drawing and ask again for how many to delete"}


def test_the_last_ones_again_with_the_drawing_as_it_was(acad, app, busy):
    remaining = cut(acad, app, busy)
    before = left(app)
    result = acad.delete_last_entities(remaining)
    assert result["deleted_handles"] == before[-6:] and "truncated" not in result


@pytest.mark.parametrize("change", ["drawn", "erased", "both"])
def test_the_last_ones_again_after_the_user_changed_it_deletes_nothing_and_says_so(acad, app, busy, change):
    remaining = cut(acad, app, busy)
    if change != "drawn":
        space_of(app).items.pop(0)
    if change != "erased":
        space_of(app).add("AcDbText", TextString="the user's")
    before = left(app)
    assert acad.delete_last_entities(remaining) == CHANGED and left(app) == before
    result = acad.delete_last_entities(remaining)  # asked again, knowing it: the cut is forgotten
    assert result["deleted_handles"] == before[-6:] and result["deleted_count"] == 6


def test_a_call_that_autocad_refuses_before_it_deletes_does_not_forget_the_cut(acad, app, busy):
    for call in range(1, 40):
        space_of(app).items.clear()
        remaining = cut(acad, app, busy)
        busy.command(call=call)
        result = acad.delete_last_entities(remaining)
        busy._at_call.clear()
        busy.ends()
        if "error" not in result:  # it began: from here on the counts are in its answer
            assert call > 5
            return
        space_of(app).add("AcDbText", TextString="the user's")
        before = left(app)
        assert "busy" in result["error"] and acad.delete_last_entities(remaining) == CHANGED, call
        assert left(app) == before
    raise AssertionError("it never began")


def test_another_number_forgets_the_cut_and_deletes_as_always(acad, app, busy):
    remaining = cut(acad, app, busy)
    space_of(app).add("AcDbText", TextString="the user's")
    before = left(app)
    assert acad.delete_last_entities(2)["deleted_handles"] == before[-2:]
    assert acad.delete_last_entities(remaining)["deleted_handles"] == before[-8:-2]


def test_a_cut_in_one_drawing_says_nothing_of_another(acad, app, busy):
    from fake_acad import FakeDocument
    remaining = cut(acad, app, busy)
    first = app.ActiveDocument
    app.open(FakeDocument(name="Other.dwg"))
    draw(app)
    before = left(app)
    assert acad.delete_last_entities(remaining)["deleted_handles"] == before[-6:]
    app.ActiveDocument = first
    space_of(app).add("AcDbText", TextString="the user's")
    assert acad.delete_last_entities(remaining) == CHANGED


@pytest.mark.parametrize("stuck", [1, 3, 25])
def test_the_last_ones_that_cannot_be_deleted_leave_no_other_behind(acad, app, busy, stuck):
    """QA-4: counted from the end again, the one that failed took the place of one that could be deleted."""
    busy.cost = 1.0
    wanted = draw(app)["last"]
    locked = [lock(entity) for entity in space_of(app).items[-stuck:]]
    result, calls = acad.delete_last_entities(30), 1
    while "truncated" in result:
        result, calls = acad.delete_last_entities(result["remaining"]), calls + 1
        assert calls < 20
    assert calls > 1 and set(left(app)) & set(wanted) == set(locked)


# By their handles

def test_by_handles_stops_at_the_budget_and_gives_the_ones_left(acad, app, busy):
    busy.cost = 39 / (223 * 5)  # what a COM call took in a real drawing: 39 s for 223 layers, five calls each
    handles = [space_of(app).add("AcDbLine").Handle for _ in range(800)]
    keep = space_of(app).add("AcDbLine").Handle
    asked, results, deleted = [*handles, "FFFF"], [], []
    while asked:
        began = busy.now
        results.append(acad.delete_entities_by_handles(asked))
        assert busy.now - began < AUTOCAD.call_timeout
        result = results[-1]
        assert result["deleted_count"] + len(result["not_found"]) + result.get("not_checked", 0) == len(asked)
        assert len(result.get("not_checked_handles", [])) == result.get("not_checked", 0)
        deleted += result["deleted_handles"]
        asked = result.get("not_checked_handles")
    assert len(results) > 1 and results[0]["truncated"] is True
    assert "stopped after 40 s" in results[0]["message"] and "again" in results[0]["message"] and "not_checked_handles" in results[0]["message"]
    assert sorted(deleted) == sorted(handles) and results[-1]["not_found"] == ["FFFF"] and left(app) == [keep]


@pytest.mark.parametrize("seconds", [1, FOREVER])
def test_by_handles_no_call_that_autocad_refuses_loses_the_counts(acad, app, busy, seconds):
    space = space_of(app)
    for call in range(1, 60):
        space.items.clear()
        handles = [space.add("AcDbLine").Handle for _ in range(8)]
        busy.command(seconds, call=call)
        result = acad.delete_entities_by_handles([*handles, "FFFF"])
        busy._at_call.clear()
        busy.ends()
        if "error" in result:
            assert len(left(app)) == 8
            continue
        assert result["deleted_handles"] == [h for h in handles if h not in left(app)]
        assert set(result.get("not_checked_handles", [])) >= set(left(app)) and set(result["not_found"]) <= {"FFFF"}
        if "truncated" in result:
            acad.delete_entities_by_handles(result["not_checked_handles"])
        assert left(app) == [], call


def test_by_handles_one_that_autocad_refuses_to_delete_is_counted(acad, app, busy):
    space = space_of(app)
    handles = [space.add("AcDbLine").Handle for _ in range(5)]
    lock(space.items[2])
    result = acad.delete_entities_by_handles(handles)
    assert (result["deleted_count"], result["failed_count"], result["first_error"]) == (4, 1, "On locked layer")


# The time of a call

@pytest.mark.parametrize("way", [*WAYS, "handles"])
def test_an_autocad_busy_again_and_again_does_not_take_it_past_the_time_of_a_call(acad, app, busy, way):
    draw(app)
    for delete in range(1, ROOMS):
        busy.command(seconds=4.5, delete=delete)
    WAYS[way](acad) if way in WAYS else acad.delete_entities_by_handles(left(app))
    assert server_module.TOOL_BUDGET <= busy.now < AUTOCAD.call_timeout - 5  # and the redraw comes after it


@pytest.mark.parametrize("way", [*WAYS, "handles"])
def test_past_its_time_it_does_not_wait_again(acad, app, busy, way):
    """Busy after every call from just before its time is over, whatever it was doing then."""
    budget, busy.cost = server_module.TOOL_BUDGET, 0.5
    for calls_before in range(1, 11):
        space_of(app).items.clear()
        draw(app)
        acad._cut.clear()
        busy.restless = None
        busy.ends()
        began = busy.now
        busy.restless = (began + budget - calls_before * busy.cost, 4.5)
        WAYS[way](acad) if way in WAYS else acad.delete_entities_by_handles(left(app))
        assert budget - 5 <= busy.now - began <= budget + 5 + 4 * busy.cost, calls_before
